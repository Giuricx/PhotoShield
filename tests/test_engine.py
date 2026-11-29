"""Smoke test del motore con un VAE piccolo a pesi casuali (nessun download). Richiede torch+diffusers."""
import unittest

import numpy as np
import torch
from diffusers import AutoencoderKL
from PIL import Image

from photoshield import protect as ps


def tiny_vae():
    torch.manual_seed(0)
    vae = AutoencoderKL(
        in_channels=3, out_channels=3,
        down_block_types=("DownEncoderBlock2D",) * 4, up_block_types=("UpDecoderBlock2D",) * 4,
        block_out_channels=(16, 16, 32, 32), latent_channels=4, layers_per_block=1,
        norm_num_groups=8, sample_size=64,
    ).eval()
    for p in vae.parameters():
        p.requires_grad_(False)
    return vae


class Engine(unittest.TestCase):
    def test_attack_mechanics(self):
        y, x = np.mgrid[0:64, 0:80]
        arr = np.stack([x * 3, y * 4, (x + y) * 2], axis=2).astype(np.uint8)
        img = Image.fromarray(arr)
        eps = 8 / 255
        prot, rep = ps.encoder_attack(img, tiny_vae(), eps=eps, steps=15, max_side=128)
        self.assertEqual(prot.size, (80, 64))
        self.assertLessEqual(rep["max_pixel_delta"], 8)
        self.assertLessEqual(rep["loss_best_float"], rep["loss_start"] + 1e-9)
        print(rep["loss_original"], rep["loss_start"], rep["loss_export_png"], rep["loss_random_sign_baseline"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
