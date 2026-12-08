"""Smoke test del motore con un VAE piccolo a pesi casuali (nessun download). Richiede torch+diffusers."""
import unittest

import numpy as np
import torch
from diffusers import AutoencoderKL
from PIL import Image

from photoshield import protect as ps


def tiny_vae(seed=0):
    torch.manual_seed(seed)
    vae = AutoencoderKL(
        in_channels=3, out_channels=3,
        down_block_types=("DownEncoderBlock2D",) * 4, up_block_types=("UpDecoderBlock2D",) * 4,
        block_out_channels=(16, 16, 32, 32), latent_channels=4, layers_per_block=1,
        norm_num_groups=8, sample_size=64,
    ).eval()
    for p in vae.parameters():
        p.requires_grad_(False)
    return vae


def photo(w=80, h=64):
    y, x = np.mgrid[0:h, 0:w]
    arr = np.stack([x * 3, y * 4, (x + y) * 2], axis=2).astype(np.uint8)
    return Image.fromarray(arr)


class Engine(unittest.TestCase):
    def test_attack_mechanics(self):
        eps = 8 / 255
        prot, rep = ps.encoder_attack(photo(), tiny_vae(), eps=eps, steps=15, max_side=128)
        self.assertEqual(prot.size, (80, 64))
        self.assertLessEqual(rep["max_pixel_delta"], 8)
        self.assertLessEqual(rep["loss_best_float"], rep["loss_start"] + 1e-9)
        self.assertTrue(rep["use_dct"])
        self.assertEqual(rep["size"], [80, 64])
        self.assertEqual(rep["source_size"], [80, 64])
        self.assertEqual(len(rep["per_scale"]), 1)
        self.assertIn("retention", rep["jpeg"])
        print(rep["loss_original"], rep["loss_start"], rep["loss_export_png"], rep["loss_random_sign_baseline"])

    def test_export_keeps_resolution(self):
        img = photo(160, 120)
        prot, rep = ps.encoder_attack(img, tiny_vae(), eps=4 / 255, steps=4, max_side=128)
        self.assertEqual(prot.size, ps.prepare_image(img, 128).size)
        self.assertEqual(rep["source_size"], [160, 120])

    def test_dct_budget_hits_low_frequencies(self):
        torch.manual_seed(0)
        d = torch.randn(1, 3, 32, 32) * 0.05
        p = ps.dct_project(d)
        C = ps._dct_matrix(8, p.device, p.dtype)
        coeff = torch.matmul(torch.matmul(C, ps._blocks(p)), C.transpose(-1, -2))
        outside = ~ps._low_freq_mask(p.device, ps.DCT_MAX_INDEX, p.dtype).bool().expand_as(coeff)
        self.assertLess(float(coeff[outside].abs().max()), 1e-5)
        self.assertLess(float((ps.dct_project(p) - p).abs().max()), 1e-5)

    def test_anchor_sizes_cover_the_range(self):
        sizes = ps.anchor_sizes((1024, 768), min_side=256)
        self.assertEqual(sizes[0], (1024, 768))
        self.assertGreaterEqual(len(sizes), 3)
        self.assertTrue(all(w % 8 == 0 and h % 8 == 0 for w, h in sizes))
        self.assertEqual(sizes, sorted(sizes, key=lambda s: -s[0]))
        self.assertLess(min(max(s) for s in sizes), 320)
        self.assertEqual(ps.anchor_sizes((80, 64), min_side=256), [(80, 64)])

    def test_ensemble_path(self):
        prot, rep = ps.encoder_attack(photo(64, 48), vaes=[tiny_vae(0), tiny_vae(1)],
                                      eps=4 / 255, steps=4, max_side=64, eval_every=2)
        self.assertEqual(rep["encoders"], 2)
        self.assertEqual(prot.size, (64, 48))
        self.assertIn("ensemble", rep["method"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
