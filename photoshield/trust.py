"""PhotoShield Trust Kit - firme digitali per PROVARE cosa è originale e chi lo ha pubblicato.

Non impedisce a nessuno di creare falsi: rende verificabile il vero. Chi firma le proprie foto/dichiarazioni
con una chiave Ed25519 e pubblica l'impronta (fingerprint) della chiave sui propri canali ufficiali permette
a chiunque di controllare se un'immagine corrisponde a un originale firmato da lui.

La chiave privata non va MAI condivisa né caricata su GitHub. Senza firma NON significa "falso".
"""
import argparse
import base64
import getpass
import hashlib
import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from PIL import Image

from . import provenance as pv

PRIVATE_NAME = "photoshield_private.pem"
PUBLIC_NAME = "photoshield_public.pem"


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def fingerprint(public_key) -> str:
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:32]


def pretty_fingerprint(fp: str) -> str:
    return " ".join(fp[i:i + 4] for i in range(0, len(fp), 4))


def _public_pem(public_key) -> bytes:
    return public_key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def generate_keys(directory, passphrase: str) -> str:
    """Crea la coppia di chiavi. La privata è sempre cifrata con la passphrase. Ritorna il fingerprint."""
    if not passphrase or len(passphrase) < 8:
        raise ValueError("La passphrase deve avere almeno 8 caratteri.")
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    if (d / PRIVATE_NAME).exists():
        raise FileExistsError(f"{d / PRIVATE_NAME} esiste già: non lo sovrascrivo.")
    priv = Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(passphrase.encode("utf-8")),
    )
    (d / PRIVATE_NAME).write_bytes(pem)
    pub = priv.public_key()
    (d / PUBLIC_NAME).write_bytes(_public_pem(pub))
    return fingerprint(pub)


def load_private(path, passphrase: str) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(Path(path).read_bytes(), passphrase.encode("utf-8"))
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Chiave non Ed25519.")
    return key


def sign_manifest(manifest: dict, private_key: Ed25519PrivateKey, handle: str = "") -> dict:
    pub = private_key.public_key()
    payload = {"manifest": manifest, "handle": handle, "signed_utc": _utc(), "key_fingerprint": fingerprint(pub)}
    payload_json = _canon(payload).decode("utf-8")   # la firma copre ESATTAMENTE questa stringa
    sig = private_key.sign(payload_json.encode("utf-8"))
    return {
        "version": 2,
        "payload_json": payload_json,
        "signature": base64.b64encode(sig).decode("ascii"),
        "public_key_pem": _public_pem(pub).decode("ascii"),
    }


def payload_of(signed: dict) -> dict:
    return json.loads(signed["payload_json"])


def verify_signed(signed: dict, expected_fingerprint: str = None) -> dict:
    """Controlla la firma. `matches_expected_key` è l'unico dato che lega la firma alla PERSONA:
    confronta il fingerprint con quello pubblicato sui canali ufficiali della persona."""
    try:
        pub = serialization.load_pem_public_key(signed["public_key_pem"].encode("ascii"))
        if not isinstance(pub, Ed25519PublicKey):
            raise ValueError("chiave non Ed25519")
        pub.verify(base64.b64decode(signed["signature"]), signed["payload_json"].encode("utf-8"))
        payload = json.loads(signed["payload_json"])
        fp = fingerprint(pub)
        if fp != payload["key_fingerprint"]:
            raise ValueError("fingerprint incoerente")
    except (InvalidSignature, ValueError, KeyError, TypeError) as error:
        return {"valid": False, "reason": f"firma non valida o documento alterato ({type(error).__name__})"}
    matches = None
    if expected_fingerprint:
        matches = fp == expected_fingerprint.replace(" ", "").lower()
    return {
        "valid": True, "fingerprint": fp, "handle": payload.get("handle", ""),
        "signed_utc": payload["signed_utc"], "matches_expected_key": matches,
    }


def check(suspect_bytes: bytes, signed: dict, expected_fingerprint: str = None) -> dict:
    """Verifica completa: firma + corrispondenza dell'immagine con l'originale firmato."""
    sig = verify_signed(signed, expected_fingerprint)
    if not sig["valid"]:
        return {"signature": sig, "image": None, "verdict": "MANIFEST NON VALIDO: non fidarti di questo file."}
    img = Image.open(io.BytesIO(suspect_bytes))
    match = pv.verify(img, payload_of(signed)["manifest"], suspect_bytes)
    who = f"chiave {pretty_fingerprint(sig['fingerprint'])}"
    if sig["matches_expected_key"] is False:
        verdict = "ATTENZIONE: la firma è valida ma NON è della chiave ufficiale che ti aspettavi."
    elif match["exact_match"] or match["distance_to_original"] <= 0.10 or match["distance_to_protected"] <= 0.10:
        verdict = (f"L'immagine corrisponde a un originale firmato dalla {who}. "
                   "Controlla che quella chiave sia davvero quella ufficiale della persona.")
    else:
        verdict = ("L'immagine NON corrisponde a nessuna foto di questo manifest. Non prova che sia falsa, "
                   "ma non è verificata da questa firma.")
    return {"signature": sig, "image": match, "verdict": verdict,
            "warning": "Verifica indicativa; non è una prova legale."}


