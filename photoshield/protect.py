"""PhotoShield - protezione sperimentale in stile PhotoGuard, con due correzioni robustezza.

Metodi di riferimento (reimplementazione indipendente, vedi THIRD_PARTY_NOTICES.md):
- PhotoGuard, Salman et al., ICML 2023: https://github.com/MadryLab/photoguard (MIT).
  Obiettivo:  min_delta || E(x + delta) - E(grigio) ||^2  con ||delta||_inf <= eps, E = encoder VAE.
- SRIM, Guo & Lin, arXiv 2610.07464 (2026): ancore di scala e caso peggiore sul resize.
  Il resize che il servizio applica prima di editare distrugge una perturbazione ottimizzata a
  una sola risoluzione; qui ogni passo lavora sulla scala in cui la protezione e' piu' debole.
- DCT-Shield, Bala et al., ICCV 2025: budget nel dominio DCT. Il JPEG quantizza le alte frequenze,
  quindi la perturbazione vive nei coefficienti a bassa/media frequenza (u+v <= dct_max_index)
  e sopravvive alla ricompressione molto meglio di un rumore L-inf uniforme.

Nessun metodo qui dentro garantisce protezione: serve a rendere l'editing piu' costoso, non impossibile.
Le metriche sul latente sono surrogate; l'efficacia va misurata con validate_sd.py su un editor reale.
"""
import io
import math
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

from . import metrics

# eps in pixel [0,1] (8 bit: eps*255). Profili ri-tarati: SRIM mostra piu' effetto a 2/255 che
# gli approcci precedenti a 8/255, e il rumore a 8/255 era visibile (log E-0.6.0).
PROFILES = {
    "leggero": {"eps": 2 / 255, "steps": 60},
    "bilanciato": {"eps": 4 / 255, "steps": 100},
    "forte": {"eps": 8 / 255, "steps": 160},
}
DEFAULT_VAE = "stabilityai/sd-vae-ft-mse"
# Secondo encoder per l'ensemble: i servizi reali (Meta AI, ChatGPT, Gemini) non usano il VAE SD 1.5.
ENSEMBLE_VAES = [DEFAULT_VAE, "madebyollin/sdxl-vae-fp16-fix"]
SCALE_RATIO = 1.4      # griglia geometrica delle ancore (SRIM)
DCT_MAX_INDEX = 4      # u+v <= 4 -> 15 coefficienti su 64 per blocco 8x8
MIN_SCALE_SIDE = 256   # lato minimo delle ancore: sotto, l'editor non scende quasi mai


def get_device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_vae(model_id=DEFAULT_VAE, device=None):
    from diffusers import AutoencoderKL
    device = device or get_device()
    vae = AutoencoderKL.from_pretrained(model_id, torch_dtype=torch.float32).to(device).eval()
    for p in vae.parameters():
        p.requires_grad_(False)
    return vae


def load_vaes(model_ids=None, device=None):
    """Ensemble di encoder: il trasferimento verso un modello sconosciuto cresce con la diversita'."""
    return [load_vae(m, device) for m in (model_ids or [DEFAULT_VAE])]


def prepare_image(image, max_side=512):
    """Orientamento EXIF applicato, RGB, lato massimo limitato, lati multipli di 8 (niente padding).

    `max_side=None` mantiene la risoluzione nativa (costoso: usare solo se serve e con GPU).
    """
    img = ImageOps.exif_transpose(image).convert("RGB")
    w, h = img.size
    if max_side is None:
        max_side = max(w, h)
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


