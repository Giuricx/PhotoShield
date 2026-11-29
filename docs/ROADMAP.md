# PhotoShield roadmap

A milestone is complete only when its evidence is recorded in `docs/EXPERIMENT_LOG.md`.

## Phase 0 — Repository
- [x] Clean structure, tests, CI, documentation
- [x] Engine, provenance, metrics, UI, validation script

## Phase 1 — Stable Diffusion validation (next)
- [ ] Run `colab_validate.ipynb` with profiles `leggero`, `bilanciato`, `forte` on 3–5 authorised photos (landscape, object, texture, detail)
- [ ] Record `effetto_ssim` and look at the grids; repeat with several edit seeds
- [ ] Record whether the effect survives JPEG 75
- [ ] Decide: if there is no effect on SD at any usable budget, stop and change strategy

## Phase 2 — Reduce visibility (only if Phase 1 shows an effect)
- [ ] Texture-adaptive budget (more perturbation in textured regions, almost none in flat sky). This changes the constraint from a uniform L∞ ball to a spatially varying one: document and validate it separately from the reference method.
- [ ] Compare visibility (PSNR/SSIM and a visual check) vs effect for each variant

## Phase 3 — Robustness
- [ ] Simulate JPEG / resize inside the optimisation loop
- [ ] Re-measure after recompression typical of social platforms

## Phase 4 — Other encoders and tasks
- [ ] Ensemble over several VAEs / pipelines; inpainting
- [ ] Check which encoder each target pipeline really uses (compare weights)

## Phase 5 — Transferability
- [ ] Repeat the Meta AI scenario as a separate, documented experiment; do not assume transfer

## Phase 5b — Trust Kit growth
- [x] Keys, signed manifests, verification, evidence pack, action plan (CLI)
- [x] Public verification page (static, GitHub Pages) where anyone drops an image + signed file; runs in the browser
- [ ] Public registry of creators' fingerprints (self-published JSON on their own site/GitHub Pages)
- [ ] "Sign" tab in the Streamlit app (local), OpenTimestamps step integrated
- [ ] Optional: C2PA/Content Credentials export so signatures also work with existing tools
- [ ] Plain-language guide (Italian/English) for non-technical people

## Phase 6 — Product
- [ ] Hugging Face Space demo (free CPU, small images) and/or documented Colab flow
- [ ] OpenTimestamps step documented for provenance
- [ ] Tiling or other strategy for full-resolution output (document any change to the objective)

## Phase 7 — 1.0
- [ ] Full testing, documentation and an honest limits page
