"""Genera i dati per tests/web_core_test.mjs: stessa foto, stesso manifest firmato, impronte calcolate da Python."""
import io
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from photoshield import provenance as pv
from photoshield import trust


def photo(seed, size):
    rng = np.random.default_rng(seed)
    base = rng.random((size[1] // 8, size[0] // 8, 3))
    return Image.fromarray((base * 255).astype(np.uint8)).resize(size, Image.BICUBIC)


def png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    orig = photo(0, (320, 240))
    variants = {"orig": orig, "small": orig.resize((160, 120), Image.LANCZOS), "other": photo(9, (320, 240)),
                "odd": photo(2, (301, 197))}
    fx = {"images": {}}
    for name, im in variants.items():
        rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
        fx["images"][name] = {"w": im.width, "h": im.height, "rgba_hex": rgba.tobytes().hex(),
                              "dhash": pv.dhash_box_hex(im), "sha256": pv.sha256_bytes(png(im))}
    with tempfile.TemporaryDirectory() as tmp:
        pw = "passphrase-di-test"
        fp = trust.generate_keys(tmp, pw)
        priv = trust.load_private(Path(tmp) / trust.PRIVATE_NAME, pw)
        data = png(orig)
        m = pv.build_manifest(orig, orig, data, {"eps_8bit": 8.0, "nota": "perché è così – àèìòù"})
        signed = trust.sign_manifest(m, priv, "Tester Àè")
    fx["signed"], fx["fingerprint"], fx["orig_png_hex"] = signed, fp, data.hex()
    bad = json.loads(json.dumps(signed))
    bad["payload_json"] = bad["payload_json"].replace("Tester", "Hacker")
    fx["tampered"] = bad
    (out / "fixture.json").write_text(json.dumps(fx), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
