"""PhotoShield local web app: FastAPI backend + static editorial frontend.

Design constraints, in order:
1. local-first: bind 127.0.0.1 by default, refuse non-loopback Host headers, no external calls
   (the only optional one is OpenTimestamps, and only when the user presses the button);
2. a per-run token in the URL is required for every /api call, so another page open in the
   same browser cannot drive the app;
3. one protection job at a time, progress polled from the UI, temporary files reaped after an hour;
4. the passphrase and the private key never touch the disk here: they live in the request only.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import secrets
import shutil
import tempfile
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from .. import __version__
from .. import provenance as pv
from .. import sanitize as sn
from .. import trust

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 32 * 1024 * 1024
MAX_JSON = 16 * 1024 * 1024
JOB_TTL = 60 * 60
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
PROFILES = ("leggero", "bilanciato", "forte")
SIDES = ("384", "512", "768", "1024", "1536", "piena")
FILE_KINDS = ("png", "manifest", "original")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
}
# `--preview` exists to show the app inside a hosted preview iframe; framing stays closed everywhere else.
PREVIEW_HEADERS = {k: v for k, v in SECURITY_HEADERS.items() if k != "X-Frame-Options"}
PREVIEW_HEADERS["Content-Security-Policy"] = SECURITY_HEADERS["Content-Security-Policy"].replace(
    "frame-ancestors 'none'", "frame-ancestors *"
)
# Shown only with --preview: there the photo leaves the machine, so the page must say it.
PREVIEW_NOTICE = (
    '<div class="preview-warning" role="alert">'
    "<b>Demo ospitata.</b> La foto che carichi viene inviata a questo server e resta in una "
    "cartella temporanea fino a un'ora. Usa solo immagini di prova, non foto personali."
    "</div>"
)
# Mirror of protect.PROFILES, used only to describe the UI when torch is not installed.
_PROFILE_FALLBACK = {
    "leggero": {"eps_8bit": 2.0, "steps": 60},
    "bilanciato": {"eps_8bit": 4.0, "steps": 100},
    "forte": {"eps_8bit": 8.0, "steps": 160},
}

_VAE_CACHE: dict[bool, list] = {}
_VAE_LOCK = threading.Lock()


@dataclass
class Job:
    id: str
    directory: str
    status: str = "queued"
    progress: float = 0.0
    phase: str = "In coda"
    error: str | None = None
    result: dict | None = None
    created: float = field(default_factory=time.time)


def _torch_available() -> bool:
    import importlib.util

    return importlib.util.find_spec("torch") is not None and importlib.util.find_spec("diffusers") is not None


def _device() -> str:
    if not _torch_available():
        return "assente"
    from ..protect import get_device

    return get_device()


def _load_vaes(ensemble: bool):
    from .. import protect as ps

    key = bool(ensemble)
    with _VAE_LOCK:
        if key not in _VAE_CACHE:
            ids = ps.ENSEMBLE_VAES if key else [ps.DEFAULT_VAE]
            _VAE_CACHE[key] = ps.load_vaes(ids)
        return _VAE_CACHE[key]


_PATH_PATTERNS = (
    re.compile(r"\b[A-Za-z]:\\[^\s'\"]*"),                 # Windows absolute path
    re.compile(r"(?<![\w/])/(?:[^\s/'\"]+/)*[^\s/'\"]+"),  # POSIX absolute path
)


def _safe_error(error: BaseException) -> str:
    """Error text for the UI, with absolute paths masked: they describe the host, not the photo."""
    name = type(error).__name__
    text = str(error).strip().replace("\n", " ")
    for pattern in _PATH_PATTERNS:
        text = pattern.sub("<percorso>", text)
    if len(text) > 300:
        text = text[:297] + "..."
    return f"{name}: {text}" if text else name


def _run_protect(job: Job, data: bytes, filename: str, profile: str, side: str, ensemble: bool) -> None:
    """Worker: one protection job. Never logs pixels, paths or parameters beyond the report."""
    try:
        job.status = "running"
        job.phase = "Preparo l'immagine"
        from .. import protect as ps

        try:
            image = Image.open(io.BytesIO(data))
            image.load()
        except Exception as error:  # noqa: BLE001 - reported to the user, not swallowed
            raise ValueError("Immagine non leggibile: usa JPG, PNG o WEBP.") from error

        max_side = None if side == "piena" else int(side)
        working = ps.prepare_image(image, max_side)
        job.phase = "Carico il modello VAE (la prima volta scarica circa 330 MB)"
        vaes = _load_vaes(ensemble)
        params = ps.PROFILES[profile]

        def progress(fraction: float) -> None:
            job.progress = max(0.0, min(1.0, float(fraction)))
            job.phase = "Ottimizzazione della perturbazione"

        job.phase = "Ottimizzazione della perturbazione"
        protected, report = ps.encoder_attack(
            image, vaes=vaes, eps=params["eps"], steps=params["steps"],
            max_side=max_side, progress=progress,
        )

        job.phase = "Scrivo PNG e manifest"
        png = pv.export_png_bytes(protected)
        manifest = pv.build_manifest(working, protected, png, report, original_bytes=data)
        stem = Path(filename).stem or "foto"
        out = Path(job.directory)
        (out / "protected.png").write_bytes(png)
        (out / "manifest.json").write_bytes(pv.manifest_bytes(manifest))
        working.save(out / "original.jpg", "JPEG", quality=88)

        job.result = {
            "name": stem,
            "size": list(protected.size),
            "source_size": report.get("source_size"),
            "report": report,
            "manifest": manifest,
            "files": {kind: kind for kind in FILE_KINDS},
        }
        job.progress = 1.0
        job.phase = "Fatto"
        job.status = "done"
    except Exception as error:  # noqa: BLE001 - the UI needs the reason, the process must survive
        job.status = "error"
        job.error = _safe_error(error)
        job.phase = "Errore"


def create_app(token: str | None = None, allowed_hosts=(), preview: bool = False) -> FastAPI:
    token = token or secrets.token_urlsafe(24)
    allowed = set(LOOPBACK) | {h.lower() for h in allowed_hosts}
    headers = PREVIEW_HEADERS if preview else SECURITY_HEADERS
    app = FastAPI(title="PhotoShield", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token
    app.state.preview = bool(preview)
    app.state.allowed_hosts = allowed
    jobs: dict[str, Job] = {}
    lock = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photoshield-job")

    # ---------------------------------------------------------------- security
    @app.middleware("http")
    async def guard(request: Request, call_next):
        async def blocked(detail: str, status: int):
            resp = JSONResponse({"detail": detail}, status_code=status)
            resp.headers.update(headers)
            return resp

        host = request.headers.get("host", "")
        hostname = (urlsplit(f"//{host}").hostname or "").lower()
        if hostname and hostname not in allowed:
            return await blocked("Host non consentito: PhotoShield ascolta solo in locale.", 403)

        path = request.url.path
        if path.startswith("/api"):
            if request.method == "POST":
                origin = request.headers.get("origin")
                if origin:
                    origin_host = (urlsplit(origin).hostname or "").lower()
                    if origin_host not in allowed:
                        return await blocked("Origine non consentita.", 403)
            supplied = request.headers.get("x-photoshield-token") or request.query_params.get("t") or ""
            if not secrets.compare_digest(supplied, token):
                return await blocked("Token mancante o errato: apri il link stampato nel terminale.", 401)
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
        else:
            response = await call_next(request)
        response.headers.update(headers)
        return response

    # ---------------------------------------------------------------- helpers
    async def read_limited(upload: UploadFile, limit: int = MAX_UPLOAD) -> bytes:
        data = await upload.read(limit + 1)
        if not data:
            raise HTTPException(400, "File vuoto.")
        if len(data) > limit:
            raise HTTPException(413, f"File troppo grande (massimo {limit // (1024 * 1024)} MB).")
        return data

    def get_job(job_id: str) -> Job:
        with lock:
            job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Risultato scaduto o inesistente: rilancia la protezione.")
        return job

    def parse_json(data: bytes, label: str) -> dict:
        try:
            obj = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise HTTPException(422, f"{label} non è un JSON valido.") from error
        if not isinstance(obj, dict):
            raise HTTPException(422, f"{label} deve essere un oggetto JSON.")
        return obj

    def reaper() -> None:
        while True:
            time.sleep(60)
            now = time.time()
            with lock:
                expired = [job for job in jobs.values() if now - job.created > JOB_TTL]
                for job in expired:
                    jobs.pop(job.id, None)
            for job in expired:
                shutil.rmtree(job.directory, ignore_errors=True)

    threading.Thread(target=reaper, name="photoshield-reaper", daemon=True).start()

    # ---------------------------------------------------------------- meta
    @app.get("/api/meta")
    async def meta():
        profiles = _PROFILE_FALLBACK
        if _torch_available():
            profiles = {name: {"eps_8bit": round(p["eps"] * 255, 3), "steps": p["steps"]}
                        for name, p in _profiles().items()}
        return {
            "version": __version__,
            "engine": _torch_available(),
            "device": _device(),
            "profiles": profiles,
            "sides": list(SIDES),
            "limits": {"upload_mb": MAX_UPLOAD // (1024 * 1024)},
        }

    # ---------------------------------------------------------------- protect
    @app.post("/api/protect")
    async def protect(
        image: UploadFile = File(...),
        profile: str = Form("bilanciato"),
        side: str = Form("512"),
        ensemble: bool = Form(False),
    ):
        if profile not in PROFILES:
            raise HTTPException(422, "Profilo sconosciuto.")
        if side not in SIDES:
            raise HTTPException(422, "Risoluzione sconosciuta.")
        if not _torch_available():
            raise HTTPException(
                503,
                "Motore non installato: esegui `pip install -r requirements-ml.txt` e riavvia.",
            )
        data = await read_limited(image)
        try:
            probe = Image.open(io.BytesIO(data))
            probe.verify()
        except Exception as error:  # noqa: BLE001 - reject before queueing a job
            raise HTTPException(422, "Immagine non leggibile: usa JPG, PNG o WEBP.") from error
        job_id = secrets.token_hex(8)
        directory = tempfile.mkdtemp(prefix=f"photoshield-{job_id}-")
        job = Job(id=job_id, directory=directory)
        with lock:
            jobs[job_id] = job
        pool.submit(_run_protect, job, data, image.filename or "foto", profile, side, bool(ensemble))
        return {"job_id": job_id}

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: str):
        job = get_job(job_id)
        with lock:
            return {
                "status": job.status,
                "progress": job.progress,
                "phase": job.phase,
                "error": job.error,
                "result": job.result if job.status == "done" else None,
            }

    @app.get("/api/jobs/{job_id}/file/{kind}")
    async def job_file(job_id: str, kind: str):
        if kind not in FILE_KINDS:
            raise HTTPException(404, "File sconosciuto.")
        job = get_job(job_id)
        if job.status != "done":
            raise HTTPException(409, "Il risultato non è ancora pronto.")
        names = {"png": ("protected.png", "image/png"), "manifest": ("manifest.json", "application/json"),
                 "original": ("original.jpg", "image/jpeg")}
        filename, media = names[kind]
        path = Path(job.directory) / filename
        if not path.exists():
            raise HTTPException(404, "File non più disponibile.")
        return FileResponse(path, media_type=media, filename=filename)

    # ---------------------------------------------------------------- sanitize
    @app.post("/api/sanitize")
    async def sanitize_photo(image: UploadFile = File(...)):
        data = await read_limited(image)
        try:
            # HEIC richiede una ricodifica: fuori dal loop async, come i job di protezione.
            result = await run_in_threadpool(sn.sanitize_bytes, data)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(image.filename or "foto").stem).strip("._-")
        filename = f"{(stem or 'foto')[:60]}-pulita{sn.EXTENSIONS[result.format]}"
        report = json.dumps(result.report, ensure_ascii=True, separators=(",", ":"))
        if len(report.encode("ascii")) > 6000:  # header HTTP: si tiene solo l'essenziale
            keep = ("format", "width", "height", "bytes_in", "bytes_out", "orientation_applied",
                    "reencoded", "removed")
            report = json.dumps({key: result.report[key] for key in keep},
                                ensure_ascii=True, separators=(",", ":"))
        return Response(
            result.data,
            media_type=sn.MEDIA_TYPES[result.format],
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-PhotoShield-Report": report,
            },
        )

    # ---------------------------------------------------------------- verify
    @app.post("/api/verify")
    async def verify(
        image: UploadFile = File(...),
        manifest: UploadFile = File(...),
        fingerprint: str = Form(""),
    ):
        suspect = await read_limited(image)
        signed = parse_json(await read_limited(manifest, MAX_JSON), "Il file firmato")
        try:
            result = trust.check(suspect, signed, fingerprint.strip() or None)
        except Exception as error:  # noqa: BLE001 - a corrupt image is a user error, not a crash
            raise HTTPException(422, f"Controllo non riuscito ({_safe_error(error)}).") from error
        result["file"] = {
            "name": Path(image.filename or "immagine").name,
            "sha256": pv.sha256_bytes(suspect),
            "bytes": len(suspect),
        }
        return result

    @app.post("/api/evidence")
    async def evidence(
        image: UploadFile = File(...),
        manifest: UploadFile = File(...),
        fingerprint: str = Form(""),
    ):
        suspect = await read_limited(image)
        signed = parse_json(await read_limited(manifest, MAX_JSON), "Il file firmato")
        with tempfile.TemporaryDirectory(prefix="photoshield-evidence-") as tmp:
            out = Path(tmp) / "prove.zip"
            try:
                trust.build_evidence_pack(suspect, image.filename or "sospetta", signed, out,
                                          fingerprint.strip() or None)
            except Exception as error:  # noqa: BLE001
                raise HTTPException(422, f"Pacchetto non creato ({_safe_error(error)}).") from error
            data = out.read_bytes()
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="photoshield-prove.zip"'},
        )

    # ---------------------------------------------------------------- trust kit
    @app.post("/api/keys")
    async def keys(passphrase: str = Form(...), handle: str = Form("")):
        try:
            private_pem, public_pem, fingerprint = trust.new_keypair(passphrase)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {
            "private_pem": private_pem.decode("ascii"),
            "public_pem": public_pem.decode("ascii"),
            "fingerprint": fingerprint,
            "pretty_fingerprint": trust.pretty_fingerprint(fingerprint),
            "handle": handle,
        }

    @app.post("/api/sign")
    async def sign(
        manifest: UploadFile = File(...),
        key: UploadFile = File(...),
        passphrase: str = Form(...),
        handle: str = Form(""),
    ):
        key_bytes = await read_limited(key, 64 * 1024)
        manifest_obj = parse_json(await read_limited(manifest, MAX_JSON), "Il manifest")
        try:
            private_key = trust.load_private_bytes(key_bytes, passphrase)
        except Exception as error:  # noqa: BLE001 - bad passphrase and bad key look the same on purpose
            raise HTTPException(422, "Passphrase errata o chiave non valida.") from error
        return trust.sign_manifest(manifest_obj, private_key, handle)

    @app.post("/api/registry")
    async def registry(public_key: UploadFile = File(...), handle: str = Form("")):
        pem = await read_limited(public_key, 64 * 1024)
        try:
            meta = trust.registry_json(handle, pem)
            page = trust.registry_html(handle, pem)
        except Exception as error:  # noqa: BLE001
            raise HTTPException(422, f"Chiave pubblica non valida ({type(error).__name__}).") from error
        return {"fingerprint": meta["fingerprint"], "html": page,
                "json": json.dumps(meta, indent=2, ensure_ascii=False)}

    @app.post("/api/stamp")
    async def stamp(manifest: UploadFile = File(...)):
        data = await read_limited(manifest, MAX_JSON)
        with tempfile.TemporaryDirectory(prefix="photoshield-ots-") as tmp:
            path = Path(tmp) / "signed.json"
            path.write_bytes(data)
            result = trust.ots_stamp(path)
            if result.get("ok") and result.get("proof"):
                proof = Path(result["proof"])
                if proof.exists():
                    import base64

                    return {"ok": True,
                            "proof_b64": base64.b64encode(proof.read_bytes()).decode("ascii")}
        return JSONResponse({"ok": False, "reason": result.get("reason", "OpenTimestamps non disponibile.")})

    # ---------------------------------------------------------------- static
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    async def index():
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        if app.state.preview:
            # Explicit opt-in only (--preview): the token travels in the page so a hosted
            # preview can call the API, and the page must warn that uploads reach the server.
            meta = f'<meta name="photoshield-token" content="{token}">\n</head>'
            page = page.replace("</head>", meta, 1)
            page = page.replace("<body>", "<body>\n" + PREVIEW_NOTICE, 1)
            page = page.replace(
                "<li><b>Locale</b><span>CPU o GPU, nessun upload</span></li>",
                '<li><b>Demo</b><span>l\'immagine viene caricata sul server</span></li>',
                1,
            )
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})

    return app


def _profiles():
    from .. import protect as ps

    return ps.PROFILES


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="photoshield-web", description="PhotoShield — interfaccia locale")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--token", default=None, help="token di sessione (default: generato)")
    parser.add_argument("--no-browser", action="store_true", help="non aprire il browser")
    parser.add_argument("--allow-host", action="append", default=[],
                        help="hostname extra consentito (solo anteprime ospitate)")
    parser.add_argument("--preview", action="store_true",
                        help="anteprima ospitata: mette il token nella pagina e accetta upload "
                             "(NON usare con foto personali)")
    args = parser.parse_args(argv)

    import uvicorn

    if args.preview:
        args.allow_host = list(args.allow_host) + ["127.0.0.1", "localhost"]
    app = create_app(args.token, allowed_hosts=args.allow_host, preview=args.preview)
    url = f"http://{args.host}:{args.port}/?t={app.state.token}"
    engine = _torch_available()
    print()
    print(f"  PhotoShield {__version__} — interfaccia locale")
    print(f"  {url}")
    print("  " + "-" * 62)
    print("  Apri il link qui sopra: contiene il token di questa sessione.")
    print("  Motore: " + ("pronto (" + _device() + ")" if engine else
                          "NON installato — pip install -r requirements-ml.txt"))
    print("  Verifica e firma funzionano anche senza il motore. Ctrl+C per chiudere.")
    if args.preview:
        print("  ATTENZIONE: modalità anteprima — il token è nella pagina e le foto caricate")
        print("  restano sul server fino a un'ora. Non usarla con foto personali.")
    print()
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", access_log=False)
    return 0
