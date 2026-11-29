# PhotoShield

**Protect the creator. Protect the image.**

A free toolkit to prove what is real and make AI misuse harder: signed originals, **[in-browser verification](https://giuricx.github.io/PhotoShield/)**, an evidence pack and an anti-impersonation guide, plus experimental PhotoGuard-style image protection. It is a research project with no guarantees.

> [!WARNING]
> PhotoShield is experimental. No protection against AI editing is guaranteed. A lower latent-space loss, a watermark or a successful local test does **not** prove that an external image-generation or editing system cannot modify an image.

## What it does

1. **Protect (experimental):** a bounded, PhotoGuard-style *Encoder Attack* perturbs the image so that the VAE encoder used by Stable Diffusion 1.x pipelines sees something different. Three profiles: `leggero` 4/255, `bilanciato` 8/255, `forte` 16/255.
2. **Prove originality:** the export is a fresh PNG (no EXIF/GPS) plus a JSON manifest (SHA-256 and perceptual hash). For a certain date, timestamp the manifest with an external service such as OpenTimestamps.
3. **Verify:** given a suspect image and your manifest, estimate whether it derives from your photo (indicative only, not legal proof).
4. **Trust Kit:** sign your originals with your own key and publish its fingerprint, so anyone can check what is really yours — **in the browser, with nothing uploaded** ([verifier page](https://giuricx.github.io/PhotoShield/), source in `docs/index.html`); plus an evidence pack and an action plan against impersonation and fakes. See [docs/TRUST.md](docs/TRUST.md). The idea: you cannot stop every fake, but you can make the real thing provable.

## Project status — 28 November 2026

| Area | Status | Evidence |
|---|---|---|
| Encoder Attack engine (`photoshield/protect.py`) | Runs; unit and smoke tests pass; first local run moved the VAE latent 46.6% toward the target vs −20.9% for equal-energy random noise | [experiment log](docs/EXPERIMENT_LOG.md) |
| Visual quality | **Noise is visible** at 8/255 (PSNR 31.7 dB, SSIM 0.88 on the first test) | experiment log |
| Effect on Stable Diffusion edits | **Not yet validated** — `validate_sd.py` / Colab notebook ready | roadmap, phase 1 |
| Effect on Meta AI | Previous approach (0.4.1, latent-norm objective) **failed** in one test; current engine untested | experiment log |
| Robustness to JPEG / resize / crop | Not yet measured (JPEG 75 case included in `validate_sd.py`) | roadmap, phase 3 |
| Provenance manifest + verification | Implemented, unit-tested | `tests/test_core.py` |
| Trust Kit (keys, signatures, evidence pack) | Implemented (CLI + module) and in-browser verifier, unit-tested incl. Python↔JavaScript cross-check; signing is CLI-only, no public registry yet | `tests/test_trust.py`, [docs/TRUST.md](docs/TRUST.md) |
| Invisible watermark | Not carried over: the old LSB watermark does not survive compression | experiment log |
| Speed | ~15 min for 100 steps at 384×256 on a laptop CPU; use a GPU (Colab) for real runs | experiment log |

## Quick start (Windows, CPU)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements.txt
pip install -r requirements-ml.txt
python -m unittest tests.test_core tests.test_trust -v
python -m unittest tests.test_engine -v   # smoke test with a tiny random VAE, no download
python -m streamlit run app.py
```

The first run of the app downloads the VAE `stabilityai/sd-vae-ft-mse` (about 330 MB).

## Validate against Stable Diffusion (free GPU)

Open `colab_validate.ipynb` in Google Colab (Runtime → T4 GPU), upload the project ZIP and 3–5 authorised test images. For each image it compares the edit of: original / random ±eps noise / protected / protected re-saved as JPEG 75, with the same prompt and seed, and writes comparison grids and `results.json`. The attack uses the pipeline's own VAE (`pipe.vae`), so the encoder is identical by construction. Positive `effetto_ssim` visible in the grids means a useful effect; near zero means none — record it either way.

## Repository layout

```text
PhotoShield/
├── app.py                    # Streamlit UI: Protect / Verify tabs
├── validate_sd.py            # Stable Diffusion img2img validation
├── colab_validate.ipynb      # runs validate_sd.py on Colab
├── photoshield/
│   ├── protect.py            # Encoder Attack (PGD on the VAE encoder)
│   ├── provenance.py         # clean PNG export, manifest, verification
│   ├── trust.py              # Trust Kit: Ed25519 keys, signed manifests, evidence pack
│   └── metrics.py            # PSNR, MAE, standard SSIM
├── docs/index.html           # in-browser verifier (GitHub Pages), no dependencies
├── tests/                    # test_core, test_trust, web_core_test.mjs (no PyTorch), test_engine (smoke)
├── docs/                     # experiment log, roadmap, development notes
├── exports/                  # local outputs (not committed)
├── requirements.txt          # light dependencies
└── requirements-ml.txt       # PyTorch / Diffusers
```

## Principles

- Local processing; no mandatory paid API; CPU-compatible, GPU optional.
- Measure image quality and its cost, always.
- Keep baselines, failed experiments and successful experiments.
- Evaluate against real editing pipelines before making efficacy claims; never generalise from one model.
- Reproducible runs with explicit model, version and seed information, and machine-readable reports.

## Known limitations

- Protection is not guaranteed and may not transfer to other models or services.
- JPEG compression, resizing and cropping can weaken the perturbation.
- The output is resized (256–768 px longest side), not the full-resolution photo.
- The perceptual-hash verification is a heuristic, not proof.

## Contributing and collaborators

Collaborators are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Report validation runs with the **Experiment report** issue template, including negative results. Never commit private photographs or personal data.

## Security

See [SECURITY.md](SECURITY.md). Publishing checklist: [docs/PUBLISHING.md](docs/PUBLISHING.md).

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## License

MIT. See [LICENSE](LICENSE). The method is based on PhotoGuard (Salman et al., ICML 2023); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
