"""「檢查播放清單的新歌」：列出記住的播放清單，逐一讀取後顯示各有幾首新歌。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from yt_media_tool.core.downloader import PlaylistInfo
from yt_media_tool.core.errors import explain_error
from yt_media_tool.core.saved_playlists import SavedPlaylist, SavedPlaylistStore
from yt_media_tool.core.task_models import quality_label
from yt_media_tool.gui.safe_text import plain
from yt_media_tool.gui.workers import BackgroundJob

HINT = ("從播放清單下載後，程式會記住該清單。按「檢查全部」會列出上次之後才加進清單的新歌，勾選後即可下載，"
        "存到原本的資料夾。\n要下載以前沒有勾選的歌，請再貼一次播放清單網址。")
EMPTY_HINT = ("目前沒有記住的播放清單。請在主視窗貼上播放清單網址，在選歌視窗加入要下載的歌；\n"
              "都已經下載過時，按「只記住清單」即可，不必重新下載。")
COL_TITLE, COL_FORMAT, COL_FOLDER, COL_CHECKED, COL_RESULT = range(5)


def _short_time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def formats_text(playlist: SavedPlaylist) -> str:
    return "＋".join(f"{fmt.label} {quality_label(fmt, quality)}" for fmt, quality in playlist.targets)


class SavedPlaylistsDialog(QDialog):
    """read：清單網址 → PlaylistInfo（在背景執行緒呼叫）；count_new：（清單, 內容）→ 新歌數（主執行緒）；
    pick：讓使用者挑選新歌並加入佇列，回傳加入的筆數；取消時回傳 None。"""

    idle = Signal()  # 檢查到一半關閉視窗後，進行中的讀取也結束了：可以安全釋放

    def __init__(self, store: SavedPlaylistStore, read: Callable[[str], PlaylistInfo],
                 count_new: Callable[[SavedPlaylist, PlaylistInfo], int],
                 pick: Callable[[list[tuple[SavedPlaylist, PlaylistInfo]]], int | None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store, self._read, self._count_new, self._pick = store, read, count_new, pick
        self._playlists: list[SavedPlaylist] = []
        self._waiting: list[SavedPlaylist] = []  # 還沒檢查的清單
        self._total = 0
        self._job: BackgroundJob | None = None
        self._current: SavedPlaylist | None = None
        self._closed = False
        self._found: dict[str, tuple[SavedPlaylist, PlaylistInfo, int]] = {}  # 有新歌、還沒加入的清單
        self.setWindowTitle("檢查播放清單的新歌")
        self.resize(940, 460)

        self.hint = QLabel()
        self.hint.setObjectName("hintLabel")
        self.hint.setWordWrap(True)
        self.table = QTableWidget(0, 5)
        self.table.setAccessibleName("記住的播放清單")
        self.table.setHorizontalHeaderLabels(["播放清單", "格式", "儲存位置", "上次檢查", "結果"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setTabKeyNavigation(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        for col, width in {COL_FORMAT: 195, COL_FOLDER: 150, COL_CHECKED: 125, COL_RESULT: 170}.items():
            self.table.setColumnWidth(col, width)
        self.table.itemSelectionChanged.connect(self._update_buttons)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.check_all_button = QPushButton("檢查全部")
        self.check_all_button.setObjectName("primaryButton")
        self.check_all_button.clicked.connect(lambda: self.check(self._playlists))
        self.check_selected_button = QPushButton("檢查所選")
        self.check_selected_button.clicked.connect(lambda: self.check(self._selected()))
        self.pick_button = QPushButton("挑選新歌…")
        self.pick_button.clicked.connect(self.pick_new)
        self.forget_button = QPushButton("不再檢查所選")
        self.forget_button.setToolTip("從這個列表移除，不會刪除已下載的檔案。\n再次從該清單下載時會重新記住。")
        self.forget_button.clicked.connect(self._forget)
        self.close_button = QPushButton("關閉")
        self.close_button.clicked.connect(self.reject)
        for button in (self.check_selected_button, self.pick_button, self.forget_button, self.close_button):
            button.setAutoDefault(False)
        buttons = QHBoxLayout()
        for button in (self.check_all_button, self.check_selected_button, self.pick_button, self.forget_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.hint)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.status)
        layout.addLayout(buttons)
        self.reload()

    # ---- 顯示 ----
    def reload(self) -> None:
        self._playlists = self._store.load()
        self.hint.setText(HINT if self._playlists else EMPTY_HINT)
        self.table.setRowCount(len(self._playlists))
        for row, playlist in enumerate(self._playlists):
            values = (playlist.title, formats_text(playlist), Path(playlist.folder).name or playlist.folder,
                      _short_time(playlist.checked_at), "")
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(plain(playlist.folder if col == COL_FOLDER else value))
                self.table.setItem(row, col, item)
        self._update_buttons()

    def _selected(self) -> list[SavedPlaylist]:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        return [self._playlists[row] for row in rows]

    def _set_result(self, key: str, text: str, tip: str = "", checked: bool = False) -> None:
        for row, playlist in enumerate(self._playlists):
            if playlist.key == key:
                item = self.table.item(row, COL_RESULT)
                item.setText(text)
                item.setToolTip(plain(tip or text))
                if checked:
                    self.table.item(row, COL_CHECKED).setText(f"{datetime.now():%Y-%m-%d %H:%M}")

    def _update_buttons(self) -> None:
        busy, selected = self.is_checking(), bool(self.table.selectionModel().selectedRows())
        new = sum(count for *_, count in self._found.values())
        self.check_all_button.setEnabled(not busy and bool(self._playlists))
        self.check_selected_button.setEnabled(not busy and selected)
        self.forget_button.setEnabled(not busy and selected)
        self.pick_button.setEnabled(not busy and new > 0)
        self.pick_button.setText(f"挑選新歌…（{new} 首）" if new else "挑選新歌…")

    # ---- 檢查 ----
    def is_checking(self) -> bool:
        return self._job is not None

    def is_closed(self) -> bool:
        return self._closed

    def check(self, playlists: list[SavedPlaylist]) -> None:
        if self.is_checking() or not playlists:
            return
        self._found.clear()
        wanted = {p.key for p in playlists}
        self._playlists = self._store.load()  # 重新讀取：上次加入新歌後，看過的影片已更新
        self._waiting = [p for p in self._playlists if p.key in wanted]
        self._total = len(self._waiting)
        for row in range(self.table.rowCount()):
            self._set_result(self._playlists[row].key, "")
        for playlist in self._waiting:
            self._set_result(playlist.key, "等待檢查")
        self._next()

    def _next(self) -> None:
        if self._closed or not self._waiting:
            self._finished()
            return
        self._current = self._waiting.pop(0)
        url, read = self._current.source_url, self._read
        self._set_result(self._current.key, "檢查中…")
        number = self._total - len(self._waiting)
        self.status.setText(f"正在檢查 {number} / {self._total}：{plain(self._current.title)}")
        job = BackgroundJob(lambda: read(url))
        job.signals.succeeded.connect(self._on_read)
        job.signals.failed.connect(self._on_failed)
        self._job = job  # 保留參照直到完成
        self._update_buttons()
        QThreadPool.globalInstance().start(job)

    def _on_read(self, info: PlaylistInfo) -> None:
        playlist = self._current
        if playlist is not None and not self._closed:
            count = self._count_new(playlist, info)
            note = f"\n清單超過 {len(info.entries)} 部，只檢查前 {len(info.entries)} 部。" if info.truncated else ""
            if count:
                self._found[playlist.key] = (playlist, info, count)
            self._store.mark_checked(playlist.key)
            text = f"{count} 首新歌" if count else "沒有新歌"
            self._set_result(playlist.key, text + ("（只檢查部分）" if note else ""), text + note, checked=True)
        self._advance()

    def _on_failed(self, exc: Exception) -> None:
        if self._current is not None and not self._closed:
            reason = explain_error(exc)
            self._set_result(self._current.key, f"讀取失敗：{reason.splitlines()[0]}", reason)
        self._advance()

    def _advance(self) -> None:
        self._job = None
        self._next()

    def _finished(self) -> None:
        self._waiting.clear()
        self._current = None
        if self._closed:
            self.idle.emit()
            return
        new = sum(count for *_, count in self._found.values())
        failed = sum(self.table.item(r, COL_RESULT).text().startswith("讀取失敗") for r in range(self.table.rowCount()))
        self.status.setText((f"檢查完成：找到 {new} 首新歌。" if new else "檢查完成：沒有新歌。")
                            + (f"有 {failed} 個清單讀取失敗，滑鼠停在「結果」上可看原因。" if failed else ""))
        self._update_buttons()
        if new:
            self.pick_new()

    def pick_new(self) -> None:
        """開啟選歌視窗；加入後這些清單就沒有新歌了，取消則保留，可再按「挑選新歌…」。"""
        if not self._found or self.is_checking():
            return
        found = [(playlist, info) for playlist, info, _ in self._found.values()]
        added = self._pick(found)
        if added is not None:
            for playlist, _ in found:
                self._set_result(playlist.key, "已處理")
            self._found.clear()
            self.status.setText(f"已加入 {added} 筆任務到下載佇列。" if added else "沒有加入新的下載。")
        self._update_buttons()

    def _forget(self) -> None:
        selected = self._selected()
        if not selected or self.is_checking():
            return
        names = "\n".join(f"• {p.title}（{formats_text(p)}）" for p in selected[:8])
        more = f"\n…等共 {len(selected)} 個" if len(selected) > 8 else ""
        answer = QMessageBox.question(self, "不再檢查", plain(
            f"以下播放清單之後不再檢查新歌（已下載的檔案不受影響）：\n\n{names}{more}"))
        if answer != QMessageBox.StandardButton.Yes:
            return
        for playlist in selected:
            self._found.pop(playlist.key, None)
        self._store.forget(p.key for p in selected)
        self.reload()

    def done(self, result: int) -> None:
        self._closed = True  # 檢查到一半關閉：讀取中的那一個結束後就停止
        super().done(result)
