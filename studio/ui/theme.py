"""QSS loader: inject absolute icon directory so double-click launches keep styles intact."""
from __future__ import annotations

from pathlib import Path

UI_DIR = Path(__file__).resolve().parent
ICON_DIR = UI_DIR.parent / 'resources' / 'icons'
STYLE_FILE = UI_DIR / 'style.qss'


def load_style() -> str:
    if not STYLE_FILE.exists():
        return ''
    text = STYLE_FILE.read_text(encoding='utf-8')
    return text.replace('@ICON_DIR@', str(ICON_DIR).replace('\\', '/'))
