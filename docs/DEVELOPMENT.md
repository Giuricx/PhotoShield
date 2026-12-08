# Development workflow

## Setup (Windows, CPU)
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements.txt
pip install -r requirements-ml.txt
python -m unittest tests.test_core tests.test_trust -v
python -m unittest tests.test_engine -v
python -m streamlit run app.py
```
`python -m streamlit` avoids PATH problems with `streamlit.exe`. Do not install CUDA packages or assume a GPU; if a GPU exists (Colab), the engine uses it automatically.

## Local web interface (v0.8)
```bash
python -m photoshield.web            # http://127.0.0.1:8765/?t=<token>, opens the browser
python -m photoshield.web --port 9000 --no-browser
python -m unittest tests.test_web -v  # API tests, no torch needed
```
The backend is `photoshield/web/server.py`, the frontend is plain HTML/CSS/JS in
`photoshield/web/static/` (fonts self-hosted, no build step). Rules that must not regress:
- bind loopback only; the `Host` header and any `Origin` must be loopback, otherwise 403;
- every `/api` call needs the per-run token from `--token` or the printed URL (header
  `X-PhotoShield-Token`); responses are `no-store` and carry a strict CSP;
- one protection job at a time, temporary files outside the repository, reaped after an hour;
- the passphrase and the private key are used in the request only: never logged, never written to disk.
`--allow-host`/`--preview` exist only for a hosted demo; `--preview` puts the token in the page, so never use
it for personal photos. Keep `tests/test_web.py` green when touching the API: it covers token, host/origin
refusal, verify, sign, registry, the evidence pack and the job plumbing.

## Engine options (`photoshield/protect.py`)
`encoder_attack` keeps one entry point; the robustness features are parameters, not separate pipelines:
- `vaes=[...]` ensemble of encoders (default: the single `vae` passed by the caller);
- `use_dct` / `dct_max_index`: budget on low/mid DCT coefficients (default on, `u+v <= 4`);
- `min_scale_side`: smallest anchor scale (default 256 px);
- `max_side=None`: protect at the native resolution. The exported PNG is always the protected working resolution, never a second downscale.
The report carries `per_scale` (one row per anchor) and `jpeg` (`shift_pct`, `retention`), so a regression in robustness shows up in the JSON, not only in the eye.

## Development loop
Analysis → change → test → result → next step. Make the smallest complete change, run the tests, record exact output and versions.

## Running the validation
Use `colab_validate.ipynb` (free T4 GPU). Locally: `python validate_sd.py photo1.jpg photo2.jpg --profile bilanciato --out risultati` (slow on CPU).
The script prints PASS/FAIL against the thresholds pre-registered in `docs/EXPERIMENT_LOG.md`; `--no-dct` runs the uniform L∞ baseline for comparison.

## Online demo
For a Hugging Face Space (Streamlit SDK), create one combined requirements file with both the light and ML dependencies, and keep images small (256–384 px) on the free CPU.

## Git hygiene and privacy
- Keep `main` coherent; one logical change per commit; record commit SHAs in experiment reports.
- Never commit `.venv`, private photographs, manifests of private photos, secrets, checkpoints or generated user exports (`exports/` and `risultati*/` are ignored).
- Commit with the GitHub noreply email (Settings → Emails → keep my email private, and block pushes that expose it). Check `git status` and `git log --format='%an %ae'` before the first push.
- A file removed in a later commit stays in history: if something private is committed by mistake, rewrite history or recreate the repository.

## Scientific reporting
Latent-space movement is a surrogate objective, not an external-protection metric. Any resistance claim must name the tested model, revision and conditions, and report negative results.
