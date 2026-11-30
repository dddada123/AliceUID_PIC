"""Unified AliceUID_PIC repository & manifest manager (wallpapers, fonts, SP character art)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = REPO_ROOT / 'pic_manifest.json'
ROSTER_MAP_PATH = REPO_ROOT / 'nikke_roster_map.json'

CAT_MAP: dict[str, str] = {
    'aliceuid_pic/landscape/day': 'landscape_day',
    'aliceuid_pic/landscape/night': 'landscape_night',
    'aliceuid_pic/portrait/day': 'portrait_day',
    'aliceuid_pic/portrait/night': 'portrait_night',
    'aliceuid_pic/wallpaper/day': 'login_day',
    'aliceuid_pic/wallpaper/night': 'login_night',
    'formts': 'font',
    'aliceuid_pic/sp/characters/full': 'sp_full',
    'aliceuid_pic/sp/characters/portraits': 'sp_portrait',
}
REV_CAT_MAP: dict[str, str] = {v: k for k, v in CAT_MAP.items()}
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}
FONT_EXTS = {'.ttf', '.otf', '.ttc'}
ALLOWED_EXTS = IMAGE_EXTS | FONT_EXTS
_SP_NAME_RE = re.compile(r'^c(\d{3,5})_(\d{2})$', re.I)


def _load_manifest() -> dict:
    if MANIFEST_PATH.is_file():
        try:
            data = json.loads(MANIFEST_PATH.read_text('utf-8'))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {'schema_version': 1, 'repo': 'dddada123/AliceUID_PIC', 'branch': 'main', 'probe_file': 'README.md', 'assets': []}


def _load_roster_map() -> list[dict]:
    if not ROSTER_MAP_PATH.is_file():
        return []
    try:
        data = json.loads(ROSTER_MAP_PATH.read_text('utf-8'))
        return list(data.get('characters') or []) if isinstance(data, dict) else []
    except Exception:
        return []


def _roster_name_by_rid() -> dict[int, str]:
    out: dict[int, str] = {}
    for row in _load_roster_map():
        try:
            rid = int(row['resource_id'])
            out[rid] = str(row.get('name_cn') or row.get('name_tw') or '')
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _validate_public_https(url: str) -> str:
    raw = str(url or '').strip()
    if not raw:
        return ''
    parsed = urlsplit(raw)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError(f'图床链接必须为无凭据的公网 HTTPS 地址: {raw}')
    return raw


def rebuild_manifest() -> dict:
    """Scan all managed folders, recompute SHA-256, and preserve existing metadata."""
    old = _load_manifest()
    prev_by_path: dict[str, dict] = {}
    for item in old.get('assets') or []:
        rp = str(item.get('repo_path') or '')
        if rp:
            prev_by_path[rp] = item

    roster_names = _roster_name_by_rid()
    assets: list[dict] = []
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
            prev = prev_by_path.get(rel, {})
            data = p.read_bytes()
            entry: dict = {
                'id': f'{cat}_{p.stem}'.lower(),
                'category': cat,
                'repo_path': rel,
                'local_path': rel,
                'imagehost_url': str(prev.get('imagehost_url') or '').strip(),
                'sha256': hashlib.sha256(data).hexdigest(),
                'size': len(data),
            }
            if cat in ('sp_full', 'sp_portrait'):
                m = _SP_NAME_RE.match(p.stem)
                if m:
                    rid = int(m.group(1))
                    skin = int(m.group(2))
                    entry['resource_id'] = rid
                    entry['skin_index'] = skin
                    char_name = str(prev.get('character_name') or '').strip() or roster_names.get(rid, '')
                    if char_name:
                        entry['character_name'] = char_name
                if isinstance(prev.get('framing'), dict):
                    entry['framing'] = prev['framing']
            assets.append(entry)

    manifest = {
        'schema_version': 1,
        'repo': 'dddada123/AliceUID_PIC',
        'branch': 'main',
        'probe_file': 'README.md',
        'assets': assets,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return manifest


def cmd_sync_roster(args) -> None:
    src = Path(args.json_path)
    if not src.is_file():
        raise SystemExit(f'找不到插件角色表: {src}')
    rows = json.loads(src.read_text('utf-8'))
    try:
        from opencc import OpenCC
        t2s = OpenCC('tw2s')
    except Exception:
        t2s = None

    chars = []
    seen_rids: set[int] = set()
    for row in rows:
        if not isinstance(row, dict) or not row.get('resource_id'):
            continue
        rid = int(row['resource_id'])
        if rid in seen_rids:
            continue
        seen_rids.add(rid)
        name_tw = str((row.get('name_localkey') or {}).get('name') or '').strip()
        name_cn = t2s.convert(name_tw) if t2s and name_tw else name_tw
        chars.append({
            'id': row.get('id'),
            'resource_id': rid,
            'name_code': row.get('name_code'),
            'name_tw': name_tw,
            'name_cn': name_cn,
            'corporation': row.get('corporation', ''),
            'rare': row.get('original_rare', ''),
            'file_stem': f'c{rid:03d}_00',
        })
    chars.sort(key=lambda x: x['resource_id'])
    payload = {'count': len(chars), 'characters': chars}
    ROSTER_MAP_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Synced {len(chars)} characters -> {ROSTER_MAP_PATH.name}')
    rebuild_manifest()


def _resolve_char(query: str) -> dict:
    roster = _load_roster_map()
    if not roster:
        raise SystemExit('请先运行 sync-roster 同步全妮姬名单映射表。')
    q = str(query or '').strip()
    if q.isdigit():
        rid = int(q)
        for row in roster:
            if int(row['resource_id']) == rid:
                return row
    ql = q.lower()
    exact = [r for r in roster if ql in (str(r.get('name_cn', '')).lower(), str(r.get('name_tw', '')).lower())]
    if len(exact) == 1:
        return exact[0]
    partial = [r for r in roster if ql in str(r.get('name_cn', '')).lower() or ql in str(r.get('name_tw', '')).lower()]
    if len(partial) == 1:
        return partial[0]
    if not partial:
        raise SystemExit(f'未找到匹配「{query}」的妮姬。')
    print('匹配到多个妮姬，请指定更精确的名称或 resource_id:')
    for r in partial[:12]:
        print(f"  rid={r['resource_id']} | {r['name_cn']} ({r['name_tw']}) -> {r['file_stem']}")
    raise SystemExit(1)


def cmd_search(args) -> None:
    roster = _load_roster_map()
    if not roster:
        raise SystemExit('请先运行 sync-roster 同步全妮姬名单映射表。')
    q = str(args.keyword or '').strip().lower()
    hits = [r for r in roster if q in str(r.get('name_cn', '')).lower() or q in str(r.get('name_tw', '')).lower() or q == str(r.get('resource_id'))]
    if not hits:
        print(f'未找到匹配「{args.keyword}」的妮姬。')
        return
    manifest = _load_manifest()
    sp_paths = {a['repo_path'] for a in manifest.get('assets') or [] if a.get('category') in ('sp_full', 'sp_portrait')}
    for r in hits[:20]:
        stem = r['file_stem']
        has_full = any(f'aliceuid_pic/sp/characters/full/{stem}.{ext}' in sp_paths for ext in ('png', 'webp'))
        has_port = any(f'aliceuid_pic/sp/characters/portraits/{stem}.{ext}' in sp_paths for ext in ('png', 'webp'))
        print(f"rid={r['resource_id']:>4} | code={r.get('name_code')} | {r['name_cn']} ({r['name_tw']}) | {stem} | full={'✅' if has_full else '—'} | portraits={'✅' if has_port else '—'}")


def cmd_list(args) -> None:
    manifest = _load_manifest()
    for a in manifest.get('assets') or []:
        if args.cat and a.get('category') != args.cat:
            continue
        url = str(a.get('imagehost_url') or '').strip()
        if args.missing_url and url:
            continue
        kb = int(a.get('size') or 0) / 1024
        extra = f" [{a['character_name']}]" if a.get('character_name') else ''
        url_flag = f'URL={url}' if url else 'URL=未填'
        print(f"{a.get('category'):<15} | {a.get('id'):<36} | {kb:7.1f} KB | {url_flag}{extra}")


def cmd_add_sp(args) -> None:
    src = Path(args.image_path)
    if not src.is_file() or src.suffix.lower() not in ('.png', '.webp'):
        raise SystemExit('SP 立绘仅支持 .png 或 .webp 文件。')
    row = _resolve_char(args.char)
    rid = int(row['resource_id'])
    skin = int(args.skin)
    sub = 'full' if args.kind == 'full' else 'portraits'
    dst_dir = REPO_ROOT / 'aliceuid_pic' / 'sp' / 'characters' / sub
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / f'c{rid:03d}_{skin:02d}{src.suffix.lower()}'
    shutil.copy2(src, dst)
    manifest = rebuild_manifest()
    rel = dst.relative_to(REPO_ROOT).as_posix()
    for a in manifest['assets']:
        if a['repo_path'] == rel:
            if args.url:
                a['imagehost_url'] = _validate_public_https(args.url)
            if args.scale != 1.0 or args.ox != 0 or args.oy != 0:
                a['framing'] = {'scale': float(args.scale), 'offset_x': int(args.ox), 'offset_y': int(args.oy)}
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Added SP {sub}: {rel} ({row['name_cn']})")


def cmd_add_bg(args) -> None:
    if args.cat not in REV_CAT_MAP or args.cat in ('sp_full', 'sp_portrait'):
        raise SystemExit(f'不支持的背景/字体分类: {args.cat}')
    src = Path(args.file_path)
    if not src.is_file():
        raise SystemExit(f'文件不存在: {src}')
    valid_exts = FONT_EXTS if args.cat == 'font' else IMAGE_EXTS
    if src.suffix.lower() not in valid_exts:
        raise SystemExit(f'不支持的文件扩展名 {src.suffix}（需要 {sorted(valid_exts)}）')
    dst_dir = REPO_ROOT / REV_CAT_MAP[args.cat]
    dst_dir.mkdir(parents=True, exist_ok=True)
    name = args.name or src.name
    dst = dst_dir / name
    shutil.copy2(src, dst)
    manifest = rebuild_manifest()
    if args.url:
        rel = dst.relative_to(REPO_ROOT).as_posix()
        for a in manifest['assets']:
            if a['repo_path'] == rel:
                a['imagehost_url'] = _validate_public_https(args.url)
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Added {args.cat}: {dst.relative_to(REPO_ROOT).as_posix()}')


def cmd_set_url(args) -> None:
    manifest = _load_manifest()
    target = str(args.target or '').strip()
    url = _validate_public_https(args.url)
    matches = [
        a for a in manifest.get('assets') or []
        if target in (a.get('id'), a.get('repo_path'), Path(str(a.get('repo_path', ''))).name, Path(str(a.get('repo_path', ''))).stem)
    ]
    if len(matches) != 1:
        raise SystemExit(f'目标「{target}」匹配到 {len(matches)} 项，请使用更精确的 id 或 repo_path。')
    matches[0]['imagehost_url'] = url
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Updated imagehost_url for {matches[0]['repo_path']} -> {url or '(cleared)'}")


def cmd_export_urls(args) -> None:
    manifest = _load_manifest()
    out = Path(args.csv_path or (REPO_ROOT / 'imagehost_urls.csv'))
    with out.open('w', encoding='utf-8-sig', newline='') as fp:
        writer = csv.writer(fp)
        writer.writerow(['id', 'category', 'repo_path', 'character_name', 'imagehost_url'])
        for a in manifest.get('assets') or []:
            writer.writerow([a.get('id', ''), a.get('category', ''), a.get('repo_path', ''), a.get('character_name', ''), a.get('imagehost_url', '')])
    print(f'Exported {len(manifest.get("assets") or [])} rows -> {out}')


def cmd_import_urls(args) -> None:
    src = Path(args.csv_path)
    if not src.is_file():
        raise SystemExit(f'CSV 文件不存在: {src}')
    manifest = _load_manifest()
    by_path = {a['repo_path']: a for a in manifest.get('assets') or [] if 'repo_path' in a}
    updated = 0
    with src.open('r', encoding='utf-8-sig', newline='') as fp:
        for row in csv.DictReader(fp):
            rp = str(row.get('repo_path') or '').strip()
            if rp in by_path:
                url = _validate_public_https(row.get('imagehost_url') or '')
                if by_path[rp].get('imagehost_url', '') != url:
                    by_path[rp]['imagehost_url'] = url
                    updated += 1
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Imported CSV: updated {updated} imagehost_url entries.')


def cmd_set_framing(args) -> None:
    manifest = _load_manifest()
    target = str(args.target or '').strip()
    matches = [
        a for a in manifest.get('assets') or []
        if a.get('category') == 'sp_full'
        and target in (a.get('id'), a.get('repo_path'), Path(str(a.get('repo_path', ''))).stem)
    ]
    if len(matches) != 1:
        raise SystemExit(f'SP 大立绘「{target}」匹配到 {len(matches)} 项。')
    matches[0]['framing'] = {'scale': float(args.scale), 'offset_x': int(args.ox), 'offset_y': int(args.oy)}
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Updated framing for {matches[0]['repo_path']}: {matches[0]['framing']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description='AliceUID_PIC 一体化图库与 SP 立绘管理工具')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_sync = sub.add_parser('sync-roster', help='从插件 nikke_list_zh-TW_v2.json 同步全妮姬映射')
    p_sync.add_argument('json_path')
    p_sync.set_defaults(func=cmd_sync_roster)

    p_search = sub.add_parser('search', help='按名称或编号查询妮姬与 SP 状态')
    p_search.add_argument('keyword')
    p_search.set_defaults(func=cmd_search)

    p_list = sub.add_parser('list', help='列出全仓资源与图床状态')
    p_list.add_argument('--cat', default='')
    p_list.add_argument('--missing-url', action='store_true')
    p_list.set_defaults(func=cmd_list)

    p_add_sp = sub.add_parser('add-sp', help='添加或更新 SP 角色大小立绘')
    p_add_sp.add_argument('image_path')
    p_add_sp.add_argument('--char', required=True)
    p_add_sp.add_argument('--kind', choices=['full', 'portraits'], default='full')
    p_add_sp.add_argument('--skin', type=int, default=0)
    p_add_sp.add_argument('--url', default='')
    p_add_sp.add_argument('--scale', type=float, default=1.0)
    p_add_sp.add_argument('--ox', type=int, default=0)
    p_add_sp.add_argument('--oy', type=int, default=0)
    p_add_sp.set_defaults(func=cmd_add_sp)

    p_add_bg = sub.add_parser('add-bg', help='添加壁纸或字体')
    p_add_bg.add_argument('file_path')
    p_add_bg.add_argument('--cat', required=True)
    p_add_bg.add_argument('--name', default='')
    p_add_bg.add_argument('--url', default='')
    p_add_bg.set_defaults(func=cmd_add_bg)

    p_url = sub.add_parser('set-url', help='设置单个资源的图床链接')
    p_url.add_argument('target')
    p_url.add_argument('url')
    p_url.set_defaults(func=cmd_set_url)

    p_exp = sub.add_parser('export-urls', help='导出全仓图床链接 CSV')
    p_exp.add_argument('csv_path', nargs='?', default='')
    p_exp.set_defaults(func=cmd_export_urls)

    p_imp = sub.add_parser('import-urls', help='导入全仓图床链接 CSV')
    p_imp.add_argument('csv_path')
    p_imp.set_defaults(func=cmd_import_urls)

    p_fr = sub.add_parser('set-framing', help='设置 SP 大立绘构图微调参数')
    p_fr.add_argument('target')
    p_fr.add_argument('--scale', type=float, default=1.0)
    p_fr.add_argument('--ox', type=int, default=0)
    p_fr.add_argument('--oy', type=int, default=0)
    p_fr.set_defaults(func=cmd_set_framing)

    p_rb = sub.add_parser('rebuild', help='重扫仓库并更新 pic_manifest.json')
    p_rb.set_defaults(func=lambda _a: print(f"Rebuilt {MANIFEST_PATH.name}: {len(rebuild_manifest()['assets'])} assets"))

    if argv is None and len(sys.argv) <= 1:
        _interactive_menu()
        return

    args = parser.parse_args(argv)
    args.func(args)


def _interactive_menu() -> None:
    """Interactive menu when double-clicked or launched with no CLI arguments."""
    from types import SimpleNamespace

    while True:
        print('\n==================================================')
        print('  AliceUID_PIC 一体化图库与 SP 立绘管理工具')
        print('==================================================')
        print('  1. 查询妮姬编号与 SP 立绘状态 (search)')
        print('  2. 添加 / 更新 SP 角色大小立绘 (add-sp)')
        print('  3. 添加 / 更新壁纸或卡片字体 (add-bg)')
        print('  4. 查看全仓资源与图床链接状态 (list)')
        print('  5. 设置单个资源的图床链接 (set-url)')
        print('  6. 导出全仓图床链接 CSV (export-urls)')
        print('  7. 导入全仓图床链接 CSV (import-urls)')
        print('  8. 设置 SP 大立绘构图微调 (set-framing)')
        print('  9. 重扫仓库并更新 pic_manifest.json (rebuild)')
        print('  0. 退出')
        choice = input('\n请输入操作编号 [0-9]: ').strip()
        try:
            if choice == '0':
                return
            if choice == '1':
                kw = input('请输入妮姬名称关键词或 resource_id（如 红莲 / 472）: ').strip()
                cmd_search(SimpleNamespace(keyword=kw))
            elif choice == '2':
                img = input('请拖入或输入 SP 立绘图片路径 (.png/.webp): ').strip().strip('"')
                ch = input('请输入妮姬名称或 resource_id（如 红莲：弑神 / 472）: ').strip()
                kind = (input('立绘类型 [full=大立绘 / portraits=小立绘，默认 full]: ').strip() or 'full')
                skin = int(input('皮肤编号 [默认 0 表示原皮]: ').strip() or '0')
                url = input('图床外链 HTTPS（可留空回车跳过）: ').strip()
                cmd_add_sp(SimpleNamespace(image_path=img, char=ch, kind=kind, skin=skin, url=url, scale=1.0, ox=0, oy=0))
            elif choice == '3':
                print('可选分类:', ', '.join(k for k in REV_CAT_MAP if k not in ('sp_full', 'sp_portrait')))
                fp = input('请拖入或输入壁纸/字体文件路径: ').strip().strip('"')
                cat = input('请输入目标分类: ').strip()
                name = input('保存文件名（留空保持原文件名）: ').strip()
                url = input('图床外链 HTTPS（可留空回车跳过）: ').strip()
                cmd_add_bg(SimpleNamespace(file_path=fp, cat=cat, name=name, url=url))
            elif choice == '4':
                cat = input('筛选分类（直接回车查看全部）: ').strip()
                miss = input('仅显示未填图床链接的素材？[y/N]: ').strip().lower() == 'y'
                cmd_list(SimpleNamespace(cat=cat, missing_url=miss))
            elif choice == '5':
                target = input('请输入资源 id、文件名（如 c472_00.png）或 repo_path: ').strip()
                url = input('请输入新的图床 HTTPS 链接（留空表示清空）: ').strip()
                cmd_set_url(SimpleNamespace(target=target, url=url))
            elif choice == '6':
                csv_p = input('导出路径（直接回车默认仓库内 imagehost_urls.csv）: ').strip().strip('"')
                cmd_export_urls(SimpleNamespace(csv_path=csv_p))
            elif choice == '7':
                csv_p = input('请拖入或输入 CSV 文件路径: ').strip().strip('"')
                cmd_import_urls(SimpleNamespace(csv_path=csv_p))
            elif choice == '8':
                target = input('请输入 SP 大立绘文件名或 id（如 c472_00）: ').strip()
                scale = float(input('缩放比例 [默认 1.0]: ').strip() or '1.0')
                ox = int(input('水平偏移 px [默认 0]: ').strip() or '0')
                oy = int(input('垂直偏移 px [默认 0]: ').strip() or '0')
                cmd_set_framing(SimpleNamespace(target=target, scale=scale, ox=ox, oy=oy))
            elif choice == '9':
                print(f"Rebuilt {MANIFEST_PATH.name}: {len(rebuild_manifest()['assets'])} assets")
            else:
                print('无效编号，请重新输入。')
        except (SystemExit, ValueError) as exc:
            if str(exc) not in ('', '1'):
                print(f'操作提示: {exc}')
        except Exception as exc:
            print(f'执行出错: {type(exc).__name__}: {exc}')


if __name__ == '__main__':
    main()
