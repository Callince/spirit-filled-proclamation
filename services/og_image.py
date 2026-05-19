"""Auto-generated Open Graph share images (1200×630 PNG) for saints + prayers.

Each generated image is cached on disk under static/uploads/og/<sha>.png so we
only run the renderer once per unique payload. Social platforms (WhatsApp,
Facebook, X, Telegram, iMessage) crawl <meta property="og:image"> and display
the generated card.

Branding:
  - Background: brand-ivory with a thin gold border
  - Saint portrait (if available) clipped to a circle on the left
  - Saint name in display-font on the right
  - Date + ministry name at the bottom
  - Logo + cross/dove glyph top-right
"""
from __future__ import annotations

import hashlib
import os
import textwrap
from io import BytesIO
from pathlib import Path
from typing import Optional

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from flask import current_app


# --- brand tokens (mirror Vestments palette) ---
BRAND_PURPLE = (90, 42, 130)         # #5A2A82
BRAND_PURPLE_DEEP = (63, 27, 92)     # #3F1B5C
BRAND_GOLD = (184, 134, 43)          # #B8862B
BRAND_GOLD_SOFT = (242, 230, 200)    # #F2E6C8
BRAND_IVORY = (245, 239, 224)        # #F5EFE0
BRAND_CREAM = (251, 247, 238)        # #FBF7EE
BRAND_CHARCOAL = (31, 27, 46)        # #1F1B2E
BRAND_STONE = (107, 99, 115)         # #6B6373

CANVAS_W, CANVAS_H = 1200, 630
USER_AGENT = "SpiritFilledProclamation-OG/1.0"


