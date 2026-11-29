# Contributing to PhotoShield

Collaborators are welcome. The project is a research effort: evidence matters more than features.

## Before changing code
- Read the current implementation and its tests; run them (`python -m unittest tests.test_core`,
  and `tests.test_engine` if PyTorch + Diffusers are installed).
- Identify whether the change affects the scientific objective, the pixel budget, the image format or any UI claim.
- Keep the layout: engine in `photoshield/`, UI in `app.py`, experiments in `validate_sd.py` and `docs/`.

## Pull requests
A focused change should include: the problem statement, files changed and why, tests run with exact
commands and results, dependency/model versions, before/after metrics for image-processing changes,
and limitations or known failures.

## Research integrity
- Keep negative results (see `docs/EXPERIMENT_LOG.md`).
- Do not report surrogate metrics (latent loss on a local VAE) as proof of protection.
- Do not generalise from one editing model to all AI systems.
- SSIM here is the standard 11x11 Gaussian-window SSIM (`photoshield/metrics.py`); do not rename simplified variants.
- Identify the model and revision used for every experiment; use the issue template "Experiment report".
- Say honestly whether code is reused, adapted or independently implemented (`THIRD_PARTY_NOTICES.md`).

## Privacy and repository hygiene
Do not submit private photographs, personal exports or manifests of private photos, secrets, API keys,
model checkpoints, virtual environments or machine-specific cache/paths. Use synthetic or explicitly
authorised test images. Commit with your GitHub **noreply** email (GitHub Settings -> Emails ->
"Keep my email addresses private") so no personal address ends up in the public history.
