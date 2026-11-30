"""Three-column main window for AliceUID_PIC Studio."""
from __future__ import annotations

import webbrowser
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QSpinBox,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from core.repo_service import BG_CATEGORIES, CATEGORY_LABELS, RepoError, RepoService, SP_CATEGORIES
from core.thumbs import human_size, image_info, thumb_file
from ui.dialogs import AddBgDialog, AddSpDialog, BatchUrlDialog

NAV_SPEC: list[tuple[str, str, bool]] = [
    ('all', '全部资源', False),
    ('missing_url', '未填图床', False),
    ('_hdr_sp', 'SP 差分立绘', True),
    ('sp_full', 'SP 大立绘 (full)', False),
    ('sp_portrait', 'SP 小立绘 (portraits)', False),
    ('_hdr_bg', '壁纸与字体', True),
    ('landscape_day', '横版亮色', False),
    ('landscape_night', '横版暗色', False),
    ('portrait_day', '竖版亮色', False),
    ('portrait_night', '竖版暗色', False),
    ('login_day', '登录亮色', False),
    ('login_night', '登录暗色', False),
    ('font', '卡片字体', False),
    ('_hdr_roster', '妮姬名录', True),
    ('roster', '全妮姬查表 (SP)', False),
]


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.service = RepoService()
        self.current_nav = 'all'
        self.current_repo_path: str | None = None
        self.setWindowTitle('AliceUID_PIC Studio · 图库与 SP 立绘管理器')
        self.resize(1220, 760)
        self.setAcceptDrops(True)

        central = QWidget()
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        root_lay.addWidget(self._build_toolbar())

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_center())
        splitter.addWidget(self._build_detail())
        splitter.setSizes([210, 560, 440])
        root_lay.addWidget(splitter, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self._refresh_all()

    # ---------- UI builders ----------
    def _build_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName('toolbar')
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        title = QLabel('AliceUID_PIC Studio')
        title.setObjectName('brandTitle')
        lay.addWidget(title)
        lay.addSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText('搜索文件名 / 妮姬名称 / resource_id...')
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._populate_center)
        lay.addWidget(self.search_edit, 1)

        btn_sp = QPushButton('+ SP 立绘')
        btn_sp.setObjectName('primary')
        btn_sp.clicked.connect(self._open_add_sp)
        btn_bg = QPushButton('+ 壁纸/字体')
        btn_bg.clicked.connect(self._open_add_bg)
        btn_urls = QPushButton('批量图床')
        btn_urls.clicked.connect(self._open_batch_urls)
        btn_sync = QPushButton('同步名录')
        btn_sync.clicked.connect(self._sync_roster)
        btn_rebuild = QPushButton('重扫清单')
        btn_rebuild.clicked.connect(self._rebuild_manifest)
        for b in (btn_sp, btn_bg, btn_urls, btn_sync, btn_rebuild):
            lay.addWidget(b)
        return bar

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName('sidebar')
        lay = QVBoxLayout(side)
        lay.setContentsMargins(6, 8, 6, 8)
        self.nav_list = QListWidget()
        self.nav_list.setObjectName('navList')
        self.nav_list.currentItemChanged.connect(self._on_nav_changed)
        lay.addWidget(self.nav_list)
        return side

    def _build_center(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName('centerPanel')
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        self.center_title = QLabel('全部资源')
        self.center_title.setObjectName('panelTitle')
        self.center_hint = QLabel('提示：可直接将 PNG/WebP/JPG/TTF 文件拖入窗口导入')
        self.center_hint.setObjectName('muted')
        hdr.addWidget(self.center_title)
        hdr.addStretch()
        hdr.addWidget(self.center_hint)
        lay.addLayout(hdr)

        self.asset_list = QListWidget()
        self.asset_list.setObjectName('assetList')
        self.asset_list.setIconSize(QSize(56, 56))
        self.asset_list.currentItemChanged.connect(self._on_item_selected)
        self.asset_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        lay.addWidget(self.asset_list, 1)
        return panel

    def _build_detail(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName('detailPanel')
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self.detail_preview = QLabel('请从左侧选择一项素材')
        self.detail_preview.setObjectName('previewBox')
        self.detail_preview.setAlignment(Qt.AlignCenter)
        self.detail_preview.setMinimumHeight(250)
        lay.addWidget(self.detail_preview)

        self.detail_info = QLabel('')
        self.detail_info.setObjectName('infoText')
        self.detail_info.setWordWrap(True)
        lay.addWidget(self.detail_info)

        # URL editor group
        self.url_group = QGroupBox('图床外链 (HTTPS)')
        u_lay = QVBoxLayout(self.url_group)
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText('https://你的图床域名/xxx.png（留空则走镜像）')
        u_lay.addWidget(self.url_edit)
        u_btns = QHBoxLayout()
        btn_test_url = QPushButton('浏览器打开')
        btn_test_url.clicked.connect(self._open_url_browser)
        btn_save_url = QPushButton('保存链接')
        btn_save_url.setObjectName('primary')
        btn_save_url.clicked.connect(self._save_current_url)
        u_btns.addWidget(btn_test_url)
        u_btns.addStretch()
        u_btns.addWidget(btn_save_url)
        u_lay.addLayout(u_btns)
        lay.addWidget(self.url_group)

        # SP framing group
        self.framing_group = QGroupBox('SP 大立绘构图微调')
        f_lay = QFormLayout(self.framing_group)
        fr_row = QHBoxLayout()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.5, 2.0)
        self.scale_spin.setSingleStep(0.05)
        self.ox_spin = QSpinBox()
        self.ox_spin.setRange(-500, 500)
        self.oy_spin = QSpinBox()
        self.oy_spin.setRange(-500, 500)
        btn_save_fr = QPushButton('应用微调')
        btn_save_fr.clicked.connect(self._save_current_framing)
        fr_row.addWidget(QLabel('缩放'))
        fr_row.addWidget(self.scale_spin)
        fr_row.addWidget(QLabel('X'))
        fr_row.addWidget(self.ox_spin)
        fr_row.addWidget(QLabel('Y'))
        fr_row.addWidget(self.oy_spin)
        fr_row.addWidget(btn_save_fr)
        f_lay.addRow(fr_row)
        lay.addWidget(self.framing_group)

        # Roster quick-action group
        self.roster_group = QGroupBox('为该妮姬配置 SP 立绘')
        r_lay = QHBoxLayout(self.roster_group)
        btn_add_full = QPushButton('上传 SP 大立绘 (full)')
        btn_add_full.setObjectName('primary')
        btn_add_full.clicked.connect(lambda: self._add_sp_for_selected_roster('full'))
        btn_add_port = QPushButton('上传 SP 小立绘 (portraits)')
        btn_add_port.clicked.connect(lambda: self._add_sp_for_selected_roster('portraits'))
        r_lay.addWidget(btn_add_full)
        r_lay.addWidget(btn_add_port)
        lay.addWidget(self.roster_group)

        lay.addStretch()

        # Bottom file actions
        self.actions_widget = QWidget()
        act_lay = QHBoxLayout(self.actions_widget)
        act_lay.setContentsMargins(0, 0, 0, 0)
        btn_reveal = QPushButton('定位文件')
        btn_reveal.clicked.connect(self._reveal_current)
        btn_replace = QPushButton('替换文件')
        btn_replace.clicked.connect(self._replace_current)
        btn_remove = QPushButton('移出仓库')
        btn_remove.setObjectName('danger')
        btn_remove.clicked.connect(self._remove_current)
        act_lay.addWidget(btn_reveal)
        act_lay.addWidget(btn_replace)
        act_lay.addStretch()
        act_lay.addWidget(btn_remove)
        lay.addWidget(self.actions_widget)

        self._clear_detail()
        return panel

    # ---------- Drag & drop ----------
    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        files = [u.toLocalFile() for u in ev.mimeData().urls() if Path(u.toLocalFile()).is_file()]
        if not files:
            return
        if self.current_nav in SP_CATEGORIES or (len(files) == 1 and Path(files[0]).suffix.lower() in ('.png', '.webp') and self.current_nav == 'roster'):
            kind = 'portraits' if self.current_nav == 'sp_portrait' else 'full'
            rid = self._selected_roster_rid()
            dlg = AddSpDialog(self.service, self, initial_rid=rid, initial_kind=kind, initial_file=files[0])
            if dlg.exec():
                self._refresh_all(select_path=getattr(dlg, 'added_path', None))
            return
        init_cat = self.current_nav if self.current_nav in BG_CATEGORIES else 'landscape_day'
        dlg = AddBgDialog(self.service, self, initial_cat=init_cat, initial_files=files)
        if dlg.exec():
            paths = getattr(dlg, 'imported_paths', [])
            self._refresh_all(select_path=paths[0] if paths else None)

    # ---------- Refresh & selection ----------
    def _refresh_all(self, *, select_path: str | None = None) -> None:
        self.service.reload()
        assets = self.service.assets()
        counts: dict[str, int] = {
            'all': len(assets),
            'missing_url': sum(1 for a in assets if not str(a.get('imagehost_url') or '').strip()),
            'roster': len(self.service.roster),
        }
        for a in assets:
            cat = str(a.get('category') or 'other')
            counts[cat] = counts.get(cat, 0) + 1

        self.nav_list.blockSignals(True)
        self.nav_list.clear()
        restore_row = 0
        for key, label, is_header in NAV_SPEC:
            text = label if is_header else f'{label}  ({counts.get(key, 0)})'
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            if is_header:
                it.setFlags(Qt.NoItemFlags)
            elif key == self.current_nav:
                restore_row = self.nav_list.count()
            self.nav_list.addItem(it)
        self.nav_list.setCurrentRow(restore_row)
        self.nav_list.blockSignals(False)

        self._populate_center(select_path=select_path)
        st = self.service.stats()
        self.status_bar.showMessage(
            f"仓库共 {st['total']} 项素材（SP 立绘 {st['sp']} 项 · 已配置图床 {st['with_url']}/{st['total']}）"
            f" · 名录 {st['roster']} 名 · pic_manifest.json"
        )

    def _on_nav_changed(self, cur, _prev) -> None:
        if cur is None:
            return
        self.current_nav = str(cur.data(Qt.UserRole))
        self.center_title.setText(cur.text().split('  (')[0])
        self._populate_center()

    def _populate_center(self, *_args, select_path: str | None = None) -> None:
        q = self.search_edit.text().strip().lower()
        self.asset_list.blockSignals(True)
        self.asset_list.clear()

        if self.current_nav == 'roster':
            rows = self.service.roster_search(q, limit=250)
            for r in rows:
                rid = int(r['resource_id'])
                sp = self.service.sp_status(rid)
                badge = f"full:{'✅' if 'full' in sp else '—'}  port:{'✅' if 'portraits' in sp else '—'}"
                it = QListWidgetItem(f"[{rid}] {r.get('name_cn', '')} ({r.get('name_tw', '')}) · {r.get('corporation', '')}\n{r.get('file_stem')}   |   {badge}")
                it.setData(Qt.UserRole, ('roster', rid))
                self.asset_list.addItem(it)
            self.asset_list.blockSignals(False)
            if self.asset_list.count() > 0:
                self.asset_list.setCurrentRow(0)
            else:
                self._clear_detail()
            return

        target_row = 0
        for a in self.service.assets():
            cat = str(a.get('category') or 'other')
            if self.current_nav == 'missing_url' and str(a.get('imagehost_url') or '').strip():
                continue
            if self.current_nav not in ('all', 'missing_url') and cat != self.current_nav:
                continue
            rp = str(a.get('repo_path') or '')
            cname = str(a.get('character_name') or '')
            rid_str = str(a.get('resource_id') or '')
            if q and q not in f'{rp}|{cname}|{rid_str}|{a.get("id", "")}'.lower():
                continue

            cat_label = CATEGORY_LABELS.get(cat, cat)
            name = Path(rp).name
            title_line = f'{name}  —  {cname}' if cname else name
            url_tag = '✅ 已填图床' if str(a.get('imagehost_url') or '').strip() else '未填图床'
            sub_line = f'{cat_label} · {human_size(int(a.get("size") or 0))} · {url_tag}'
            it = QListWidgetItem(f'{title_line}\n{sub_line}')
            it.setData(Qt.UserRole, ('asset', rp))
            tf = thumb_file(self.service.root / rp, 56)
            if tf:
                it.setIcon(QIcon(str(tf)))
            if select_path and rp == select_path:
                target_row = self.asset_list.count()
            self.asset_list.addItem(it)

        self.asset_list.blockSignals(False)
        if self.asset_list.count() > 0:
            self.asset_list.setCurrentRow(target_row)
        else:
            self._clear_detail()

    def _clear_detail(self) -> None:
        self.current_repo_path = None
        self.detail_preview.setPixmap(QPixmap())
        self.detail_preview.setText('请从左侧选择一项素材')
        self.detail_info.setText('')
        self.url_group.setVisible(False)
        self.framing_group.setVisible(False)
        self.roster_group.setVisible(False)
        self.actions_widget.setVisible(False)

    def _on_item_selected(self, cur, _prev) -> None:
        if cur is None:
            self._clear_detail()
            return
        kind, payload = cur.data(Qt.UserRole)
        if kind == 'roster':
            self._show_roster_detail(int(payload))
        else:
            self._show_asset_detail(str(payload))

    def _on_item_double_clicked(self, item) -> None:
        kind, _ = item.data(Qt.UserRole)
        if kind == 'roster':
            self._add_sp_for_selected_roster('full')

    def _show_asset_detail(self, repo_path: str) -> None:
        entry = self.service.find(repo_path)
        if entry is None:
            self._clear_detail()
            return
        self.current_repo_path = repo_path
        path = self.service.root / repo_path
        tf = thumb_file(path, 380)
        if tf:
            pix = QPixmap(str(tf)).scaled(390, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.detail_preview.setPixmap(pix)
        else:
            self.detail_preview.setPixmap(QPixmap())
            self.detail_preview.setText('无法预览')

        cat = str(entry.get('category') or 'other')
        lines = [
            f'<b>{Path(repo_path).name}</b>（{CATEGORY_LABELS.get(cat, cat)}）',
            f'路径：{repo_path}',
            f'规格：{image_info(path)} · {human_size(int(entry.get("size") or 0))}',
        ]
        if entry.get('character_name'):
            lines.append(f"妮姬：{entry['character_name']}（rid={entry.get('resource_id')}, skin={entry.get('skin_index', 0):02d}）")
        lines.append(f"SHA256：{str(entry.get('sha256') or '')[:16]}...")
        self.detail_info.setText('<br>'.join(lines))

        self.url_group.setVisible(True)
        self.url_edit.setText(str(entry.get('imagehost_url') or ''))
        self.roster_group.setVisible(False)
        self.actions_widget.setVisible(True)

        is_sp_full = (cat == 'sp_full')
        self.framing_group.setVisible(is_sp_full)
        if is_sp_full:
            fr = entry.get('framing') if isinstance(entry.get('framing'), dict) else {}
            self.scale_spin.setValue(float(fr.get('scale', 1.0)))
            self.ox_spin.setValue(int(fr.get('offset_x', 0)))
            self.oy_spin.setValue(int(fr.get('offset_y', 0)))

    def _show_roster_detail(self, rid: int) -> None:
        row = self.service.roster_entry(rid)
        if row is None:
            self._clear_detail()
            return
        self.current_repo_path = None
        sp = self.service.sp_status(rid)
        show_path = sp.get('full') or sp.get('portraits')
        if show_path:
            tf = thumb_file(self.service.root / show_path, 380)
            if tf:
                self.detail_preview.setPixmap(QPixmap(str(tf)).scaled(390, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.detail_preview.setPixmap(QPixmap())
            self.detail_preview.setText('该妮姬暂未配置 SP 差分立绘\n（默认使用官方原版资源）')

        lines = [
            f"<b>{row.get('name_cn', '')}</b>（{row.get('name_tw', '')}）",
            f"resource_id：{rid} · name_code：{row.get('name_code')} · 企业：{row.get('corporation', '')}",
            f"标准文件名：<b>{row.get('file_stem')}</b>",
            f"SP 大立绘：{'✅ ' + sp['full'] if 'full' in sp else '未配置（使用官方）'}",
            f"SP 小立绘：{'✅ ' + sp['portraits'] if 'portraits' in sp else '未配置（使用官方）'}",
        ]
        self.detail_info.setText('<br>'.join(lines))
        self.url_group.setVisible(False)
        self.framing_group.setVisible(False)
        self.actions_widget.setVisible(False)
        self.roster_group.setVisible(True)

    # ---------- Actions ----------
    def _selected_roster_rid(self) -> int | None:
        cur = self.asset_list.currentItem()
        if cur is None:
            return None
        kind, payload = cur.data(Qt.UserRole)
        return int(payload) if kind == 'roster' else None

    def _open_add_sp(self) -> None:
        kind = 'portraits' if self.current_nav == 'sp_portrait' else 'full'
        dlg = AddSpDialog(self.service, self, initial_rid=self._selected_roster_rid(), initial_kind=kind)
        if dlg.exec():
            self._refresh_all(select_path=getattr(dlg, 'added_path', None))

    def _add_sp_for_selected_roster(self, kind: str) -> None:
        dlg = AddSpDialog(self.service, self, initial_rid=self._selected_roster_rid(), initial_kind=kind)
        if dlg.exec():
            self._refresh_all(select_path=getattr(dlg, 'added_path', None))

    def _open_add_bg(self) -> None:
        init_cat = self.current_nav if self.current_nav in BG_CATEGORIES else 'landscape_day'
        dlg = AddBgDialog(self.service, self, initial_cat=init_cat)
        if dlg.exec():
            paths = getattr(dlg, 'imported_paths', [])
            self._refresh_all(select_path=paths[0] if paths else None)

    def _open_batch_urls(self) -> None:
        dlg = BatchUrlDialog(self.service, self)
        if dlg.exec():
            self._refresh_all(select_path=self.current_repo_path)

    def _sync_roster(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self,
            '选择 AliceUID 插件的 nikke_list_zh-TW_v2.json',
            str(self.service.root.parent.parent),
            'JSON (*.json)',
        )
        if not fp:
            return
        try:
            self.service.sync_roster(fp)
            self._refresh_all(select_path=self.current_repo_path)
            QMessageBox.information(self, '同步完成', f'已同步 {len(self.service.roster)} 名妮姬并更新清单。')
        except RepoError as exc:
            QMessageBox.warning(self, '同步失败', str(exc))

    def _rebuild_manifest(self) -> None:
        manifest = self.service.rebuild()
        self._refresh_all(select_path=self.current_repo_path)
        QMessageBox.information(self, '重扫完成', f"已更新 pic_manifest.json，共 {len(manifest.get('assets') or [])} 项素材。")

    def _save_current_url(self) -> None:
        if not self.current_repo_path:
            return
        try:
            self.service.set_url(self.current_repo_path, self.url_edit.text().strip())
            self._refresh_all(select_path=self.current_repo_path)
            self.status_bar.showMessage(f'已保存图床外链：{self.current_repo_path}', 4000)
        except RepoError as exc:
            QMessageBox.warning(self, '保存失败', str(exc))

    def _open_url_browser(self) -> None:
        url = self.url_edit.text().strip()
        if url.startswith('https://'):
            webbrowser.open(url)
        else:
            QMessageBox.information(self, '提示', '请先填写有效的 https:// 图床外链。')

    def _save_current_framing(self) -> None:
        if not self.current_repo_path:
            return
        try:
            self.service.set_framing(
                self.current_repo_path,
                self.scale_spin.value(),
                self.ox_spin.value(),
                self.oy_spin.value(),
            )
            self.status_bar.showMessage('已保存 SP 大立绘构图微调参数', 4000)
        except RepoError as exc:
            QMessageBox.warning(self, '保存失败', str(exc))

    def _reveal_current(self) -> None:
        if self.current_repo_path:
            self.service.reveal(self.service.root / self.current_repo_path)

    def _replace_current(self) -> None:
        if not self.current_repo_path:
            return
        fp, _ = QFileDialog.getOpenFileName(self, '选择替换文件', '')
        if not fp:
            return
        try:
            new_rp = self.service.replace(self.current_repo_path, fp)
            self._refresh_all(select_path=new_rp)
        except RepoError as exc:
            QMessageBox.warning(self, '替换失败', str(exc))

    def _remove_current(self) -> None:
        if not self.current_repo_path:
            return
        ans = QMessageBox.question(
            self,
            '确认移出仓库',
            f'确定将 {self.current_repo_path} 移出仓库并更新 pic_manifest.json 吗？\n（原文件会暂存到 studio/data/removed/ 备份）',
        )
        if ans != QMessageBox.Yes:
            return
        try:
            self.service.remove(self.current_repo_path)
            self._refresh_all()
        except RepoError as exc:
            QMessageBox.warning(self, '移除失败', str(exc))
