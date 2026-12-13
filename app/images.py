"""ตรวจว่าไฟล์เป็นรูปจริง และสร้างรูปย่อ (ไม่แตะไฟล์ต้นฉบับ)"""
import hashlib
import io
import warnings

from PIL import Image, ImageOps

from . import config

Image.MAX_IMAGE_PIXELS = 80_000_000  # กันไฟล์รูปที่จงใจทำให้ใหญ่ผิดปกติ (decompression bomb)

_HEIF_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}


class BadImage(ValueError):
    pass


def sniff(data: bytes) -> tuple[str, str] | None:
    """ดูชนิดไฟล์จากเนื้อไฟล์จริง ไม่เชื่อนามสกุลหรือ Content-Type ที่ส่งมา"""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg", "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS:
        return "heic", "image/heic"
    return None


def inspect(data: bytes) -> dict:
    kind = sniff(data)
    if not kind:
        raise BadImage("ไฟล์นี้ไม่ใช่รูป JPEG, PNG, WEBP หรือ HEIC")
    ext, mime = kind
    info = {"ext": ext, "mime": mime, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "width": None, "height": None, "thumb": None}
    if ext == "heic":
        # Pillow อ่าน HEIC ไม่ได้ถ้าไม่ได้ติดตั้งส่วนเสริม เก็บต้นฉบับไว้ แต่ไม่มีรูปย่อ
        return info
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as im:
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                info["width"], info["height"] = im.size
                im = ImageOps.exif_transpose(im)  # หมุนรูปตามที่กล้องบันทึกไว้
                if im.mode not in ("RGB", "L"):
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    im = im.convert("RGBA")
                    bg.paste(im, mask=im.split()[-1])
                    im = bg
                im.thumbnail((config.THUMB_SIZE, config.THUMB_SIZE))
                out = io.BytesIO()
                im.convert("RGB").save(out, "JPEG", quality=80, optimize=True)  # รูปย่อไม่มี EXIF/GPS
                info["thumb"] = out.getvalue()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise BadImage("รูปมีขนาดพิกเซลใหญ่เกินกำหนด")
    except BadImage:
        raise
    except Exception:
        raise BadImage("เปิดไฟล์รูปไม่ได้ ไฟล์อาจเสีย")
    return info
