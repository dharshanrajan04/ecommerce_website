import math
import os
import random
import uuid
from PIL import Image, ImageDraw
from werkzeug.utils import secure_filename


SPICE_PALETTES = {
    "black_pepper": ((248, 245, 240), (32, 28, 26), (62, 54, 48), "pepper"),
    "white_pepper": ((245, 244, 240), (214, 198, 172), (176, 158, 130), "pepper"),
    "cardamom": ((244, 249, 242), (82, 132, 62), (132, 174, 96), "pods"),
    "cumin": ((249, 245, 238), (134, 96, 52), (168, 126, 74), "seeds"),
    "cinnamon": ((248, 242, 236), (138, 72, 34), (178, 102, 52), "sticks"),
    "cloves": ((246, 241, 238), (74, 40, 26), (112, 62, 40), "cloves"),
    "cashew": ((249, 246, 239), (236, 214, 168), (206, 176, 122), "cashews"),
    "raisins": ((248, 243, 238), (94, 44, 62), (146, 78, 52), "raisins"),
    "coriander": ((248, 246, 238), (176, 138, 76), (204, 168, 104), "pepper"),
    "fennel": ((244, 248, 242), (124, 152, 82), (156, 182, 106), "seeds"),
    "mustard": ((249, 245, 238), (58, 42, 36), (186, 146, 56), "pepper"),
    "turmeric": ((252, 246, 232), (206, 128, 16), (238, 168, 36), "turmeric_fingers"),
    "chilli": ((252, 242, 240), (176, 22, 20), (218, 44, 34), "whole_chillies"),
    "star_anise": ((248, 242, 238), (116, 56, 28), (152, 82, 42), "stars"),
    "bay_leaf": ((243, 248, 242), (88, 118, 66), (122, 148, 86), "leaves"),
    "fenugreek": ((249, 245, 234), (188, 138, 48), (214, 166, 72), "seeds"),
}


def _detect_spice_style(product_name: str) -> tuple:
    low = (product_name or "").lower()
    if "white pepper" in low:
        return SPICE_PALETTES["white_pepper"]
    if "black pepper" in low or "pepper" in low:
        return SPICE_PALETTES["black_pepper"]
    if "cardamom" in low or "elakkai" in low:
        return SPICE_PALETTES["cardamom"]
    if "cumin" in low or "seeragam" in low:
        return SPICE_PALETTES["cumin"]
    if "cinnamon" in low or "pattai" in low:
        return SPICE_PALETTES["cinnamon"]
    if "clove" in low or "lavangam" in low:
        return SPICE_PALETTES["cloves"]
    if "cashew" in low:
        return SPICE_PALETTES["cashew"]
    if "grape" in low or "raisin" in low:
        return SPICE_PALETTES["raisins"]
    if "coriander" in low:
        return SPICE_PALETTES["coriander"]
    if "fennel" in low or "saunf" in low:
        return SPICE_PALETTES["fennel"]
    if "mustard" in low:
        return SPICE_PALETTES["mustard"]
    if "turmeric" in low or "haldi" in low:
        return SPICE_PALETTES["turmeric"]
    if "chilli" in low or "chili" in low or "paprika" in low:
        return SPICE_PALETTES["chilli"]
    if "star anise" in low or "anise" in low:
        return SPICE_PALETTES["star_anise"]
    if "bay" in low or "curry leaf" in low or "leaf" in low:
        return SPICE_PALETTES["bay_leaf"]
    if "fenugreek" in low or "methi" in low:
        return SPICE_PALETTES["fenugreek"]
    return SPICE_PALETTES["cumin"]


