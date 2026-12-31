"""下載佇列表格：資料模型、進度條與操作按鈕 delegate。"""

from __future__ import annotations

import re

from PySide6.QtCore import (
    QAbstractTableModel, QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QPersistentModelIndex, QRect, QSize,
    Qt, Signal,
)
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionButton,
    QStyleOptionProgressBar, QStyleOptionViewItem, QTableView,
)

from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus, format_eta, format_speed
from yt_media_tool.gui.safe_text import plain
from yt_media_tool.gui.theme import STATUS_COLORS

COLUMNS = ["編號", "影片名稱", "格式", "品質", "進度", "速度", "剩餘時間", "狀態", "操作"]
COL_ID, COL_TITLE, COL_FORMAT, COL_QUALITY, COL_PROGRESS, COL_SPEED, COL_ETA, COL_STATUS, COL_ACTIONS = range(9)

MIN_TITLE_WIDTH = 180
DEFAULT_WIDTHS = {COL_ID: 50, COL_FORMAT: 55, COL_QUALITY: 185, COL_PROGRESS: 120, COL_SPEED: 90, COL_ETA: 75,
                  COL_STATUS: 150, COL_ACTIONS: 150}
# 視窗較窄時依序隱藏的欄位（速度與剩餘時間仍可從進度欄的提示看到），讓「操作」按鈕不必捲動就看得到
HIDE_WHEN_NARROW = (COL_ETA, COL_ID, COL_SPEED)
NARROW_WIDTHS = {COL_QUALITY: 130, COL_PROGRESS: 95, COL_STATUS: 110, COL_ACTIONS: 132}
EMPTY_TEXT = "還沒有下載任務\n貼上 YouTube 網址，選好格式後按「加入佇列」，進度會顯示在這裡"

ACTION_CANCEL = "cancel"
ACTION_RETRY = "retry"
ACTION_OPEN = "open"
ACTION_PLAY = "play"
ACTION_LABELS = {ACTION_CANCEL: "取消", ACTION_RETRY: "重試", ACTION_PLAY: "播放", ACTION_OPEN: "開啟位置"}

TaskRole = Qt.ItemDataRole.UserRole + 1


def actions_for(task: DownloadTask) -> list[str]:
    """每列的按鈕只放當下用得到的動作；還沒有檔案時的「開啟檔案位置」仍在右鍵選單。"""
    if task.status is TaskStatus.COMPLETED:
        return [ACTION_PLAY, ACTION_OPEN]
    if task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
        return [ACTION_RETRY]
    return [ACTION_CANCEL]


def progress_text(task: DownloadTask) -> str:
    """進度欄文字；還沒開始、失敗與取消的任務不顯示「0.0%」。"""
    if task.status is TaskStatus.COMPLETED:
        return "100%"
    return f"{task.progress:.1f}%" if task.status.is_active else ""


def status_text(task: DownloadTask) -> str:
    if task.cancel_requested and not task.status.is_finished:
        return "取消中…"
    if task.status.is_active and task.stage:
        return task.stage  # 例如「取得影片資訊中」「影音合併中」「MP3 轉檔中」
    return task.status.label


def quality_text(task: DownloadTask) -> str:
    """品質欄文字；只下載片段時附上「｜片段 1:20～4:35」。"""
    text = _quality_text(task)
    return f"{text}｜{task.clip_text}" if task.is_clip else text


