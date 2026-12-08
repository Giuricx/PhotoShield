# PhotoShield

**Protect the creator. Protect the image.**

A free toolkit to prove what is real and make AI misuse harder: signed originals, **[in-browser verification](https://giuricx.github.io/PhotoShield/)**, an evidence pack and an anti-impersonation guide, plus experimental PhotoGuard-style image protection. It is a research project with no guarantees.

> [!WARNING]
> PhotoShield is experimental. No protection against AI editing is guaranteed. A lower latent-space loss, a watermark or a successful local test does **not** prove that an external image-generation or editing system cannot modify an image.

## What it does

1. **Protect (experimental):** a bounded PhotoGuard-style *Encoder Attack* on a VAE encoder, hardened in three ways: **scale anchors** (each step works on the scale where protection is weakest, so an editor's downscale does not erase it — SRIM-style), a **DCT budget** (the perturbation lives in low/mid frequencies, which survive JPEG), and an optional **ensemble of encoders**. Three profiles: `leggero` 2/255, `bilanciato` 4/255, `forte` 8/255. The DCT budget makes a deliberate trade: less surrogate latent movement than uniform L∞, in exchange for a visibly cleaner image and a perturbation that survives JPEG (the anchor ablation is still missing, so their own quality cost is unmeasured). The output keeps the working resolution you choose; `piena` protects the photo at its native resolution.
2. **Prove originality:** the export is a fresh PNG (no EXIF/GPS) plus a JSON manifest (SHA-256 and perceptual hash). For a certain date, timestamp the manifest with an external service such as OpenTimestamps.
3. **Verify:** given a suspect image and your manifest, estimate whether it derives from your photo (indicative only, not legal proof).
4. **Trust Kit:** sign your originals with your own key and publish its fingerprint, so anyone can check what is really yours — **in the browser, with nothing uploaded** ([verifier page](https://giuricx.github.io/PhotoShield/), source in `docs/index.html`); plus an evidence pack and an action plan against impersonation and fakes. See [docs/TRUST.md](docs/TRUST.md). The idea: you cannot stop every fake, but you can make the real thing provable.

## Project status — 30 November 2026

| Area | Status | Evidence |
|---|---|---|
| Local interface | **New editorial UI** (v0.8): FastAPI backend + static frontend, per-run token, local-only default; protect / verify / sign / registry / evidence pack in one page; API tests | `tests/test_web.py` |
| Engine v2 (`photoshield/protect.py`) | Scale anchors + DCT budget + ensemble; unit and smoke tests pass. Real-VAE ablation at 4/255: the DCT budget **trades surrogate shift for quality and JPEG survival** (20.0% toward the target vs 32.7% for uniform L∞), still far from the −29.9% of equal-energy random noise | [experiment log](docs/EXPERIMENT_LOG.md) |
| Visual quality | **Much better**: PSNR 44.9 dB, SSIM 0.979 at 4/255 with the DCT budget (uniform L∞ at the same budget: 40.7 dB / 0.935; older engine: 31.7 dB / 0.882 at 8/255, visibly noisy) | experiment log |
| Effect on Stable Diffusion edits | **Not yet validated** — `validate_sd.py` now has pre-registered acceptance thresholds and prints PASS/FAIL | roadmap, phase 1 |
| Effect on Meta AI | Previous approach (0.4.1, latent-norm objective) **failed** in one test; current engine untested on any external service | experiment log |
| Robustness to JPEG / resize / crop | Resize is modelled in the loop (anchors); JPEG 75 retention 1.06 (DCT) vs 0.71 (uniform L∞) on the surrogate — the budget survives recompression that eats a third of the uniform perturbation. Crop untested | experiment log |
| Provenance manifest + verification | Implemented, unit-tested | `tests/test_core.py` |
| Trust Kit (keys, signatures, evidence pack) | CLI + app "Firma" tab + in-browser verifier, unit-tested incl. Python↔JavaScript cross-check; **public fingerprint page** (`publish`) and **OpenTimestamps hook** | `tests/test_trust.py`, [docs/TRUST.md](docs/TRUST.md) |
| Invisible watermark | Not carried over: the old LSB watermark does not survive compression | experiment log |
| Speed | 76 s for 12 steps at 320×240 on 2 CPU cores (full profiles are ~60–160 steps); use a GPU (Colab) for real runs | experiment log |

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

## Local interface (v0.8)

```bash
python -m photoshield.web
```

A FastAPI backend with a static editorial frontend (no Node build, fonts self-hosted). It opens
`http://127.0.0.1:8765/?t=…`: the per-run token in the link is required for every `/api` call, the server
refuses non-loopback `Host` headers and foreign `Origin`s, and temporary files are deleted after an hour.
The page has three sections:

1. **Proteggi** — profiles, working resolution and encoder ensemble; progress is polled from a single job,
   and the result drawer shows PSNR/SSIM, the latent shift with its random baseline, JPEG retention and the
   per-scale table.
2. **Verifica** — image + signed manifest (+ optional official fingerprint) with the same verdict logic as
   the CLI; the evidence-pack ZIP never contains the suspect image.
3. **Firma** — Ed25519 key generation in memory, manifest signing, OpenTimestamps hook and the static
   registry page (`index.html` + `fingerprint.json`).
4. **Pulisci** — metadata sanitizer for JPG/PNG/WEBP/HEIC: removes EXIF (GPS, phone make/model, dates, serial,
   software, author), XMP, IPTC, comments, PNG text, EXIF thumbnail and ICC profile. JPG/PNG/WEBP containers
   are rewritten without recompressing the pixels (the Adobe APP14 colour marker of CMYK JPEGs is kept, and so
   is any EXIF orientation applied to the pixels). HEIC cannot be rewritten in place: it is re-encoded at
   quality 90 and the report says so. The page shows what was found and never echoes GPS coordinates.

Options: `--port`, `--no-browser`. `--preview` is only for a hosted demo: it puts the token in the page
(never use it on a personal machine). The older Streamlit app remains available with
`python -m streamlit run app.py`.

## Validate against Stable Diffusion (free GPU)

Open `colab_validate.ipynb` in Google Colab (Runtime → T4 GPU), upload the project ZIP and 3–5 authorised test images. For each image it compares the edit of: original / random ±eps noise / protected / protected re-saved as JPEG 75, with the same prompt and seed, and writes comparison grids and `results.json`. The attack uses the pipeline's own VAE (`pipe.vae`), so the encoder is identical by construction. Positive `effetto_ssim` visible in the grids means a useful effect; near zero means none — record it either way. The run prints PASS/FAIL against thresholds fixed **before** measuring: PSNR ≥ 38 dB, median effect ≥ 0.05, JPEG 75 retention ≥ 70%, at least 5 images.

## Repository layout

```text
PhotoShield/
├── app.py                    # Streamlit UI: Protect / Verify tabs (legacy interface)
├── validate_sd.py            # Stable Diffusion img2img validation
├── colab_validate.ipynb      # runs validate_sd.py on Colab
├── photoshield/
│   ├── protect.py            # encoder attack: scale anchors (SRIM) + DCT budget + ensemble
│   ├── provenance.py         # clean PNG export, manifest, verification
│   ├── trust.py              # Trust Kit: Ed25519 keys, signed manifests, registry page, evidence pack
│   ├── metrics.py            # PSNR, MAE, standard SSIM
│   └── web/                  # local FastAPI app + static editorial frontend
├── docs/index.html           # in-browser verifier (GitHub Pages), no dependencies
├── tests/                    # test_core, test_trust, test_web, web_core_test.mjs (no PyTorch), test_engine (smoke)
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

- Protection is not guaranteed and does not transfer to other models or services. Model mismatch plus purification defeats every published pixel protection (see [docs/ROADMAP.md](docs/ROADMAP.md)).
- JPEG compression, resizing and cropping weaken the perturbation: the DCT budget and the scale anchors make this better, not impossible. Cropping is untested.
- The DCT budget costs surrogate latent movement (20.0% instead of 32.7% at the same eps and steps): the gain in PSNR (+4.3 dB) and JPEG retention (0.71 → 1.06) is the reason it is the default, not a claim of stronger protection.
- With a capped working resolution the output is that size; `piena` keeps the native resolution but is much slower.
- The perceptual-hash verification is a heuristic, not proof.

## Contributing and collaborators

Collaborators are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Report validation runs with the **Experiment report** issue template, including negative results. Never commit private photographs or personal data.

## Security

See [SECURITY.md](SECURITY.md). Publishing checklist: [docs/PUBLISHING.md](docs/PUBLISHING.md).

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## License

MIT. See [LICENSE](LICENSE). The method is based on PhotoGuard (Salman et al., ICML 2023); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