def _og_dir() -> Path:
    static_root = Path(current_app.root_path) / "static"
    d = static_root / "uploads" / "og"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _try_font(weight: str, size: int) -> ImageFont.ImageFont:
    """Find an installed serif/sans font; fall back to PIL default."""
    candidates_serif = [
        "C:/Windows/Fonts/georgia.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
        "C:/Windows/Fonts/times.ttf",
        "/System/Library/Fonts/Georgia.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    ]
    candidates_sans = [
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    pool = candidates_serif if weight == "display" else candidates_sans
    for p in pool:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _circle_crop(img: Image.Image, size: int) -> Image.Image:
    """Crop the (already-sized) image into a circular mask."""
    img = img.resize((size, size), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _load_remote_or_local(src: str) -> Optional[Image.Image]:
    """Accept either an https URL or a local /static path; return PIL Image."""
    if not src:
        return None
    try:
        if src.startswith(("http://", "https://")):
            r = requests.get(src, timeout=15, headers={"User-Agent": USER_AGENT}, stream=True)
            if r.status_code != 200:
                return None
            return Image.open(BytesIO(r.content)).convert("RGBA")
        # Local /static/... path
        if src.startswith("/static/"):
            rel = src[len("/static/"):]
            full = Path(current_app.root_path) / "static" / rel
            if full.exists():
                return Image.open(full).convert("RGBA")
    except Exception:
        current_app.logger.warning("OG image source load failed: %s", src, exc_info=True)
    return None


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    """Greedy word-wrap honoring the canvas pixel width."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = (current + " " + word).strip()
        w = draw.textlength(candidate, font=font)
        if w <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    # If we ran out of lines, ellipsize the last one
    if len(lines) == max_lines and len(" ".join(words)) > sum(len(l) for l in lines):
        last = lines[-1]
        while draw.textlength(last + "…", font=font) > max_width and " " in last:
            last = last.rsplit(" ", 1)[0]
        lines[-1] = last + "…"
    return lines


def render_saint_card(
    name: str,
    date_label: str,
    type_label: str = "",
    portrait_src: str = "",
    logo_src: str = "",
    ministry_name: str = "Spirit-Filled Proclamation",
) -> Image.Image:
    """Render a 1200×630 saint card."""
    canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), BRAND_IVORY)
    draw = ImageDraw.Draw(canvas)

    # Soft gold-tinted gradient overlay (top → bottom) for depth
    for y in range(CANVAS_H):
        ratio = y / CANVAS_H
        r = int(BRAND_IVORY[0] * (1 - ratio * 0.04) + BRAND_GOLD_SOFT[0] * ratio * 0.04)
        g = int(BRAND_IVORY[1] * (1 - ratio * 0.04) + BRAND_GOLD_SOFT[1] * ratio * 0.04)
        b = int(BRAND_IVORY[2] * (1 - ratio * 0.04) + BRAND_GOLD_SOFT[2] * ratio * 0.04)
        draw.line([(0, y), (CANVAS_W, y)], fill=(r, g, b))

    # Outer gold border
    draw.rectangle([(0, 0), (CANVAS_W - 1, CANVAS_H - 1)], outline=BRAND_GOLD, width=4)
    # Inner thin border (luxe Catholic card feel)
    draw.rectangle([(20, 20), (CANVAS_W - 21, CANVAS_H - 21)], outline=BRAND_GOLD, width=1)

    # === Portrait (left, ~440px circle) ===
    PORTRAIT_SIZE = 440
    portrait_x = 80
    portrait_y = (CANVAS_H - PORTRAIT_SIZE) // 2

    portrait_img = _load_remote_or_local(portrait_src)
    if portrait_img:
        # Resize to cover before circle-cropping (avoids distortion)
        src_w, src_h = portrait_img.size
        scale = max(PORTRAIT_SIZE / src_w, PORTRAIT_SIZE / src_h)
        portrait_img = portrait_img.resize((int(src_w * scale), int(src_h * scale)), Image.LANCZOS)
        # Center-crop to square
        left = (portrait_img.width - PORTRAIT_SIZE) // 2
        top = (portrait_img.height - PORTRAIT_SIZE) // 2
        portrait_img = portrait_img.crop((left, top, left + PORTRAIT_SIZE, top + PORTRAIT_SIZE))
        circle = _circle_crop(portrait_img, PORTRAIT_SIZE)
        # Soft drop shadow
        shadow = Image.new("RGBA", (PORTRAIT_SIZE + 30, PORTRAIT_SIZE + 30), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.ellipse((15, 18, PORTRAIT_SIZE + 15, PORTRAIT_SIZE + 18), fill=(31, 27, 46, 70))
        shadow = shadow.filter(ImageFilter.GaussianBlur(8))
        canvas.paste(shadow, (portrait_x - 15, portrait_y - 12), shadow)
        canvas.paste(circle, (portrait_x, portrait_y), circle)
        # Gold ring around portrait
        draw.ellipse(
            (portrait_x - 6, portrait_y - 6, portrait_x + PORTRAIT_SIZE + 6, portrait_y + PORTRAIT_SIZE + 6),
            outline=BRAND_GOLD, width=4,
        )
    else:
        # Placeholder cross glyph in a soft circle
        draw.ellipse(
            (portrait_x, portrait_y, portrait_x + PORTRAIT_SIZE, portrait_y + PORTRAIT_SIZE),
            fill=BRAND_GOLD_SOFT, outline=BRAND_GOLD, width=4,
        )
        cx = portrait_x + PORTRAIT_SIZE // 2
        cy = portrait_y + PORTRAIT_SIZE // 2
        # Simple cross
        draw.rectangle((cx - 14, cy - 110, cx + 14, cy + 110), fill=BRAND_PURPLE)
        draw.rectangle((cx - 70, cy - 30, cx + 70, cy - 2), fill=BRAND_PURPLE)

    # === Text column (right) ===
    text_x = portrait_x + PORTRAIT_SIZE + 60
    text_max_w = CANVAS_W - text_x - 80

    # Eyebrow: "TODAY'S SAINT" + date
    eyebrow_font = _try_font("sans", 22)
    eyebrow = ("TODAY'S SAINT" if type_label.upper() in ("MEMORIAL", "OPT_MEMORIAL", "")
               else type_label.replace("_", " ").upper())
    draw.text((text_x, 100), eyebrow, fill=BRAND_GOLD, font=eyebrow_font)
    if date_label:
        date_font = _try_font("sans", 20)
        date_w = draw.textlength(eyebrow, font=eyebrow_font)
        draw.text((text_x + date_w + 16, 104), "· " + date_label,
                  fill=BRAND_STONE, font=date_font)

    # Decorative gold underline below eyebrow
    draw.line([(text_x, 140), (text_x + 60, 140)], fill=BRAND_GOLD, width=3)

    # Main: saint name (display serif, multi-line, auto-shrink)
    name_size = 64
    while name_size >= 38:
        title_font = _try_font("display", name_size)
        lines = _wrap_text(draw, name, title_font, text_max_w, 3)
        # Total height
        line_h = int(name_size * 1.1)
        total_h = line_h * len(lines)
        if total_h <= 320:
            break
        name_size -= 4

    title_font = _try_font("display", name_size)
    lines = _wrap_text(draw, name, title_font, text_max_w, 3)
    title_y = 170
    for line in lines:
        draw.text((text_x, title_y), line, fill=BRAND_PURPLE, font=title_font)
        title_y += int(name_size * 1.1)

    # Ministry name + URL at the bottom
    foot_font = _try_font("sans", 22)
    foot_text_font = _try_font("display", 26)
    draw.line([(text_x, CANVAS_H - 110), (text_x + 50, CANVAS_H - 110)], fill=BRAND_GOLD, width=3)
    draw.text((text_x, CANVAS_H - 98), ministry_name, fill=BRAND_PURPLE, font=foot_text_font)
    draw.text((text_x, CANVAS_H - 62), "spiritfilledproclamation.com",
              fill=BRAND_STONE, font=foot_font)

    # Optional small logo top-right
    if logo_src:
        logo = _load_remote_or_local(logo_src)
        if logo:
            logo = logo.resize((86, 86), Image.LANCZOS).convert("RGBA")
            mask = Image.new("L", (86, 86), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, 86, 86), fill=255)
            canvas.paste(logo, (CANVAS_W - 86 - 60, 60), mask)
            draw.ellipse((CANVAS_W - 86 - 60 - 2, 58, CANVAS_W - 60 + 2, 60 + 86 + 2),
                         outline=BRAND_GOLD, width=2)

    return canvas


def card_path_for(cache_key: str) -> Path:
    """Return the local disk path where a card for the given key would be."""
    sha = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:16]
    return _og_dir() / f"{sha}.png"


def get_or_build_saint_card(
    *,
    cache_key: str,
    name: str,
    date_label: str,
    type_label: str = "",
    portrait_src: str = "",
    logo_src: str = "",
    ministry_name: str = "Spirit-Filled Proclamation",
) -> str:
    """Build the image if missing on disk, return the public /static path."""
    dest = card_path_for(cache_key)
    if not dest.exists():
        try:
            canvas = render_saint_card(
                name=name,
                date_label=date_label,
                type_label=type_label,
                portrait_src=portrait_src,
                logo_src=logo_src,
                ministry_name=ministry_name,
            )
            canvas.save(dest, "PNG", optimize=True)
        except Exception:
            current_app.logger.warning("OG card render failed", exc_info=True)
            return ""
    return f"/static/uploads/og/{dest.name}"
