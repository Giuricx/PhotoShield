# Publishing checklist (GitHub)

**Repository name:** `PhotoShield`  ·  **Visibility:** Public  ·  **License:** MIT (file `LICENSE`)

**Description (About box):**
> Free, local-first toolkit to prove what's real and make AI misuse harder: signed originals, in-browser verification, evidence pack and anti-impersonation guide, plus experimental PhotoGuard-style image protection. Research project, no guarantees.

**Website:** `https://giuricx.github.io/PhotoShield/`

**Topics:** `deepfake-defense` `image-provenance` `digital-signatures` `ed25519` `content-authenticity` `adversarial-attack` `photoguard` `stable-diffusion` `impersonation` `privacy` `creators` `streamlit` `python`

## One-time settings
1. **Settings → Emails:** keep my email private + block pushes that expose it. Commit with the noreply address.
2. **Settings → Pages:** Source = *Deploy from a branch*, Branch = `main`, folder = `/docs`.
3. **Settings → Code security:** enable *Private vulnerability reporting*.
4. **Settings → General:** enable Issues; add collaborators under *Collaborators* if you want.
5. Create a **Release** `v0.8.0` once the first real validation results are in `docs/EXPERIMENT_LOG.md`
   (phase 1 must show PASS, not just a working engine).
6. **Registry:** run `python -m photoshield.trust publish --handle <name> --out sito` and host the two
   generated files on your own site (or a second Pages branch). The repository Pages site stays the
   verifier; the registry page belongs to the person publishing it.

## Before every push
`git status` (only code, no photos/keys) and `git log --format='%an %ae'` (noreply email).
