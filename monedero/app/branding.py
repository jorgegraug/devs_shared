"""Imagen de cada asociación: color corporativo e iconos de la app generados con su inicial.

Los iconos se generan una vez en instance/icons/ y se regeneran al cambiar el nombre o el color.
"""

import hashlib
import io
import os
import re
import unicodedata

from PIL import Image, ImageDraw, ImageFont

DEFAULT_COLOR = "#0f3d3e"
GOLD = (242, 179, 61)
GOLD_DARK = (196, 132, 20)

# nombre de fichero -> (tamaño, esquinas redondeadas, escala de la moneda, opaco)
ICONS = {
    "icon-192.png": (192, True, 0.62, False),
    "icon-512.png": (512, True, 0.62, False),
    "maskable-512.png": (512, False, 0.5, True),     # Android recorta: moneda dentro de la zona segura
    "apple-touch-icon.png": (180, False, 0.62, True),  # iOS pone sus propias esquinas
    "favicon-32.png": (32, True, 0.7, False),
}


def normalize_color(value):
    value = (value or "").strip().lower()
    if re.fullmatch(r"#[0-9a-f]{6}", value):
        return value
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        return "#" + "".join(c * 2 for c in value[1:])
    return None


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c))) for c in rgb)


def _luminance(rgb):
    def ch(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def palette(color):
    """Variantes del color principal para la interfaz.

    brand_2 es una versión algo más clara (degradados, enlaces); si el color elegido es demasiado claro
    para llevar texto blanco encima, se oscurece para mantener el contraste.
    """
    rgb = _rgb(normalize_color(color) or DEFAULT_COLOR)
    while _luminance(rgb) > 0.18:  # texto blanco legible (contraste >= 4.5:1)
        rgb = tuple(c * 0.9 for c in rgb)
    brand = _hex(rgb)
    brand_2 = _hex(tuple(c + (255 - c) * 0.12 for c in rgb))
    return {"brand": brand, "brand_2": brand_2}


def initials(name):
    """Inicial (o dos) para el icono: «Ateneo Mercantil» -> «A», «Casal Jove» -> «CJ»."""
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    stop = {"de", "del", "la", "las", "el", "los", "y", "i", "a", "en", "asociacion", "associacio", "club"}
    words = [w for w in re.findall(r"[A-Za-z0-9]+", plain) if w.lower() not in stop]
    if not words:
        return "M"
    if len(words) >= 2 and len(words[0]) <= 8:
        return (words[0][0] + words[1][0]).upper()
    return words[0][0].upper()


def _font(size):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_icon(size, color, letters, rounded=True, coin_scale=0.62, opaque=False):
    big = size * 4  # se dibuja a 4x y se reduce para suavizar bordes
    brand = _rgb(palette(color)["brand"])
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if rounded:
        d.rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.22), fill=brand)
    else:
        d.rectangle((0, 0, big, big), fill=brand)
    c, r = big / 2, big * coin_scale / 2
    d.ellipse((c - r, c - r, c + r, c + r), fill=GOLD_DARK)
    r2 = r * 0.86
    d.ellipse((c - r2, c - r2, c + r2, c + r2), fill=GOLD)
    font = _font(int(r * (1.15 if len(letters) == 1 else 0.8)))
    d.text((c, c + r * 0.02), letters, font=font, fill=brand, anchor="mm")
    img = img.resize((size, size), Image.LANCZOS)
    return img.convert("RGB") if opaque else img


# ---------------------------------------------------------------- logo e icono propios

IMAGE_KINDS = ("logo", "icon")        # logo.png (cabecera, cartel, email) e icon.png (icono propio de la app)
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP", "GIF"}
MAX_UPLOAD = 8 * 1024 * 1024
MAX_SIDE = 1024
ICON_MODES = {"initials": "Iniciales sobre la moneda", "logo": "El logo", "image": "Una imagen propia"}
ICON_BACKGROUNDS = {"brand": "Color principal", "white": "Blanco"}


class ImageError(Exception):
    pass