def generate_favicons_from_logo(static_dir: str, force_regen: bool = False) -> None:
    """Prepare favicon.ico, 16x16, 32x32, and apple-touch-icon.png from company-logo.jpg."""
    images_dir = os.path.join(static_dir, "images")
    src = os.path.join(images_dir, "company-logo.jpg")
    if not os.path.exists(src):
        return

    ico_path = os.path.join(static_dir, "favicon.ico")
    f16_path = os.path.join(images_dir, "favicon-16x16.png")
    f32_path = os.path.join(images_dir, "favicon-32x32.png")
    apple_path = os.path.join(images_dir, "apple-touch-icon.png")

    if not force_regen and all(os.path.exists(p) for p in (ico_path, f16_path, f32_path, apple_path)):
        return

    img = Image.open(src).convert("RGBA")

    def make_square(size: int) -> Image.Image:
        canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
        copy = img.copy()
        copy.thumbnail((size, size), Image.Resampling.LANCZOS)
        canvas.paste(copy, ((size - copy.width) // 2, (size - copy.height) // 2), copy)
        return canvas

    make_square(16).save(f16_path, "PNG")
    make_square(32).save(f32_path, "PNG")

    apple_bg = Image.new("RGBA", (180, 180), (255, 255, 255, 255))
    copy180 = img.copy()
    copy180.thumbnail((164, 164), Image.Resampling.LANCZOS)
    apple_bg.paste(copy180, ((180 - copy180.width) // 2, (180 - copy180.height) // 2), copy180)
    apple_bg.convert("RGB").save(apple_path, "PNG")

    make_square(48).save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])


def ensure_company_assets(static_dir: str, force_regen: bool = False) -> str:
    """Ensure company logo and favicons exist without overwriting user-uploaded files."""
    images_dir = os.path.join(static_dir, "images")
    os.makedirs(images_dir, exist_ok=True)
    generate_favicons_from_logo(static_dir, force_regen=force_regen)
    logo_path = os.path.join(images_dir, "logo.png")
    if os.path.exists(logo_path) and not force_regen:
        return logo_path

    img = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Primary Blue Emblem
    draw.rounded_rectangle([8, 8, 232, 232], radius=48, fill=(29, 78, 216, 255))
    # Inner subtle ring
    draw.rounded_rectangle([20, 20, 220, 220], radius=38, outline=(147, 197, 253, 180), width=4)
    # Green Spice Leaf Accent (right)
    draw.polygon([(122, 166), (176, 118), (168, 66), (120, 108)], fill=(22, 163, 74, 255))
    # Crisp White Left Leaf / Pestle Curve
    draw.polygon([(118, 166), (64, 118), (72, 66), (120, 108)], fill=(255, 255, 255, 255))
    # Highlight Red Spice Berry / Pod Center
    draw.ellipse([100, 146, 140, 186], fill=(220, 38, 38, 255))
    draw.ellipse([110, 156, 130, 176], fill=(254, 202, 202, 255))
    img.save(logo_path, "PNG")
    return logo_path


def generate_product_placeholder(
    output_path: str,
    product_code: str,
    product_name: str,
    category_name: str = "",
    idx: int = 0,
    force_regen: bool = False,
) -> None:
    """Generate clean, realistic studio-style spice bowl/product illustration without overlaid text."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    if os.path.exists(output_path) and not force_regen:
        return

    bg_color, primary, secondary, motif = _detect_spice_style(product_name)
    rng = random.Random(f"{product_code}-{product_name}-{idx}")

    w, h = 640, 480
    img = Image.new("RGB", (w, h), bg_color)
    draw = ImageDraw.Draw(img)

    # Warm wood / linen studio tabletop surface
    table_top = 290
    draw.rectangle([0, table_top, w, h], fill=(235, 224, 208))
    for y in range(table_top, h, 14):
        shade = 226 + (y % 9)
        draw.line([(0, y), (w, y)], fill=(shade, shade - 12, shade - 28), width=2)

    cx, cy = w // 2, 256

    # Soft tabletop drop shadow beneath wooden/ceramic spice bowl
    draw.ellipse([cx - 196, cy + 78, cx + 196, cy + 132], fill=(204, 190, 172))

    # Outer handcrafted ceramic/brass spice bowl
    draw.ellipse([cx - 186, cy - 32, cx + 186, cy + 116], fill=(64, 48, 38))
    draw.ellipse([cx - 178, cy - 102, cx + 178, cy + 76], fill=(228, 222, 212))
    draw.ellipse([cx - 162, cy - 88, cx + 162, cy + 62], fill=(246, 243, 236))

    # Fill bowl according to the specific whole raw spice botanical motif
    if motif == "turmeric_fingers":
        # Whole Raw Turmeric Fingers / Rhizomes (never powder)
        for _ in range(28):
            tx = cx + rng.randint(-108, 108)
            ty = cy + rng.randint(-54, 28)
            ang = rng.uniform(-0.8, 0.8)
            dx = int(math.cos(ang) * 44)
            dy = int(math.sin(ang) * 44)
            col = primary if rng.random() > 0.4 else secondary
            draw.line([(tx - dx, ty - dy), (tx + dx, ty + dy)], fill=col, width=19)
            draw.ellipse([tx - dx - 9, ty - dy - 9, tx - dx + 9, ty - dy + 9], fill=col)
            draw.ellipse([tx + dx - 9, ty + dy - 9, tx + dx + 9, ty + dy + 9], fill=secondary)
    elif motif == "whole_chillies":
        # Whole Dried Red Chillies with stems (never powder)
        for _ in range(24):
            rx = cx + rng.randint(-104, 104)
            ry = cy + rng.randint(-54, 28)
            ang = rng.uniform(0, math.pi * 2)
            dx = int(math.cos(ang) * 48)
            dy = int(math.sin(ang) * 48)
            col = primary if rng.random() > 0.35 else secondary
            draw.line([(rx - dx, ry - dy), (rx + dx, ry + dy)], fill=col, width=15)
            draw.ellipse([rx - dx - 7, ry - dy - 7, rx - dx + 7, ry - dy + 7], fill=col)
            # Green/olive calyx stem at base
            draw.line([(rx + dx, ry + dy), (rx + dx + int(math.cos(ang) * 14), ry + dy + int(math.sin(ang) * 14))], fill=(92, 128, 54), width=5)
    elif motif == "sticks":
        # Cinnamon bark quills
        for k in range(-3, 4):
            ang = -0.35 + k * 0.11 + rng.uniform(-0.04, 0.04)
            dx = int(math.cos(ang) * 95)
            dy = int(math.sin(ang) * 95)
            ox = cx + k * 24 + rng.randint(-6, 6)
            oy = cy - 14 + abs(k) * 5
            draw.line([(ox - dx, oy - dy), (ox + dx, oy + dy)], fill=primary, width=26)
            draw.line([(ox - dx, oy - dy - 4), (ox + dx, oy + dy - 4)], fill=secondary, width=10)
            draw.ellipse([ox + dx - 11, oy + dy - 11, ox + dx + 11, oy + dy + 11], fill=(92, 46, 20))
    elif motif == "leaves":
        # Aromatic Bay Leaves / Curry Leaves
        for _ in range(22):
            lx = cx + rng.randint(-105, 105)
            ly = cy + rng.randint(-55, 25)
            ang = rng.uniform(0, math.pi)
            rx, ry = 54, 22
            pts = []
            for t in range(12):
                th = (t / 12) * math.pi * 2
                px = math.cos(th) * rx
                py = math.sin(th) * ry
                pts.append(
                    (
                        lx + px * math.cos(ang) - py * math.sin(ang),
                        ly + px * math.sin(ang) + py * math.cos(ang),
                    )
                )
            col = secondary if rng.random() > 0.45 else primary
            draw.polygon(pts, fill=col, outline=(62, 86, 46))
            draw.line(
                [
                    (lx - rx * 0.7 * math.cos(ang), ly - rx * 0.7 * math.sin(ang)),
                    (lx + rx * 0.7 * math.cos(ang), ly + rx * 0.7 * math.sin(ang)),
                ],
                fill=(180, 204, 148),
                width=2,
            )
    elif motif == "stars":
        # 8-pointed Star Anise pods
        for _ in range(18):
            sx = cx + rng.randint(-108, 108)
            sy = cy + rng.randint(-54, 28)
            rot = rng.uniform(0, math.pi)
            col = secondary if rng.random() > 0.5 else primary
            for arm in range(8):
                a = rot + arm * (math.pi / 4)
                ex = sx + math.cos(a) * 28
                ey = sy + math.sin(a) * 28
                draw.line([(sx, sy), (ex, ey)], fill=col, width=9)
                draw.ellipse([ex - 5, ey - 5, ex + 5, ey + 5], fill=(80, 36, 16))
            draw.ellipse([sx - 7, sy - 7, sx + 7, sy + 7], fill=(176, 106, 56))
    elif motif == "cashews":
        # Plump curved Ivory Cashew Nuts
        for _ in range(44):
            kx = cx + rng.randint(-112, 112)
            ky = cy + rng.randint(-55, 28)
            col = primary if rng.random() > 0.35 else secondary
            draw.arc([kx - 22, ky - 14, kx + 22, ky + 18], start=20, end=230, fill=col, width=14)
            draw.ellipse([kx - 16, ky - 10, kx + 4, ky + 6], fill=col)
    elif motif == "cloves":
        # Nail-shaped Cloves
        for _ in range(95):
            kx = cx + rng.randint(-120, 120)
            ky = cy + rng.randint(-56, 32)
            a = rng.uniform(0, math.pi * 2)
            ex = kx + math.cos(a) * 24
            ey = ky + math.sin(a) * 24
            draw.line([(kx, ky), (ex, ey)], fill=primary, width=6)
            draw.ellipse([ex - 6, ey - 6, ex + 6, ey + 6], fill=secondary)
    elif motif == "pods":
        # Ribbed Green Cardamom Pods
        for _ in range(72):
            kx = cx + rng.randint(-118, 118)
            ky = cy + rng.randint(-55, 30)
            col = primary if rng.random() > 0.4 else secondary
            draw.ellipse([kx - 14, ky - 8, kx + 14, ky + 8], fill=col, outline=(56, 92, 40))
            draw.line([(kx - 10, ky), (kx + 10, ky)], fill=(178, 212, 134), width=2)
    elif motif == "seeds":
        # Cumin / Fennel / Fenugreek oblong seeds
        for _ in range(210):
            kx = cx + rng.randint(-128, 128)
            ky = cy + rng.randint(-60, 34)
            if ((kx - cx) / 138) ** 2 + ((ky - (cy - 12)) / 66) ** 2 <= 1:
                col = primary if rng.random() > 0.42 else secondary
                a = rng.uniform(0, math.pi)
                dx = math.cos(a) * 10
                dy = math.sin(a) * 10
                draw.line([(kx - dx, ky - dy), (kx + dx, ky + dy)], fill=col, width=5)
    else:
        # Round peppercorns / coriander / mustard / raisins
        radius_base = 12 if motif == "raisins" else 8
        for _ in range(160):
            kx = cx + rng.randint(-128, 128)
            ky = cy + rng.randint(-60, 34)
            if ((kx - cx) / 138) ** 2 + ((ky - (cy - 12)) / 66) ** 2 <= 1:
                r = radius_base + rng.randint(-2, 3)
                col = primary if rng.random() > 0.35 else secondary
                draw.ellipse([kx - r, ky - r, kx + r, ky + r], fill=col)
                draw.ellipse([kx - r // 2, ky - r // 2, kx, ky], fill=secondary)

    # Scatter a few authentic spice pieces on the tabletop beside the bowl
    for _ in range(10):
        sx = cx + rng.choice([-1, 1]) * rng.randint(155, 235)
        sy = cy + rng.randint(52, 115)
        r = 7 if motif in ("pepper", "raisins") else 9
        draw.ellipse([sx - r, sy - r // 2 - 2, sx + r, sy + r // 2 + 2], fill=primary)

    img.save(output_path, "PNG", optimize=True)


def allowed_image_file(filename: str, allowed_extensions: set[str]) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_extensions


def save_uploaded_product_image(file_storage, upload_folder: str, allowed_extensions: set[str]) -> str:
    """Validate and store an uploaded product image, returning relative static path."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No image file selected.")

    original = secure_filename(file_storage.filename)
    if not allowed_image_file(original, allowed_extensions):
        raise ValueError("Unsupported image format. Allowed: PNG, JPG, JPEG, WEBP.")

    ext = original.rsplit(".", 1)[1].lower()
    try:
        file_storage.stream.seek(0)
        from PIL import Image as PILImage
        with PILImage.open(file_storage.stream) as probe:
            probe.verify()
        file_storage.stream.seek(0)
    except Exception as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc

    os.makedirs(upload_folder, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    dest_path = os.path.join(upload_folder, unique_name)
    file_storage.save(dest_path)
    return f"uploads/products/{unique_name}"
