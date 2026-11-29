# Development workflow

## Setup (Windows, CPU)
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements.txt
pip install -r requirements-ml.txt
python -m unittest tests.test_core -v
python -m unittest tests.test_engine -v
python -m streamlit run app.py
```
`python -m streamlit` avoids PATH problems with `streamlit.exe`. Do not install CUDA packages or assume a GPU; if a GPU exists (Colab), the engine uses it automatically.

## Development loop
Analysis → change → test → result → next step. Make the smallest complete change, run the tests, record exact output and versions.

## Running the validation
Use `colab_validate.ipynb` (free T4 GPU). Locally: `python validate_sd.py photo1.jpg photo2.jpg --profile bilanciato --out risultati` (slow on CPU).

## Online demo
For a Hugging Face Space (Streamlit SDK), create one combined requirements file with both the light and ML dependencies, and keep images small (256–384 px) on the free CPU.

## Git hygiene and privacy
- Keep `main` coherent; one logical change per commit; record commit SHAs in experiment reports.
- Never commit `.venv`, private photographs, manifests of private photos, secrets, checkpoints or generated user exports (`exports/` and `risultati*/` are ignored).
- Commit with the GitHub noreply email (Settings → Emails → keep my email private, and block pushes that expose it). Check `git status` and `git log --format='%an %ae'` before the first push.
- A file removed in a later commit stays in history: if something private is committed by mistake, rewrite history or recreate the repository.

## Scientific reporting
Latent-space movement is a surrogate objective, not an external-protection metric. Any resistance claim must name the tested model, revision and conditions, and report negative results.
