"""Test del Trust Kit (richiede `cryptography`, non PyTorch)."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from photoshield import provenance as pv
from photoshield import trust


def photo(seed=0, size=(160, 120)):
    rng = np.random.default_rng(seed)
    base = rng.random((size[1] // 8, size[0] // 8, 3))
    return Image.fromarray((base * 255).astype(np.uint8)).resize(size, Image.BICUBIC)


def png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class Trust(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fp = trust.generate_keys(self.dir, "passphrase-di-test")
        self.priv = trust.load_private(self.dir / trust.PRIVATE_NAME, "passphrase-di-test")
        self.orig = photo(0)
        data = png_bytes(self.orig)
        manifest = pv.build_manifest(self.orig, self.orig, data, {"x": 1})
        self.signed = trust.sign_manifest(manifest, self.priv, "tester")
        self.data = data

    def tearDown(self):
        self.tmp.cleanup()

    def test_weak_passphrase_rejected(self):
        with self.assertRaises(ValueError):
            trust.generate_keys(self.dir / "k2", "corta")

    def test_private_key_is_encrypted(self):
        with self.assertRaises(TypeError):
            trust.serialization.load_pem_private_key((self.dir / trust.PRIVATE_NAME).read_bytes(), None)

    def test_signature_valid_and_fingerprint(self):
        r = trust.verify_signed(self.signed, self.fp)
        self.assertTrue(r["valid"])
        self.assertTrue(r["matches_expected_key"])
        self.assertFalse(trust.verify_signed(self.signed, "0" * 32)["matches_expected_key"])

    def test_tampering_detected(self):
        bad = json.loads(json.dumps(self.signed))
        bad["payload_json"] = bad["payload_json"].replace("tester", "hacker")
        self.assertFalse(trust.verify_signed(bad)["valid"])

    def test_check_original_resized_and_other(self):
        ok = trust.check(png_bytes(self.orig.resize((80, 60))), self.signed, self.fp)
        self.assertIn("corrisponde a un originale firmato", ok["verdict"])
        other = trust.check(png_bytes(photo(9)), self.signed, self.fp)
        self.assertIn("NON corrisponde", other["verdict"])
        wrong = trust.check(self.data, self.signed, "f" * 32)
        self.assertIn("NON è della chiave ufficiale", wrong["verdict"])

    def test_new_keypair_publishes_registry(self):
        pem, pub, fp = trust.new_keypair("passphrase-di-test")
        self.assertEqual(len(fp), 32)
        out = self.dir / "sito"
        r = trust.publish_registry(out, '<script>alert(1)</script>', pub)
        self.assertEqual(r["fingerprint"], fp)
        meta = json.loads((out / "fingerprint.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["fingerprint"], fp)
        self.assertEqual(meta["handle"], '<script>alert(1)</script>')
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn(trust.pretty_fingerprint(fp), page)
        self.assertNotIn("<script>alert(1)</script>", page)     # handle escapato
        self.assertNotIn("PRIVATE KEY", page)
        self.assertNotIn(pem.decode("ascii"), page)

    def test_registry_requires_ed25519(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
        pem = other.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        with self.assertRaises(ValueError):
            trust.registry_json("x", pem)

    def test_ots_without_binary_is_a_hint(self):
        with mock.patch.object(trust.shutil, "which", return_value=None):
            r = trust.ots_stamp(Path("qualcosa.json"))
        self.assertFalse(r["ok"])
        self.assertIn("OpenTimestamps", r["reason"])
        self.assertIn("ots stamp", r["command"])

    def test_evidence_pack_has_no_suspect_image(self):
        out = self.dir / "prove.zip"
        sus = png_bytes(photo(9))
        trust.build_evidence_pack(sus, "falso.png", self.signed, out)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
        self.assertEqual(sorted(names), ["README_PROVE.txt", "signed_manifest.json", "suspect_info.json",
                                         "verification.json"])
        self.assertFalse(any(n.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) for n in names))


if __name__ == "__main__":
    unittest.main(verbosity=2)
