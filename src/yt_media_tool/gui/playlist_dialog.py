"""播放清單選擇對話框：列出清單中的影片，讓使用者勾選要下載的項目。

- 「預計檔名」欄顯示整理後的名稱，點兩下可修改；修改過的名稱下載時一定採用。
- 「已下載」欄標示歷史紀錄中已下載過（檔案還在）的影片；這些影片預設不勾選，
  再次加入同一個播放清單時就只會下載新加入的歌（播放清單同步）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from yt_media_tool.core.downloader import PlaylistEntry
from yt_media_tool.core.saved_playlists import UNAVAILABLE_TITLES, is_mix
from yt_media_tool.core.task_models import format_eta
from yt_media_tool.gui.safe_text import plain

UrlRole = Qt.ItemDataRole.UserRole + 1
AutoNameRole = Qt.ItemDataRole.UserRole + 2  # 自動產生的檔名（判斷使用者是否修改過）
DownloadedRole = Qt.ItemDataRole.UserRole + 3
UnavailableRole = Qt.ItemDataRole.UserRole + 4  # 私人或已刪除，無法下載
COL_TITLE, COL_NAME, COL_DURATION, COL_STATUS = range(4)


@dataclass
class PlaylistGroup:
    """對話框中的一個播放清單。preselect_video_id 有值時只預先勾選該影片（從清單中某支影片的網址加入時）。

    names：網址 → 預計檔名（不含副檔名）；downloaded：網址 → 已下載的檔案位置（所選格式都有）。
    同時下載影片與音樂時，partial：網址 → 只有其中一種格式的說明；files：格式 → 網址 → 檔案位置。
    order：只列出部分影片（例如新歌）時，整個播放清單的網址順序，用於編號與清單檔（.m3u8）。
    """

    title: str
    entries: list[PlaylistEntry]
    preselect_video_id: str | None = None
    truncated: bool = False
    names: dict[str, str] = field(default_factory=dict)
    downloaded: dict[str, str] = field(default_factory=dict)
    partial: dict[str, str] = field(default_factory=dict)
    files: dict[str, dict[str, str]] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    playlist_id: str = ""

    def all_urls(self) -> list[str]:
        return self.order or [e.url for e in self.entries]

    def unavailable(self) -> set[str]:
        """私人或已刪除、無法下載的影片（之前已下載過、檔案還在的不算）。"""
        return {e.url for e in self.entries if e.title in UNAVAILABLE_TITLES and e.url not in self.downloaded}

    def all_downloaded(self) -> bool:
        """能下載的影片是否全部都已經下載過。"""
        return bool(self.downloaded) and self.downloaded.keys() | self.unavailable() >= set(self.all_urls())

    def can_remember(self) -> bool:
        """能不能記住這個清單供日後檢查新歌（YouTube 自動產生的合輯每次內容都不同，不記）。"""
        return bool(self.playlist_id) and not is_mix(self.playlist_id)


def _duration_text(seconds: float | None) -> str:
    return format_eta(seconds) if seconds else ""


class PlaylistPickerDialog(QDialog):
    def __init__(self, groups: list[PlaylistGroup], limit: int, parent: QWidget | None = None,
                 destination: str = "", new_only: bool = False) -> None:
        super().__init__(parent)
        # 沒有勾選任何影片時，按鈕的作用：（文字, 說明）；None 表示不能按
        self._empty_action: tuple[str, str] | None = None
        if new_only:
            self._empty_action = ("全部略過", "不下載這些歌，下次檢查時不會再列出。")
        elif any(g.can_remember() for g in groups):
            self._empty_action = ("只記住清單", "不下載任何影片，只記住這個播放清單。\n"
                                              "之後可用「工具 → 檢查播放清單的新歌」下載新加入的歌。")
        self.setWindowTitle("選擇要下載的新歌" if new_only else "選擇要下載的影片")
        self.resize(940, 580)

        lines = ["以下是上次之後才加進播放清單的歌。勾選要下載的後按「加入」；沒有勾選的，下次檢查時不會再列出。"
                 if new_only else
                 "勾選要下載的影片後按「加入」；「預計檔名」可點兩下修改。從播放清單中某支影片的網址加入時，"
                 "預設只勾選該影片；要下載整個清單請按「全選」。"]
        downloaded = sum(len(g.downloaded) for g in groups)
        if downloaded:
            lines.append(f"其中 {downloaded} 部之前已經下載過（檔案還在），預設不勾選，只下載還沒有的歌。")
            if self._empty_action and not new_only and all(g.all_downloaded() for g in groups):
                lines.append("要在日後檢查有沒有新歌，請按「只記住清單」，不必重新下載。")
        if unavailable := sum(len(g.unavailable()) for g in groups):
            lines.append(f"其中 {unavailable} 部是私人或已刪除的影片，無法下載。")
        if any(g.partial for g in groups):
            lines.append("標示「已有 MP4」「已有 MP3」等的影片，只會下載還缺的格式。")
        if destination:
            lines.append(destination)
        if any(g.truncated for g in groups):
            lines.append(f"部分清單超過 {limit} 部，只列出前 {limit} 部。")
        hint = QLabel("\n".join(lines))
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜尋影片名稱")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜尋影片名稱")
        self.search.textChanged.connect(self._apply_filter)
        select_all = QPushButton("全選")
        select_all.setToolTip("勾選目前顯示的所有影片（有搜尋時只勾選符合的影片）")
        select_all.clicked.connect(lambda: self._set_visible_checked(True))
        select_none = QPushButton("全不選")
        select_none.setToolTip("取消勾選目前顯示的所有影片（有搜尋時只影響符合的影片）")
        select_none.clicked.connect(lambda: self._set_visible_checked(False))
        self.select_new = QPushButton("只選未下載的")
        self.select_new.setToolTip("勾選目前顯示的影片中還沒下載過的，已下載過的取消勾選")
        self.select_new.clicked.connect(self._select_not_downloaded)
        self.select_new.setVisible(downloaded > 0)
        tools = QHBoxLayout()
        tools.addWidget(self.search, 1)
        tools.addWidget(select_all)
        tools.addWidget(select_none)
        tools.addWidget(self.select_new)

        self._items: list[QTreeWidgetItem] = []  # 所有影片項目（依清單順序）
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("播放清單中的影片")
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["影片名稱", "預計檔名（點兩下可修改）", "長度", "已下載"])
        self.tree.headerItem().setToolTip(
            COL_NAME, "下載後的檔名（不含副檔名）。\n沒有修改時，若 YouTube 提供歌曲資訊（影片中的音樂），"
                      "下載時會以歌曲資訊為準；修改過的名稱一定採用。\n用「演出者 - 歌名」的寫法時，"
                      "音樂播放器也會顯示這個演出者與歌名。")
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)  # 只允許編輯「預計檔名」欄
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_DURATION, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        for group in groups:
            self._add_group(group)
        self.tree.expandAll()
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._edit_name)

        self.count_label = QLabel()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setObjectName("primaryButton")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.count_label)
        bottom.addStretch(1)
        bottom.addWidget(self.buttons)

        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(tools)
        layout.addWidget(self.tree, 1)
        layout.addLayout(bottom)
        self._update_count()

    def _add_group(self, group: PlaylistGroup) -> None:
        parent = QTreeWidgetItem(self.tree, [f"{group.title or '播放清單'}（{len(group.entries)} 部）", "", "", ""])
        numbers = {url: i for i, url in enumerate(group.all_urls(), 1)}
        parent.setFlags(parent.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
        unavailable = group.unavailable()
        for entry in group.entries:
            downloaded = group.downloaded.get(entry.url, "")
            if entry.url in unavailable:
                checked = False
            elif group.preselect_video_id is not None:
                checked = entry.video_id == group.preselect_video_id
            else:
                checked = not downloaded  # 播放清單同步：已下載過的預設不勾選
            name = group.names.get(entry.url, "")
            item = QTreeWidgetItem(parent, [f"{numbers.get(entry.url, 0)}. {entry.title or entry.url}", name,
                                            _duration_text(entry.duration),
                                            "✓ 已下載" if downloaded else "無法觀看" if entry.url in unavailable
                                            else group.partial.get(entry.url, "")])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(COL_TITLE, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setData(COL_TITLE, UrlRole, entry.url)
            self._items.append(item)
            item.setData(COL_TITLE, AutoNameRole, name)
            item.setData(COL_TITLE, DownloadedRole, bool(downloaded))
            item.setToolTip(COL_TITLE, plain(f"{entry.title}\n{entry.url}" if entry.title else entry.url))
            item.setToolTip(COL_NAME, "點兩下可修改檔名")
            item.setData(COL_TITLE, UnavailableRole, entry.url in unavailable)
            if entry.url in unavailable:
                item.setDisabled(True)
                for column in range(self.tree.columnCount()):
                    item.setToolTip(column, "私人或已刪除的影片，無法下載。")
            if downloaded:
                item.setToolTip(COL_STATUS, f"已下載：{downloaded}")
            item.setTextAlignment(COL_DURATION, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _on_item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        # 勾選整個清單時，Qt 會連無法下載的影片一起勾選：取消它
        if item.data(COL_TITLE, UnavailableRole) and item.checkState(COL_TITLE) != Qt.CheckState.Unchecked:
            item.setCheckState(COL_TITLE, Qt.CheckState.Unchecked)
        self._update_count()

    def _edit_name(self, item: QTreeWidgetItem, column: int) -> None:
        if item.data(COL_TITLE, UrlRole) and not item.data(COL_TITLE, UnavailableRole):
            self.tree.editItem(item, COL_NAME)

    def _entry_items(self) -> list[QTreeWidgetItem]:
        return self._items

    def _apply_filter(self, text: str) -> None:
        keyword = text.strip().lower()
        for item in self._entry_items():
            haystack = f"{item.text(COL_TITLE)}\n{item.text(COL_NAME)}".lower()
            item.setHidden(bool(keyword) and keyword not in haystack)

    def _set_checked(self, decide) -> None:
        self.tree.blockSignals(True)
        for item in self._entry_items():
            if not item.isHidden():
                checked = decide(item) and not item.data(COL_TITLE, UnavailableRole)
                state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                item.setCheckState(COL_TITLE, state)
        self.tree.blockSignals(False)
        self.tree.viewport().update()
        self._update_count()

    def _set_visible_checked(self, checked: bool) -> None:
        self._set_checked(lambda item: checked)

    def _select_not_downloaded(self) -> None:
        self._set_checked(lambda item: not item.data(COL_TITLE, DownloadedRole))

    def _update_count(self) -> None:
        total = sum(not item.data(COL_TITLE, UnavailableRole) for item in self._entry_items())
        count = len(self.selected_urls())
        self.count_label.setText(f"已選 {count} / {total} 部")
        text, tip = (f"加入 {count} 部", "") if count or self._empty_action is None else self._empty_action
        self.ok_button.setText(text)
        self.ok_button.setToolTip(tip)
        self.ok_button.setEnabled(count > 0 or self._empty_action is not None)

    def selected_by_group(self) -> list[list[str]]:
        """依清單分組回傳勾選的影片網址（順序與傳入的清單相同）。"""
        result = []
        for i in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(i)
            result.append([group.child(j).data(COL_TITLE, UrlRole) for j in range(group.childCount())
                           if group.child(j).checkState(COL_TITLE) == Qt.CheckState.Checked])
        return result

    def selected_urls(self) -> list[str]:
        """依清單順序回傳勾選的影片網址。"""
        return [item.data(COL_TITLE, UrlRole) for item in self._entry_items()
                if item.checkState(COL_TITLE) == Qt.CheckState.Checked]

    def custom_names(self) -> dict[str, str]:
        """使用者修改過的檔名：網址 → 新檔名（只含勾選的影片；改回原樣或清空的不算）。"""
        names = {}
        for item in self._entry_items():
            text = item.text(COL_NAME).strip()
            if (item.checkState(COL_TITLE) == Qt.CheckState.Checked and text
                    and text != (item.data(COL_TITLE, AutoNameRole) or "")):
                names[item.data(COL_TITLE, UrlRole)] = text
        return names