def _quality_text(task: DownloadTask) -> str:
    """品質欄文字：實際品質與目標相同時只顯示一次；低於目標時顯示「目標 → 實際 ⚠」
    （MP3 的實際值為原始音源位元率，例如「192 kbps → 124 kbps ⚠」）；
    影片還有更高解析度時附上「（最高 1080p）」。

    完整說明（編碼、可用解析度、原始音源位元率）見儲存格提示。
    """
    actual = task.actual_quality
    if not actual:
        return task.quality_text
    if task.media_format is MediaFormat.MP3:
        source = re.search(r"原始音源約 (\d+) kbps", actual)
        if source and "高於原始音源" in actual:
            return f"{task.quality_text} → {source.group(1)} kbps ⚠"
        return task.quality_text
    if task.media_format is MediaFormat.M4A:
        if "轉換" in actual:  # 影片沒有 AAC 音訊：不是原始音質
            return "已轉換 ⚠"
        source = re.search(r"約 (\d+) kbps", actual)
        return f"{task.quality_text}（{source.group(1)} kbps）" if source else task.quality_text
    match = re.match(r"(\d+)p", actual)
    if not match:
        return f"{task.quality_text} → {actual.split('（')[0].strip()}"
    height = int(match.group(1))
    if task.quality == "best":
        return f"{task.quality_text} → {height}p"
    if height != int(task.quality):
        return f"{task.quality_text} → {height}p" + (" ⚠" if height < int(task.quality) else "")
    highest = re.search(r"最高 (\d+)p", actual)
    if highest and int(highest.group(1)) > height:
        return f"{task.quality_text}（最高 {highest.group(1)}p）"
    return task.quality_text


class QueueTableModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tasks: list[DownloadTask] = []
        self._rows: dict[int, int] = {}

    # ---- Qt 介面 ----
    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._tasks)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        task = self._tasks[index.row()]
        col = index.column()
        if role == TaskRole:
            return task
        if role == Qt.ItemDataRole.DisplayRole:
            return {
                COL_ID: str(task.id),
                COL_TITLE: task.display_title,
                COL_FORMAT: task.media_format.label,
                COL_QUALITY: quality_text(task),
                COL_PROGRESS: progress_text(task),
                COL_SPEED: format_speed(task.speed) if task.status.is_active else "",
                COL_ETA: format_eta(task.eta) if task.status.is_active else "",
                COL_STATUS: status_text(task),
                COL_ACTIONS: "",
            }.get(col)
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == COL_TITLE:
                return plain(f"{task.display_title}\n{task.url}")
            if col == COL_QUALITY and task.actual_quality:
                return f"目標：{task.quality_text}\n實際：{task.actual_quality}"
            if col == COL_PROGRESS and task.status.is_active and task.speed:
                return f"速度：{format_speed(task.speed)}\n剩餘時間：{format_eta(task.eta) or '計算中'}"
            if col == COL_STATUS:
                return plain(task.error_message) if task.error_message else status_text(task)
        if role == Qt.ItemDataRole.ForegroundRole and col == COL_STATUS:
            return QColor(STATUS_COLORS.get(task.status.value, "#e6e9ee"))
        if role == Qt.ItemDataRole.TextAlignmentRole and col in (COL_ID, COL_FORMAT, COL_SPEED, COL_ETA):
            return int(Qt.AlignmentFlag.AlignCenter)
        return None

    # ---- 資料操作 ----
    def _reindex(self) -> None:
        self._rows = {t.id: i for i, t in enumerate(self._tasks)}  # type: ignore[misc]

    def set_tasks(self, tasks: list[DownloadTask]) -> None:
        self.beginResetModel()
        self._tasks = sorted(tasks, key=lambda t: (t.sort_order, t.id or 0))
        self._reindex()
        self.endResetModel()

    def upsert(self, task: DownloadTask) -> None:
        row = self._rows.get(task.id)  # type: ignore[arg-type]
        if row is None:
            pos = len(self._tasks)
            for i, existing in enumerate(self._tasks):
                if (existing.sort_order, existing.id or 0) > (task.sort_order, task.id or 0):
                    pos = i
                    break
            self.beginInsertRows(QModelIndex(), pos, pos)
            self._tasks.insert(pos, task)
            self._reindex()
            self.endInsertRows()
            return
        old = self._tasks[row]
        self._tasks[row] = task
        if old.sort_order != task.sort_order:
            self.set_tasks(self._tasks)
        else:
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def remove(self, task_id: int) -> None:
        row = self._rows.get(task_id)
        if row is None:
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        del self._tasks[row]
        self._reindex()
        self.endRemoveRows()

    def task_at(self, row: int) -> DownloadTask | None:
        return self._tasks[row] if 0 <= row < len(self._tasks) else None

    def row_of(self, task_id: int) -> int | None:
        return self._rows.get(task_id)

    def tasks(self) -> list[DownloadTask]:
        return list(self._tasks)


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        task: DownloadTask | None = index.data(TaskRole)
        if task is None:
            return super().paint(painter, option, index)
        if not progress_text(task):
            return None
        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(4, 5, -4, -5)
        bar.minimum, bar.maximum = 0, 1000
        bar.progress = int(task.progress * 10)
        bar.text = progress_text(task)
        bar.textVisible = True
        bar.textAlignment = Qt.AlignmentFlag.AlignCenter
        # 必須指定水平：Qt 6 以 State_Horizontal 判斷方向，沒有時會由下往上填滿
        bar.state = option.state | QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Horizontal
        bar.palette = option.palette
        if task.status is TaskStatus.COMPLETED:
            bar.palette.setColor(bar.palette.ColorRole.Highlight, QColor("#2f8a57"))
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ProgressBar, bar, painter, option.widget)
        return None


