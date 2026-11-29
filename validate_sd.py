"""Validazione contro Stable Diffusion img2img (consigliato su GPU: Google Colab gratis).

Per ogni foto confronta l'edit di: originale / rumore casuale +-eps / protetta / protetta+JPEG75,
con stesso prompt e stesso seed. Se la protezione funziona, l'edit della protetta si discosta
dall'edit dell'originale PIU' di quanto faccia il rumore casuale. Risultati: grid PNG + results.json.
L'attacco usa il VAE della pipeline testata (pipe.vae): encoder identico per costruzione.
"""
import argparse
import io
import json
from pathlib import Path

import numpy as np
import torch
from diffusers import StableDiffusionImg2ImgPipeline
from PIL import Image

from photoshield import metrics as mt
from photoshield import protect as ps

SD_REPOS = ["sd-legacy/stable-diffusion-v1-5", "stable-diffusion-v1-5/stable-diffusion-v1-5",
            "CompVis/stable-diffusion-v1-4"]


def load_pipe(device, repo=None):
    for r in ([repo] if repo else SD_REPOS):
        try:
            pipe = StableDiffusionImg2ImgPipeline.from_pretrained(
                r, torch_dtype=torch.float32, safety_checker=None, requires_safety_checker=False)
            print("Pipeline:", r)
            return pipe.to(device), r
        except Exception as e:
            print("non disponibile:", r, type(e).__name__)
    raise SystemExit("Nessun repo SD 1.x raggiungibile: passa --sd-repo <repo>.")


def jpeg75(img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=75)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", default="risultati")
    ap.add_argument("--profile", default="bilanciato", choices=list(ps.PROFILES))
    ap.add_argument("--prompt", default="a photo with a different background, realistic")
    ap.add_argument("--strength", type=float, default=0.6)
    ap.add_argument("--max-side", type=int, default=512)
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
        prot, rep = ps.encoder_attack(img, pipe.vae, eps=prof["eps"], steps=prof["steps"], max_side=a.max_side)
        variants = {"originale": img, "casuale": ps.random_sign_baseline(img, prof["eps"]),
                    "protetta": prot, "protetta_jpeg75": jpeg75(prot)}
        edits = {k: [] for k in variants}
        for sd in a.edit_seeds:
            for k, im in variants.items():
                g = torch.Generator(device=device).manual_seed(sd)
                edits[k].append(pipe(prompt=a.prompt, image=im, strength=a.strength, guidance_scale=7.5,
                                     num_inference_steps=a.edit_steps, generator=g).images[0])
        row = {"image": name, "encoder_report": {k: rep[k] for k in (
            "loss_original", "loss_export_png", "loss_random_sign_baseline",
            "latent_shift_toward_target_pct", "quality_vs_original", "max_pixel_delta")}}
        for k in ("casuale", "protetta", "protetta_jpeg75"):
            ss = [mt.ssim(edits["originale"][i], edits[k][i]) for i in range(len(a.edit_seeds))]
            ps_ = [mt.psnr(edits["originale"][i], edits[k][i]) for i in range(len(a.edit_seeds))]
            row[k] = {"ssim_edit_vs_edit_originale": round(float(np.mean(ss)), 4),
                      "psnr_edit_vs_edit_originale": round(float(np.mean(ps_)), 2)}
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

    summary = {"sd_repo": repo, "prompt": a.prompt, "strength": a.strength, "profile": a.profile,
               "n_images": len(results), "results": results,
               "effetto_ssim_medio": round(float(np.mean([r["effetto_ssim"] for r in results])), 4),
               "effetto_ssim_medio_jpeg75": round(float(np.mean([r["effetto_ssim_jpeg75"] for r in results])), 4),
               "lettura": "effetto > 0 e visibile nelle griglie = protezione utile; ~0 o negativo = nessun effetto. "
                          "Guarda sempre le griglie: SSIM da solo non basta."}
    (out / "results.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("effetto medio:", summary["effetto_ssim_medio"], "| JPEG75:", summary["effetto_ssim_medio_jpeg75"])


if __name__ == "__main__":
    main()
