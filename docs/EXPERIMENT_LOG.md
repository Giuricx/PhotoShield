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

## Template for new entries
ID · date · commit SHA · images (authorised/synthetic) · model + revision · profile/eps/steps/seed · surrogate metrics · quality metrics · external edit setup and outcome (same prompt and seed) · JPEG 75 result · conclusion and limitations.