class ActionDelegate(QStyledItemDelegate):
    """在儲存格內繪製操作按鈕，點擊時發出 actionTriggered(task_id, action)。"""

    actionTriggered = Signal(int, str)
    BUTTON_SPACING = 4

    def _button_rects(self, option: QStyleOptionViewItem, task: DownloadTask) -> list[tuple[str, QRect]]:
        metrics = option.fontMetrics
        option_rect = option.rect
        x = option_rect.x() + 4
        rects = []
        for action in actions_for(task):
            width = metrics.horizontalAdvance(ACTION_LABELS[action]) + 16
            rects.append((action, QRect(x, option_rect.y() + 3, width, option_rect.height() - 6)))
            x += width + self.BUTTON_SPACING
        return rects

    def paint(self, painter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        task: DownloadTask | None = index.data(TaskRole)
        if task is None:
            return
        style = option.widget.style() if option.widget else QApplication.style()
        for action, rect in self._button_rects(option, task):
            btn = QStyleOptionButton()
            btn.rect = rect
            btn.text = ACTION_LABELS[action]
            btn.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Raised
            btn.palette = option.palette
            style.drawControl(QStyle.ControlElement.CE_PushButton, btn, painter, option.widget)

    def editorEvent(self, event: QEvent, model, option: QStyleOptionViewItem, index: QModelIndex) -> bool:
        if event.type() == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            task: DownloadTask | None = index.data(TaskRole)
            if task is not None and event.button() == Qt.MouseButton.LeftButton:
                for action, rect in self._button_rects(option, task):
                    if rect.contains(event.position().toPoint()):
                        self.actionTriggered.emit(task.id, action)
                        return True
        return super().editorEvent(event, model, option, index)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex):
        size = super().sizeHint(option, index)
        size.setWidth(170)
        return size


