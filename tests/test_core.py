"""Test senza torch: metriche e provenienza."""
import io
import unittest

import numpy as np
from PIL import Image

from photoshield import metrics as mt
from photoshield import provenance as pv


def photo(seed=0, size=(160, 120)):
    rng = np.random.default_rng(seed)
    base = rng.random((size[1] // 8, size[0] // 8, 3))
    img = Image.fromarray((base * 255).astype(np.uint8)).resize(size, Image.BICUBIC)
    return img


class Core(unittest.TestCase):
    def test_metrics_identical(self):
        im = photo()
        self.assertEqual(mt.psnr(im, im), float("inf"))
        self.assertAlmostEqual(mt.ssim(im, im), 1.0, places=6)

    def test_metrics_noise_lowers_ssim(self):
        im = photo()
        a = np.asarray(im, dtype=np.int16)
        n = np.clip(a + np.random.default_rng(1).integers(-16, 17, a.shape), 0, 255).astype(np.uint8)
        self.assertLess(mt.ssim(im, Image.fromarray(n)), 1.0)
        self.assertTrue(20 < mt.psnr(im, Image.fromarray(n)) < 45)

    def test_manifest_and_verify(self):
        o = photo(0)
        png = pv.export_png_bytes(o)
        prot = Image.open(io.BytesIO(png))
        self.assertFalse("exif" in prot.info)
        m = pv.build_manifest(o, prot, png, {"x": 1})
        small = o.resize((80, 60))
        self.assertLessEqual(pv.verify(small, m)["distance_to_original"], 0.10)
        self.assertTrue(pv.verify(prot, m, suspect_bytes=png)["exact_match"])
        self.assertGreater(pv.verify(photo(7), m)["distance_to_original"], 0.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
