"""Disk-cached thumbnails with checkerboard transparency and font sample previews."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .repo_service import DATA_DIR

THUMB_DIR = DATA_DIR / 'thumbs'
FONT_EXTS = {'.ttf', '.otf', '.ttc'}
_RESAMPLE = Image.Resampling.LANCZOS


def _checker(size: tuple[int, int], cell: int = 10) -> Image.Image:
    w, h = size
    bg = Image.new('RGBA', (w, h), (255, 255, 255, 255))
    draw = ImageDraw.Draw(bg)
    for y in range(0, h, cell):
        start = cell if (y // cell) % 2 else 0
        for x in range(start, w, cell * 2):
            draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=(228, 233, 241, 255))
    return bg


def _font_preview(path: Path, box: int) -> Image.Image:
    w, h = box, max(80, box // 2)
    img = Image.new('RGBA', (w, h), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    data = path.read_bytes()
    lines = [('AliceUID 妮姬', 0.22), ('Aa 0123 胜利女神', 0.15)]
    y = int(h * 0.12)
    for text, ratio in lines:
        try:
            font = ImageFont.truetype(io.BytesIO(data), max(10, int(box * ratio)))
        except Exception:
            font = ImageFont.load_default()
        draw.text((int(w * 0.06), y), text, fill=(15, 46, 77, 255), font=font)
        y += int(box * ratio * 1.45)
    return img


def render_preview(path: Path, box: int) -> Image.Image:
    if path.suffix.lower() in FONT_EXTS:
        return _font_preview(path, box)
    with Image.open(path) as im:
        try:
            im.draft('RGB', (box * 2, box * 2))
        except Exception:
            pass
        img = ImageOps.exif_transpose(im).convert('RGBA')
    img.thumbnail((box, box), _RESAMPLE)
    bg = _checker(img.size)
    bg.alpha_composite(img)
    return bg


def thumb_file(path: Path, box: int) -> Path | None:
    """Return a cached PNG thumbnail path (generated on first use)."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = hashlib.sha1(f'{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{box}'.encode('utf-8')).hexdigest()
    target = THUMB_DIR / f'{key}.png'
    if target.is_file():
        return target
    try:
        img = render_preview(path, box)
    except Exception:
        return None
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    img.save(target, format='PNG')
    return target


def image_info(path: Path) -> str:
    if path.suffix.lower() in FONT_EXTS:
        return '字体文件'
    try:
        with Image.open(path) as im:
            return f'{im.width}×{im.height} · {im.mode}'
    except Exception:
        return '无法读取图片信息'


def human_size(num: int) -> str:
    if num >= 1024 * 1024:
        return f'{num / 1024 / 1024:.2f} MB'
    return f'{num / 1024:.1f} KB'