class QueueTableView(QTableView):
    actionTriggered = Signal(int, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.queue_model = QueueTableModel(self)
        self.setModel(self.queue_model)
        self._progress_delegate = ProgressDelegate(self)
        self._action_delegate = ActionDelegate(self)
        self._action_delegate.actionTriggered.connect(self.actionTriggered)
        self.setItemDelegateForColumn(COL_PROGRESS, self._progress_delegate)
        self.setItemDelegateForColumn(COL_ACTIONS, self._action_delegate)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setHighlightSections(False)
        self._wide_widths: dict[int, int] | None = None  # 進入窄版前的欄寬（使用者可能調整過）；None 表示目前是一般寬度
        for col, width in DEFAULT_WIDTHS.items():
            self.setColumnWidth(col, width)
        # 重新排序、暫停、重試時整個表格會重設：記住選取的任務，重設後恢復（否則連按「上移」要一直重選）
        self._saved_selection: tuple[list[int], int | None] = ([], None)
        self.queue_model.modelAboutToBeReset.connect(self._save_selection)
        self.queue_model.modelReset.connect(self._restore_selection)

    def minimumSizeHint(self) -> QSize:
        """視窗縮到最小時，至少看得到標題列與兩筆任務，而且「操作」欄不必水平捲動。
        標題列與捲軸的大小隨字型與樣式而變，因此在需要時才計算。"""
        frame = 2 * self.frameWidth() + 2
        height = self.horizontalHeader().sizeHint().height() + 2 * self.verticalHeader().defaultSectionSize() + frame
        columns = sum(NARROW_WIDTHS.get(c, w) for c, w in DEFAULT_WIDTHS.items() if c not in HIDE_WHEN_NARROW)
        width = MIN_TITLE_WIDTH + columns + self.verticalScrollBar().sizeHint().width() + frame
        return QSize(width, height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_columns()
        # 影片名稱欄平常填滿剩餘寬度；視窗太窄時固定最小寬度（改用水平捲軸），否則名稱會縮到看不見
        header = self.horizontalHeader()
        others = sum(header.sectionSize(c) for c in range(len(COLUMNS)) if c != COL_TITLE)  # 隱藏的欄位為 0
        narrow = self.viewport().width() - others < MIN_TITLE_WIDTH
        mode = QHeaderView.ResizeMode.Interactive if narrow else QHeaderView.ResizeMode.Stretch
        if header.sectionResizeMode(COL_TITLE) != mode:
            header.setSectionResizeMode(COL_TITLE, mode)
        if narrow:
            self.setColumnWidth(COL_TITLE, MIN_TITLE_WIDTH)

    def _fit_columns(self) -> None:
        """視窗較窄時隱藏次要欄位並縮小欄寬；變寬時恢復原本的欄寬。"""
        widths = self._wide_widths or {c: self.columnWidth(c) for c in range(len(COLUMNS)) if c != COL_TITLE}
        missing = MIN_TITLE_WIDTH + sum(widths.values()) - self.viewport().width()
        hidden = set()
        for col in HIDE_WHEN_NARROW:
            if missing > 0:
                hidden.add(col)
                missing -= widths[col]
        for col in HIDE_WHEN_NARROW:
            self.setColumnHidden(col, col in hidden)
        if hidden and self._wide_widths is None:
            self._wide_widths = widths
        for col, narrow in NARROW_WIDTHS.items():
            if self._wide_widths is not None:
                self.setColumnWidth(col, min(narrow, widths[col]) if missing > 0 else widths[col])
        if not hidden:
            self._wide_widths = None

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.queue_model.rowCount() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(QColor("#8a919c"))
            painter.drawText(self.viewport().rect(), int(Qt.AlignmentFlag.AlignCenter), EMPTY_TEXT)

    def _save_selection(self) -> None:
        current = self.current_task()
        self._saved_selection = (self.selected_task_ids(), current.id if current else None)

    def _restore_selection(self) -> None:
        ids, current_id = self._saved_selection
        selection = QItemSelection()
        last = len(COLUMNS) - 1
        for task_id in ids:
            row = self.queue_model.row_of(task_id)
            if row is not None:
                selection.select(self.queue_model.index(row, 0), self.queue_model.index(row, last))
        model = self.selectionModel()
        current_row = self.queue_model.row_of(current_id) if current_id is not None else None
        if current_row is not None:
            model.setCurrentIndex(self.queue_model.index(current_row, 0), QItemSelectionModel.SelectionFlag.NoUpdate)
        model.select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def selected_task_ids(self) -> list[int]:
        rows = sorted({index.row() for index in self.selectionModel().selectedRows()})
        return [t.id for r in rows if (t := self.queue_model.task_at(r)) is not None]  # type: ignore[misc]

    def current_task(self) -> DownloadTask | None:
        index = self.currentIndex()
        return self.queue_model.task_at(index.row()) if index.isValid() else None
