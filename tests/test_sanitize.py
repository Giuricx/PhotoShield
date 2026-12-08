"""Test del sanitizer: metadati via, pixel intatti, orientamento applicato."""
import io
import struct
import unittest
from unittest import mock

from PIL import Image, ImageChops, ImageCms
from PIL.PngImagePlugin import PngInfo

from photoshield.sanitize import HEIC_AVAILABLE, sanitize_bytes


def _entry(tag: int, typ: int, count: int, value4: bytes) -> bytes:
    return struct.pack("<HHI", tag, typ, count) + value4


def exif_with_gps() -> bytes:
    """EXIF minimale (little-endian) con Make, Model, DateTime e IFD GPS."""
    make, model = b"TestPhone\x00", b"Model X\x00"
    dt = b"2024:05:01 10:00:00\x00"
    lat = ((45, 1), (30, 1), (0, 1))
    lon = ((9, 1), (12, 1), (0, 1))

    ifd0_size = 2 + 4 * 12 + 4
    gps_offset = 8 + ifd0_size
    data_offset = gps_offset + (2 + 4 * 12 + 4)
    make_off = data_offset
    model_off = make_off + len(make)
    dt_off = model_off + len(model)
    lat_off = dt_off + len(dt)
    lon_off = lat_off + 24

    out = bytearray(b"II*\x00" + struct.pack("<I", 8))
    out += struct.pack("<H", 4)
    out += _entry(0x010F, 2, len(make), struct.pack("<I", make_off))
    out += _entry(0x0110, 2, len(model), struct.pack("<I", model_off))
    out += _entry(0x0132, 2, len(dt), struct.pack("<I", dt_off))
    out += _entry(0x8825, 4, 1, struct.pack("<I", gps_offset))
    out += struct.pack("<I", 0)
    out += struct.pack("<H", 4)
    out += _entry(1, 2, 2, b"N\x00\x00\x00")
    out += _entry(2, 5, 3, struct.pack("<I", lat_off))
    out += _entry(3, 2, 2, b"E\x00\x00\x00")
    out += _entry(4, 5, 3, struct.pack("<I", lon_off))
    out += struct.pack("<I", 0)
    out += make + model + dt
    out += b"".join(struct.pack("<II", n, d) for n, d in lat)
    out += b"".join(struct.pack("<II", n, d) for n, d in lon)
    return bytes(out)


def jpeg_with_exif(size=(64, 48)) -> bytes:
    image = Image.new("RGB", size, (140, 70, 30))
    buf = io.BytesIO()
    # Il JPEG vuole il payload APP1 completo, prefisso "Exif\0\0" incluso.
    image.save(buf, "JPEG", quality=90, exif=b"Exif\x00\x00" + exif_with_gps())
    return buf.getvalue()


def _pixels(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


class SanitizeJpeg(unittest.TestCase):
    def test_strips_exif_gps_device_and_keeps_pixels(self):
        original = jpeg_with_exif()
        result = sanitize_bytes(original)

        self.assertIn("gps", result.report["removed"])
        self.assertIn("device", result.report["removed"])
        self.assertIn("dates", result.report["removed"])
        self.assertEqual(result.report["found"]["make"], "TestPhone")
        self.assertEqual(result.report["found"]["model"], "Model X")
        self.assertFalse(result.report["orientation_applied"])
        self.assertEqual(result.report["format"], "JPEG")
        self.assertLess(result.report["bytes_out"], result.report["bytes_in"])

        self.assertNotIn(b"Exif\x00\x00", result.data)
        self.assertNotIn(b"TestPhone", result.data)
        self.assertNotIn(b"Model X", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(dict(cleaned.getexif()), {})
            diff = ImageChops.difference(cleaned.convert("RGB"), _pixels(original))
            self.assertIsNone(diff.getbbox(), "i pixel JPEG devono restare identici")

    def test_preserves_adobe_app14_for_cmyk(self):
        image = Image.new("CMYK", (40, 30), (0, 120, 200, 10))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90)
        original = buf.getvalue()
        self.assertIn(b"Adobe", original)

        result = sanitize_bytes(original)

        self.assertIn(b"Adobe", result.data)
        self.assertNotIn(b"Exif\x00\x00", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(cleaned.mode, "CMYK")
            self.assertIsNone(ImageChops.difference(cleaned, image).getbbox())
            reference = Image.open(io.BytesIO(original)).convert("RGB")
            self.assertIsNone(ImageChops.difference(cleaned.convert("RGB"), reference).getbbox(),
                              "i colori CMYK non devono cambiare")

    def test_strips_xmp_and_icc_profile(self):
        image = Image.new("RGB", (40, 30), (10, 100, 200))
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
               b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               b'<rdf:Description exif:GPSLatitude="45,30.0N"/></rdf:RDF></x:xmpmeta>')
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90, icc_profile=icc, xmp=xmp)

        result = sanitize_bytes(buf.getvalue())

        self.assertIn("xmp", result.report["removed"])
        self.assertIn("icc", result.report["removed"])
        self.assertNotIn(b"xmpmeta", result.data)
        self.assertNotIn(b"ICC_PROFILE", result.data)

    def test_drops_data_appended_after_eoi(self):
        original = jpeg_with_exif() + b"\nSECRET-NOTE-45.4642,9.1900"

        result = sanitize_bytes(original)

        self.assertNotIn(b"SECRET-NOTE", result.data)
        self.assertTrue(result.data.endswith(b"\xff\xd9"))

    def test_applies_orientation_before_removing_exif(self):
        image = Image.new("RGB", (40, 20), (10, 120, 200))
        exif = Image.Exif()
        exif[274] = 6
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90, exif=exif.tobytes())

        result = sanitize_bytes(buf.getvalue())

        self.assertTrue(result.report["orientation_applied"])
        self.assertEqual((result.report["width"], result.report["height"]), (20, 40))
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(cleaned.size, (20, 40))
            self.assertEqual(dict(cleaned.getexif()), {})


