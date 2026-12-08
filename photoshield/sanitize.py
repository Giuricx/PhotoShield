"""Rimozione dei metadati personali dalle foto, senza toccare i pixel.

EXIF (GPS, marca e modello del telefono, date, seriale, software, autore,
copyright), XMP, IPTC, commenti, testo PNG, profilo colore e miniatura vengono
eliminati a livello di contenitore: JPEG, PNG e WEBP restano validi e i pixel
non vengono ricompressi. L'unica eccezione e' il tag EXIF Orientation: se dice
che la foto va ruotata, la rotazione viene applicata ai pixel prima di scartare
l'EXIF, altrimenti la foto apparirebbe storta.

HEIC (iPhone) e' supportato tramite pillow-heif, ma il formato non permette di
riscrivere il contenitore senza ricodificare: li' l'immagine viene ricodificata
a qualita' 90 e il report lo dichiara (`reencoded`). Un JPEG CMYK conserva il
marcatore Adobe APP14, che serve a interpretare i colori.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps

try:  # HEIC/HEIF (iPhone): dipendenza opzionale, il resto funziona senza
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIC_AVAILABLE = True
except ImportError:  # pragma: no cover - dipende dall'ambiente
    HEIC_AVAILABLE = False

SUPPORTED_FORMATS = ("JPEG", "PNG", "WEBP", "HEIF") if HEIC_AVAILABLE else ("JPEG", "PNG", "WEBP")
EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "HEIF": ".heic"}
MEDIA_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "HEIF": "image/heic"}
MAX_INPUT_BYTES = 96 * 1024 * 1024
MAX_PIXELS = 60_000_000
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}

# Tag EXIF che vale la pena nominare nel report (l'orientamento e' gestito a parte).
_EXIF_TAGS = {
    270: "description",
    271: "make",
    272: "model",
    305: "software",
    306: "datetime",
    315: "artist",
    33432: "copyright",
    36867: "datetime_original",
    36868: "datetime_digitized",
    37510: "user_comment",
    42033: "serial",
    42036: "lens",
}
_ORIENTATION = 274
_GPS_IFD = 0x8825

_SAFE_PNG_CHUNKS = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"sRGB", b"cHRM", b"pHYs", b"bKGD",
}
_WEBP_METADATA_CHUNKS = {b"EXIF", b"XMP ", b"ICCP"}


@dataclass
class CleanResult:
    """Immagine ripulita e resoconto di cio' che e' stato tolto."""

    data: bytes
    format: str
    report: dict


def _text(value, limit: int = 60) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    text = str(value).replace("\x00", " ").strip()
    return text[:limit]


def _jpeg_segments(data: bytes):
    """Segmenti JPEG prima dei dati compressi: (marker, payload)."""
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("JPEG non valido")
    i, n = 2, len(data)
    while i + 3 < n:
        if data[i] != 0xFF:
            raise ValueError("JPEG non valido")
        while i + 1 < n and data[i + 1] == 0xFF:
            i += 1
        marker = data[i + 1]
        if marker == 0xDA:  # inizio dei dati compressi: da qui si copia tutto
            return
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if length < 2 or i + 2 + length > n:
            raise ValueError("JPEG troncato")
        yield marker, data[i + 4:i + 2 + length]
        i += 2 + length


def _strip_jpeg(data: bytes) -> bytes:
    """Copia i segmenti non personali e i dati compressi originali (nessuna ricompressione)."""
    out = bytearray(b"\xff\xd8")
    i, n = 2, len(data)
    while i + 3 < n:
        if data[i] != 0xFF:
            raise ValueError("JPEG non valido")
        while i + 1 < n and data[i + 1] == 0xFF:
            i += 1
        marker = data[i + 1]
        if marker == 0xDA:
            # Copia i dati compressi, ma fermati all'EOI: cio' che e' appeso dopo
            # il JPEG (payload nascosti, testi, altre immagini) non va pubblicato.
            scan = data[i:]
            eoi = scan.find(b"\xff\xd9")
            if eoi != -1:
                scan = scan[:eoi + 2]
            out += scan
            return bytes(out)
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            out += data[i:i + 2]
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if length < 2 or i + 2 + length > n:
            raise ValueError("JPEG troncato")
        payload = data[i + 4:i + 2 + length]
        keep = False
        if marker == 0xE0 and payload.startswith(b"JFIF\x00"):
            keep = True
        elif marker == 0xEE and payload.startswith(b"Adobe"):
            keep = True  # APP14: dice come interpretare i colori di CMYK/YCCK, non e' un dato personale
        elif marker not in range(0xE1, 0xF0) and marker not in (0xE0, 0xFE):
            keep = True  # SOF, DQT, DHT, DRI, ... servono al decodificatore
        if keep:
            out += data[i:i + 2 + length]
        i += 2 + length
    raise ValueError("JPEG troncato")


def _png_chunks(data: bytes):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG non valido")
    i = 8
    while i + 12 <= len(data):
        length = int.from_bytes(data[i:i + 4], "big")
        ctype = data[i + 4:i + 8]
        yield ctype
        i += 12 + length
        if ctype == b"IEND":
            return


def _strip_png(data: bytes) -> bytes:
    """Tiene solo i chunk necessari ai pixel: via testo, EXIF, profilo colore, timestamp."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG non valido")
    out = bytearray(data[:8])
    i, n = 8, len(data)
    while i + 12 <= n:
        length = int.from_bytes(data[i:i + 4], "big")
        ctype = data[i + 4:i + 8]
        end = i + 12 + length
        if end > n:
            raise ValueError("PNG troncato")
        if ctype in _SAFE_PNG_CHUNKS:
            out += data[i:end]
        i = end
        if ctype == b"IEND":
            return bytes(out)
    raise ValueError("PNG troncato")


