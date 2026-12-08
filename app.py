import json
import tempfile
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps

from photoshield import __version__
from photoshield import protect as ps
from photoshield import provenance as pv
from photoshield import trust

st.set_page_config(page_title="PhotoShield", page_icon="🛡️", layout="wide")
st.title("🛡️ PhotoShield")
st.caption(f"v{__version__} · Protect the creator. Protect the image.")

device = ps.get_device()

SIDES = ["384", "512", "768", "1024", "1536", "piena"]


@st.cache_resource(show_spinner="Carico il modello VAE (la prima volta scarica circa 330 MB)...")
def get_vaes(ensemble: bool):
    return ps.load_vaes(ps.ENSEMBLE_VAES if ensemble else [ps.DEFAULT_VAE])


tab_protect, tab_verify, tab_sign = st.tabs(["Proteggi", "Verifica", "Firma"])

with tab_protect:
    st.info(
        "Protezione sperimentale: rende più difficile modificare la foto con i modelli di editing, "
        "ma NON è garantita e può non funzionare su altri servizi. "
        "Il manifest e la firma ti servono invece a dimostrare quale era la tua foto originale."
    )
    up = st.file_uploader("Foto", type=["png", "jpg", "jpeg", "webp"])
    c1, c2, c3 = st.columns(3)
    profile = c1.selectbox("Profilo", list(ps.PROFILES), index=1,
                           help="leggero 2/255 · bilanciato 4/255 · forte 8/255. "
                                "Il budget è applicato alle frequenze basse (DCT) invece che a tutti i pixel.")
    side_label = c2.selectbox("Risoluzione di lavoro", SIDES, index=1 if device == "cpu" else 3,
                              help="'piena' protegge la foto alla sua risoluzione: più efficace e più lento.")
    ensemble = c3.toggle("Ensemble di encoder", value=False,
                         help="SD 1.5 + SDXL: più trasferibilità verso servizi che non usano SD 1.5. "
                              "Richiede GPU e molta RAM.")
    max_side = None if side_label == "piena" else int(side_label)
    st.caption(
        f"Calcolo su: {device.upper()} · ancore di scala fino a {ps.MIN_SCALE_SIDE}px (il resize dei servizi) "
        f"· budget sulle basse frequenze (DCT) · output alla risoluzione di lavoro scelta."
    )
    if ensemble and device == "cpu":
        st.warning("L'ensemble su CPU è molto lento: usa una GPU (Colab) o disattivalo.")
    if max_side is None and device == "cpu":
        st.warning("Alla risoluzione piena su CPU il calcolo può durare decine di minuti: per una prova usa 512.")

    if up is not None and st.button("Proteggi", type="primary"):
        raw = up.getvalue()
        original = ImageOps.exif_transpose(Image.open(up)).convert("RGB")
        p = ps.PROFILES[profile]
        bar = st.progress(0.0, text="Ottimizzazione in corso...")
        protected, rep = ps.encoder_attack(
            original, vaes=get_vaes(ensemble), eps=p["eps"], steps=p["steps"],
            max_side=max_side, progress=lambda f: bar.progress(f),
        )
        bar.empty()
        png = pv.export_png_bytes(protected)
        manifest = pv.build_manifest(original, protected, png, rep, original_bytes=raw)
        st.session_state["res"] = {
            "original": ps.prepare_image(original, max_side), "protected": protected,
            "report": rep, "png": png, "manifest": pv.manifest_bytes(manifest), "name": up.name,
        }
        st.session_state.pop("signed", None)

    res = st.session_state.get("res")
    if res:
        rep = res["report"]
        a, b = st.columns(2)
        a.image(res["original"], caption="Originale (risoluzione di lavoro)", width="stretch")
        b.image(res["protected"], caption="Protetta", width="stretch")
        m = st.columns(4)
        m[0].metric("PSNR", f"{rep['quality_vs_original']['psnr']} dB")
        m[1].metric("SSIM", rep["quality_vs_original"]["ssim"])
        m[2].metric("Delta max pixel", rep["max_pixel_delta"])
        m[3].metric("Tempo", f"{rep['seconds']} s")
        st.write(
            f"Spostamento del latente verso il target: **{rep['latent_shift_toward_target_pct']}%** "
            f"(rumore casuale di pari ampiezza: {rep['latent_shift_random_baseline_pct']}%). "
            f"Ancore: {len(rep['anchors'])} scale. Dopo JPEG {rep['jpeg']['quality']}: "
            f"**{rep['jpeg']['shift_pct']}%** (retention {rep['jpeg']['retention']}). "
            "Misura sul VAE locale, non prova di protezione."
        )
        d1, d2 = st.columns(2)
        stem = res["name"].rsplit(".", 1)[0]
        d1.download_button("Scarica PNG protetto", res["png"], f"{stem}_photoshield.png", "image/png")
        d2.download_button("Scarica manifest (JSON)", res["manifest"], f"{stem}_photoshield.json", "application/json")
        with st.expander("Report tecnico (per scala)"):
            st.json(rep)

