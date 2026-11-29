"""Prova di originalità: hash, impronta percettiva, manifest, verifica. Solo numpy + Pillow."""
import hashlib
import io
import json
import time

import numpy as np
from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

TOOL = "PhotoShield"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(img):
    return ImageOps.exif_transpose(img).convert("L")


def dhash_hex(img, size=16) -> str:
    """Impronta percettiva dHash a size*size bit (default 256 bit)."""
    g = _norm(img).resize((size + 1, size), Image.LANCZOS)
    a = np.asarray(g, dtype=np.float64)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return np.packbits(bits).tobytes().hex()


BOX_EPS = 1e-6


def _area_matrix(n_src: int, n_dst: int):
    """Pesi di media per area (frazioni di pixel): uguali in Python e nel verificatore web (docs/index.html)."""
    m = np.zeros((n_dst, n_src), dtype=np.float64)
    for j in range(n_dst):
        a, b = j * n_src / n_dst, (j + 1) * n_src / n_dst
        for x in range(int(np.floor(a)), int(np.ceil(b))):
            ov = min(b, x + 1) - max(a, x)
            if ov > 0:
                m[j, x] = ov / (b - a)
    return m


def dhash_box_hex(img, size=16) -> str:
    """dHash 256 bit con media per area. Riproducibile bit per bit nel browser (non dipende dal resampling di PIL)."""
    arr = np.asarray(ImageOps.exif_transpose(img).convert("RGB"), dtype=np.uint8)
    gray = (299 * arr[:, :, 0].astype(np.int32) + 587 * arr[:, :, 1].astype(np.int32)
            + 114 * arr[:, :, 2].astype(np.int32)) / 1000.0
    h, w = gray.shape
    small = _area_matrix(h, size) @ gray @ _area_matrix(w, size + 1).T
    bits = (small[:, 1:] > small[:, :-1] + BOX_EPS).flatten()
    return np.packbits(bits).tobytes().hex()


def hamming_fraction(hex_a: str, hex_b: str) -> float:
    a = np.unpackbits(np.frombuffer(bytes.fromhex(hex_a), dtype=np.uint8))
    b = np.unpackbits(np.frombuffer(bytes.fromhex(hex_b), dtype=np.uint8))
    return float(np.mean(a != b))


def export_png_bytes(img) -> bytes:
    """PNG nuovo: nessun EXIF/GPS, solo una nota informativa."""
    meta = PngInfo()
    meta.add_text("Software", TOOL)
    meta.add_text(TOOL, "Protected with PhotoShield (experimental). Informational notice only.")
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=meta)
    return buf.getvalue()


def build_manifest(original_img, protected_img, protected_png: bytes, params: dict, original_bytes: bytes = None) -> dict:
    m = {
        "tool": TOOL,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sha256_protected_png": sha256_bytes(protected_png),
        "hash_algo": "box16-v1",
        "dhash_box_original": dhash_box_hex(original_img),
        "dhash_box_protected": dhash_box_hex(protected_img),
        "params": params,
        "note": "Per una data certa, applica un timestamp esterno (es. OpenTimestamps) a questo file.",
    }
    if original_bytes is not None:
        m["sha256_original_file"] = sha256_bytes(original_bytes)
    return m


def verify(suspect_img, manifest: dict, suspect_bytes: bytes = None) -> dict:
    if "dhash_box_original" in manifest:
        h, ho, hp = dhash_box_hex(suspect_img), manifest["dhash_box_original"], manifest["dhash_box_protected"]
    else:  # manifest vecchi (versioni precedenti)
        h, ho, hp = dhash_hex(suspect_img), manifest["dhash_original"], manifest["dhash_protected"]
    d_orig = hamming_fraction(h, ho)
    d_prot = hamming_fraction(h, hp)
    d = min(d_orig, d_prot)
    exact = suspect_bytes is not None and sha256_bytes(suspect_bytes) == manifest.get("sha256_protected_png")
    if exact:
        verdict = "IDENTICA al file protetto (hash SHA-256 uguale)"
    elif d <= 0.10:
        verdict = "molto probabilmente DERIVATA dalla tua foto"
    elif d <= 0.25:
        verdict = "forse derivata (modifiche forti): controllo manuale consigliato"
    else:
        verdict = "probabilmente DIVERSA"
    return {"distance_to_original": round(d_orig, 4), "distance_to_protected": round(d_prot, 4),
            "exact_match": bool(exact), "verdict": verdict,
            "warning": "Verifica indicativa (impronta percettiva), non prova legale."}


def manifest_bytes(m: dict) -> bytes:
    return json.dumps(m, indent=2, ensure_ascii=False).encode("utf-8")
