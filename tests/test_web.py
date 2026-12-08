"""Test della nuova interfaccia locale (FastAPI). Non serve torch: percorso verifica + Trust Kit."""
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from photoshield import provenance as pv
from photoshield import trust
from photoshield.sanitize import HEIC_AVAILABLE
from photoshield.web.server import create_app

TOKEN = "token-di-test"


def photo(seed=0, size=(160, 120)):
    rng = np.random.default_rng(seed)
    base = rng.random((size[1] // 8, size[0] // 8, 3))
    return Image.fromarray((base * 255).astype(np.uint8)).resize(size, Image.BICUBIC)


def png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class WebApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fp = trust.generate_keys(self.dir, "passphrase-di-test")
        self.priv = trust.load_private(self.dir / trust.PRIVATE_NAME, "passphrase-di-test")
        self.img = photo()
        self.data = png(self.img)
        self.manifest = pv.build_manifest(self.img, self.img, self.data, {"x": 1})
        self.signed = trust.sign_manifest(self.manifest, self.priv, "tester")
        self.app = create_app(TOKEN)
        self.client = TestClient(self.app, base_url="http://127.0.0.1")
        self.auth = {"X-PhotoShield-Token": TOKEN}

    def tearDown(self):
        self.tmp.cleanup()

    def test_token_required(self):
        self.assertEqual(self.client.get("/api/meta").status_code, 401)
        r = self.client.get("/api/meta", headers=self.auth)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("version", body)
        self.assertEqual(set(body["profiles"]), {"leggero", "bilanciato", "forte"})
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertIn("content-security-policy", r.headers)

    def test_foreign_host_and_origin_are_rejected(self):
        r = self.client.get("/api/meta", headers={**self.auth, "Host": "evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/api/keys", data={"passphrase": "passphrase-di-test"},
                             headers={**self.auth, "Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/api/keys", data={"passphrase": "passphrase-di-test"},
                             headers={**self.auth, "Origin": "http://127.0.0.1"})
        self.assertEqual(r.status_code, 200)

    def test_static_page_loads_without_token(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("PhotoShield", r.text)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(self.client.get("/static/fonts.css").status_code, 200)
        self.assertEqual(self.client.get("/static/fonts/instrument-serif-400-normal.woff2").status_code, 200)

    def test_verify_signed_image_and_evidence(self):
        files = {"image": ("sospetta.png", self.data, "image/png"),
                 "manifest": ("firmato.json", json.dumps(self.signed).encode(), "application/json")}
        r = self.client.post("/api/verify", files=files, data={"fingerprint": self.fp}, headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["signature"]["valid"])
        self.assertTrue(body["signature"]["matches_expected_key"])
        self.assertTrue(body["image"]["exact_match"])
        self.assertIn("corrisponde", body["verdict"])
        self.assertEqual(body["file"]["sha256"], pv.sha256_bytes(self.data))

        r = self.client.post("/api/evidence", files=files, data={"fingerprint": self.fp}, headers=self.auth)
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            names = z.namelist()
        self.assertIn("verification.json", names)
        self.assertFalse(any(n.lower().endswith((".png", ".jpg")) for n in names))

    def test_tampered_manifest_is_refused(self):
        bad = json.loads(json.dumps(self.signed))
        bad["payload_json"] = bad["payload_json"].replace("tester", "hacker")
        files = {"image": ("sospetta.png", self.data, "image/png"),
                 "manifest": ("firmato.json", json.dumps(bad).encode(), "application/json")}
        r = self.client.post("/api/verify", files=files, headers=self.auth)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["signature"]["valid"])
        self.assertIn("NON VALIDO", r.json()["verdict"])

    def test_sign_and_registry_roundtrip(self):
        files = {"manifest": ("manifest.json", json.dumps(self.manifest).encode(), "application/json"),
                 "key": ("chiave.pem", (self.dir / trust.PRIVATE_NAME).read_bytes(), "application/x-pem-file")}
        r = self.client.post("/api/sign", files=files,
                             data={"passphrase": "passphrase-di-test", "handle": "web"},
                             headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        signed = r.json()
        checked = trust.verify_signed(signed)
        self.assertTrue(checked["valid"])
        self.assertEqual(checked["handle"], "web")

        r = self.client.post("/api/sign", files=files,
                             data={"passphrase": "sbagliata", "handle": "web"}, headers=self.auth)
        self.assertEqual(r.status_code, 422)

        files = {"public_key": ("pubblica.pem", (self.dir / trust.PUBLIC_NAME).read_bytes(),
                                "application/x-pem-file")}
        r = self.client.post("/api/registry", files=files,
                             data={"handle": "<script>alert(1)</script>"}, headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["fingerprint"], self.fp)
        self.assertIn(trust.pretty_fingerprint(self.fp), body["html"])
        self.assertNotIn("<script>alert(1)</script>", body["html"])
        self.assertNotIn("PRIVATE KEY", body["html"])

    def test_protect_job_plumbing_with_stub_engine(self):
        report = {
            "steps": 4, "eps_8bit": 4.0, "size": [160, 120], "source_size": [160, 120],
            "quality_vs_original": {"psnr": 40.0, "ssim": 0.98, "mae": 1.0},
            "max_pixel_delta": 4, "seconds": 0.1,
            "latent_shift_toward_target_pct": 20.0, "latent_shift_random_baseline_pct": -30.0,
            "jpeg": {"quality": 75, "shift_pct": 21.0, "retention": 1.05},
            "per_scale": [{"size": [160, 120], "shift_pct": 20.0, "shift_random_pct": -30.0,
                           "loss_export_png": 0.1}],
        }

        def fake_attack(image, vaes=None, eps=0, steps=0, max_side=None, progress=None, **kwargs):
            for fraction in (0.5, 1.0):
                if progress:
                    progress(fraction)
            return photo(3, image.size), report

        with mock.patch("photoshield.web.server._load_vaes", return_value=[object()]), \
                mock.patch("photoshield.protect.encoder_attack", side_effect=fake_attack):
            r = self.client.post("/api/protect", files={"image": ("foto.png", self.data, "image/png")},
                                 data={"profile": "bilanciato", "side": "512"}, headers=self.auth)
            self.assertEqual(r.status_code, 200, r.text)
            job_id = r.json()["job_id"]
            job = {}
            for _ in range(120):
                job = self.client.get(f"/api/jobs/{job_id}", headers=self.auth).json()
                if job["status"] in ("done", "error"):
                    break
                time.sleep(0.05)
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["progress"], 1.0)
        self.assertTrue(job["result"]["manifest"]["sha256_protected_png"])
        for kind, content_type in (("png", "image/png"), ("manifest", "application/json"),
                                   ("original", "image/jpeg")):
            r = self.client.get(f"/api/jobs/{job_id}/file/{kind}", headers=self.auth)
            self.assertEqual(r.status_code, 200, kind)
            self.assertEqual(r.headers["content-type"].split(";")[0], content_type)
        self.assertEqual(self.client.get(f"/api/jobs/{job_id}/file/altro", headers=self.auth).status_code, 404)

    def test_preview_mode_is_opt_in_and_frames_the_page(self):
        app = create_app("token-preview", preview=True)
        client = TestClient(app, base_url="http://127.0.0.1")
        r = client.get("/")
        self.assertIn('name="photoshield-token" content="token-preview"', r.text)
        self.assertIn("frame-ancestors *", r.headers["content-security-policy"])
        self.assertNotIn("x-frame-options", r.headers)
        # In modalità normale la pagina non contiene mai il token e non è incorniciabile.
        normal = TestClient(self.app, base_url="http://127.0.0.1").get("/")
        self.assertNotIn("photoshield-token", normal.text)
        self.assertEqual(normal.headers["x-frame-options"], "DENY")

    def test_sanitize_strips_metadata_and_requires_token(self):
        image = Image.new("RGB", (48, 32), (90, 140, 200))
        exif = Image.Exif()
        exif[271] = "TestPhone"
        exif[272] = "Model X"
        exif[306] = "2024:05:01 10:00:00"
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90, exif=exif.tobytes())
        data = buf.getvalue()

        r = self.client.post("/api/sanitize", files={"image": ("foto.jpg", data, "image/jpeg")},
                             headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["content-type"], "image/jpeg")
        self.assertIn('filename="foto-pulita.jpg"', r.headers["content-disposition"])
        report = json.loads(r.headers["x-photoshield-report"])
        self.assertIn("device", report["removed"])
        self.assertEqual(report["found"]["model"], "Model X")
        self.assertNotIn(b"Exif\x00\x00", r.content)
        self.assertNotIn(b"TestPhone", r.content)

        missing = self.client.post("/api/sanitize", files={"image": ("foto.jpg", data, "image/jpeg")})
        self.assertEqual(missing.status_code, 401)

        broken = self.client.post("/api/sanitize", files={"image": ("foto.txt", b"nope", "text/plain")},
                                  headers=self.auth)
        self.assertEqual(broken.status_code, 422)

    @unittest.skipUnless(HEIC_AVAILABLE, "pillow-heif non installato")
    def test_sanitize_accepts_heic(self):
        exif = Image.Exif()
        exif[271] = "Apple"
        exif[272] = "iPhone 15"
        buf = io.BytesIO()
        Image.new("RGB", (32, 24), (10, 80, 140)).save(buf, "HEIF", quality=90, exif=exif.tobytes())

        r = self.client.post("/api/sanitize", files={"image": ("IMG_0001.HEIC", buf.getvalue(), "image/heic")},
                             headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["content-type"], "image/heic")
        self.assertIn('filename="IMG_0001-pulita.heic"', r.headers["content-disposition"])
        report = json.loads(r.headers["x-photoshield-report"])
        self.assertEqual(report["format"], "HEIC")
        self.assertIn("device", report["removed"])
        self.assertNotIn(b"Exif", r.content)

    def test_protect_validates_inputs_and_never_starts_a_job(self):
        files = {"image": ("foto.png", self.data, "image/png")}
        r = self.client.post("/api/protect", files=files, data={"profile": "sbagliato"}, headers=self.auth)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/protect", files=files, data={"side": "9999"}, headers=self.auth)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/protect", files={"image": ("foto.txt", b"nope", "text/plain")},
                             data={"profile": "bilanciato"}, headers=self.auth)
        self.assertIn(r.status_code, (422, 503))


if __name__ == "__main__":
    unittest.main(verbosity=2)
