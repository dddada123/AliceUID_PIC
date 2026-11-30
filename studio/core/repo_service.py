"""GUI-safe service layer over manage_pic_repo (shared with CLI and GitHub Actions)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

STUDIO_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = STUDIO_DIR.parent
DATA_DIR = STUDIO_DIR / 'data'
REMOVED_DIR = DATA_DIR / 'removed'

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import manage_pic_repo as mpr  # noqa: E402

CATEGORY_LABELS: dict[str, str] = {
    'landscape_day': '横版亮色',
    'landscape_night': '横版暗色',
    'portrait_day': '竖版亮色',
    'portrait_night': '竖版暗色',
    'login_day': '登录亮色',
    'login_night': '登录暗色',
    'font': '卡片字体',
    'sp_full': 'SP 大立绘',
    'sp_portrait': 'SP 小立绘',
    'other': '未归类',
}
BG_CATEGORIES: tuple[str, ...] = (
    'landscape_day', 'landscape_night', 'portrait_day', 'portrait_night', 'login_day', 'login_night', 'font',
)
SP_CATEGORIES: tuple[str, ...] = ('sp_full', 'sp_portrait')
SP_KIND_DIR = {'full': 'full', 'portraits': 'portraits'}
SP_EXTS = ('.png', '.webp')


class RepoError(Exception):
    """User-facing repository operation error."""


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SystemExit as exc:
        msg = str(exc)
        raise RepoError(msg if msg not in ('', '0', '1', 'None') else '操作未完成，请检查输入。') from None
    except ValueError as exc:
        raise RepoError(str(exc)) from None


def validate_url(url: str) -> str:
    return _guard(mpr._validate_public_https, url)


class RepoService:
    def __init__(self) -> None:
        self.root = REPO_ROOT
        self._manifest: dict | None = None
        self._roster: list[dict] | None = None

    # ---------- loading ----------
    def reload(self) -> None:
        self._manifest = mpr._load_manifest()
        self._roster = mpr._load_roster_map()

    @property
    def manifest(self) -> dict:
        if self._manifest is None:
            self.reload()
        return self._manifest  # type: ignore[return-value]

    @property
    def roster(self) -> list[dict]:
        if self._roster is None:
            self.reload()
        return self._roster  # type: ignore[return-value]

    def assets(self) -> list[dict]:
        return [a for a in (self.manifest.get('assets') or []) if isinstance(a, dict)]

    def find(self, repo_path: str) -> dict | None:
        for a in self.manifest.get('assets') or []:
            if a.get('repo_path') == repo_path:
                return a
        return None

    def abs_path(self, repo_path: str) -> Path:
        p = (self.root / repo_path).resolve()
        if self.root.resolve() not in p.parents:
            raise RepoError(f'路径越界: {repo_path}')
        return p

    def _write(self, manifest: dict) -> None:
        mpr.MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self._manifest = manifest

    def rebuild(self) -> dict:
        manifest = mpr.rebuild_manifest()
        self._manifest = manifest
        return manifest

    # ---------- metadata ----------
    def set_url(self, repo_path: str, url: str) -> None:
        clean = validate_url(url)
        manifest = self.manifest
        for a in manifest.get('assets') or []:
            if a.get('repo_path') == repo_path:
                a['imagehost_url'] = clean
                self._write(manifest)
                return
        raise RepoError(f'清单中找不到资源: {repo_path}')

    def bulk_set_urls(self, mapping: dict[str, str]) -> int:
        cleaned = {rp: validate_url(u) for rp, u in mapping.items()}
        manifest = self.manifest
        changed = 0
        for a in manifest.get('assets') or []:
            rp = a.get('repo_path')
            if rp in cleaned and str(a.get('imagehost_url') or '') != cleaned[rp]:
                a['imagehost_url'] = cleaned[rp]
                changed += 1
        if changed:
            self._write(manifest)
        return changed

    def set_framing(self, repo_path: str, scale: float, ox: int, oy: int) -> None:
        manifest = self.manifest
        for a in manifest.get('assets') or []:
            if a.get('repo_path') == repo_path:
                if a.get('category') != 'sp_full':
                    raise RepoError('构图微调仅适用于 SP 大立绘。')
                if abs(scale - 1.0) < 1e-6 and ox == 0 and oy == 0:
                    a.pop('framing', None)
                else:
                    a['framing'] = {'scale': round(float(scale), 3), 'offset_x': int(ox), 'offset_y': int(oy)}
                self._write(manifest)
                return
        raise RepoError(f'清单中找不到资源: {repo_path}')

    # ---------- files ----------
    def _stash(self, path: Path) -> Path:
        stamp = time.strftime('%Y%m%d_%H%M%S')
        dest = REMOVED_DIR / stamp / path.resolve().relative_to(self.root.resolve())
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(dest))
        return dest

    def sp_dir(self, kind: str) -> Path:
        return self.root / 'aliceuid_pic' / 'sp' / 'characters' / SP_KIND_DIR[kind]

    def sp_variants(self, rid: int, kind: str, skin: int) -> list[Path]:
        folder = self.sp_dir(kind)
        stem = f'c{int(rid):03d}_{int(skin):02d}'
        return [folder / f'{stem}{ext}' for ext in SP_EXTS if (folder / f'{stem}{ext}').is_file()]

    def sp_target(self, rid: int, kind: str, skin: int, ext: str) -> Path:
        return self.sp_dir(kind) / f'c{int(rid):03d}_{int(skin):02d}{ext.lower()}'

    def add_sp(self, src: str | Path, rid: int, kind: str, skin: int, *, url: str = '', framing: tuple[float, int, int] | None = None) -> str:
        src = Path(src)
        if not src.is_file() or src.suffix.lower() not in SP_EXTS:
            raise RepoError('SP 立绘仅支持 .png 或 .webp 文件。')
        if kind not in SP_KIND_DIR:
            raise RepoError(f'未知立绘类型: {kind}')
        clean_url = validate_url(url) if url else ''
        dst = self.sp_target(rid, kind, skin, src.suffix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        prev_url = ''
        for other in self.sp_variants(rid, kind, skin):
            prev = self.find(other.relative_to(self.root).as_posix())
            prev_url = prev_url or str((prev or {}).get('imagehost_url') or '')
            if other.resolve() != src.resolve():
                self._stash(other)
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        manifest = self.rebuild()
        rel = dst.relative_to(self.root).as_posix()
        for a in manifest['assets']:
            if a['repo_path'] == rel:
                a['imagehost_url'] = clean_url or prev_url
                if framing and kind == 'full':
                    scale, ox, oy = framing
                    if not (abs(scale - 1.0) < 1e-6 and ox == 0 and oy == 0):
                        a['framing'] = {'scale': round(float(scale), 3), 'offset_x': int(ox), 'offset_y': int(oy)}
        self._write(manifest)
        return rel

    def add_bg(self, src: str | Path, cat: str, *, name: str = '', url: str = '') -> str:
        if cat not in BG_CATEGORIES:
            raise RepoError(f'不支持的背景/字体分类: {cat}')
        src = Path(src)
        valid = mpr.FONT_EXTS if cat == 'font' else mpr.IMAGE_EXTS
        if not src.is_file() or src.suffix.lower() not in valid:
            raise RepoError(f'{src.name} 扩展名不受支持（需要 {"/".join(sorted(valid))}）。')
        clean_url = validate_url(url) if url else ''
        file_name = (name.strip() or src.name)
        if Path(file_name).suffix.lower() != src.suffix.lower():
            file_name = f'{Path(file_name).stem}{src.suffix.lower()}'
        dst = self.root / mpr.REV_CAT_MAP[cat] / file_name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        manifest = self.rebuild()
        rel = dst.relative_to(self.root).as_posix()
        if clean_url:
            for a in manifest['assets']:
                if a['repo_path'] == rel:
                    a['imagehost_url'] = clean_url
            self._write(manifest)
        return rel

    def replace(self, repo_path: str, src: str | Path) -> str:
        entry = self.find(repo_path)
        if entry is None:
            raise RepoError(f'清单中找不到资源: {repo_path}')
        src = Path(src)
        cat = str(entry.get('category'))
        valid = SP_EXTS if cat in SP_CATEGORIES else (mpr.FONT_EXTS if cat == 'font' else mpr.IMAGE_EXTS)
        if not src.is_file() or src.suffix.lower() not in valid:
            raise RepoError(f'替换文件扩展名不受支持（需要 {"/".join(sorted(valid))}）。')
        old = self.abs_path(repo_path)
        new = old.with_suffix(src.suffix.lower())
        keep_url = str(entry.get('imagehost_url') or '')
        keep_framing = entry.get('framing')
        keep_name = entry.get('character_name')
        if old.exists():
            self._stash(old)
        shutil.copy2(src, new)
        manifest = self.rebuild()
        rel = new.relative_to(self.root).as_posix()
        for a in manifest['assets']:
            if a['repo_path'] == rel:
                a['imagehost_url'] = keep_url
                if isinstance(keep_framing, dict):
                    a['framing'] = keep_framing
                if keep_name and not a.get('character_name'):
                    a['character_name'] = keep_name
        self._write(manifest)
        return rel

    def remove(self, repo_path: str) -> Path:
        path = self.abs_path(repo_path)
        if not path.exists():
            raise RepoError(f'文件不存在: {repo_path}')
        dest = self._stash(path)
        self.rebuild()
        return dest

    # ---------- roster & csv ----------
    def sync_roster(self, json_path: str | Path) -> None:
        _guard(mpr.cmd_sync_roster, SimpleNamespace(json_path=str(json_path)))
        self.reload()

    def export_csv(self, path: str | Path) -> None:
        _guard(mpr.cmd_export_urls, SimpleNamespace(csv_path=str(path)))

    def import_csv(self, path: str | Path) -> None:
        _guard(mpr.cmd_import_urls, SimpleNamespace(csv_path=str(path)))
        self.reload()

    def roster_entry(self, rid: int) -> dict | None:
        for r in self.roster:
            if int(r.get('resource_id') or 0) == int(rid):
                return r
        return None

    def roster_search(self, query: str, limit: int = 300) -> list[dict]:
        q = str(query or '').strip().lower()
        if not q:
            return list(self.roster)[:limit]
        out = []
        for r in self.roster:
            hay = f"{r.get('name_cn', '')}|{r.get('name_tw', '')}|{r.get('resource_id')}|{r.get('name_code')}|{r.get('corporation', '')}".lower()
            if q in hay:
                out.append(r)
        return out[:limit]

    def sp_status(self, rid: int) -> dict[str, str]:
        status: dict[str, str] = {}
        for a in self.assets():
            if a.get('category') in SP_CATEGORIES and int(a.get('resource_id', -1)) == int(rid) and int(a.get('skin_index', -1)) == 0:
                status['full' if a['category'] == 'sp_full' else 'portraits'] = a['repo_path']
        return status

    def stats(self) -> dict[str, int]:
        assets = self.assets()
        return {
            'total': len(assets),
            'sp': sum(1 for a in assets if a.get('category') in SP_CATEGORIES),
            'with_url': sum(1 for a in assets if str(a.get('imagehost_url') or '').strip()),
            'roster': len(self.roster),
        }

    def reveal(self, path: Path) -> None:
        if path.exists():
            subprocess.Popen(['explorer', '/select,', str(path)])
        else:
            subprocess.Popen(['explorer', str(path.parent if path.parent.exists() else self.root)])