with tab_verify:
    st.write("Carica un'immagine sospetta e il manifest della tua foto: controllo se ne deriva.")
    s = st.file_uploader("Immagine sospetta", type=["png", "jpg", "jpeg", "webp"], key="sus")
    mf = st.file_uploader("Manifest (.json)", type=["json"], key="man")
    if s is not None and mf is not None:
        r = pv.verify(Image.open(s), json.load(mf), suspect_bytes=s.getvalue())
        st.subheader(r["verdict"])
        st.json(r)

with tab_sign:
    st.write(
        "La protezione pixel è sperimentale; la firma invece **funziona oggi**: dimostra che un'immagine "
        "corrisponde a un originale firmato da te. La chiave privata non esce mai da questo computer."
    )
    keys = st.session_state.get("keys")
    k1, k2 = st.columns(2)
    with k1:
        st.subheader("1. Crea la tua chiave")
        passphrase = st.text_input("Passphrase (min 8 caratteri)", type="password", key="kp")
        handle = st.text_input("Nome che vuoi mostrare", key="kh", placeholder="IlTuoNome")
        if st.button("Crea chiave"):
            try:
                pem, pub, fp = trust.new_keypair(passphrase)
                st.session_state["keys"] = {"private_pem": pem, "public_pem": pub, "fingerprint": fp}
                keys = st.session_state["keys"]
            except ValueError as e:
                st.error(str(e))
        if keys:
            st.success("Fingerprint: " + trust.pretty_fingerprint(keys["fingerprint"]))
            st.caption("Pubblicalo sui tuoi canali ufficiali: è ciò che lega la firma alla tua persona.")
            st.download_button("Scarica chiave privata (cifrata)", keys["private_pem"],
                               trust.PRIVATE_NAME, "application/x-pem-file")
            st.download_button("Scarica chiave pubblica", keys["public_pem"], trust.PUBLIC_NAME,
                               "application/x-pem-file")
    with k2:
        st.subheader("2. Pagina pubblica del fingerprint")
        st.caption("Carica questi due file sul tuo sito: chiunque può confrontare il fingerprint ufficiale.")
        if keys:
            meta = trust.registry_json(handle or "", keys["public_pem"])
            st.download_button("index.html", trust.registry_html(handle or "", keys["public_pem"]),
                               "index.html", "text/html")
            st.download_button("fingerprint.json", json.dumps(meta, indent=2, ensure_ascii=False),
                               "fingerprint.json", "application/json")
        else:
            st.info("Crea prima la chiave.")

    st.divider()
    st.subheader("3. Firma il manifest della foto protetta")
    res = st.session_state.get("res")
    if not res:
        st.info("Prima proteggi una foto nella scheda «Proteggi»: poi potrai firmarne il manifest.")
    else:
        use_session = keys is not None and st.checkbox("Usa la chiave creata qui sopra", value=keys is not None)
        up_key = None if use_session else st.file_uploader("Chiave privata (.pem)", type=["pem"], key="pk")
        sign_pass = st.text_input("Passphrase della chiave", type="password", key="sp")
        sign_handle = st.text_input("Nome nel documento firmato", value=handle, key="sh")
        if st.button("Firma", type="primary"):
            try:
                if use_session:
                    priv = trust.load_private_bytes(st.session_state["keys"]["private_pem"], sign_pass)
                else:
                    priv = trust.load_private_bytes(up_key.getvalue(), sign_pass) if up_key else None
                if priv is None:
                    st.error("Serve la chiave privata.")
                else:
                    signed = trust.sign_manifest(json.loads(res["manifest"]), priv, sign_handle)
                    st.session_state["signed"] = signed
            except Exception as e:  # passphrase errata, chiave non valida
                st.error(f"Firma non riuscita: {type(e).__name__}")
        signed = st.session_state.get("signed")
        if signed:
            data = json.dumps(signed, indent=2, ensure_ascii=False)
            st.success("Manifest firmato. Pubblicalo accanto alla foto (o conservalo come prova).")
            st.download_button("Scarica manifest firmato", data, "foto_photoshield_signed.json", "application/json")
            st.caption("Data certa: `python -m photoshield.trust stamp foto_photoshield_signed.json` "
                       "(OpenTimestamps, gratuito).")
            if st.button("Aggiungi data certa con OpenTimestamps"):
                with tempfile.TemporaryDirectory() as tmp:
                    p = Path(tmp) / "signed.json"
                    p.write_text(data, encoding="utf-8")
                    r = trust.ots_stamp(p)
                    if r["ok"]:
                        proof = Path(r["proof"]) if r.get("proof") else None
                        if proof and proof.exists():
                            st.download_button("Scarica prova .ots", proof.read_bytes(),
                                               "foto_photoshield_signed.json.ots", "application/octet-stream")
                        st.json(r)
                    else:
                        st.warning(r.get("reason", "OpenTimestamps non disponibile."))
