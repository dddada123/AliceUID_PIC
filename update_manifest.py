"""Auto-generate pic_manifest.json for AliceUID_PIC (delegates to manage_pic_repo)."""
from __future__ import annotations

from manage_pic_repo import MANIFEST_PATH, rebuild_manifest


def main() -> None:
    manifest = rebuild_manifest()
    print(f'Updated {MANIFEST_PATH.name}: {len(manifest["assets"])} assets')


if __name__ == '__main__':
    main()
