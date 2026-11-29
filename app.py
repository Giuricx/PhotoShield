import json

import streamlit as st
from PIL import Image, ImageOps

from photoshield import __version__
from photoshield import protect as ps
from photoshield import provenance as pv

st.set_page_config(page_title="PhotoShield", page_icon="🛡️", layout="wide")
st.title("🛡️ PhotoShield")
st.caption(f"v{__version__} · Protect the creator. Protect the image.")

device = ps.get_device()


@st.cache_resource(show_spinner="Carico il modello VAE (la prima volta scarica circa 330 MB)...")
def get_vae():
    return ps.load_vae()


tab_protect, tab_verify = st.tabs(["Proteggi", "Verifica"])

with tab_protect:
    st.info(
        "Protezione sperimentale: rende più difficile modificare la foto con modelli basati sul VAE di "
        "Stable Diffusion, ma NON è garantita e può non funzionare su altri servizi. "
        "Il manifest che scarichi ti serve invece a dimostrare quale era la tua foto originale."
    )
    up = st.file_uploader("Foto", type=["png", "jpg", "jpeg", "webp"])
    c1, c2 = st.columns(2)
    profile = c1.selectbox("Profilo", list(ps.PROFILES), index=1,
                           help="leggero 4/255 · bilanciato 8/255 · forte 16/255 (come il paper)")
    max_side = c2.select_slider("Lato massimo (px)", options=[256, 384, 512, 768],
                                value=512 if device == "cuda" else 384)
    st.caption(f"Calcolo su: {device.upper()} · l'output ha il lato massimo scelto.")

    if up is not None and st.button("Proteggi", type="primary"):
        raw = up.getvalue()
        original = ImageOps.exif_transpose(Image.open(up)).convert("RGB")
        vae = get_vae()
        p = ps.PROFILES[profile]
        bar = st.progress(0.0, text="Ottimizzazione in corso...")
        protected, rep = ps.encoder_attack(original, vae, eps=p["eps"], steps=p["steps"],
                                           max_side=max_side, progress=lambda f: bar.progress(f))
        bar.empty()
        png = pv.export_png_bytes(protected)
        manifest = pv.build_manifest(original, protected, png, rep, original_bytes=raw)
        st.session_state["res"] = {
            "original": ps.prepare_image(original, max_side), "protected": protected,
            "report": rep, "png": png, "manifest": pv.manifest_bytes(manifest), "name": up.name,
        }

    res = st.session_state.get("res")
    if res:
        rep = res["report"]
        a, b = st.columns(2)
        a.image(res["original"], caption="Originale (ridimensionata)", width="stretch")
        b.image(res["protected"], caption="Protetta", width="stretch")
        m = st.columns(4)
        m[0].metric("PSNR", f"{rep['quality_vs_original']['psnr']} dB")
        m[1].metric("SSIM", rep["quality_vs_original"]["ssim"])
        m[2].metric("Delta max pixel", rep["max_pixel_delta"])
        m[3].metric("Tempo", f"{rep['seconds']} s")
        st.write(
            f"Spostamento del latente verso il target: **{rep['latent_shift_toward_target_pct']}%** "
            f"(rumore casuale di pari ampiezza: {rep['latent_shift_random_baseline_pct']}%). "
            "Misura sul VAE locale, non prova di protezione."
        )
        d1, d2 = st.columns(2)
        stem = res["name"].rsplit(".", 1)[0]
        d1.download_button("Scarica PNG protetto", res["png"], f"{stem}_photoshield.png", "image/png")
        d2.download_button("Scarica manifest (JSON)", res["manifest"], f"{stem}_photoshield.json", "application/json")
        with st.expander("Report tecnico"):
            st.json(rep)

with tab_verify:
    st.write("Carica un'immagine sospetta e il manifest della tua foto: controllo se ne deriva.")
    s = st.file_uploader("Immagine sospetta", type=["png", "jpg", "jpeg", "webp"], key="sus")
    mf = st.file_uploader("Manifest (.json)", type=["json"], key="man")
    if s is not None and mf is not None:
        r = pv.verify(Image.open(s), json.load(mf), suspect_bytes=s.getvalue())
        st.subheader(r["verdict"])
        st.json(r)
