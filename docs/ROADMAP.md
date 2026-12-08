# PhotoShield roadmap

A milestone is complete only when its evidence is recorded in `docs/EXPERIMENT_LOG.md`.

## Phase 0 — Repository
- [x] Clean structure, tests, CI, documentation
- [x] Engine, provenance, metrics, UI, validation script
- [x] Engine v2: scale anchors (SRIM), DCT budget (DCT-Shield), encoder ensemble, full-resolution option, JPEG retention in the report

## Phase 1 — Stable Diffusion validation (next: needs a GPU run)
- [ ] Run `colab_validate.ipynb` with profiles `leggero`, `bilanciato`, `forte` on 3–5 authorised photos (landscape, object, texture, detail)
- [ ] Record `effetto_ssim` and look at the grids; repeat with several edit seeds
- [ ] Record whether the effect survives JPEG 75
- [ ] Decide: if there is no effect on SD at any usable budget, stop and change strategy

## Phase 2 — Reduce visibility
- [x] Frequency-domain budget (DCT low/mid coefficients) instead of a uniform L∞ ball: +4.3 dB PSNR and JPEG 75 retention 1.06 vs 0.71 on the surrogate (E-0.7.0-a). Documented separately from the reference method.
- [ ] Texture-adaptive weighting: more perturbation in textured regions, almost none in flat sky. This changes the constraint again: document and validate it separately.
- [ ] Compare visibility (PSNR/SSIM and a visual check) vs effect for each variant

## Phase 3 — Robustness
- [x] Resize inside the optimisation loop (scale anchors, worst-case scale per step)
- [ ] Simulate JPEG inside the loop with a differentiable JPEG; today the DCT budget absorbs it and JPEG is measured after the fact
- [ ] Re-measure after recompression typical of social platforms; add crop

## Phase 4 — Other encoders and tasks
- [ ] Ensemble over several VAEs / pipelines; inpainting
- [ ] Check which encoder each target pipeline really uses (compare weights)

## Phase 5 — Transferability
- [x] Document the hard limit honestly: under model mismatch plus purification every published pixel protection fails (arXiv 2603.13028; ICLR 2025 evaluation)
- [ ] Repeat the Meta AI scenario as a separate, documented experiment with engine v2; do not assume transfer

## Phase 5b — Trust Kit growth
- [x] Keys, signed manifests, verification, evidence pack, action plan (CLI)
- [x] Public verification page (static, GitHub Pages) where anyone drops an image + signed file; runs in the browser
- [x] Public registry of creators' fingerprints: `python -m photoshield.trust publish` writes `index.html` + `fingerprint.json` to host on the creator's own site
- [x] "Sign" tab in the Streamlit app (local) + OpenTimestamps step (`trust stamp`, optional client)
- [ ] Optional: C2PA/Content Credentials export so signatures also work with existing tools. Note: platforms read C2PA at ingest and strip it when serving, so the sidecar + published fingerprint remains the channel that works
- [ ] Plain-language guide (Italian/English) for non-technical people

## Phase 6 — Product
- [x] Local editorial interface (v0.8): FastAPI + static frontend, per-run token, protect/verify/sign/registry/evidence pack in one page; API tests in `tests/test_web.py`
- [ ] Hugging Face Space demo (free CPU, small images) and/or documented Colab flow
- [ ] OpenTimestamps step documented for provenance
- [ ] Tiling or other strategy for full-resolution output (document any change to the objective)

## Phase 7 — 1.0
- [ ] Full testing, documentation and an honest limits page
