"""
notes_widget.py — вкладка «Блокнот»: список заметок и текстовый редактор.

Папки — это теги заметки. Заметка с тегами не показывается в общем списке,
а появляется внутри своей папки (папка разворачивается кликом). Порядок
заметок меняется кнопками ↑/↓.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon
from .notes import NoteStore, format_note_tags, parse_note_tags
from .theme import get_palette
from .widgets import IconButton, confirm_delete
from .i18n import tr

NOTE_LIMIT = 16_384
ROLE_ID = Qt.UserRole
ROLE_KIND = Qt.UserRole + 1
ROLE_GROUP = Qt.UserRole + 2


class _HeaderToggle(QWidget):
    """Пустое место в шапке: клик сворачивает/разворачивает редактор."""

    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class NotesWidget(QWidget):
    """Заметки: список всегда виден, справа редактор с автосохранением."""

    def __init__(
        self,
        store: Optional[NoteStore] = None,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.store = store or NoteStore()
        self.theme = theme
        self._current_id: Optional[str] = None
        self._current_group: Optional[str] = None
        self._expanded_folders: set[str] = set()
        self._loading = False
        self._loading_tags = False
        self._editor_open = True
        self._sizes_before_close: list[int] = []

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._flush)

        self._tag_timer = QTimer(self)
        self._tag_timer.setSingleShot(True)
        self._tag_timer.setInterval(350)
        self._tag_timer.timeout.connect(self._apply_tags)

        self._build_ui()
        self._reload_list()
        instance = QApplication.instance()
        if instance is not None:
            instance.aboutToQuit.connect(self._flush)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(6)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel(tr("Блокнот"))
        title.setObjectName("DayTitle")
        text_col.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        text_col.addWidget(self._summary)
        header.addLayout(text_col)

        self._header_toggle = _HeaderToggle()
        self._header_toggle.setCursor(Qt.PointingHandCursor)
        self._header_toggle.setToolTip(tr("Свернуть или развернуть редактор"))
        self._header_toggle.setMinimumHeight(26)
        self._header_toggle.clicked.connect(self._toggle_editor)
        header.addWidget(self._header_toggle, 1)

        self._up_btn = IconButton("chevron-up", tr("Переместить заметку выше"), 26, 13)
        self._up_btn.clicked.connect(lambda: self._move_current(-1))
        header.addWidget(self._up_btn)

        self._down_btn = IconButton(
            "chevron-down", tr("Переместить заметку ниже"), 26, 13
        )
        self._down_btn.clicked.connect(lambda: self._move_current(1))
        header.addWidget(self._down_btn)

        self._new_btn = QPushButton(tr("Новая"))
        self._new_btn.setObjectName("Primary")
        self._new_btn.setFixedHeight(30)
        self._new_btn.setCursor(Qt.PointingHandCursor)
        self._new_btn.setIcon(make_icon("plus", t["on_accent"], 14))
        self._new_btn.clicked.connect(self._new_note)
        header.addWidget(self._new_btn)

        self._delete_btn = IconButton("trash", tr("Удалить заметку"), 30, 15)
        self._delete_btn.clicked.connect(self._delete_note)
        self._delete_btn.setEnabled(False)
        header.addWidget(self._delete_btn)
        layout.addLayout(header)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setObjectName("NotesSplitter")
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(False)
        self._splitter = splitter

        self._list = QListWidget()
        self._list.setObjectName("NotesList")
        self._list.setMinimumWidth(110)
        self._list.setMaximumWidth(240)
        self._list.setFrameShape(QFrame.NoFrame)
        self._list.currentRowChanged.connect(self._on_row_changed)
        self._list.itemClicked.connect(self._on_item_clicked)
        splitter.addWidget(self._list)

        editor_pane = QWidget()
        self._editor_pane = editor_pane
        editor_layout = QVBoxLayout(editor_pane)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(4)

        self._editor = QTextEdit()
        self._editor.setObjectName("NoteEditor")
        self._editor.setAcceptRichText(False)
        self._editor.setPlaceholderText(
            tr("Выберите заметку слева или создайте новую.")
        )
        self._editor.setEnabled(False)
        self._editor.textChanged.connect(self._on_text_changed)
        editor_layout.addWidget(self._editor, 1)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(2, 0, 2, 0)
        bottom_row.setSpacing(5)
        self._count = QLabel()
        self._count.setObjectName("NoteCount")
        self._count.setToolTip(
            tr("Символов в текущей заметке / всего в блокноте. Красным — после {limit}.").format(
                limit=NOTE_LIMIT
            )
        )
        self._count.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom_row.addWidget(self._count, 1)

        tag_mark = QLabel("#")
        tag_mark.setObjectName("NoteTagMark")
        tag_mark.setToolTip(tr("Папки заметки: # (мое, финансы)"))
        bottom_row.addWidget(tag_mark)

        self._tags_edit = QLineEdit()
        self._tags_edit.setObjectName("NoteTags")
        self._tags_edit.setPlaceholderText(tr("папки"))
        self._tags_edit.setToolTip(
            tr("Теги-папки через запятую: # (мое, финансы). "
            "Заметка появится в каждой из папок.")
        )
        self._tags_edit.setClearButtonEnabled(True)
        self._tags_edit.setMaximumWidth(210)
        self._tags_edit.setMinimumWidth(130)
        self._tags_edit.setEnabled(False)
        self._tags_edit.textChanged.connect(self._on_tags_changed)
        self._tags_edit.returnPressed.connect(self._apply_tags)
        self._tags_edit.editingFinished.connect(self._apply_tags)
        bottom_row.addWidget(self._tags_edit)
        editor_layout.addLayout(bottom_row)

        splitter.addWidget(editor_pane)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([150, 430])
        layout.addWidget(splitter, 1)

        self._update_count()
        self._update_summary()
        self._update_move_buttons()

    # ─── Список и выбор ─────────────────────────────────────────────────────

    def _make_note_item(self, note, group: Optional[str]) -> QListWidgetItem:
        prefix = "    " if group else ""
        item = QListWidgetItem(prefix + note.title)
        item.setData(ROLE_ID, note.id)
        item.setData(ROLE_KIND, "note")
        item.setData(ROLE_GROUP, group)
        item.setToolTip(note.body[:400])
        return item

    def _make_folder_item(self, name: str, count: int) -> QListWidgetItem:
        item = QListWidgetItem(f"{name}  · {count}")
        item.setData(ROLE_ID, None)
        item.setData(ROLE_KIND, "folder")
        item.setData(ROLE_GROUP, name.casefold())
        item.setIcon(make_icon("folder", get_palette(self.theme)["text_muted"], 14))
        font = item.font()
        font.setBold(True)
        item.setFont(font)
        item.setToolTip(tr("Папка из тегов заметок"))
        return item

    def _build_rows(
        self, select_id: Optional[str] = None, expand_target: bool = True
    ) -> int:
        """Строит список; возвращает строку выбранной заметки или -1."""
        self._list.blockSignals(True)
        self._list.clear()

        for name, count in self.store.folders():
            key = name.casefold()
            self._list.addItem(self._make_folder_item(name, count))
            if key in self._expanded_folders:
                for note in self.store.notes_for_group(name):
                    self._list.addItem(self._make_note_item(note, name))

        for note in self.store.notes_for_group(None):
            self._list.addItem(self._make_note_item(note, None))

        target = select_id or self._current_id
        row = self._find_note_row(target) if target else -1
        if row < 0 and target and expand_target:
            note = self.store.get(target)
            if note is not None and note.tags:
                for tag in note.tags:
                    self._expanded_folders.add(tag.casefold())
                self._list.blockSignals(False)
                return self._build_rows(target, expand_target=True)

        if row < 0:
            row = self._first_note_row()
        if row >= 0:
            self._list.setCurrentRow(row)
        self._list.blockSignals(False)
        return row

    def _find_note_row(self, note_id: str) -> int:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if (
                item.data(ROLE_KIND) == "note"
                and item.data(ROLE_ID) == note_id
            ):
                return row
        return -1

    def _first_note_row(self) -> int:
        for row in range(self._list.count()):
            if self._list.item(row).data(ROLE_KIND) == "note":
                return row
        return -1

    def _reload_list(self, select_id: Optional[str] = None) -> None:
        row = self._build_rows(select_id)
        if row >= 0:
            item = self._list.item(row)
            note = self.store.get(item.data(ROLE_ID))
            self._current_group = item.data(ROLE_GROUP)
            if note is not None:
                self._load_note(note)
        else:
            self._current_id = None
            self._current_group = None
            self._editor.clear()
            self._editor.setEnabled(False)
            self._tags_edit.clear()
            self._tags_edit.setEnabled(False)
            self._delete_btn.setEnabled(False)
        self._update_summary()
        self._update_count()
        self._update_move_buttons()

    def _refresh_list_only(self) -> None:
        row = self._build_rows(self._current_id, expand_target=False)
        if row < 0:
            self._current_group = None
        self._update_summary()
        self._update_move_buttons()

    def _on_row_changed(self, row: int) -> None:
        if row < 0:
            return
        item = self._list.item(row)
        if item is None or item.data(ROLE_KIND) != "note":
            return
        if not self._editor_open:
            self._set_editor_open(True)
        self._current_group = item.data(ROLE_GROUP)
        note = self.store.get(item.data(ROLE_ID))
        if note is None or note.id == self._current_id:
            return
        self._flush()
        self._load_note(note)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if item.data(ROLE_KIND) == "folder":
            key = str(item.data(ROLE_GROUP) or "")
            if key in self._expanded_folders:
                self._expanded_folders.discard(key)
            else:
                self._expanded_folders.add(key)
            self._refresh_list_only()
            self._select_folder_row(key)
            return
        self._set_editor_open(True)

    def _select_folder_row(self, key: str) -> None:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if (
                item.data(ROLE_KIND) == "folder"
                and str(item.data(ROLE_GROUP) or "") == key
            ):
                self._list.blockSignals(True)
                self._list.setCurrentRow(row)
                self._list.blockSignals(False)
                return

    def _toggle_editor(self) -> None:
        self._set_editor_open(not self._editor_open)

    def _set_editor_open(self, opened: bool) -> None:
        if opened == self._editor_open:
            return
        if not opened:
            self._flush()
            self._sizes_before_close = self._splitter.sizes()
            self._splitter.setHandleWidth(0)
        self._editor_pane.setVisible(opened)
        self._editor_open = opened
        if opened:
            self._splitter.setHandleWidth(6)
            if self._sizes_before_close:
                self._splitter.setSizes(self._sizes_before_close)

    def _load_note(self, note) -> None:
        self._loading = True
        self._current_id = note.id
        self._editor.setEnabled(True)
        self._editor.setPlainText(note.body)
        self._editor.moveCursor(QTextCursor.Start)
        self._loading = False

        self._loading_tags = True
        self._tags_edit.setEnabled(True)
        self._tags_edit.setText(format_note_tags(note.tags))
        self._loading_tags = False

        self._delete_btn.setEnabled(True)
        self._update_count()
        self._update_summary()
        self._update_move_buttons()

    # ─── Редактирование ─────────────────────────────────────────────────────

    def _on_text_changed(self) -> None:
        if self._loading or not self._current_id:
            return
        note = self.store.get(self._current_id)
        if note is None:
            return
        note.body = self._editor.toPlainText()
        note.updated_at = datetime.now().isoformat()
        self._update_current_item(note)
        self._save_timer.start()
        self._update_count()

    def _update_current_item(self, note) -> None:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if (
                item.data(ROLE_KIND) == "note"
                and item.data(ROLE_ID) == note.id
            ):
                prefix = "    " if item.data(ROLE_GROUP) else ""
                item.setText(prefix + note.title)
                item.setToolTip(note.body[:400])
                break

    def _flush(self) -> None:
        self._save_timer.stop()
        if not self._current_id:
            return
        self.store.save()

    def _new_note(self) -> None:
        self._flush()
        self._set_editor_open(True)
        note = self.store.create("")
        self._expanded_folders.clear()
        self._reload_list(note.id)
        self._editor.setFocus()

    def _delete_note(self) -> None:
        if not self._current_id:
            return
        note = self.store.get(self._current_id)
        if note is None:
            return
        if note.body.strip() and not confirm_delete(self, note.title):
            return
        self.store.delete(note.id)
        self._current_id = None
        self._reload_list()

    # ─── Папки и порядок ────────────────────────────────────────────────────

    def _on_tags_changed(self, _text: str) -> None:
        if self._loading_tags or not self._current_id:
            return
        self._tag_timer.start()

    def _apply_tags(self) -> None:
        self._tag_timer.stop()
        if self._loading_tags or not self._current_id:
            return
        note = self.store.get(self._current_id)
        if note is None:
            return
        tags = parse_note_tags(self._tags_edit.text())
        if tags == note.tags:
            return
        note.tags = tags
        note.updated_at = datetime.now().isoformat()
        self.store.save()
        for tag in tags:
            self._expanded_folders.add(tag.casefold())
        if tags:
            self._current_group = tags[0]
        else:
            self._current_group = None
        self._refresh_list_only()
        self._update_summary()

    def _move_current(self, delta: int) -> None:
        if not self._current_id:
            return
        note = self.store.get(self._current_id)
        if note is None:
            return
        group = self._current_group
        if group is not None and group.casefold() not in note.folder_keys:
            group = note.tags[0] if note.tags else None
        if self.store.move(note.id, delta, group):
            self._current_group = group
            self._refresh_list_only()
            self._update_move_buttons()

    def _update_move_buttons(self) -> None:
        if not hasattr(self, "_up_btn"):
            return
        note = self.store.get(self._current_id) if self._current_id else None
        if note is None:
            self._up_btn.setEnabled(False)
            self._down_btn.setEnabled(False)
            return
        group = self._current_group
        if group is not None and group.casefold() not in note.folder_keys:
            group = note.tags[0] if note.tags else None
        siblings = self.store.notes_for_group(group)
        try:
            index = next(
                pos for pos, sibling in enumerate(siblings)
                if sibling.id == note.id
            )
        except StopIteration:
            self._up_btn.setEnabled(False)
            self._down_btn.setEnabled(False)
            return
        self._up_btn.setEnabled(index > 0)
        self._down_btn.setEnabled(index < len(siblings) - 1)

    # ─── Счётчики ───────────────────────────────────────────────────────────

    def refresh_theme(self) -> None:
        """Перечитать цвета палитры после смены оттенка/акцента."""
        palette = get_palette(self.theme)
        self._new_btn.setIcon(make_icon("plus", palette["on_accent"], 14))
        self._refresh_list_only()
        self.update()

    def _update_count(self) -> None:
        if not hasattr(self, "_count"):
            return
        current = len(self._editor.toPlainText()) if self._current_id else 0
        total = self.store.total_chars()
        text = f"{current:,}".replace(",", " ")
        if total != current:
            text += f" / {total:,}".replace(",", " ")
        if current > NOTE_LIMIT:
            text += f" / {NOTE_LIMIT:,}".replace(",", " ")
        self._count.setText(text)
        self._count.setProperty("overLimit", current > NOTE_LIMIT)
        self._count.style().unpolish(self._count)
        self._count.style().polish(self._count)

    def _update_summary(self) -> None:
        count = len(self.store.notes)
        folders = len(self.store.folders())
        if count:
            text = tr("Заметок: {count}").format(count=count)
            if folders:
                text += tr(" · папок: {folders}").format(folders=folders)
            self._summary.setText(text)
        else:
            self._summary.setText(tr("Пока ни одной заметки"))

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._flush()
        self._apply_tags()
        super().hideEvent(event)