def save_image(file_storage, folder, kind):
    """Valida la imagen subida y la guarda limpia como PNG (sin metadatos, máx. 1024 px). Devuelve una huella corta."""
    if kind not in IMAGE_KINDS:
        raise ImageError("Tipo de imagen no válido.")
    data = file_storage.read(MAX_UPLOAD + 1)
    if not data:
        raise ImageError("No se ha recibido ninguna imagen.")
    if len(data) > MAX_UPLOAD:
        raise ImageError("La imagen es demasiado grande (máximo 8 MB).")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise ImageError("Formato no admitido. Usa PNG, JPG, WebP o GIF (el SVG no se admite).")
        if img.width * img.height > 40_000_000:
            raise ImageError("La imagen tiene demasiados píxeles.")
        img.seek(0)  # GIF animado: primer fotograma
        img = img.convert("RGBA")
    except ImageError:
        raise
    except Exception:  # noqa: BLE001 - Pillow lanza errores variados con ficheros corruptos
        raise ImageError("No se ha podido leer la imagen. Prueba con otro fichero PNG o JPG.")
    bbox = img.getchannel("A").getbbox()  # recorta márgenes transparentes
    if bbox:
        img = img.crop(bbox)
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    os.makedirs(folder, exist_ok=True)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    with open(os.path.join(folder, f"{kind}.png"), "wb") as fh:
        fh.write(out.getvalue())
    return hashlib.sha1(out.getvalue()).hexdigest()[:10]


def delete_image(folder, kind):
    try:
        os.remove(os.path.join(folder, f"{kind}.png"))
    except OSError:
        pass


def _load(folder, kind):
    path = os.path.join(folder, f"{kind}.png")
    return Image.open(path).convert("RGBA") if os.path.exists(path) else None


def _round_mask(img, radius):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=radius, fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _fit(src, box):
    """Escala src para que quepa en un cuadrado de lado box, manteniendo proporciones."""
    src = src.copy()
    scale = box / max(src.width, src.height)
    return src.resize((max(1, round(src.width * scale)), max(1, round(src.height * scale))), Image.LANCZOS)


def _cover(src, size):
    """Recorta src al centro en cuadrado y lo escala a size×size."""
    side = min(src.width, src.height)
    left, top = (src.width - side) // 2, (src.height - side) // 2
    return src.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)


def draw_image_icon(size, color, src, mode, background, rounded, opaque, maskable):
    brand = _rgb(palette(color)["brand"]) + (255,)
    if mode == "image":
        img = _cover(src, size)
        if opaque or maskable:
            base = Image.new("RGBA", (size, size), (255, 255, 255, 255))
            base.alpha_composite(img)
            img = base
    else:  # logo centrado sobre fondo
        bg = (255, 255, 255, 255) if background == "white" else brand
        img = Image.new("RGBA", (size, size), bg)
        logo = _fit(src, int(size * (0.58 if maskable else 0.72)))
        img.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    if rounded:
        img = _round_mask(img, int(size * 0.22))
    return img.convert("RGB") if opaque else img


def generate_icons(folder, s, brand_dir):
    os.makedirs(folder, exist_ok=True)
    mode = s.get("icon_mode") or "initials"
    src = None
    if mode == "logo":
        src = _load(brand_dir, "logo")
    elif mode == "image":
        src = _load(brand_dir, "icon")
    letters = initials(s.get("org_name"))
    for filename, (size, rounded, scale, opaque) in ICONS.items():
        if src is not None:
            img = draw_image_icon(size, s.get("brand_color"), src, mode, s.get("icon_bg"), rounded, opaque,
                                  filename.startswith("maskable"))
        else:  # sin imagen subida: iniciales
            img = draw_icon(size, s.get("brand_color"), letters, rounded, scale, opaque)
        img.save(os.path.join(folder, filename))
    with open(os.path.join(folder, ".firma"), "w", encoding="utf-8") as fh:
        fh.write(signature(s))


def signature(s):
    """Huella de todo lo que influye en los iconos: si cambia, se regeneran (y cambia la URL para los navegadores)."""
    mode = s.get("icon_mode") or "initials"
    parts = [normalize_color(s.get("brand_color")) or DEFAULT_COLOR, mode]
    if mode == "initials":
        parts.append(initials(s.get("org_name")))
    elif mode == "logo":
        parts += [s.get("logo_version") or "", s.get("icon_bg") or "brand"]
    else:
        parts.append(s.get("icon_version") or "")
    return "-".join(p.replace("#", "") for p in parts)


def ensure_icons(folder, s, brand_dir):
    """Genera los iconos si faltan o si ha cambiado algo de la marca."""
    try:
        with open(os.path.join(folder, ".firma"), encoding="utf-8") as fh:
            if fh.read() == signature(s) and all(os.path.exists(os.path.join(folder, f)) for f in ICONS):
                return
    except OSError:
        pass
    generate_icons(folder, s, brand_dir)
