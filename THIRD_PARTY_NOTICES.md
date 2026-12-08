# Third-party notices

## PhotoGuard (method and reference code)

- Project: https://github.com/MadryLab/photoguard (reported as MIT-licensed; check the upstream license file)
- Paper: Hadi Salman, Alaa Khaddaj, Guillaume Leclerc, Andrew Ilyas, Aleksander Madry,
  "Raising the Cost of Malicious AI-Powered Image Editing", ICML 2023, https://arxiv.org/abs/2302.06588

**How it is used here.** `photoshield/protect.py` implements the paper's *Encoder Attack* (target-latent
PGD on the VAE encoder) as an independent reimplementation written from the published description.
Some conventions (random start inside the budget, linearly decaying step size) follow what the public
reference demo does. No upstream source file was copied. This repository does **not** implement the
paper's Diffusion Attack. If upstream code is ever copied or adapted, say so here and keep the upstream
copyright and permission notice. This is attribution, not a claim of affiliation or endorsement.

## SRIM (scale-robust protection)

- Paper: Zhongliang Guo, Yan Lin, "Protective Perturbations Must Survive the Resize: Scale-Robust Image
  Immunization against Malicious Editing", arXiv:2610.07464 (2026). No public code was found at the time of writing.

**How it is used here.** `photoshield/protect.py` implements, from the published description, an independent
simplified version of the idea: anchor scales on a geometric grid and, at each optimisation step, target the
scale where the protection is currently weakest. We do not reproduce the paper's spectral analysis, its
provable worst-case bound or its full-resolution 12-megapixel protocol. No code was copied.

## DCT-Shield (frequency-domain budget)

- Paper: Bala et al., "DCT-Shield: A Robust Frequency Domain Defense against Malicious Image Editing", ICCV 2025.

**How it is used here.** The perturbation is restricted to low/mid-frequency DCT coefficients (u+v ≤ 4 per
8×8 block) as an independent implementation of the published idea. No code was copied and no numbers from
the paper are claimed as ours; the ablation in `docs/EXPERIMENT_LOG.md` is measured on this code.

## Interface fonts

The local interface self-hosts three typefaces, all under the SIL Open Font License 1.1; the license texts and
copyright lines are in `photoshield/web/static/fonts/LICENSES.md` and the `.woff2` files are unmodified subsets
served by Google Fonts:

- **Instrument Serif** — https://fonts.google.com/specimen/Instrument+Serif
- **Inter** — https://fonts.google.com/specimen/Inter
- **JetBrains Mono** — https://fonts.google.com/specimen/JetBrains+Mono

## HEIC/HEIF support

Optional decoding of iPhone HEIC photos uses `pillow-heif` (BSD-3-Clause) and its bundled
`libheif` (LGPL-3.0), installed from PyPI through `requirements.txt`. No third-party code is
copied into this repository. Because a HEIC container cannot be rewritten without decoding the
image, HEIC photos are re-encoded at quality 90 and the sanitizer report says so.

## Runtime dependencies and models

PhotoShield uses PyTorch, Diffusers, Safetensors, NumPy, Pillow, Streamlit, FastAPI, Uvicorn,
`python-multipart` and `cryptography`; each keeps its own license.
Model weights (for example `stabilityai/sd-vae-ft-mse` and the Stable Diffusion 1.x pipeline used by
`validate_sd.py`) are **downloaded at run time and are not distributed here**. Read each model card for its
license and terms before use or redistribution. A release must list the exact versions it requires
(see `requirements.txt` and `requirements-ml.txt`).

The browser verifier (`docs/index.html`) uses only the browser's Web Crypto API and has no third-party code or external requests.