EVIDENCE_TEXT = """PACCHETTO PROVE - generato il {when}
=====================================
Cosa contiene: verification.json (esito del controllo), signed_manifest.json (il tuo originale firmato),
suspect_info.json (hash e impronta del file sospetto). L'immagine sospetta NON è inclusa di proposito.

COSA FARE ADESSO (in quest'ordine)
1. Non rispondere e non interagire con chi ha pubblicato il falso. Non condividerlo.
2. Fai screenshot della pagina/profilo (con URL, data e ora visibili) e salva i link.
3. Segnala il contenuto alla piattaforma con la funzione "impersonificazione"/"contenuto manipolato".
4. Immagini intime false o reali diffuse senza consenso: StopNCII.org (hash sul tuo dispositivo, gratis);
   se eri minorenne nell'immagine: takeitdown.ncmec.org.
5. Avvisa le persone che ti conoscono con un messaggio sui tuoi canali ufficiali.
6. In Italia puoi segnalare/denunciare alla Polizia Postale (commissariatodips.it) e, per diffusione di
   immagini intime, al Garante privacy. Per le conseguenze legali parla con un avvocato: questo
   pacchetto non è un parere legale.
7. Per truffe con voce o video clonati: richiama il parente/collega su un numero che conosci e usa la parola
   d'ordine concordata.

ESITO DEL CONTROLLO
{verdict}
Limite: la verifica è indicativa e non sostituisce una perizia.
"""


def build_evidence_pack(suspect_bytes: bytes, suspect_name: str, signed: dict, out_path, expected_fingerprint: str = None):
    """Crea uno ZIP con prove tecniche. Per scelta NON include l'immagine sospetta (potrebbe essere
    un contenuto intimo/illegale da non far circolare): solo hash e impronta."""
    result = check(suspect_bytes, signed, expected_fingerprint)
    info = {
        "file_name": Path(suspect_name).name, "sha256": pv.sha256_bytes(suspect_bytes), "size_bytes": len(suspect_bytes),
        "dhash": pv.dhash_hex(Image.open(io.BytesIO(suspect_bytes))), "checked_utc": _utc(),
    }
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README_PROVE.txt", EVIDENCE_TEXT.format(when=info["checked_utc"], verdict=result["verdict"]))
        z.writestr("verification.json", json.dumps(result, indent=2, ensure_ascii=False))
        z.writestr("signed_manifest.json", json.dumps(signed, indent=2, ensure_ascii=False))
        z.writestr("suspect_info.json", json.dumps(info, indent=2, ensure_ascii=False))
    return result


def _passphrase(prompt="Passphrase: "):
    return os.environ.get("PHOTOSHIELD_PASSPHRASE") or getpass.getpass(prompt)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m photoshield.trust")
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="crea la tua coppia di chiavi")
    k.add_argument("--out", default="keys")
    s = sub.add_parser("sign", help="firma un manifest creato da PhotoShield")
    s.add_argument("manifest")
    s.add_argument("--key", default=f"keys/{PRIVATE_NAME}")
    s.add_argument("--handle", default="")
    s.add_argument("--out", default=None)
    v = sub.add_parser("verify", help="controlla un'immagine contro un manifest firmato")
    v.add_argument("image")
    v.add_argument("signed")
    v.add_argument("--fingerprint", default=None, help="fingerprint ufficiale della persona")
    e = sub.add_parser("evidence", help="crea il pacchetto prove (ZIP)")
    e.add_argument("image")
    e.add_argument("signed")
    e.add_argument("--fingerprint", default=None)
    e.add_argument("--out", default="pacchetto_prove.zip")
    a = ap.parse_args(argv)

    if a.cmd == "keygen":
        fp = generate_keys(a.out, _passphrase("Scegli una passphrase (min 8 caratteri): "))
        print("Chiavi create in", a.out)
        print("Il tuo fingerprint (pubblicalo sui tuoi canali ufficiali):", pretty_fingerprint(fp))
        print(f"NON condividere né caricare mai {PRIVATE_NAME}. Salvane una copia al sicuro.")
    elif a.cmd == "sign":
        manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
        signed = sign_manifest(manifest, load_private(a.key, _passphrase()), a.handle)
        out = a.out or str(Path(a.manifest).with_suffix("")) + "_signed.json"
        Path(out).write_text(json.dumps(signed, indent=2, ensure_ascii=False), encoding="utf-8")
        print("Manifest firmato:", out)
    elif a.cmd == "verify":
        signed = json.loads(Path(a.signed).read_text(encoding="utf-8"))
        print(json.dumps(check(Path(a.image).read_bytes(), signed, a.fingerprint), indent=2, ensure_ascii=False))
    elif a.cmd == "evidence":
        signed = json.loads(Path(a.signed).read_text(encoding="utf-8"))
        r = build_evidence_pack(Path(a.image).read_bytes(), a.image, signed, a.out, a.fingerprint)
        print(r["verdict"], "\nPacchetto:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