def _webp_chunks(data: bytes):
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("WEBP non valido")
    i = 12
    while i + 8 <= len(data):
        fourcc = data[i:i + 4]
        size = int.from_bytes(data[i + 4:i + 8], "little")
        yield fourcc
        i += 8 + size + (size & 1)


def _strip_webp(data: bytes) -> bytes:
    """Rimuove i chunk EXIF/XMP/ICCP e azzera i flag corrispondenti in VP8X."""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("WEBP non valido")
    chunks = []
    i, n = 12, len(data)
    while i + 8 <= n:
        fourcc = data[i:i + 4]
        size = int.from_bytes(data[i + 4:i + 8], "little")
        end = i + 8 + size + (size & 1)
        if end > n:
            raise ValueError("WEBP troncato")
        if fourcc not in _WEBP_METADATA_CHUNKS:
            chunks.append(bytearray(data[i:end]))
        i = end
    for chunk in chunks:
        if chunk[:4] == b"VP8X" and len(chunk) >= 9:
            chunk[8] &= ~0x2C  # ICC (0x20), EXIF (0x08), XMP (0x04)
    body = b"WEBP" + b"".join(bytes(chunk) for chunk in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def _reencode(image: Image.Image, fmt: str) -> bytes:
    """Ricodifica dopo una rotazione: i pixel sono gia' stati modificati, non c'e' alternativa."""
    # pillow-heif (e in alcuni casi anche Pillow) ricopia image.info nel file: via i metadati.
    for key in ("exif", "xmp", "icc_profile", "comment", "text", "metadata", "thumbnails",
                "original_orientation"):
        image.info.pop(key, None)
    # Se getexif() e' gia' stato chiamato, l'EXIF resta nella cache dell'immagine:
    # pillow-heif lo riscriverebbe da li'. Va svuotata anche quella.
    try:
        image.getexif().clear()
    except (AttributeError, TypeError):
        pass
    buf = io.BytesIO()
    if fmt == "JPEG":
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        try:
            image.save(buf, "JPEG", quality="keep", subsampling="keep")
        except (OSError, ValueError, KeyError):
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=95)
    elif fmt == "PNG":
        image.save(buf, "PNG")
    elif fmt == "HEIF":
        image.save(buf, "HEIF", quality=90)
    else:
        image.save(buf, "WEBP", quality=95, method=4)
    return buf.getvalue()


def _exif_flags(exif) -> tuple:
    """(valori leggibili, GPS presente)."""
    values = {}
    for tag, name in _EXIF_TAGS.items():
        value = exif.get(tag)
        if value in (None, ""):
            continue
        text = _text(value)
        if text:
            values[name] = text
    gps = False
    get_ifd = getattr(exif, "get_ifd", None)
    if get_ifd is not None:
        try:
            gps = bool(get_ifd(_GPS_IFD))
        except Exception:  # noqa: BLE001 - EXIF malformato: si limita a non segnalare GPS
            gps = False
    return values, gps


def _container_flags(data: bytes, fmt: str) -> dict:
    flags = {"xmp": False, "iptc": False, "icc": False, "comment": False, "thumbnail": False}
    if fmt == "JPEG":
        for marker, payload in _jpeg_segments(data):
            if marker == 0xE0 and payload.startswith(b"JFXX\x00"):
                flags["thumbnail"] = True
            elif marker == 0xE1:
                if payload.startswith(b"Exif\x00\x00") and b"\xff\xd8" in payload[6:]:
                    flags["thumbnail"] = True  # miniatura JPEG dentro l'EXIF (IFD1)
                elif b"ns.adobe.com/xap/1.0" in payload or b"<x:xmpmeta" in payload:
                    flags["xmp"] = True
            elif marker == 0xE2 and payload.startswith(b"ICC_PROFILE\x00"):
                flags["icc"] = True
            elif marker == 0xED and payload.startswith(b"Photoshop 3.0"):
                flags["iptc"] = True
            elif marker == 0xFE:
                flags["comment"] = True
    elif fmt == "PNG":
        for ctype in _png_chunks(data):
            if ctype in (b"tEXt", b"zTXt", b"iTXt"):
                flags["comment"] = True
            elif ctype == b"iCCP":
                flags["icc"] = True
    else:
        for fourcc in _webp_chunks(data):
            if fourcc == b"XMP ":
                flags["xmp"] = True
            elif fourcc == b"ICCP":
                flags["icc"] = True
    return flags


