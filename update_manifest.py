"""Auto-generate pic_manifest.json for AliceUID_PIC while preserving existing imagehost_url values."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = REPO_ROOT / 'pic_manifest.json'

CAT_MAP = {
    'aliceuid_pic/landscape/day': 'landscape_day',
    'aliceuid_pic/landscape/night': 'landscape_night',
    'aliceuid_pic/portrait/day': 'portrait_day',
    'aliceuid_pic/portrait/night': 'portrait_night',
    'aliceuid_pic/wallpaper/day': 'login_day',
    'aliceuid_pic/wallpaper/night': 'login_night',
    'formts': 'font',
}
ALLOWED_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.ttf', '.otf', '.ttc'}


def main() -> None:
    existing_urls: dict[str, str] = {}
    if MANIFEST_PATH.is_file():
        try:
            old = json.loads(MANIFEST_PATH.read_text('utf-8'))
            for item in old.get('assets') or []:
                rp = str(item.get('repo_path') or '')
                iu = str(item.get('imagehost_url') or '').strip()
                if rp and iu:
                    existing_urls[rp] = iu
        except Exception:
            pass

    assets = []
    for base_name in ('aliceuid_pic', 'formts'):
        base_dir = REPO_ROOT / base_name
        if not base_dir.is_dir():
            continue
        for p in sorted(base_dir.rglob('*')):
            if not p.is_file() or p.suffix.lower() not in ALLOWED_EXTS:
                continue
            rel = p.relative_to(REPO_ROOT).as_posix()
            parent_rel = p.parent.relative_to(REPO_ROOT).as_posix()
            cat = CAT_MAP.get(parent_rel, 'other')
            data = p.read_bytes()
            assets.append({
                'id': f'{cat}_{p.stem}'.lower(),
                'category': cat,
                'repo_path': rel,
                'local_path': rel,
                'imagehost_url': existing_urls.get(rel, ''),
                'sha256': hashlib.sha256(data).hexdigest(),
                'size': len(data),
            })

    manifest = {
        'schema_version': 1,
        'repo': 'dddada123/AliceUID_PIC',
        'branch': 'main',
        'probe_file': 'README.md',
        'assets': assets,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Updated {MANIFEST_PATH.name}: {len(assets)} assets')


if __name__ == '__main__':
    main()
