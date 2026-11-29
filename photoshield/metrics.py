"""Metriche di qualità (solo numpy). SSIM standard: finestra gaussiana 11x11, sigma 1.5."""
import numpy as np


def _gauss(size=11, sigma=1.5):
    ax = np.arange(size) - (size - 1) / 2.0
    k = np.exp(-(ax ** 2) / (2 * sigma ** 2))
    return k / k.sum()


def _blur(x, k):
    n = len(k)
    h, w = x.shape
    out = sum(k[i] * x[:, i:w - n + 1 + i] for i in range(n))
    out = sum(k[i] * out[i:h - n + 1 + i, :] for i in range(n))
    return out


def _arr(img):
    return np.asarray(img.convert("RGB"), dtype=np.float64)


def psnr(a, b):
    mse = float(np.mean((_arr(a) - _arr(b)) ** 2))
    return float("inf") if mse == 0 else float(10 * np.log10(255.0 ** 2 / mse))


def mae(a, b):
    return float(np.mean(np.abs(_arr(a) - _arr(b))))


def ssim(a, b):
    x, y = _arr(a), _arr(b)
    k = _gauss()
    if min(x.shape[:2]) < len(k):
        return float("nan")
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    vals = []
    for c in range(3):
        p, q = x[:, :, c], y[:, :, c]
        mp, mq = _blur(p, k), _blur(q, k)
        spp = _blur(p * p, k) - mp ** 2
        sqq = _blur(q * q, k) - mq ** 2
        spq = _blur(p * q, k) - mp * mq
        m = ((2 * mp * mq + c1) * (2 * spq + c2)) / ((mp ** 2 + mq ** 2 + c1) * (spp + sqq + c2))
        vals.append(m.mean())
    return float(np.mean(vals))


def compare(a, b):
    return {"psnr": round(psnr(a, b), 3), "mae": round(mae(a, b), 4), "ssim": round(ssim(a, b), 5)}
