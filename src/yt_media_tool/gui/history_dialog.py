"""下載歷史紀錄對話框。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from yt_media_tool.core.task_models import (
    STATUS_LABELS, MediaFormat, TaskStatus, quality_label, validate_quality,
)
from yt_media_tool.core.url_parser import parse_urls
from yt_media_tool.gui.safe_text import plain
from yt_media_tool.gui.theme import STATUS_COLORS
from yt_media_tool.storage.database import Database
from yt_media_tool.utils import system_open


@dataclass(frozen=True)
class RedownloadItem:
    url: str
    media_format: MediaFormat
    quality: str
    title: str = ""


# 重新下載：回傳（加入佇列的筆數, 略過的筆數）；沒有加入（例如使用者取消）時回傳 None
RedownloadCallback = Callable[[list[RedownloadItem]], tuple[int, int] | None]

HISTORY_LIMIT = 2000


def _local_time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso


class HistoryDialog(QDialog):
    HEADERS = ("時間", "影片名稱", "格式", "品質", "狀態", "檔案 / 錯誤")

    def __init__(self, db: Database, parent: QWidget | None = None,
                 on_redownload: RedownloadCallback | None = None) -> None:
        super().__init__(parent)
        self._db = db
        self._on_redownload = on_redownload
        self._rows: list[dict[str, Any]] = []
        self.setWindowTitle("下載歷史紀錄")
        self.resize(980, 520)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜尋影片名稱、網址或檔名")
        self.search.setClearButtonEnabled(True)
        self.search.setFocus()  # 開啟後可直接輸入；焦點在表格時第一格會看起來像被選取
        self.search.setAccessibleName("搜尋下載歷史紀錄")
        self.search.textChanged.connect(self._apply_filter)
        hint = QLabel("雙擊可在檔案總管中顯示檔案；按住 Ctrl / Shift 可多選，Ctrl+A 全選。"
                      f"最多顯示最近 {HISTORY_LIMIT} 筆。")
        hint.setObjectName("hintLabel")

        self.table = QTableWidget(0, len(self.HEADERS), self)
        self.table.setAccessibleName("下載歷史紀錄")
        self.table.setHorizontalHeaderLabels(list(self.HEADERS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, width in {0: 150, 2: 55, 3: 110, 4: 70, 5: 260}.items():
            self.table.setColumnWidth(col, width)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.cellDoubleClicked.connect(lambda row, _col: self.reveal(row))

        self.play_button = QPushButton("播放")
        self.play_button.clicked.connect(lambda: self.play(self.selected_rows()[0]))
        self.reveal_button = QPushButton("開啟位置")
        self.reveal_button.clicked.connect(lambda: self.reveal(self.selected_rows()[0]))
        self.redownload_button = QPushButton("重新下載")
        self.redownload_button.setToolTip("以相同的格式與品質加入佇列，存到目前的下載資料夾。")
        self.redownload_button.clicked.connect(lambda: self.redownload(self.selected_rows()))
        self.redownload_button.setVisible(on_redownload is not None)
        self.delete_button = QPushButton("刪除所選紀錄")
        self.delete_button.setToolTip("快捷鍵：Delete。只刪除紀錄，不會刪除已下載的檔案。")
        self.delete_button.clicked.connect(self.delete_selected)
        delete_key = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.table)
        delete_key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete_key.activated.connect(self.delete_selected)
        clear_button = QPushButton("清除全部紀錄")
        clear_button.setObjectName("dangerButton")
        clear_button.clicked.connect(self._clear)
        close_button = QPushButton("關閉")
        close_button.clicked.connect(self.accept)
        self.result_label = QLabel()
        self.result_label.setObjectName("hintLabel")
        self.result_label.setWordWrap(True)
        self.result_label.setVisible(False)
        buttons = QHBoxLayout()
        for button in (self.play_button, self.reveal_button, self.redownload_button, self.delete_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(clear_button)
        buttons.addWidget(close_button)
        for button in (self.play_button, self.reveal_button, self.redownload_button, self.delete_button,
                       clear_button, close_button):
            button.setAutoDefault(False)  # 在搜尋欄按 Enter 時不可觸發按鈕
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())

        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(hint)
        layout.addWidget(self.table)
        layout.addWidget(self.result_label)
        layout.addLayout(buttons)
        self.reload()

    def reload(self) -> None:
        self._rows = self._db.list_history(HISTORY_LIMIT)
        self.table.clearSelection()
        self.table.setRowCount(len(self._rows))
        for r, row in enumerate(self._rows):
            try:
                fmt = MediaFormat(row["media_format"])
                quality = quality_label(fmt, row["quality"])
                fmt_text = fmt.label
            except ValueError:
                fmt_text, quality = row["media_format"], row["quality"]
            try:
                status = STATUS_LABELS[TaskStatus(row["status"])]
            except ValueError:
                status = row["status"]
            output = row["output_path"]
            error = (row["error_message"] or "").splitlines()
            detail = Path(output).name if output else (error[0] if error else "")
            values = [_local_time(row["finished_at"]), row["title"] or row["url"], fmt_text, quality, status, detail]
            tips = ["", "\n".join(filter(None, (row["title"], row["url"]))), "", "", "",
                    output or row["error_message"]]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(plain(tips[c] or str(value)))
                if c == 4:
                    item.setForeground(QColor(STATUS_COLORS.get(row["status"], "#e6e9ee")))
                self.table.setItem(r, c, item)
        self._apply_filter(self.search.text())

    def _apply_filter(self, text: str) -> None:
        keyword = text.strip().lower()
        for r, row in enumerate(self._rows):
            haystack = " ".join(str(row.get(k) or "") for k in ("title", "url", "output_path")).lower()
            self.table.setRowHidden(r, bool(keyword) and keyword not in haystack)
        self._update_buttons()

    def visible_rows(self) -> list[int]:
        return [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]

    def selected_rows(self) -> list[int]:
        """選取的列（由上到下）。搜尋時「全選」也會選到被隱藏的列：看不到的一律不算，避免誤刪。"""
        return sorted({i.row() for i in self.table.selectionModel().selectedRows()
                       if not self.table.isRowHidden(i.row())})

    def _update_buttons(self) -> None:
        rows = self.selected_rows()
        single_file = len(rows) == 1 and bool(self._rows[rows[0]]["output_path"])
        self.play_button.setEnabled(single_file)
        self.reveal_button.setEnabled(single_file)
        self.redownload_button.setEnabled(bool(rows))
        self.delete_button.setEnabled(bool(rows))
        count = f"（{len(rows)} 筆）" if len(rows) > 1 else ""
        self.redownload_button.setText(f"重新下載{count}")
        self.delete_button.setText(f"刪除所選紀錄{count}")

    def _show_result(self, text: str) -> None:
        self.result_label.setText(plain(text))
        self.result_label.setVisible(True)

    # ---- 動作 ----
    def _existing_file(self, row: int) -> Path | None:
        """該筆的檔案；沒有檔案時回傳 None，檔案已不存在時另外提示。"""
        output = self._rows[row]["output_path"] if 0 <= row < len(self._rows) else ""
        if not output:
            return None
        if not Path(output).is_file():
            QMessageBox.information(self, "下載歷史紀錄",
                                    plain(f"檔案已不存在（可能已被移動或刪除）：\n{output}"))
            return None
        return Path(output)

    def play(self, row: int) -> bool:
        path = self._existing_file(row)
        return path is not None and system_open.open_media(path)

    def reveal(self, row: int) -> bool:
        """在檔案總管中顯示該筆的檔案；檔案已不存在時提示。"""
        path = self._existing_file(row)
        return path is not None and system_open.reveal_file(path)

    def redownload(self, rows: list[int]) -> None:
        items, clips = [], 0
        for row in reversed(rows):  # 列表是新 → 舊：依當初下載的順序加入佇列
            data = self._rows[row]
            try:
                fmt = MediaFormat(data["media_format"])
                quality = validate_quality(fmt, data["quality"])
            except ValueError:
                continue
            if not parse_urls(data["url"]).valid:
                continue  # 紀錄損壞或被竄改：只下載 YouTube 網址
            items.append(RedownloadItem(data["url"], fmt, quality, data["title"] or ""))
            clips += bool(data.get("is_clip"))
        if self._on_redownload is None:
            return
        if not items:
            self._show_result("選取的紀錄不完整，無法重新下載")
            return
        outcome = self._on_redownload(items)
        if outcome is None:
            return
        added, skipped = outcome
        parts = [f"已加入 {added} 筆任務到佇列" if added else "沒有加入新的任務"]
        if skipped:
            parts.append(f"略過 {skipped} 筆（已在佇列中或檔案還在）")
        if clips and added:
            parts.append(f"其中 {clips} 筆當初只下載片段，這次會下載整部影片")
        self._show_result("；".join(parts))

    def delete_selected(self) -> None:
        ids = [self._rows[row]["id"] for row in self.selected_rows()]
        if not ids:
            return
        if QMessageBox.question(self, "刪除所選紀錄",
                                f"要刪除選取的 {len(ids)} 筆紀錄嗎？\n\n不會刪除已下載的檔案；"
                                "但之後再貼上這些影片時，程式不會再提醒「已經下載過」。") \
                != QMessageBox.StandardButton.Yes:
            return
        self._db.delete_history(ids)
        self.reload()
        self._show_result(f"已刪除 {len(ids)} 筆紀錄")

    def build_context_menu(self, row: int) -> QMenu:
        menu = QMenu(self)
        selected = self.selected_rows()
        if len(selected) > 1 and row in selected:
            if self._on_redownload is not None:
                menu.addAction(f"重新下載所選（{len(selected)} 筆）", lambda: self.redownload(selected))
            menu.addAction(f"刪除所選紀錄（{len(selected)} 筆，不刪除檔案）", self.delete_selected)
            return menu
        data = self._rows[row]
        if data["output_path"]:
            menu.addAction("播放", lambda: self.play(row))
            menu.addAction("在檔案總管中顯示", lambda: self.reveal(row))
        menu.addAction("複製網址", lambda: QGuiApplication.clipboard().setText(data["url"]))
        if self._on_redownload is not None:
            menu.addAction("重新下載（以相同格式加入佇列）", lambda: self.redownload([row]))
        if selected == [row]:
            menu.addAction("刪除這筆紀錄（不刪除檔案）", self.delete_selected)
        return menu

    def _show_context_menu(self, pos) -> None:
        index = self.table.indexAt(pos)
        if index.isValid():
            self.build_context_menu(index.row()).exec(self.table.viewport().mapToGlobal(pos))

    def _clear(self) -> None:
        if QMessageBox.question(self, "清除全部紀錄",
                                "確定要清除全部的下載歷史紀錄嗎？清除後無法復原。\n\n不會刪除已下載的檔案；"
                                "但之後再貼上這些影片時，程式不會再提醒「已經下載過」。") \
                == QMessageBox.StandardButton.Yes:
            self._db.clear_history()
            self.reload()
            self._show_result("已清除全部紀錄")
