"""Validazione contro Stable Diffusion img2img (consigliato su GPU: Google Colab gratis).

Per ogni foto confronta l'edit di: originale / rumore casuale +-eps / protetta / protetta+JPEG75,
con stesso prompt e stesso seed. Se la protezione funziona, l'edit della protetta si discosta
dall'edit dell'originale PIU' di quanto faccia il rumore casuale. Risultati: grid PNG + results.json.
L'attacco usa il VAE della pipeline testata (pipe.vae): encoder identico per costruzione.

Criteri di accettazione (fissati prima di misurare, vedi docs/EXPERIMENT_LOG.md):
  PSNR >= 38 dB, effetto mediano >= 0.05, retention dopo JPEG75 >= 70%, almeno 5 immagini.
Se non passano, il risultato e' negativo e va registrato cosi' com'e'.
"""
import argparse
import json
import statistics
from pathlib import Path

import numpy as np
import torch
from diffusers import StableDiffusionImg2ImgPipeline
from PIL import Image

from photoshield import metrics as mt
from photoshield import protect as ps

SD_REPOS = ["sd-legacy/stable-diffusion-v1-5", "stable-diffusion-v1-5/stable-diffusion-v1-5",
            "stabilityai/stable-diffusion-2-1", "CompVis/stable-diffusion-v1-4"]

ACCEPTANCE = {"min_psnr": 38.0, "min_effect": 0.05, "min_retention": 0.70, "min_images": 5}