def _removed_categories(values: dict, gps: bool, flags: dict) -> list:
    removed = []
    if gps:
        removed.append("gps")
    if any(key in values for key in ("make", "model", "lens", "serial")):
        removed.append("device")
    if any(key in values for key in ("datetime", "datetime_original", "datetime_digitized")):
        removed.append("dates")
    if "software" in values:
        removed.append("software")
    if any(key in values for key in ("artist", "copyright")):
        removed.append("author")
    if any(key in values for key in ("description", "user_comment")):
        removed.append("description")
    if flags["xmp"]:
        removed.append("xmp")
    if flags["iptc"]:
        removed.append("iptc")
    if flags["icc"]:
        removed.append("icc")
    if flags["comment"]:
        removed.append("comment")
    if flags["thumbnail"]:
        removed.append("thumbnail")
    return removed


def _looks_like_heic(data: bytes) -> bool:
    return len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS


def sanitize_bytes(data: bytes) -> CleanResult:
    """Ripulisce una foto JPEG/PNG/WEBP/HEIC e restituisce i byte sicuri con il resoconto."""
    if not HEIC_AVAILABLE and _looks_like_heic(data):
        raise ValueError("Le foto HEIC richiedono pillow-heif: esegui `pip install pillow-heif` e riavvia.")
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("File troppo grande: il limite per la pulizia e' 96 MB.")
    try:
        image = Image.open(io.BytesIO(data))
    except Exception as error:  # noqa: BLE001 - input dell'utente, non un bug
        raise ValueError("Immagine non leggibile: usa JPG, PNG, WEBP o HEIC.") from error

    fmt = (image.format or "").upper()
    if fmt in ("HEIC", "HEIF"):
        fmt = "HEIF"
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError("Formato non supportato: usa JPG, PNG, WEBP o HEIC.")
    if getattr(image, "n_frames", 1) > 1:
        raise ValueError("Immagini con più fotogrammi non supportate: usa un fotogramma singolo.")
    # Il controllo va fatto sulle dimensioni dichiarate, prima di decodificare i pixel.
    if image.width * image.height > MAX_PIXELS:
        raise ValueError("Immagine troppo grande: il limite e' 60 megapixel.")
    try:
        image.load()
    except Exception as error:  # noqa: BLE001 - input dell'utente, non un bug
        raise ValueError("Immagine non leggibile: usa JPG, PNG, WEBP o HEIC.") from error

    exif = image.getexif()
    values, gps = _exif_flags(exif)
    if gps:
        values["gps"] = True

    try:
        orientation = int(exif.get(_ORIENTATION) or 1)
    except (TypeError, ValueError):
        orientation = 1

    if fmt == "HEIF":
        # pillow-heif applica gia' irot/EXIF all'apertura: l'immagine e' dritta.
        try:
            original_orientation = int(image.info.get("original_orientation") or 1)
        except (TypeError, ValueError):
            original_orientation = 1
        rotated = original_orientation not in (0, 1)
        flags = {
            "xmp": bool(image.info.get("xmp")),
            "iptc": False,
            "icc": bool(image.info.get("icc_profile")),
            "comment": False,
            "thumbnail": bool(image.info.get("thumbnails")),
        }
    else:
        rotated = 2 <= orientation <= 8
        try:
            flags = _container_flags(data, fmt)
        except ValueError:
            flags = {"xmp": False, "iptc": False, "icc": False, "comment": False, "thumbnail": False}

    if rotated and fmt != "HEIF":
        image = ImageOps.exif_transpose(image)

    reencoded = rotated or fmt == "HEIF"
    try:
        if reencoded:
            clean = _reencode(image, fmt)
        elif fmt == "JPEG":
            clean = _strip_jpeg(data)
        elif fmt == "PNG":
            clean = _strip_png(data)
        else:
            clean = _strip_webp(data)
    except ValueError:
        # Contenitore insolito ma decodificabile: si riparte dai pixel, senza metadati.
        clean = _reencode(image, fmt)
        reencoded = True

    report = {
        "format": "HEIC" if fmt == "HEIF" else fmt,
        "width": image.width,
        "height": image.height,
        "bytes_in": len(data),
        "bytes_out": len(clean),
        "orientation_applied": rotated,
        "reencoded": reencoded,
        "removed": _removed_categories(values, gps, flags),
        "found": values,
    }
    return CleanResult(data=clean, format=fmt, report=report)
