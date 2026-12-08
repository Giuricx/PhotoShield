# Experiment log

Negative and positive results are both kept. "Surrogate" means measured on the local VAE, not on an external editing system.

## E-0.4.0 — latent-norm PGD (earlier prototype, author-reported)
Objective: minimise `||E(x+δ)||`, eps 0.06 in [-1,1]. Latent norm 408.78 → 220.87 (−45.97%), max pixel delta 8. Surrogate only.

## E-0.4.1 — controlled comparison (author-reported)
Random vs PGD on the same objective: PGD improved the latent norm by 34.5% over the random start; effect survived PNG export and reload. PSNR ≈ 35 dB for both.
**External test (negative):** a protected image was uploaded to Meta AI with a background-edit request; the edit succeeded without visible difficulty. Conclusion: the latent-norm objective was insufficient for that workflow. This does not show that every protection approach fails.

## E-0.6.0-a — first local run of the rewritten engine
- Engine: target-latent Encoder Attack (target = latent of mid-gray), PGD with sign steps, random start, linearly decaying step, projection to L∞ ≤ eps, best-checkpoint, re-encoding of the exported 8-bit PNG.
- Setup: one street photograph, 384×256, profile `bilanciato` (eps 8/255, 100 steps, seed 0), CPU, VAE `stabilityai/sd-vae-ft-mse`.
- Surrogate result: latent MSE to target: original 29.056 → exported PNG 15.513 (**46.6%** shift); equal-energy random ±8 noise 35.132 (**−20.9%**). Effect survived 8-bit export (15.496 float → 15.513 PNG).
- Budget: max pixel delta 8, mean |delta| 6.08 (budget saturated on almost all pixels).
- Quality: PSNR 31.75 dB, MAE 6.08, SSIM 0.882 (standard 11×11 Gaussian window).
- **Visibility:** noise is visible to the naked eye, most evidently in the flat sky (local high-frequency noise std ≈ 5.8 vs ≈ 1 expected for a clean sky).
- Time: 928 s for 100 steps (≈ 9.3 s/step) on a laptop CPU.
- Not tested: any external editing model, JPEG recompression, resize/crop.

## E-0.6.0-b — mechanics tests
`tests.test_core` (metrics, manifest, verification): pass. `tests.test_engine` (tiny randomly-initialised VAE, no download): pass; with that toy network latent MSE original 0.0491, random start 0.0475, protected export 0.0031, equal-energy random 0.0494. This checks code mechanics only, not effectiveness.

## E-0.7.0-a — engine v2: scale anchors + DCT budget (surrogate, CPU)
- Data: 29 November 2026 · version 0.7.0 · 1 synthetic image 512×384 (flat sky + texture), no private photos.
- Model: `stabilityai/sd-vae-ft-mse`, float32, **CPU** (2 cores), torch 2.15.0+cpu, diffusers 0.43.0.
- Setup: eps 4/255, **12 steps** (quick run, not the 100-step profile), seed 0, working resolution 320×240, anchors 320/232/192, DCT budget u+v ≤ 4 per 8×8 block.
- Ablation at equal budget and equal steps (only the perturbation domain changes):

| Variant | PSNR | SSIM | MAE | latent shift | random baseline | shift after JPEG 75 | retention |
|---|---|---|---|---|---|---|---|
| uniform L∞ (old behaviour) | 40.66 dB | 0.9346 | 1.99 | 32.67% | −29.92% | 23.30% | 0.713 |
| DCT low/mid frequencies | **44.92 dB** | **0.9794** | **1.09** | 20.03% | −29.92% | **21.13%** | **1.055** |

- Per-scale shift with DCT (same run): 320×240 → 20.03%, 232×168 → 21.74%, 192×144 → 35.64%. The protection is **strongest exactly at the downscaled scales** an editor uses, which is where the old single-scale version lost it. Equal-energy random noise is negative at every scale.
- Reading: the DCT budget costs surrogate latent movement (32.7% → 20.0%) but buys +4.3 dB PSNR, roughly half the mean pixel change, and it **keeps its whole effect after JPEG 75** (retention 1.06) where the uniform L∞ version loses about 29%. For a creator-facing tool this is the right trade: less visible, harder to strip by recompression.
- Not measured here: the full 60/100/160-step profiles, any real editor, more than one image, the VAE ensemble, crop, or any external service. Surrogate metrics only; `efficacy_proven` stays `false`.
- Cost: 75.6 s per 12-step run at 320×240 on 2 CPU cores.

## E-0.7.0-b — pre-registered acceptance criteria for phase 1
Fixed before measuring, so the result cannot be reinterpreted afterwards (`validate_sd.py` prints PASS/FAIL):
PSNR ≥ 38 dB · median effect (SSIM of random edit − SSIM of protected edit) ≥ 0.05 · JPEG 75 retention ≥ 70% · at least 5 images. If any check fails, the phase-1 result is negative and is recorded as such.

## E-0.8.0 — local web interface end-to-end smoke test (not evidence)
- Date: 30 November 2026 · version 0.8.0 · synthetic 96×96 RGB gradient, no private photographs.
- Path: `python -m photoshield.web`, `POST /api/protect` → job → result files. Model `stabilityai/sd-vae-ft-mse` float32, **CPU**, one anchor (96 px is below `MIN_SCALE_SIDE`).
- Profile `leggero` (eps 2/255, 60 steps), seed 0: latent shift 23.5% toward the target (equal-energy random noise −13.98%), PSNR 46.1 dB, SSIM 0.985, max pixel delta 2, 35.6 s.
- After JPEG 75: shift 7.3%, retention 0.31. On a 96 px synthetic gradient the DCT budget does not survive recompression the way it does at 320×240 (E-0.7.0-a); this is a property of this toy image and is **not** a general result.
- Purpose: check the job pipeline, progress reporting, file endpoints and manifest generation. Not an efficacy measurement; `efficacy_proven` stays `false`.

## Template for new entries
ID · date · commit SHA · images (authorised/synthetic) · model + revision · profile/eps/steps/seed · surrogate metrics · quality metrics · external edit setup and outcome (same prompt and seed) · JPEG 75 result · conclusion and limitations.