def jpeg_roundtrip(img, quality=75):
    """Ricompressione JPEG reale (non differenziabile): serve solo a misurare, non nell'ottimizzazione."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=int(quality))
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def _to_tensor(img, device):
    a = np.asarray(img.convert("RGB"), dtype=np.uint8).copy()
    t = torch.from_numpy(a).permute(2, 0, 1).unsqueeze(0).float()
    return (t / 127.5 - 1.0).to(device)


def _to_image(t):
    a = (t.detach()[0].permute(1, 2, 0).cpu().numpy() + 1.0) * 127.5
    return Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8))


def _enc(vae, x):
    return vae.encode(x).latent_dist.mean


def _resize(x, size):
    """Resize bilineare con antialias, come il downscale che i servizi applicano prima di editare."""
    if tuple(x.shape[-2:]) == tuple(size[::-1]):
        return x
    return F.interpolate(x, size=(size[1], size[0]), mode="bilinear", align_corners=False, antialias=True)


def anchor_sizes(size, min_side=MIN_SCALE_SIDE, ratio=SCALE_RATIO):
    """Ancore geometriche dal lato nativo fino a `min_side` (SRIM), sempre multipli di 8.

    Ritorna una lista di (larghezza, altezza), dalla piu' grande alla piu' piccola.
    """
    w, h = size
    longest = max(w, h)
    if min_side >= longest:
        return [(max(8, w // 8 * 8), max(8, h // 8 * 8))]
    sides = []
    s = float(longest)
    while s > min_side:
        sides.append(s)
        s /= ratio
    sides.append(float(min_side))
    out = []
    for s in sides:
        f = s / longest
        nw = max(8, int(round(w * f / 8)) * 8)
        nh = max(8, int(round(h * f / 8)) * 8)
        if (nw, nh) not in out:
            out.append((nw, nh))
    return out


def _dct_matrix(n, device, dtype=torch.float32):
    """DCT-II ortonormale n x n (righe = frequenze)."""
    x = torch.arange(n, device=device, dtype=dtype)
    u = x.view(-1, 1)
    m = torch.cos(math.pi * (2 * x.view(1, -1) + 1) * u / (2 * n)) * math.sqrt(2.0 / n)
    m[0] = m[0] / math.sqrt(2.0)
    return m


def _blocks(t):
    b, c, h, w = t.shape
    return t.reshape(b, c, h // 8, 8, w // 8, 8).permute(0, 1, 2, 4, 3, 5)


def _unblocks(b):
    b0, c, hb, wb, _, _ = b.shape
    return b.permute(0, 1, 2, 4, 3, 5).reshape(b0, c, hb * 8, wb * 8)


def _low_freq_mask(device, max_index=DCT_MAX_INDEX, dtype=torch.float32):
    idx = torch.arange(8, device=device)
    keep = (idx.view(-1, 1) + idx.view(1, -1)) <= int(max_index)
    return keep.to(dtype).view(1, 1, 1, 1, 8, 8)


def dct_project(delta, max_index=DCT_MAX_INDEX):
    """Tiene solo i coefficienti DCT a bassa/media frequenza (budget tipo DCT-Shield)."""
    b, c, h, w = delta.shape
    ph, pw = (-h) % 8, (-w) % 8
    d = F.pad(delta, (0, pw, 0, ph)) if (ph or pw) else delta
    C = _dct_matrix(8, delta.device, delta.dtype)
    blocks = _blocks(d)
    coeff = torch.matmul(torch.matmul(C, blocks), C.transpose(-1, -2))
    coeff = coeff * _low_freq_mask(delta.device, max_index, delta.dtype)
    out = _unblocks(torch.matmul(torch.matmul(C.transpose(-1, -2), coeff), C))
    return out[..., :h, :w]


def encoder_attack(image, vae=None, eps=4 / 255, steps=100, step_frac=0.125, seed=0, max_side=512,
                   progress=None, vaes=None, use_dct=True, dct_max_index=DCT_MAX_INDEX,
                   min_scale_side=MIN_SCALE_SIDE, jpeg_quality=75, eval_every=5):
    """Ritorna (immagine protetta PIL, report dict).

    `vae` puo' essere anche `pipe.vae` di Stable Diffusion (compatibile con la versione precedente).
    `vaes` e' un ensemble opzionale di encoder; se presente ha la precedenza su `vae`.
    L'immagine esportata ha la stessa risoluzione di `prepare_image(image, max_side)`:
    nessun downscale extra, il file consegnato e' la foto (limitata solo da `max_side`).
    """
    t0 = time.time()
    models = list(vaes) if vaes else ([vae] if vae is not None else [])
    if not models:
        raise ValueError("Serve almeno un encoder VAE (vae oppure vaes).")
    device = next(models[0].parameters()).device
    src = ImageOps.exif_transpose(image).convert("RGB")
    img = prepare_image(src, max_side)
    x = _to_tensor(img, device)
    eps_t, step_t = 2.0 * eps, 2.0 * eps * step_frac
    sizes = anchor_sizes(img.size, min_scale_side)

    targets = {}

    def target_for(i, model, xs):
        key = (i, tuple(xs.shape))
        if key not in targets:
            with torch.no_grad():
                targets[key] = _enc(model, torch.zeros_like(xs))
        return targets[key]

    def loss_at(x_in, size):
        xs = _resize(x_in, size)
        total = None
        for i, model in enumerate(models):
            li = F.mse_loss(_enc(model, xs), target_for(i, model, xs))
            total = li if total is None else total + li
        return total / len(models)

    def mean_loss(x_in):
        with torch.no_grad():
            return float(np.mean([float(loss_at(x_in, s).item()) for s in sizes]))

    gen = torch.Generator(device="cpu").manual_seed(int(seed))
    noise = (torch.rand(x.shape, generator=gen) * 2 - 1).to(device) * eps_t
    x_adv = (x + noise).clamp(-1, 1)

    with torch.no_grad():
        base = [float(loss_at(x, s).item()) for s in sizes]
    loss_original = float(np.mean(base))
    loss_start = mean_loss(x_adv)
    best_mean, best_x = float("inf"), x_adv.clone()
    weakest = 0
    for i in range(int(steps)):
        if i % max(1, int(eval_every)) == 0:
            with torch.no_grad():
                cur = [float(loss_at(x_adv, s).item()) for s in sizes]
            gain = [(b - c) / max(b, 1e-12) for b, c in zip(base, cur)]
            weakest = int(min(range(len(sizes)), key=lambda k: gain[k]))
        x_req = x_adv.detach().requires_grad_(True)
        loss = loss_at(x_req, sizes[weakest])
        grad, = torch.autograd.grad(loss, x_req)
        cur_step = step_t * (1.0 - 0.99 * i / max(int(steps) - 1, 1))   # passo decrescente (come il riferimento)
        with torch.no_grad():
            delta = (x_req - cur_step * grad.sign()) - x
            if use_dct:
                delta = dct_project(delta, dct_max_index)
            delta = delta.clamp(-eps_t, eps_t)                            # proiezione L-inf
            x_adv = (x + delta).clamp(-1, 1)
        if i % max(1, int(eval_every)) == 0:
            m = mean_loss(x_adv)
            if m < best_mean:
                best_mean, best_x = m, x_adv.clone()
        if progress:
            progress(min(1.0, (i + 1) / int(steps)))
    m = mean_loss(x_adv)          # ultimo passo, anche quando non e' multiplo di eval_every
    if m < best_mean:
        best_mean, best_x = m, x_adv.clone()

    protected = _to_image(best_x)
    protected_jpeg = jpeg_roundtrip(protected, jpeg_quality)
    baseline = random_sign_baseline(img, eps, seed)
    x_exp, x_jpg, x_rnd = _to_tensor(protected, device), _to_tensor(protected_jpeg, device), _to_tensor(baseline, device)

    def shift(loss_orig, value):
        return round((loss_orig - value) / max(loss_orig, 1e-12) * 100.0, 2)

    per_scale = []
    with torch.no_grad():
        for s in sizes:
            lo = float(loss_at(x, s).item())
            le = float(loss_at(x_exp, s).item())
            lr = float(loss_at(x_rnd, s).item())
            per_scale.append({
                "size": list(s), "loss_original": round(lo, 6), "loss_export_png": round(le, 6),
                "loss_random_sign_baseline": round(lr, 6),
                "shift_pct": shift(lo, le), "shift_random_pct": shift(lo, lr),
            })
    primary = per_scale[0]
    with torch.no_grad():
        loss_jpg = float(loss_at(x_jpg, sizes[0]).item())
    shift_png, shift_jpg = primary["shift_pct"], shift(primary["loss_original"], loss_jpg)
    retention = round(shift_jpg / shift_png, 3) if shift_png > 0 else None

    a0, a1 = np.asarray(img, dtype=np.int16), np.asarray(protected, dtype=np.int16)
    diff = np.abs(a1 - a0)
    report = {
        "method": "PhotoGuard encoder attack + ancore di scala (SRIM) + budget DCT"
                  + (" + ensemble" if len(models) > 1 else ""),
        "device": str(device), "size": list(img.size), "source_size": list(src.size),
        "eps_8bit": round(eps * 255, 3), "steps": int(steps), "seed": int(seed),
        "use_dct": bool(use_dct), "dct_max_index": int(dct_max_index) if use_dct else None,
        "encoders": len(models), "anchors": [list(s) for s in sizes],
        "loss_original": round(loss_original, 6), "loss_start": round(loss_start, 6),
        "loss_best_float": round(best_mean, 6), "loss_export_png": round(primary["loss_export_png"], 6),
        "loss_random_sign_baseline": round(primary["loss_random_sign_baseline"], 6),
        "latent_shift_toward_target_pct": shift_png,
        "latent_shift_random_baseline_pct": primary["shift_random_pct"],
        "per_scale": per_scale,
        "jpeg": {"quality": int(jpeg_quality), "shift_pct": shift_jpg, "retention": retention},
        "max_pixel_delta": int(diff.max()), "mean_abs_pixel_delta": round(float(diff.mean()), 4),
        "quality_vs_original": metrics.compare(img, protected),
        "seconds": round(time.time() - t0, 1),
        "efficacy_proven": False,
        "note": "Metriche sul latente del VAE usato, NON prova di protezione contro altri modelli. "
                "Valida con validate_sd.py su un editor reale.",
    }
    return protected, report
