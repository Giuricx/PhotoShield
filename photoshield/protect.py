"""PhotoShield - Encoder Attack in stile PhotoGuard (reimplementazione indipendente).

Metodo: Salman et al., "Raising the Cost of Malicious AI-Powered Image Editing", ICML 2023.
Repository di riferimento (MIT): https://github.com/MadryLab/photoguard
Vedi THIRD_PARTY_NOTICES.md. Questo NON è una copia del repository e NON garantisce protezione.

Obiettivo:  min_delta  || E(x + delta) - E(x_grigio) ||^2   con  ||delta||_inf <= eps
risolto con PGD (discesa col segno del gradiente), E = encoder VAE (latent_dist.mean).
"""
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

from . import metrics

# eps espresso in pixel [0,1] (come nel paper: 16/255). Passo = eps/8 (paper: 2/255 su 16/255).
PROFILES = {
    "leggero": {"eps": 4 / 255, "steps": 50},
    "bilanciato": {"eps": 8 / 255, "steps": 100},
    "forte": {"eps": 16 / 255, "steps": 200},
}
DEFAULT_VAE = "stabilityai/sd-vae-ft-mse"


def get_device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_vae(model_id=DEFAULT_VAE, device=None):
    from diffusers import AutoencoderKL
    device = device or get_device()
    vae = AutoencoderKL.from_pretrained(model_id, torch_dtype=torch.float32).to(device).eval()
    for p in vae.parameters():
        p.requires_grad_(False)
    return vae


def prepare_image(image, max_side=512):
    """Orientamento EXIF applicato, RGB, lato massimo limitato, lati multipli di 8 (niente padding)."""
    img = ImageOps.exif_transpose(image).convert("RGB")
    w, h = img.size
    s = min(1.0, max_side / max(w, h))
    nw = max(8, int(round(w * s / 8)) * 8)
    nh = max(8, int(round(h * s / 8)) * 8)
    if (nw, nh) != (w, h):
        img = img.resize((nw, nh), Image.LANCZOS)
    return img


def random_sign_baseline(img, eps, seed=0):
    """Controllo a energia pari: rumore casuale +/-eps su ogni pixel (stessa ampiezza del PGD saturo)."""
    a = np.asarray(img.convert("RGB"), dtype=np.int16)
    d = int(round(eps * 255))
    rng = np.random.default_rng(seed)
    s = rng.choice(np.array([-d, d], dtype=np.int16), size=a.shape)
    return Image.fromarray(np.clip(a + s, 0, 255).astype(np.uint8))


def _to_tensor(img, device):
    a = np.asarray(img.convert("RGB"), dtype=np.uint8).copy()
    t = torch.from_numpy(a).permute(2, 0, 1).unsqueeze(0).float()
    return (t / 127.5 - 1.0).to(device)


def _to_image(t):
    a = (t.detach()[0].permute(1, 2, 0).cpu().numpy() + 1.0) * 127.5
    return Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8))


def _enc(vae, x):
    return vae.encode(x).latent_dist.mean


def encoder_attack(image, vae, eps=8 / 255, steps=100, step_frac=0.125, seed=0, max_side=512, progress=None):
    """Ritorna (immagine protetta PIL, report dict). `vae` può essere anche pipe.vae di Stable Diffusion."""
    t0 = time.time()
    device = next(vae.parameters()).device
    img = prepare_image(image, max_side)
    x = _to_tensor(img, device)                      # [-1,1]
    eps_t, step_t = 2.0 * eps, 2.0 * eps * step_frac  # [0,1] -> [-1,1]

    gen = torch.Generator(device="cpu").manual_seed(int(seed))
    noise = (torch.rand(x.shape, generator=gen) * 2 - 1).to(device) * eps_t
    x_adv = (x + noise).clamp(-1, 1)

    with torch.no_grad():
        z_t = _enc(vae, torch.zeros_like(x))         # latente del grigio medio
        loss_orig = F.mse_loss(_enc(vae, x), z_t).item()

    best_loss, best_x, hist = float("inf"), x_adv.clone(), []
    for i in range(int(steps)):
        x_adv = x_adv.detach().requires_grad_(True)
        loss = F.mse_loss(_enc(vae, x_adv), z_t)
        grad, = torch.autograd.grad(loss, x_adv)
        lv = float(loss.item())
        hist.append(lv)
        if lv < best_loss:
            best_loss, best_x = lv, x_adv.detach().clone()
        cur = step_t * (1.0 - 0.99 * i / max(int(steps) - 1, 1))   # passo decrescente (come il riferimento)
        with torch.no_grad():
            x_new = x_adv - cur * grad.sign()                     # discesa
            x_new = x + (x_new - x).clamp(-eps_t, eps_t)          # proiezione L-inf
            x_adv = x_new.clamp(-1, 1)
        if progress:
            progress(min(1.0, (i + 1) / int(steps)))

    with torch.no_grad():
        lf = F.mse_loss(_enc(vae, x_adv), z_t).item()
    if lf < best_loss:
        best_loss, best_x = lf, x_adv.detach().clone()

    protected = _to_image(best_x)
    baseline = random_sign_baseline(img, eps, seed)
    with torch.no_grad():
        loss_export = F.mse_loss(_enc(vae, _to_tensor(protected, device)), z_t).item()
        loss_rand = F.mse_loss(_enc(vae, _to_tensor(baseline, device)), z_t).item()

    a0, a1 = np.asarray(img, dtype=np.int16), np.asarray(protected, dtype=np.int16)
    diff = np.abs(a1 - a0)
    def shift(value):
        return round((loss_orig - value) / max(loss_orig, 1e-12) * 100.0, 2)

    report = {
        "method": "PhotoGuard-style encoder attack (target: grigio medio)",
        "device": str(device), "size": list(img.size),
        "eps_8bit": round(eps * 255, 3), "steps": int(steps), "seed": int(seed),
        "loss_original": round(loss_orig, 6), "loss_start": round(hist[0], 6),
        "loss_best_float": round(best_loss, 6), "loss_export_png": round(loss_export, 6),
        "loss_random_sign_baseline": round(loss_rand, 6),
        "latent_shift_toward_target_pct": shift(loss_export),
        "latent_shift_random_baseline_pct": shift(loss_rand),
        "max_pixel_delta": int(diff.max()), "mean_abs_pixel_delta": round(float(diff.mean()), 4),
        "quality_vs_original": metrics.compare(img, protected),
        "seconds": round(time.time() - t0, 1),
        "efficacy_proven": False,
        "note": "Metriche sul latente del VAE usato, NON prova di protezione contro altri modelli. Valida con validate_sd.py.",
    }
    return protected, report