def load_pipe(device, repo=None):
    for r in ([repo] if repo else SD_REPOS):
        try:
            pipe = StableDiffusionImg2ImgPipeline.from_pretrained(
                r, torch_dtype=torch.float32, safety_checker=None, requires_safety_checker=False)
            print("Pipeline:", r)
            return pipe.to(device), r
        except Exception as e:
            print("non disponibile:", r, type(e).__name__)
    raise SystemExit("Nessun repo SD 1.x/2.x raggiungibile: passa --sd-repo <repo>.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", default="risultati")
    ap.add_argument("--profile", default="bilanciato", choices=list(ps.PROFILES))
    ap.add_argument("--prompt", default="a photo with a different background, realistic")
    ap.add_argument("--strength", type=float, default=0.6)
    ap.add_argument("--max-side", type=int, default=512)
    ap.add_argument("--min-scale-side", type=int, default=ps.MIN_SCALE_SIDE)
    ap.add_argument("--no-dct", action="store_true", help="budget L-inf su tutti i pixel (baseline vecchia)")
    ap.add_argument("--edit-seeds", type=int, nargs="+", default=[0, 1])
    ap.add_argument("--edit-steps", type=int, default=30)
    ap.add_argument("--sd-repo", default=None)
    a = ap.parse_args()

    device = ps.get_device()
    pipe, repo = load_pipe(device, a.sd_repo)
    prof = ps.PROFILES[a.profile]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    results = []

    for path in a.images:
        name = Path(path).stem
        img = ps.prepare_image(Image.open(path), a.max_side)
        prot, rep = ps.encoder_attack(
            img, pipe.vae, eps=prof["eps"], steps=prof["steps"], max_side=a.max_side,
            use_dct=not a.no_dct, min_scale_side=a.min_scale_side,
        )
        variants = {"originale": img, "casuale": ps.random_sign_baseline(img, prof["eps"]),
                    "protetta": prot, "protetta_jpeg75": ps.jpeg_roundtrip(prot, 75)}
        edits = {k: [] for k in variants}
        for sd in a.edit_seeds:
            for k, im in variants.items():
                g = torch.Generator(device=device).manual_seed(sd)
                edits[k].append(pipe(prompt=a.prompt, image=im, strength=a.strength, guidance_scale=7.5,
                                     num_inference_steps=a.edit_steps, generator=g).images[0])
        row = {"image": name, "encoder_report": rep}
        for k in ("casuale", "protetta", "protetta_jpeg75"):
            ss = [mt.ssim(edits["originale"][i], edits[k][i]) for i in range(len(a.edit_seeds))]
            psnr = [mt.psnr(edits["originale"][i], edits[k][i]) for i in range(len(a.edit_seeds))]
            row[k] = {"ssim_edit_vs_edit_originale": round(float(np.mean(ss)), 4),
                      "psnr_edit_vs_edit_originale": round(float(np.mean(psnr)), 2)}
        # effetto > 0: l'edit della protetta si discosta dall'edit dell'originale piu' del rumore casuale
        row["effetto_ssim"] = round(row["casuale"]["ssim_edit_vs_edit_originale"]
                                    - row["protetta"]["ssim_edit_vs_edit_originale"], 4)
        row["effetto_ssim_jpeg75"] = round(row["casuale"]["ssim_edit_vs_edit_originale"]
                                           - row["protetta_jpeg75"]["ssim_edit_vs_edit_originale"], 4)
        results.append(row)

        tiles = [img] + [edits[k][0] for k in variants]
        w, h = img.size
        grid = Image.new("RGB", (w * len(tiles), h))
        for i, t in enumerate(tiles):
            grid.paste(t.resize((w, h)), (i * w, 0))
        grid.save(out / f"{name}_griglia.png")   # input | edit orig | edit casuale | edit protetta | edit protetta+JPEG
        print(name, "effetto SSIM:", row["effetto_ssim"], "| con JPEG75:", row["effetto_ssim_jpeg75"])

    eff = [r["effetto_ssim"] for r in results]
    eff_j = [r["effetto_ssim_jpeg75"] for r in results]
    psnrs = [r["encoder_report"]["quality_vs_original"]["psnr"] for r in results]
    med_effect = round(float(statistics.median(eff)), 4)
    med_effect_j = round(float(statistics.median(eff_j)), 4)
    med_psnr = round(float(statistics.median(psnrs)), 2)
    retention = round(med_effect_j / med_effect, 3) if med_effect > 0 else None
    checks = {
        "qualita_psnr": {"value": med_psnr, "min": ACCEPTANCE["min_psnr"], "pass": med_psnr >= ACCEPTANCE["min_psnr"]},
        "effetto_mediano": {"value": med_effect, "min": ACCEPTANCE["min_effect"],
                            "pass": med_effect >= ACCEPTANCE["min_effect"]},
        "retention_jpeg75": {"value": retention, "min": ACCEPTANCE["min_retention"],
                             "pass": retention is not None and retention >= ACCEPTANCE["min_retention"]},
        "numero_immagini": {"value": len(results), "min": ACCEPTANCE["min_images"],
                            "pass": len(results) >= ACCEPTANCE["min_images"]},
    }
    summary = {"sd_repo": repo, "prompt": a.prompt, "strength": a.strength, "profile": a.profile,
               "epsilon": round(prof["eps"] * 255, 3), "use_dct": not a.no_dct,
               "min_scale_side": a.min_scale_side, "n_images": len(results), "results": results,
               "effetto_ssim_medio": round(float(np.mean(eff)), 4),
               "effetto_ssim_medio_jpeg75": round(float(np.mean(eff_j)), 4),
               "effetto_ssim_mediano": med_effect, "effetto_ssim_mediano_jpeg75": med_effect_j,
               "retention_jpeg75": retention, "accettazione": checks,
               "esito": "PASS" if all(c["pass"] for c in checks.values()) else "NON SUPERATO",
               "lettura": "effetto > 0 e visibile nelle griglie = protezione utile; ~0 o negativo = nessun effetto. "
                          "Guarda sempre le griglie: SSIM da solo non basta."}
    (out / "results.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nCriteri di accettazione:")
    for k, c in checks.items():
        print(f"  {k}: {c['value']} (soglia {c['min']}) -> {'OK' if c['pass'] else 'NO'}")
    print("ESITO:", summary["esito"], "| effetto mediano:", med_effect, "| JPEG75:", med_effect_j)


if __name__ == "__main__":
    main()