class SanitizePng(unittest.TestCase):
    def test_strips_text_and_exif(self):
        image = Image.new("RGB", (32, 24), (0, 90, 0))
        info = PngInfo()
        info.add_text("Author", "Mario Rossi")
        info.add_text("Comment", "scattata a casa")
        buf = io.BytesIO()
        image.save(buf, "PNG", pnginfo=info, exif=exif_with_gps())
        original = buf.getvalue()

        result = sanitize_bytes(original)

        self.assertIn("comment", result.report["removed"])
        self.assertIn("gps", result.report["removed"])
        self.assertNotIn(b"tEXt", result.data)
        self.assertNotIn(b"eXIf", result.data)
        self.assertNotIn(b"Mario Rossi", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(cleaned.size, (32, 24))
            self.assertEqual(dict(cleaned.getexif()), {})
            diff = ImageChops.difference(cleaned.convert("RGB"), image.convert("RGB"))
            self.assertIsNone(diff.getbbox(), "i pixel PNG devono restare identici")


class SanitizeWebp(unittest.TestCase):
    def test_reencode_after_orientation_drops_exif(self):
        exif = Image.Exif()
        exif[274] = 6
        buf = io.BytesIO()
        Image.new("RGB", (40, 20), (30, 150, 90)).save(buf, "WEBP", quality=90, exif=exif.tobytes())

        result = sanitize_bytes(buf.getvalue())

        self.assertTrue(result.report["orientation_applied"])
        self.assertEqual((result.report["width"], result.report["height"]), (20, 40))
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(cleaned.size, (20, 40))
            self.assertEqual(dict(cleaned.getexif()), {})

    def test_strips_exif_chunk(self):
        image = Image.new("RGB", (30, 20), (200, 30, 90))
        buf = io.BytesIO()
        image.save(buf, "WEBP", quality=90, exif=exif_with_gps())
        original = buf.getvalue()

        result = sanitize_bytes(original)

        self.assertIn("gps", result.report["removed"])
        self.assertNotIn(b"EXIF", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(dict(cleaned.getexif()), {})


@unittest.skipUnless(HEIC_AVAILABLE, "pillow-heif non installato")
class SanitizeHeic(unittest.TestCase):
    def test_strips_exif_gps_and_reencodes(self):
        image = Image.new("RGB", (64, 48), (20, 90, 160))
        buf = io.BytesIO()
        image.save(buf, "HEIF", quality=90, exif=exif_with_gps())
        original = buf.getvalue()
        self.assertIn(b"Exif", original)

        result = sanitize_bytes(original)

        self.assertEqual(result.report["format"], "HEIC")
        self.assertTrue(result.report["reencoded"])
        self.assertIn("gps", result.report["removed"])
        self.assertIn("device", result.report["removed"])
        self.assertNotIn(b"Exif", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertEqual(cleaned.size, (64, 48))
            self.assertEqual(dict(cleaned.getexif()), {})

    def test_strips_xmp_and_icc(self):
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
               b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               b'<rdf:Description exif:GPSLatitude="45,30.0N"/></rdf:RDF></x:xmpmeta>')
        buf = io.BytesIO()
        Image.new("RGB", (48, 36), (10, 90, 150)).save(buf, "HEIF", quality=90, xmp=xmp, icc_profile=icc)

        result = sanitize_bytes(buf.getvalue())

        self.assertIn("xmp", result.report["removed"])
        self.assertIn("icc", result.report["removed"])
        self.assertNotIn(b"xmpmeta", result.data)
        with Image.open(io.BytesIO(result.data)) as cleaned:
            self.assertNotIn("xmp", cleaned.info)
            self.assertNotIn("icc_profile", cleaned.info)

    def test_reports_orientation_applied_by_the_plugin(self):
        exif = Image.Exif()
        exif[274] = 6
        buf = io.BytesIO()
        Image.new("RGB", (40, 20), (200, 40, 40)).save(buf, "HEIF", quality=90, exif=exif.tobytes())

        result = sanitize_bytes(buf.getvalue())

        self.assertTrue(result.report["orientation_applied"])
        self.assertEqual((result.report["width"], result.report["height"]), (20, 40))


class SanitizeErrors(unittest.TestCase):
    def test_rejects_unknown_format(self):
        with self.assertRaises(ValueError):
            sanitize_bytes(b"not an image")

    def test_rejects_unsupported_image(self):
        buf = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buf, "GIF")
        with self.assertRaises(ValueError):
            sanitize_bytes(buf.getvalue())

    def test_rejects_too_many_pixels_before_decoding(self):
        data = jpeg_with_exif(size=(64, 48))
        with mock.patch("photoshield.sanitize.MAX_PIXELS", 100):
            with self.assertRaises(ValueError) as ctx:
                sanitize_bytes(data)
        self.assertIn("troppo grande", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
