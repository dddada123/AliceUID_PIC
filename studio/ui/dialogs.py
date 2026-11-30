"""Dialogs for importing SP character art, wallpapers/fonts, and batch imagehost URLs."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.repo_service import BG_CATEGORIES, CATEGORY_LABELS, RepoError, RepoService
from core.thumbs import image_info, thumb_file


class AddSpDialog(QDialog):
    """Import or update SP full/portrait character art with fuzzy Nikke lookup."""

    def __init__(self, service: RepoService, parent=None, *, initial_rid: int | None = None, initial_kind: str = 'full', initial_file: str = '') -> None:
        super().__init__(parent)
        self.service = service
        self.setWindowTitle('导入 SP 角色差分立绘')
        self.resize(740, 520)
        self.setAcceptDrops(True)

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # Left: image picker + checkerboard preview
        left = QVBoxLayout()
        left.setSpacing(8)
        self.preview_lbl = QLabel('拖入或选择 .png / .webp 透明立绘')
        self.preview_lbl.setObjectName('previewBox')
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setFixedSize(260, 360)
        left.addWidget(self.preview_lbl)

        self.info_lbl = QLabel('未选择文件')
        self.info_lbl.setObjectName('muted')
        self.info_lbl.setWordWrap(True)
        left.addWidget(self.info_lbl)

        file_row = QHBoxLayout()
        self.file_edit = QLineEdit()
        self.file_edit.setPlaceholderText('图片文件路径...')
        self.file_edit.textChanged.connect(self._refresh_preview)
        btn_browse = QPushButton('浏览...')
        btn_browse.clicked.connect(self._browse)
        file_row.addWidget(self.file_edit, 1)
        file_row.addWidget(btn_browse)
        left.addLayout(file_row)
        root.addLayout(left)

        # Right: character search + options
        right = QVBoxLayout()
        right.setSpacing(10)

        lbl_char = QLabel('1. 选择目标妮姬（支持简繁名称 / resource_id）')
        lbl_char.setObjectName('panelTitle')
        right.addWidget(lbl_char)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText('输入关键词筛选，例如：红莲 / 472 / 爱丽丝...')
        self.search_edit.textChanged.connect(self._filter_roster)
        right.addWidget(self.search_edit)

        self.roster_list = QListWidget()
        self.roster_list.setObjectName('pickList')
        self.roster_list.currentItemChanged.connect(self._update_target_hint)
        right.addWidget(self.roster_list, 1)

        form = QFormLayout()
        form.setSpacing(8)

        kind_row = QHBoxLayout()
        self.rb_full = QRadioButton('大立绘 (full)')
        self.rb_port = QRadioButton('小立绘 (portraits)')
        self.kind_group = QButtonGroup(self)
        self.kind_group.addButton(self.rb_full)
        self.kind_group.addButton(self.rb_port)
        if initial_kind == 'portraits':
            self.rb_port.setChecked(True)
        else:
            self.rb_full.setChecked(True)
        self.rb_full.toggled.connect(self._update_target_hint)
        kind_row.addWidget(self.rb_full)
        kind_row.addWidget(self.rb_port)
        kind_row.addStretch()
        form.addRow('立绘类型', kind_row)

        self.skin_spin = QSpinBox()
        self.skin_spin.setRange(0, 99)
        self.skin_spin.setValue(0)
        self.skin_spin.setToolTip('0 = 默认原皮（绝不覆盖玩家已穿戴皮肤）；1+ = 指定皮肤编号')
        self.skin_spin.valueChanged.connect(self._update_target_hint)
        form.addRow('皮肤编号', self.skin_spin)

        self.target_hint = QLabel('—')
        self.target_hint.setObjectName('muted')
        form.addRow('入库路径', self.target_hint)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText('可选：公网 HTTPS 图床外链（留空也可正常走镜像）')
        form.addRow('图床外链', self.url_edit)

        fr_row = QHBoxLayout()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.5, 2.0)
        self.scale_spin.setSingleStep(0.05)
        self.scale_spin.setValue(1.0)
        self.ox_spin = QSpinBox()
        self.ox_spin.setRange(-500, 500)
        self.oy_spin = QSpinBox()
        self.oy_spin.setRange(-500, 500)
        fr_row.addWidget(QLabel('缩放'))
        fr_row.addWidget(self.scale_spin)
        fr_row.addWidget(QLabel('X'))
        fr_row.addWidget(self.ox_spin)
        fr_row.addWidget(QLabel('Y'))
        fr_row.addWidget(self.oy_spin)
        form.addRow('构图微调', fr_row)
        right.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton('取消')
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton('确定入库并更新清单')
        btn_ok.setObjectName('primary')
        btn_ok.clicked.connect(self._submit)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        right.addLayout(btns)
        root.addLayout(right, 1)

        self._filter_roster()
        if initial_rid is not None:
            for i in range(self.roster_list.count()):
                it = self.roster_list.item(i)
                if it.data(Qt.UserRole) == initial_rid:
                    self.roster_list.setCurrentItem(it)
                    break
        if initial_file:
            self.file_edit.setText(initial_file)

    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        urls = ev.mimeData().urls()
        if urls:
            self.file_edit.setText(urls[0].toLocalFile())

    def _browse(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, '选择 SP 立绘图片', '', 'Images (*.png *.webp)')
        if fp:
            self.file_edit.setText(fp)

    def _refresh_preview(self) -> None:
        p = Path(self.file_edit.text().strip())
        if not p.is_file():
            self.preview_lbl.setPixmap(QPixmap())
            self.preview_lbl.setText('拖入或选择 .png / .webp 透明立绘')
            self.info_lbl.setText('未选择文件')
            return
        self.info_lbl.setText(f'{p.name}\n{image_info(p)} · {p.stat().st_size / 1024:.1f} KB')
        tf = thumb_file(p, 240)
        if tf:
            pix = QPixmap(str(tf)).scaled(246, 346, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_lbl.setPixmap(pix)
        self._update_target_hint()

    def _filter_roster(self) -> None:
        q = self.search_edit.text().strip()
        self.roster_list.clear()
        for r in self.service.roster_search(q, limit=120):
            rid = int(r['resource_id'])
            it = QListWidgetItem(f"[{rid}] {r.get('name_cn', '')} ({r.get('name_tw', '')}) · {r.get('corporation', '')}")
            it.setData(Qt.UserRole, rid)
            self.roster_list.addItem(it)
        if self.roster_list.count() > 0 and self.roster_list.currentRow() < 0:
            self.roster_list.setCurrentRow(0)

    def _update_target_hint(self) -> None:
        it = self.roster_list.currentItem()
        if it is None:
            self.target_hint.setText('请先选择妮姬')
            return
        rid = int(it.data(Qt.UserRole))
        kind = 'full' if self.rb_full.isChecked() else 'portraits'
        ext = Path(self.file_edit.text().strip()).suffix.lower()
        if ext not in ('.png', '.webp'):
            ext = '.png'
        self.target_hint.setText(f'aliceuid_pic/sp/characters/{kind}/c{rid:03d}_{self.skin_spin.value():02d}{ext}')

    def _submit(self) -> None:
        it = self.roster_list.currentItem()
        if it is None:
            QMessageBox.warning(self, '提示', '请先选择一名妮姬。')
            return
        rid = int(it.data(Qt.UserRole))
        kind = 'full' if self.rb_full.isChecked() else 'portraits'
        try:
            self.added_path = self.service.add_sp(
                self.file_edit.text().strip(),
                rid,
                kind,
                self.skin_spin.value(),
                url=self.url_edit.text().strip(),
                framing=(self.scale_spin.value(), self.ox_spin.value(), self.oy_spin.value()),
            )
            self.accept()
        except RepoError as exc:
            QMessageBox.warning(self, '导入失败', str(exc))


class AddBgDialog(QDialog):
    """Import one or more wallpapers / fonts into a managed category."""

    def __init__(self, service: RepoService, parent=None, *, initial_cat: str = 'landscape_day', initial_files: list[str] | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.setWindowTitle('导入壁纸或卡片字体')
        self.resize(520, 340)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        form = QFormLayout()
        self.cat_combo = QComboBox()
        for c in BG_CATEGORIES:
            self.cat_combo.addItem(f'{CATEGORY_LABELS[c]} ({c})', c)
        idx = self.cat_combo.findData(initial_cat)
        if idx >= 0:
            self.cat_combo.setCurrentIndex(idx)
        form.addRow('目标分类', self.cat_combo)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText('可选：单文件导入时填入公网 HTTPS 图床外链')
        form.addRow('图床外链', self.url_edit)
        lay.addLayout(form)

        row = QHBoxLayout()
        lbl = QLabel('待导入文件（支持多选）')
        btn_pick = QPushButton('选择文件...')
        btn_pick.clicked.connect(self._pick_files)
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(btn_pick)
        lay.addLayout(row)

        self.file_list = QListWidget()
        self.file_list.setObjectName('pickList')
        lay.addWidget(self.file_list, 1)
        for fp in (initial_files or []):
            self.file_list.addItem(fp)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton('取消')
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton('导入并更新清单')
        b_ok.setObjectName('primary')
        b_ok.clicked.connect(self._submit)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        lay.addLayout(btns)

    def _pick_files(self) -> None:
        cat = self.cat_combo.currentData()
        flt = 'Fonts (*.ttf *.otf *.ttc)' if cat == 'font' else 'Images (*.jpg *.jpeg *.png *.webp)'
        files, _ = QFileDialog.getOpenFileNames(self, '选择壁纸或字体文件', '', flt)
        for fp in files:
            self.file_list.addItem(fp)

    def _submit(self) -> None:
        if self.file_list.count() == 0:
            QMessageBox.warning(self, '提示', '请至少选择一个文件。')
            return
        cat = self.cat_combo.currentData()
        url = self.url_edit.text().strip() if self.file_list.count() == 1 else ''
        imported = []
        try:
            for i in range(self.file_list.count()):
                fp = self.file_list.item(i).text()
                imported.append(self.service.add_bg(fp, cat, url=url))
            self.imported_paths = imported
            self.accept()
        except RepoError as exc:
            QMessageBox.warning(self, '导入失败', str(exc))


class BatchUrlDialog(QDialog):
    """Editable spreadsheet-like batch imagehost URL manager with CSV import/export."""

    def __init__(self, service: RepoService, parent=None) -> None:
        super().__init__(parent)
        self.service = service
        self.setWindowTitle('批量图床外链维护')
        self.resize(860, 540)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.only_missing = QCheckBox('仅显示未填图床的素材')
        self.only_missing.stateChanged.connect(self._populate)
        btn_exp = QPushButton('导出 CSV')
        btn_exp.clicked.connect(self._export_csv)
        btn_imp = QPushButton('导入 CSV')
        btn_imp.clicked.connect(self._import_csv)
        top.addWidget(self.only_missing)
        top.addStretch()
        top.addWidget(btn_exp)
        top.addWidget(btn_imp)
        lay.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['分类', '角色/文件名', '仓库路径', '图床 HTTPS 外链（双击编辑）'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton('关闭')
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton('保存全部修改')
        b_save.setObjectName('primary')
        b_save.clicked.connect(self._save)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        lay.addLayout(btns)

        self._populate()

    def _populate(self) -> None:
        only_miss = self.only_missing.isChecked()
        rows = [
            a for a in self.service.assets()
            if not (only_miss and str(a.get('imagehost_url') or '').strip())
        ]
        self.table.setRowCount(len(rows))
        for r_idx, a in enumerate(rows):
            cat_label = CATEGORY_LABELS.get(str(a.get('category')), str(a.get('category')))
            name = a.get('character_name') or Path(str(a.get('repo_path', ''))).name
            rp = str(a.get('repo_path') or '')
            url = str(a.get('imagehost_url') or '')
            for col, val, editable in ((0, cat_label, False), (1, name, False), (2, rp, False), (3, url, True)):
                item = QTableWidgetItem(val)
                if not editable:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r_idx, col, item)

    def _export_csv(self) -> None:
        fp, _ = QFileDialog.getSaveFileName(self, '导出图床对照 CSV', str(self.service.root / 'imagehost_urls.csv'), 'CSV (*.csv)')
        if not fp:
            return
        try:
            self.service.export_csv(fp)
            QMessageBox.information(self, '成功', f'已导出至 {fp}')
        except RepoError as exc:
            QMessageBox.warning(self, '失败', str(exc))

    def _import_csv(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, '选择图床对照 CSV', str(self.service.root), 'CSV (*.csv)')
        if not fp:
            return
        try:
            self.service.import_csv(fp)
            self._populate()
            QMessageBox.information(self, '成功', '已导入 CSV 并刷新图床链接。')
        except RepoError as exc:
            QMessageBox.warning(self, '失败', str(exc))

    def _save(self) -> None:
        mapping = {}
        for r in range(self.table.rowCount()):
            rp = self.table.item(r, 2).text().strip()
            url = self.table.item(r, 3).text().strip()
            mapping[rp] = url
        try:
            changed = self.service.bulk_set_urls(mapping)
            QMessageBox.information(self, '保存成功', f'已更新 {changed} 条图床外链。')
            self.accept()
        except RepoError as exc:
            QMessageBox.warning(self, '校验失败', str(exc))
