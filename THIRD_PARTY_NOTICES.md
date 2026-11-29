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

## Runtime dependencies and models

PhotoShield uses PyTorch, Diffusers, Safetensors, NumPy, Pillow, Streamlit and `cryptography`; each keeps its own license.
Model weights (for example `stabilityai/sd-vae-ft-mse` and the Stable Diffusion 1.x pipeline used by
`validate_sd.py`) are **downloaded at run time and are not distributed here**. Read each model card for its
license and terms before use or redistribution. A release must list the exact versions it requires
(see `requirements.txt` and `requirements-ml.txt`).

The browser verifier (`docs/index.html`) uses only the browser's Web Crypto API and has no third-party code or external requests.
