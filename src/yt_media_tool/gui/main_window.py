"""主視窗：網址輸入、格式選擇、下載佇列、整體進度與錯誤詳細資訊。"""

from __future__ import annotations

import dataclasses
import html
import logging
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction, QCloseEvent, QDesktopServices, QDragEnterEvent, QDropEvent, QGuiApplication, QKeySequence,
    QPainter, QPaintEvent, QResizeEvent, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QSizePolicy, QSplitter,
    QSystemTrayIcon, QTextEdit, QVBoxLayout, QWidget,
)

from yt_media_tool import APP_DISPLAY_NAME, APP_NAME, __version__
from yt_media_tool.app_context import AppContext
from yt_media_tool.core import converter, updates
from yt_media_tool.core.download_index import DownloadedIndex
from yt_media_tool.core.downloader import PlaylistEntry, PlaylistInfo
from yt_media_tool.core.local_convert import is_media_file
from yt_media_tool.core.playlist_files import PlaylistFileStore, same_folder
from yt_media_tool.core.saved_playlists import (
    UNAVAILABLE_TITLES, SavedPlaylist, SavedPlaylistStore, available_ids,
)
from yt_media_tool.core.title_cleanup import clean_playlist_title, clean_title
from yt_media_tool.core.errors import explain_error
from yt_media_tool.core.queue_manager import (
    QUEUE_STATE, TASK_ADDED, TASK_FINISHED, TASK_PROGRESS, TASK_REMOVED, TASK_UPDATED, TaskSpec,
)
from yt_media_tool.core.task_models import (
    M4A_ORIGINAL, DownloadTask, MediaFormat, TaskStatus, format_speed, parse_clock, quality_options,
)
from yt_media_tool import mcp_server
from yt_media_tool.core.url_parser import ParsedUrl, UrlKind, parse_urls
from yt_media_tool.gui.convert_dialog import ConvertDialog
from yt_media_tool.gui.history_dialog import HistoryDialog, RedownloadItem
from yt_media_tool.gui.rename_dialog import RenameDialog
from yt_media_tool.gui.playlist_dialog import PlaylistGroup, PlaylistPickerDialog
from yt_media_tool.gui.qt_bridge import QueueEventBridge
from yt_media_tool.gui.safe_text import plain
from yt_media_tool.gui.saved_playlists_dialog import SavedPlaylistsDialog
from yt_media_tool.gui.queue_table import ACTION_CANCEL, ACTION_OPEN, ACTION_PLAY, ACTION_RETRY, QueueTableView
from yt_media_tool.gui import update_dialog
from yt_media_tool.gui.settings_dialog import MAX_AUTO_DOWNLOADS, RELATIVE_FOLDER_MESSAGE, SettingsDialog
from yt_media_tool.gui.update_dialog import UpdateDialog, UpdateView
from yt_media_tool.gui.workers import BackgroundJob
from yt_media_tool.storage.settings import BOTH_FORMATS, BOTH_WITH_M4A, AppSettings
from yt_media_tool.utils.paths import replace_path_prefix, sanitize_filename
from yt_media_tool.utils import paths, system_open

log = logging.getLogger(__name__)

QUALITY_TOOLTIPS = {
    MediaFormat.MP4: "目標解析度；原始影片沒有該解析度時會取得最接近的較低解析度，並在佇列中標示實際結果。",
    MediaFormat.MP3: "目標 MP3 位元率；若原始音源位元率較低，提高輸出位元率不會提升實際音質，"
                     "佇列中會標示原始音源位元率。",
    MediaFormat.M4A: "保留 YouTube 的原始音訊，不重新壓縮；實際位元率會顯示在佇列中。",
}
Targets = list[tuple[MediaFormat, str]]  # 要下載的格式與品質；選「MP4＋MP3」時有兩項

QWIDGETSIZE_MAX = 16777215  # Qt 的「不限制大小」
COMBO_PADDING = 38  # 下拉選單文字左右的留白與箭頭
COMPACT_HEIGHT = 620  # 視窗高度低於這個值時，縮小網址框與詳細資訊欄，把空間讓給下載佇列
MAX_PLAYLIST_ITEMS = 500
PLAYLIST_RETRY_MS = 5000  # 播放清單檔寫入失敗後多久重寫一次
MAX_PLAYLIST_RETRIES = 24  # 約 2 分鐘；仍失敗時等下一首完成或下次開啟程式
MAX_INVALID_SHOWN = 8  # 「無法加入」訊息中最多列出幾個網址，避免視窗過長
PASTED_VIDEO_TITLE = "（您貼上的影片）"  # 貼上的影片不在讀到的播放清單中時，選擇對話框顯示的名稱
DISCLAIMER = (
    "本工具僅供下載您擁有權利、已獲授權或平台明確允許下載的內容。\n"
    "請遵守著作權法及 YouTube 服務條款；本工具不支援、也不會嘗試繞過 DRM 或其他存取限制。"
)


def _local_time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso


class ElidedLabel(QLabel):
    """空間不足時以「…」省略的單行文字；不會換行，也不會把視窗撐寬。text() 與提示仍是完整內容。"""

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), int(self.alignment()), text)


class _UpdateSignals(QObject):
    """背景下載更新 → 主執行緒。"""

    progress = Signal(float)
    finished = Signal(object)  # Path（成功）或 UpdateError


def overall_exclusion_note(failed: int, cancelled: int) -> str:
    """整體進度不計失敗與取消的任務；有這類任務時在進度條上註明，避免「5 筆失敗 2 筆卻顯示 87%」看不懂。"""
    parts = [f"{label} {n}" for label, n in (("失敗", failed), ("取消", cancelled)) if n]
    return f"（不計{'、'.join(parts)} 筆）" if parts else ""


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._closing = False
        self._compact = False
        self._busy_expanding = False
        self._last_completed_dir: str | None = None
        self._details_task_id: int | None = None  # 詳細資訊目前顯示的任務（同一個任務更新時保留捲動位置）
        self._batch_counts = {"completed": 0, "failed": 0}  # 自上次佇列全部結束以來的完成 / 失敗筆數
        self._tray: QSystemTrayIcon | None = None
        self._update_job: BackgroundJob | None = None
        self._convert_dialog: ConvertDialog | None = None
        self._playlist_files = PlaylistFileStore(ctx.db)
        self._saved_playlists = SavedPlaylistStore(ctx.db)
        self._playlist_checkers: set[SavedPlaylistsDialog] = set()  # 關閉後仍有清單正在讀取的視窗：讀完才釋放
        self._update_manual = False
        self._available_update: updates.LatestRelease | None = None
        self._update_thread: threading.Thread | None = None
        self._update_cancel: threading.Event | None = None
        self._update_path: Path | None = None
        self._update_error = ""
        self._update_progress = 0.0
        self._update_check_error = ""
        self._update_dialog: UpdateDialog | None = None
        self._install_view: UpdateView | None = None  # 安裝中 / 上次更新的結果
        self._install_details = ""
        self._closing_for_update = False
        self._update_signals = _UpdateSignals(self)
        self._update_signals.progress.connect(self._on_update_progress)
        self._update_signals.finished.connect(self._on_update_downloaded)
        self._jobs: set[BackgroundJob] = set()
        self._mcp_jobs: set[BackgroundJob] = set()  # 查詢 AI 助理帶入影片的頻道（與播放清單讀取分開）
        self._expand_context: tuple = ()
        self._custom_names: dict[str, str] = {}  # 選歌視窗中修改過的檔名（網址 → 檔名）
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.resize(1180, 760)
        self.setAcceptDrops(True)  # 可把瀏覽器的網址拖曳到視窗任何位置

        self.bridge = QueueEventBridge(self)
        self.bridge.event.connect(self._on_queue_event)
        ctx.queue.add_listener(self.bridge)

        self._build_menu()
        self._build_ui()
        self._apply_settings_to_ui()
        self._restore_geometry()
        self._refresh_dependency_banner()
        self.check_previous_update()  # 需在建立橫幅之後

        # 播放清單檔（.m3u8）被播放器或防毒軟體鎖住而寫入失敗時，稍後重寫
        self._playlist_retry_timer = QTimer(self, singleShot=True, interval=PLAYLIST_RETRY_MS)
        self._playlist_retry_timer.timeout.connect(self._retry_playlist_files)
        self._playlist_retries = 0
        self._idle_timer = QTimer(self, singleShot=True, interval=800)
        self._idle_timer.timeout.connect(self._check_queue_idle)
        # 切回程式時自動帶入剪貼簿中的 YouTube 網址；程式自己複製的內容不帶入
        self._last_clipboard: str | None = None
        QGuiApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)
        app = QGuiApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_application_state_changed)
        self._parse_timer = QTimer(self, singleShot=True, interval=250)
        self._parse_timer.timeout.connect(self._update_detection_summary)
        self.url_input.textChanged.connect(self._parse_timer.start)
        # AI 助理（MCP）帶入的網址：由另一個程序寫入 AppData 的收件資料夾，這裡定期取出放進輸入框
        self._mcp_timer = QTimer(self, interval=1500)
        self._mcp_timer.timeout.connect(self.check_mcp_inbox)
        self._mcp_timer.start()

    # ================= 介面建置 =================
    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("檔案(&F)")
        open_dir = QAction("開啟下載資料夾", self)
        open_dir.triggered.connect(lambda: self._open_folder(self.folder_edit.text()))
        file_menu.addAction(open_dir)
        file_menu.addSeparator()
        quit_action = QAction("結束(&X)", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        tools_menu = self.menuBar().addMenu("工具(&T)")
        settings_action = QAction("設定…", self)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)
        rename_action = QAction("整理舊檔案的歌名…", self)
        rename_action.triggered.connect(lambda: self.open_rename_dialog())
        tools_menu.addAction(rename_action)
        convert_action = QAction("本機檔案轉 MP3…", self)
        convert_action.triggered.connect(lambda: self.open_converter())
        tools_menu.addAction(convert_action)
        new_songs_action = QAction("檢查播放清單的新歌…", self)
        new_songs_action.triggered.connect(self.open_saved_playlists)
        tools_menu.addAction(new_songs_action)
        history_action = QAction("下載歷史紀錄…", self)
        history_action.triggered.connect(self.open_history)
        tools_menu.addAction(history_action)
        check_action = QAction("檢查程式元件（FFmpeg / Deno）", self)
        check_action.triggered.connect(self.show_dependency_report)
        tools_menu.addAction(check_action)

        help_menu = self.menuBar().addMenu("說明(&H)")
        self.help_action = QAction("使用說明（開啟網頁）", self)
        self.help_action.setShortcut(QKeySequence(QKeySequence.StandardKey.HelpContents))  # F1
        self.help_action.triggered.connect(self.open_help)
        help_menu.addAction(self.help_action)
        help_menu.addSeparator()
        notice = QAction("使用聲明", self)
        notice.triggered.connect(lambda: QMessageBox.information(self, "使用聲明", DISCLAIMER))
        help_menu.addAction(notice)
        check_update = QAction("檢查新版本…", self)
        check_update.triggered.connect(lambda: self.check_for_updates(manual=True))
        help_menu.addAction(check_update)
        self.log_folder_action = QAction("開啟記錄檔資料夾", self)
        self.log_folder_action.setStatusTip("下載失敗需要回報問題時，可把其中的 yt_media_tool.log 提供給開發者")
        self.log_folder_action.triggered.connect(self.open_log_folder)
        help_menu.addAction(self.log_folder_action)
        about = QAction("關於", self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

    def open_help(self) -> None:
        """以預設瀏覽器開啟使用說明（固定網址的 README）。"""
        if not QDesktopServices.openUrl(QUrl(updates.HELP_PAGE)):
            QMessageBox.information(self, "使用說明", f"無法開啟瀏覽器，請手動前往：\n{updates.HELP_PAGE}")

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)

        # 相依元件警示
        self.dependency_banner = QLabel()
        self.dependency_banner.setObjectName("warningLabel")
        self.dependency_banner.setWordWrap(True)
        self.dependency_banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.dependency_banner)

        # 新版本提醒
        self.update_banner = QLabel()
        self.update_banner.setObjectName("infoLabel")
        self.update_banner.setWordWrap(True)
        self.update_banner.setTextFormat(Qt.TextFormat.RichText)
        self.update_banner.linkActivated.connect(self._on_update_link)
        self.update_banner.hide()
        root.addWidget(self.update_banner)

        # ---- 網址輸入 ----
        url_group = QGroupBox("網址")
        url_layout = QVBoxLayout(url_group)
        self.url_input = QPlainTextEdit()
        self.url_input.setPlaceholderText(
            "貼上或從瀏覽器拖曳 YouTube 影片、Shorts 或播放清單網址；可一次貼上多行，重複網址會自動去除。\n"
            "含有播放清單的網址會列出清單中的影片，讓您勾選要下載哪些。")
        self.url_input.setMinimumHeight(56)  # 視窗很矮（高縮放比例的筆電）時可以縮小
        self.url_input.setMaximumHeight(90)
        self.url_input.setTabChangesFocus(True)  # Tab 移到下一個欄位，不在網址中插入定位字元
        self.url_input.setAccessibleName("YouTube 網址（可多行）")
        # 拖曳交給主視窗處理：一律另起一行附加，避免插入到既有網址中間
        self.url_input.setAcceptDrops(False)
        url_layout.addWidget(self.url_input)
        row = QHBoxLayout()
        paste_button = QPushButton("從剪貼簿貼上")
        paste_button.clicked.connect(self._paste_clipboard)
        clear_button = QPushButton("清空")
        clear_button.clicked.connect(self.url_input.clear)
        self.detection_label = QLabel()
        self.detection_label.setObjectName("hintLabel")
        self.clip_check = QCheckBox("只下載片段：")
        self.clip_check.setToolTip(
            "只下載影片中的一段（例如從演唱會或節目中截出一首歌），一次用於一部影片。\n"
            "時間格式：1:30、1:02:30 或秒數；開始留白表示從頭，結束留白表示到結尾。\n"
            "檔名會加上「（片段 開始-結束）」；MP4 的開頭可能提早 1～2 秒（從最近的關鍵畫面開始）。\n"
            "加入佇列後會自動取消勾選。")
        self.clip_start_edit = QLineEdit()
        self.clip_start_edit.setPlaceholderText("開始 0:00")
        self.clip_end_edit = QLineEdit()
        self.clip_end_edit.setPlaceholderText("結束（結尾）")
        self.clip_start_edit.setAccessibleName("片段開始時間")
        self.clip_end_edit.setAccessibleName("片段結束時間")
        for edit in (self.clip_start_edit, self.clip_end_edit):
            edit.setFixedWidth(96)
            edit.setEnabled(False)
            edit.returnPressed.connect(self.add_from_input)
        self.clip_check.toggled.connect(self._on_clip_toggled)
        row.addWidget(paste_button)
        row.addWidget(clear_button)
        row.addSpacing(16)
        row.addWidget(self.clip_check)
        row.addWidget(self.clip_start_edit)
        row.addWidget(QLabel("～"))
        row.addWidget(self.clip_end_edit)
        row.addStretch(1)
        row.addWidget(self.detection_label)
        url_layout.addLayout(row)
        root.addWidget(url_group)

        # ---- 格式與儲存位置 ----
        fmt_group = QGroupBox("下載格式與儲存位置")
        # 分成兩列：格式與品質、儲存位置。放在同一列時，視窗在高縮放比例的筆電上會超出螢幕
        fmt_rows = QVBoxLayout(fmt_group)
        fmt_layout, folder_layout = QHBoxLayout(), QHBoxLayout()
        fmt_rows.addLayout(fmt_layout)
        fmt_rows.addLayout(folder_layout)
        self.mp4_radio = QRadioButton("MP4 影片")
        self.mp3_radio = QRadioButton("MP3 音訊")
        self.m4a_radio = QRadioButton("M4A 原音")
        self.m4a_radio.setToolTip("直接保留 YouTube 的原始音訊，不轉成 MP3：音質不會再損失，\n"
                                  "檔案通常比 320 kbps 的 MP3 小。\n"
                                  "手機、電腦與多數播放器都能播放；少數較舊的車用音響可能不支援，這時請選 MP3。")
        self.both_radio = QRadioButton("MP4＋MP3")
        self.both_radio.setToolTip("同一部影片同時下載 MP4 影片和 MP3 音樂，會排成兩筆任務。")
        self.both_m4a_radio = QRadioButton("MP4＋M4A")
        self.both_m4a_radio.setToolTip("同一部影片同時下載 MP4 影片和 M4A 原音，會排成兩筆任務。\n"
                                       "M4A 直接保留 YouTube 的原始音訊，不轉成 MP3。")
        self.format_group = QButtonGroup(self)
        self.format_group.addButton(self.mp4_radio)
        self.format_group.addButton(self.mp3_radio)
        self.format_group.addButton(self.m4a_radio)
        self.format_group.addButton(self.both_radio)
        self.format_group.addButton(self.both_m4a_radio)
        self.format_group.buttonToggled.connect(self._on_format_toggled)
        self.quality_combo = QComboBox()
        self.mp3_quality_combo = QComboBox()  # 只在選「MP4＋MP3」時顯示；quality_combo 此時為 MP4 的解析度
        self.mp3_quality_combo.setAccessibleName("MP3 品質")
        self.mp3_quality_combo.setVisible(False)
        self.subtitles_check = QCheckBox("下載字幕")
        self.subtitles_check.setToolTip("MP4 一併下載字幕，存成與影片同名的 .srt 檔（播放器會自動載入）。\n"
                                        "優先順序：繁體中文 → 中文 → 簡體中文 → 英文；\n"
                                        "影片沒有提供字幕時，使用 YouTube 自動產生的字幕。\n"
                                        "對尚未開始下載的任務也會生效。")
        self.subtitles_check.toggled.connect(self._on_subtitles_toggled)
        self.folder_edit = QLineEdit()
        browse = QPushButton("瀏覽…")
        browse.clicked.connect(self._browse_folder)
        self.add_button = QPushButton("加入佇列")
        self.add_button.setObjectName("primaryButton")
        self.add_button.setShortcut(QKeySequence("Ctrl+Return"))
        self.add_button.clicked.connect(self.add_from_input)
        self.add_button.setToolTip("快捷鍵：Ctrl+Enter")
        keypad = QShortcut(QKeySequence("Ctrl+Enter"), self)  # 數字鍵盤的 Enter 是另一個按鍵
        keypad.activated.connect(self.add_button.animateClick)
        fmt_layout.addWidget(self.mp4_radio)
        fmt_layout.addWidget(self.mp3_radio)
        fmt_layout.addWidget(self.m4a_radio)
        fmt_layout.addWidget(self.both_radio)
        fmt_layout.addWidget(self.both_m4a_radio)
        self.quality_combo.setAccessibleName("品質")
        self.folder_edit.setAccessibleName("儲存至（下載資料夾）")
        fmt_layout.addSpacing(6)
        fmt_layout.addWidget(QLabel("品質："))
        fmt_layout.addWidget(self.quality_combo)
        fmt_layout.addWidget(self.mp3_quality_combo)
        fmt_layout.addStretch(1)
        folder_layout.addWidget(QLabel("儲存至："))
        folder_layout.addWidget(self.folder_edit, 1)
        folder_layout.addWidget(browse)
        folder_layout.addSpacing(8)
        folder_layout.addWidget(self.subtitles_check)  # 放在格式列時，小筆電的螢幕寬度不夠
        folder_layout.addSpacing(4)
        folder_layout.addWidget(self.add_button)
        root.addWidget(fmt_group)

        # ---- 佇列 ----
        self.table = QueueTableView()
        self.table.setAccessibleName("下載佇列")
        self.table.setTabKeyNavigation(False)  # Tab 離開表格到下一個元件；表格內用方向鍵移動
        self.table.actionTriggered.connect(self._on_row_action)
        self.table.doubleClicked.connect(lambda index: self.play(self.table.queue_model.task_at(index.row())))
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.selectionModel().currentRowChanged.connect(lambda *_: self._update_details())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_queue_controls())
        delete = QAction(self.table)
        delete.setShortcut(QKeySequence.StandardKey.Delete)
        delete.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.triggered.connect(self.remove_selected)
        self.table.addAction(delete)

        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("任務詳細資訊")
        self.details.setTabChangesFocus(True)
        self.details.setPlaceholderText("選取任務以檢視詳細資訊與錯誤訊息")
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        # ---- 佇列控制 ----
        controls = QHBoxLayout()
        self.pause_button = QPushButton()
        self.pause_button.clicked.connect(self._toggle_pause)
        self.cancel_all_button = QPushButton("全部取消")
        self.cancel_all_button.setObjectName("dangerButton")
        self.cancel_all_button.clicked.connect(self.cancel_all)
        self.retry_button = QPushButton("重試失敗任務")
        self.retry_button.clicked.connect(self._retry_failed)
        self.clear_button = QPushButton("清除已完成")
        self.clear_button.clicked.connect(self._clear_completed)
        self.remove_button = QPushButton("移除所選")
        self.remove_button.setToolTip("按住 Ctrl / Shift 可多選，Ctrl+A 全選；快捷鍵 Delete。\n"
                                      "只從佇列移除紀錄，不會刪除已下載的檔案；進行中的任務需先取消。")
        self.remove_button.clicked.connect(self.remove_selected)
        self.overall_label = ElidedLabel()
        self.overall_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 1000)
        self.overall_bar.setMinimumWidth(235)
        self.overall_bar.setMaximumWidth(300)
        self.overall_bar.setAccessibleName("整體進度")
        self.overall_bar.setFormat("整體 %p%")
        self.overall_bar.setToolTip("這一批下載的進度：佇列全部結束後再加入的任務算新的一批，之前已完成的不算。\n"
                                    "失敗與取消的任務不會再下載，也不算在內（進度條上會註明不計幾筆）。")
        for w in (self.pause_button, self.cancel_all_button, self.retry_button, self.clear_button,
                  self.remove_button):
            controls.addWidget(w)
        controls.addWidget(self.overall_label, 1)
        controls.addWidget(self.overall_bar, 1)
        root.addLayout(controls)

        self.setCentralWidget(central)
        self.speed_label = QLabel()
        self.statusBar().addPermanentWidget(self.speed_label)
        self._update_queue_controls()

    # ================= 設定 =================
    def _apply_settings_to_ui(self, previous: AppSettings | None = None) -> None:
        """套用設定到主視窗；有 previous 時只更新有變更的項目，保留使用者在主視窗目前的選擇。"""
        s = self.ctx.settings
        format_changed = previous is None or s.default_format != previous.default_format
        if format_changed:
            self._select_format(s.default_format)
        if format_changed or any(s.default_quality_for(fmt) != previous.default_quality_for(fmt)  # type: ignore[union-attr]
                                 for fmt in self.selected_formats()):
            self._refresh_quality_combo()
        if previous is None or s.download_dir != previous.download_dir:
            self.folder_edit.setText(s.download_dir)
        self.subtitles_check.blockSignals(True)
        self.subtitles_check.setChecked(s.download_subtitles)
        self.subtitles_check.blockSignals(False)

    def _select_format(self, value: str) -> None:
        {MediaFormat.MP3.value: self.mp3_radio, MediaFormat.M4A.value: self.m4a_radio,
         BOTH_FORMATS: self.both_radio, BOTH_WITH_M4A: self.both_m4a_radio}.get(value, self.mp4_radio).setChecked(True)

    def selected_formats(self) -> list[MediaFormat]:
        if self.both_radio.isChecked():
            return [MediaFormat.MP4, MediaFormat.MP3]
        if self.both_m4a_radio.isChecked():
            return [MediaFormat.MP4, MediaFormat.M4A]
        if self.m4a_radio.isChecked():
            return [MediaFormat.M4A]
        return [MediaFormat.MP3 if self.mp3_radio.isChecked() else MediaFormat.MP4]

    def selected_targets(self) -> Targets:
        """目前選擇的格式與品質。"""
        video_or_only, *audio = self.selected_formats()
        return [(video_or_only, self.quality_combo.currentData()),
                *((fmt, M4A_ORIGINAL if fmt is MediaFormat.M4A else self.mp3_quality_combo.currentData())
                  for fmt in audio)]

    def _on_subtitles_toggled(self, checked: bool) -> None:
        if checked != self.ctx.settings.download_subtitles:
            self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, download_subtitles=checked))

    def _on_format_toggled(self, _button: QRadioButton, checked: bool) -> None:
        if checked:  # 切換時會收到兩次（舊的取消、新的選取）
            self._refresh_quality_combo()

    def _refresh_quality_combo(self) -> None:
        settings = self.ctx.settings
        fmt, both = self.selected_formats()[0], self.both_radio.isChecked()
        self.subtitles_check.setVisible(fmt is MediaFormat.MP4)
        self.mp3_quality_combo.setVisible(both)
        self._fill_quality(self.quality_combo, quality_options(fmt), settings.default_quality_for(fmt))
        self.quality_combo.setToolTip(QUALITY_TOOLTIPS[fmt])
        if both:
            self._fill_quality(self.mp3_quality_combo, quality_options(MediaFormat.MP3),
                               settings.default_quality_for(MediaFormat.MP3))
            self.mp3_quality_combo.setToolTip(QUALITY_TOOLTIPS[MediaFormat.MP3])

    @staticmethod
    def _fill_quality(combo: QComboBox, options: dict[str, str], default: str) -> None:
        combo.clear()
        for key, label in options.items():
            combo.addItem(label, key)
        combo.setCurrentIndex(max(0, combo.findData(default)))
        # 寬度依選項文字與實際字型決定（Windows 的字型較寬）；樣式表的留白與箭頭 Qt 沒有完全算入，會截斷文字
        combo.ensurePolished()
        longest = max(combo.fontMetrics().horizontalAdvance(label) for label in options.values())
        combo.setMinimumWidth(longest + COMBO_PADDING)
        combo.setEnabled(combo.count() > 1)  # 只下載 M4A 時只有原始音質，沒有可選的項目

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.ctx.settings, self, channel_resolver=self.ctx.downloader.resolve_channel)
        if dialog.exec():
            previous = self.ctx.settings
            self.ctx.apply_settings(dialog.result_settings())
            self._apply_settings_to_ui(previous)
            self._refresh_dependency_banner()
            self.statusBar().showMessage("設定已儲存", 4000)
        dialog.deleteLater()

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "選擇下載資料夾", self.folder_edit.text() or str(Path.home()))
        if chosen:
            self.folder_edit.setText(chosen)

    # ================= 相依元件 =================
    def _refresh_dependency_banner(self) -> None:
        messages = []
        if not self.ctx.tools.available:
            messages.append("⚠ 找不到 FFmpeg / FFprobe：無法合併影音或轉換 MP3。"
                            "請重新安裝最新版，或到「工具 → 檢查程式元件」查看說明。")
        if not self.ctx.js_runtime.available:
            messages.append("⚠ 找不到 Deno（處理 YouTube 網頁用的元件）：部分影片可能只剩低畫質或無法下載，"
                            "請重新安裝最新版。")
        self.dependency_banner.setText("\n".join(messages))
        self.dependency_banner.setVisible(bool(messages))
        if self.ctx.tools.available:
            self.statusBar().showMessage(f"FFmpeg {self.ctx.tools.ffmpeg_version}（{self.ctx.tools.source}）", 5000)

    def dependency_report(self) -> str:
        tools = self.ctx.refresh_tools()
        js = self.ctx.js_runtime
        lines = []
        if tools.available:
            lines.append(f"✔ FFmpeg {tools.ffmpeg_version}（{tools.source}）\n   {tools.ffmpeg}\n   {tools.ffprobe}")
        else:
            lines.append("✘ " + converter.FFMPEG_INSTALL_GUIDE + "\n\n已搜尋：\n   " + "\n   ".join(tools.searched))
        if js.available:
            lines.append(f"✔ JavaScript 執行環境：{js.name}（{js.source}）\n   {js.path or ''}")
        else:
            lines.append("✘ " + converter.JS_RUNTIME_GUIDE)
        lines.append(f"YouTube 登入資訊（cookies）：{self.ctx.settings.cookie_config().describe()}")
        try:
            import yt_dlp.version

            lines.append(f"yt-dlp 版本：{yt_dlp.version.__version__}")
        except Exception:
            log.debug("無法取得 yt-dlp 版本", exc_info=True)
        return "\n\n".join(lines)

    def show_dependency_report(self) -> None:
        report = self.dependency_report()
        self._refresh_dependency_banner()
        QMessageBox.information(self, "程式元件", report)

    # ================= 新版本提醒與自動更新 =================
    def check_for_updates(self, manual: bool = False) -> None:
        """在背景向 GitHub 查詢最新正式版；manual 為使用者從選單手動檢查（開啟更新視窗顯示每一步與結果）。"""
        if manual:
            self._update_manual = True
            self._update_check_error = ""
            self._install_view = None
            self.open_update_dialog()
        if self._update_job is not None:
            return
        self._update_manual = manual
        job = BackgroundJob(updates.fetch_latest_release)
        job.signals.succeeded.connect(self._on_update_checked)
        job.signals.failed.connect(self._on_update_failed)
        self._update_job = job
        QThreadPool.globalInstance().start(job)
        self._refresh_update_dialog()

    def _on_update_checked(self, release: updates.LatestRelease | None) -> None:
        self._update_job = None
        manual = self._update_manual
        if self._closing:
            return
        if release is not None and updates.is_newer(release.version) and (
                manual or release.version != self.ctx.settings.skipped_update_version):
            if self._available_update is None or self._available_update.version != release.version:
                self._available_update, self._update_path, self._update_error = release, None, ""
            if updates.is_installed_build() and (manual or self.ctx.settings.auto_download_updates):
                self.start_update_download()
            self.show_update_banner()
        self._refresh_update_dialog()

    def _on_update_failed(self, exc: Exception) -> None:
        self._update_job = None
        message = str(exc) if isinstance(exc, updates.UpdateCheckError) else updates.OFFLINE_MESSAGE
        self._update_check_error = message
        if not self._closing:
            self._refresh_update_dialog()

    # ---- 更新視窗 ----
    def open_update_dialog(self) -> UpdateDialog:
        if self._update_dialog is None:
            self._update_dialog = UpdateDialog(self)
            self._update_dialog.actionRequested.connect(self._on_update_action)
        dialog = self._update_dialog
        dialog.show_view(self.update_view())
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def _refresh_update_dialog(self) -> None:
        if self._update_dialog is not None and self._update_dialog.isVisible():
            self._update_dialog.show_view(self.update_view())

    def update_view(self) -> UpdateView:
        """更新視窗目前要顯示的狀態與說明。"""
        if self._install_view is not None:
            return self._install_view
        if self._update_job is not None:
            return UpdateView(update_dialog.CHECKING, "正在向 GitHub 查詢最新版本，請稍候…")
        if self._update_check_error:
            return UpdateView(update_dialog.CHECK_FAILED, self._update_check_error)
        release = self._available_update
        if release is None or not updates.is_newer(release.version):
            return UpdateView(update_dialog.LATEST,
                              f"目前已是最新的正式版（{__version__}）。\n\n"
                              "測試版（版本名稱含 beta）只放在 GitHub 的 Releases 頁面供試用，不會自動提醒；"
                              "正式版發布後才會通知所有使用者更新。")
        head = f"有新版本 {release.version}（目前為 {__version__}）。"
        if not updates.is_installed_build():
            return UpdateView(update_dialog.PORTABLE,
                              f"{head}\n\n免安裝版請到下載頁面下載新的 zip，解壓縮後取代舊的資料夾"
                              "（設定與紀錄存在別處，不會遺失）。")
        if self._update_path is not None:
            return UpdateView(update_dialog.READY,
                              f"新版本 {release.version} 已下載完成，並通過檢查碼驗證。\n\n"
                              "按「立即安裝並重新開啟」後，程式會先關閉，接著出現安裝進度視窗，"
                              "安裝完成後自動重新開啟新版。設定、佇列與歷史紀錄都會保留。")
        if self.update_downloading():
            return UpdateView(update_dialog.DOWNLOADING,
                              f"{head}\n\n正在下載安裝程式… 可以先關閉這個視窗，下載會在背景繼續，"
                              "完成後視窗上方會出現「立即安裝並重新開啟」。", self._update_progress)
        if self._update_error:
            return UpdateView(update_dialog.DOWNLOAD_FAILED,
                              f"{self._update_error}\n\n可以按「重試」，或到下載頁面手動下載安裝程式。")
        return UpdateView(update_dialog.AVAILABLE,
                          f"{head}YouTube 改版時舊版可能無法下載，建議更新。\n\n"
                          "按「下載並安裝」會先下載並驗證安裝程式，完成後再由您決定何時安裝。")

    def _on_update_action(self, action: str) -> None:
        if action == "retry_check":
            self.check_for_updates(manual=True)
        elif action == "download":
            self.start_update_download()
            self.show_update_banner()
            self._refresh_update_dialog()
        elif action == "cancel":
            if self._update_cancel is not None:
                self._update_cancel.set()
        elif action == "install":
            self.install_update()
        elif action == "page":
            QDesktopServices.openUrl(QUrl(updates.RELEASES_PAGE))
        elif action == "copy":
            text = f"{self._install_view.message if self._install_view else ''}\n\n{self._install_details}".strip()
            QGuiApplication.clipboard().setText(text)
            self._last_clipboard = text  # 不要被當成貼上的網址
            button = self._update_dialog.button_widgets.get("copy") if self._update_dialog else None
            if button is not None:
                button.setText("已複製 ✓")

    def update_downloading(self) -> bool:
        return self._update_thread is not None and self._update_thread.is_alive()

    def start_update_download(self) -> bool:
        """在背景下載並驗證新版安裝程式；完成後顯示「立即安裝並重新開啟」。"""
        release = self._available_update
        if release is None or self.update_downloading() or self._update_path is not None:
            return False
        self._update_cancel = threading.Event()
        self._update_error, self._update_progress = "", 0.0
        signals, cancel = self._update_signals, self._update_cancel

        def work() -> None:
            try:
                path = updates.download_update(release, on_progress=signals.progress.emit, cancel=cancel)
            except updates.UpdateCancelledError as exc:
                signals.finished.emit(exc)
            except updates.UpdateError as exc:
                signals.finished.emit(exc)
            except Exception as exc:  # 意外錯誤也只顯示給使用者，不影響程式
                log.exception("下載更新失敗")
                signals.finished.emit(updates.UpdateError(f"下載更新失敗：{exc}"))
            else:
                signals.finished.emit(path)

        self._update_thread = threading.Thread(target=work, daemon=True)
        self._update_thread.start()
        return True

    def _on_update_progress(self, pct: float) -> None:
        self._update_progress = pct
        self.show_update_banner()
        self._refresh_update_dialog()

    def _on_update_downloaded(self, result: object) -> None:
        self._update_thread = None
        if isinstance(result, Path):
            self._update_path = result
        elif not isinstance(result, updates.UpdateCancelledError):
            self._update_error = str(result)
        if not self._closing:
            self.show_update_banner()
            self._refresh_update_dialog()

    def show_update_banner(self) -> None:
        release = self._available_update
        if release is None:
            return
        version = release.version
        head = f"有新版本 <b>{version}</b>（目前為 {__version__}）。"
        skip = '<a href="skip">略過這個版本</a>'
        page = '<a href="download">前往下載頁面</a>'
        if self._update_path is not None:
            text = (f"新版本 <b>{version}</b> 已下載完成並通過檢查。　"
                    f'<a href="install">立即安裝並重新開啟</a>　{skip}')
        elif self.update_downloading():
            text = f'{head}正在背景下載… {self._update_progress:.0f}%　<a href="progress">顯示進度</a>'
        elif self._update_error:
            text = (f"{head}自動下載失敗：{html.escape(self._update_error)}　"
                    f'<a href="update">重試</a>　{page}　{skip}')
        elif updates.is_installed_build():
            text = f'{head}YouTube 改版時舊版可能無法下載，建議更新。　<a href="update">下載並安裝</a>　{page}　{skip}'
        else:
            text = f"{head}免安裝版請下載新的 zip，解壓縮後取代舊的資料夾。　{page}　{skip}"
        self.update_banner.setText(text)
        self.update_banner.show()

    def check_previous_update(self) -> None:
        """上次啟動了自動更新：開啟程式後直接顯示更新成功或失敗（含原因），使用者不需要自己看記錄檔。"""
        pending = self.ctx.settings.pending_update_version
        if not pending:
            return
        self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, pending_update_version=""))
        if not updates.is_newer(pending):
            self._install_view = UpdateView(update_dialog.UPDATED,
                                            f"已成功更新到 {APP_NAME} {__version__}。\n\n"
                                            "設定、下載佇列與歷史紀錄都已保留。")
            self.statusBar().showMessage(f"已更新到 {APP_DISPLAY_NAME}", 10000)
        else:
            reason, self._install_details = updates.summarize_install_log()
            log.warning("自動更新到 %s 沒有完成（目前 %s）：%s", pending, __version__, reason)
            self._install_view = UpdateView(
                update_dialog.INSTALL_FAILED,
                f"上次要更新到 {pending}，但沒有完成（目前仍是 {__version__}）。\n\n原因：{reason}\n\n"
                "請按「下載安裝程式手動更新」，下載後執行即可（設定與紀錄不會遺失）。"
                "若問題持續，可按「複製詳細資訊」貼給開發者。")
            self.update_banner.setText(
                f"上次自動更新到 <b>{pending}</b> 沒有完成（目前仍是 {__version__}）。　"
                '<a href="details">查看原因</a>　<a href="download">前往下載頁面</a>')
            self.update_banner.show()
        QTimer.singleShot(300, self.open_update_dialog)  # 主視窗顯示後再開啟

    def _on_update_link(self, link: str) -> None:
        if link == "details":
            self.open_update_dialog()
        elif link == "download":
            QDesktopServices.openUrl(QUrl(updates.RELEASES_PAGE))
        elif link == "update":
            self.start_update_download()
            self.show_update_banner()
            self.open_update_dialog()
        elif link == "progress":
            self.open_update_dialog()
        elif link == "install":
            self.install_update()
        elif link == "skip" and self._available_update is not None:
            if self._update_cancel is not None:
                self._update_cancel.set()
            self.ctx.apply_settings(dataclasses.replace(self.ctx.settings,
                                                        skipped_update_version=self._available_update.version))
            self.update_banner.hide()

    def install_update(self) -> bool:
        """關閉程式並執行已驗證的新版安裝程式（安裝完成後由安裝程式重新開啟本程式）。"""
        setup, release = self._update_path, self._available_update
        if setup is None or release is None or not setup.is_file():
            return False
        if self._convert_dialog is not None and self._convert_dialog.is_running():
            QMessageBox.information(self, "安裝更新", "本機檔案轉 MP3 仍在進行中，請等轉檔完成或取消後再安裝更新。")
            return False
        message = f"程式將關閉並安裝 {APP_NAME} {release.version}，安裝完成後會自動重新開啟。"
        if self.ctx.queue.has_active_tasks():
            message += "\n\n目前進行中的下載會中斷，重新開啟後會排回佇列繼續下載。"
        if QMessageBox.question(self, "安裝更新", message) != QMessageBox.StandardButton.Yes:
            return False
        # 記下正在更新的版本：下次啟動時比對版本，顯示更新成功或失敗
        self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, pending_update_version=release.version))
        self._install_view = UpdateView(update_dialog.INSTALLING,
                                        f"正在啟動 {release.version} 的安裝程式…\n\n"
                                        "程式會自動關閉，接著出現安裝進度視窗；"
                                        "安裝完成後會自動重新開啟新版，並告訴您是否更新成功。")
        self.open_update_dialog()
        QApplication.processEvents()
        try:
            updates.ensure_unchanged(setup)  # 背景下載後可能隔很久才安裝：執行前再核對一次檢查碼
            updates.launch_installer(setup)
        except (OSError, updates.UpdateError) as exc:
            if not setup.is_file():  # 檔案已被判定不可信而刪除：讓使用者可以重新下載
                self._update_path = None
            self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, pending_update_version=""))
            self._install_details = ""
            self._install_view = UpdateView(update_dialog.INSTALL_FAILED,
                                            f"無法啟動安裝程式：{exc}\n\n"
                                            "請按「下載安裝程式手動更新」，下載後執行即可。")
            self._refresh_update_dialog()
            return False
        self._closing_for_update = True
        self.close()
        return True

    def _show_about(self) -> None:
        QMessageBox.about(self, "關於", f"<b>{APP_NAME}</b><br>版本 {__version__}<br><br>"
                          + DISCLAIMER.replace("\n", "<br>"))

    # ================= 網址處理 =================
    def _append_urls(self, text: str) -> None:
        current = self.url_input.toPlainText().rstrip()
        self.url_input.setPlainText(f"{current}\n{text}".strip() if current else text.strip())

    def _on_clipboard_changed(self) -> None:
        if QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive:
            # 在本程式中複製的（例如右鍵「複製網址」）：記為已處理，切回程式時不再帶入
            self._last_clipboard = QGuiApplication.clipboard().text()

    def _on_application_state_changed(self, state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            self.auto_paste_clipboard()

    def auto_paste_clipboard(self) -> int:
        """把剪貼簿中新的 YouTube 網址附加到輸入框（不自動加入佇列）。回傳帶入的網址數。"""
        if not self.ctx.settings.auto_paste_clipboard or self._closing:
            return 0
        text = QGuiApplication.clipboard().text()
        if not text or text == self._last_clipboard or len(text) > 100_000:
            return 0
        self._last_clipboard = text
        present = {p.dedupe_key for p in parse_urls(self.url_input.toPlainText()).valid}
        queued = {t.url for t in self.ctx.queue.tasks()}
        new = [p.original for p in parse_urls(text).valid
               if p.dedupe_key not in present and (p.video_url or p.playlist_url) not in queued]
        if not new:
            return 0
        self._append_urls("\n".join(new))
        self.statusBar().showMessage(f"已從剪貼簿帶入 {len(new)} 個網址，按「加入佇列」開始下載（可在設定關閉）", 8000)
        return len(new)

    def check_mcp_inbox(self) -> int:
        """處理 AI 助理（MCP）送來的網址。回傳立即放進輸入框的網址數。

        - 一般情況：只放進輸入框，由使用者按「加入佇列」。
        - 設定了「自動下載頻道」時：單支影片（每次最多 MAX_AUTO_DOWNLOADS 部）先在背景查詢所屬頻道，
          屬於白名單頻道的直接加入佇列，其餘放進輸入框（見 _on_mcp_channels_checked）。
        - 功能關閉時直接丟棄收到的請求，之後開啟也不會冒出舊的網址。
        """
        if self._closing:
            return 0
        requests = mcp_server.take_inbox()
        if not requests or not self.ctx.settings.mcp_enabled:
            return 0
        whitelist = {c["id"] for c in self.ctx.settings.mcp_auto_channels}
        to_input: list[str] = []
        candidates: list[tuple[ParsedUrl, dict]] = []
        for request in requests:
            pending = self.url_input.toPlainText() + "\n" + "\n".join(to_input)
            present = {p.dedupe_key for p in parse_urls(pending).valid}
            for parsed in parse_urls("\n".join(request["urls"])).valid:
                if parsed.dedupe_key in present:
                    continue
                present.add(parsed.dedupe_key)
                if (whitelist and parsed.kind in (UrlKind.VIDEO, UrlKind.SHORTS)
                        and len(candidates) < MAX_AUTO_DOWNLOADS):
                    candidates.append((parsed, request))
                else:  # 播放清單一律讓使用者在選歌視窗勾選
                    to_input.append(parsed.original)
        client = next((r["client"] for r in requests if r["client"]), "")
        choice = next(((r["format"], mcp_server.valid_quality(r["format"], r["quality"]))
                       for r in requests if r["format"]), None)
        if candidates:
            self._check_mcp_channels(candidates, client)
        return self._put_mcp_urls_in_input(to_input, client, choice)

    def _put_mcp_urls_in_input(self, urls: list[str], client: str, choice: tuple[str, str | None] | None,
                               auto_note: str = "") -> int:
        if urls:
            self._append_urls("\n".join(urls))
            if choice is not None:  # 預先選好 AI 助理指定的格式與品質；使用者仍可在加入前修改
                self._select_format(choice[0])
                if choice[1] is not None:
                    self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(choice[1])))
        if urls or auto_note:
            who = plain(client) if client else "AI 助理"
            parts = ([auto_note] if auto_note else []) + (
                [f"{len(urls)} 個網址放進輸入框，請確認後按「加入佇列」"] if urls else [])
            self.statusBar().showMessage(f"{who}：" + "；".join(parts), 15000)
            QApplication.alert(self)  # 程式不在前景時讓工作列閃爍，提醒使用者
        return len(urls)

    def _check_mcp_channels(self, candidates: list[tuple[ParsedUrl, dict]], client: str) -> None:
        downloader = self.ctx.downloader

        def work() -> list[tuple[ParsedUrl, dict, str]]:
            results = []
            for parsed, request in candidates:
                try:
                    channel = downloader.video_channel(parsed.video_url)
                except Exception:  # 讀不到頻道就當作不在白名單，交給使用者確認
                    log.info("無法讀取影片所屬頻道：%s", parsed.video_url, exc_info=True)
                    channel = None
                results.append((parsed, request, channel.channel_id if channel else ""))
            return results

        job = BackgroundJob(work)
        job.signals.succeeded.connect(lambda results, c=client, j=job: self._on_mcp_channels_checked(results, c, j))
        job.signals.failed.connect(lambda exc, c=client, j=job: self._on_mcp_channels_checked(
            [(p, r, "") for p, r in candidates], c, j))
        self._mcp_jobs.add(job)
        QThreadPool.globalInstance().start(job)

    def _on_mcp_channels_checked(self, results: list[tuple[ParsedUrl, dict, str]], client: str,
                                 job: BackgroundJob | None = None) -> None:
        self._mcp_jobs.discard(job)
        if self._closing:
            return
        settings = self.ctx.settings
        whitelist = {c["id"] for c in settings.mcp_auto_channels} if settings.mcp_enabled else set()
        index = self.downloaded_index()
        queued = {(t.url, t.media_format) for t in self.ctx.queue.tasks() if not t.status.is_finished}
        to_input, specs, skipped, videos = [], [], 0, 0
        choice = None
        for parsed, request, channel_id in results:
            formats = [MediaFormat(request["format"])] if request["format"] else settings.default_formats()
            if channel_id not in whitelist or not self.ctx.current_tools().available:
                to_input.append(parsed.original)
                if request["format"]:
                    choice = (request["format"], mcp_server.valid_quality(request["format"], request["quality"]))
                continue
            url = parsed.video_url or parsed.original
            wanted = [f for f in formats if (url, f) not in queued and index.find(url, f) is None]
            if not wanted:
                skipped += 1  # 已在佇列或已經下載過（檔案還在）：不重複下載
                continue
            videos += 1
            for fmt in wanted:
                quality = mcp_server.valid_quality(fmt.value, request["quality"]) or settings.default_quality_for(fmt)
                specs.append(TaskSpec(url, fmt, quality, settings.download_dir))
                queued.add((url, fmt))
        auto_note = ""
        if specs:
            try:
                Path(settings.download_dir).mkdir(parents=True, exist_ok=True)
                self.ctx.queue.add_tasks(specs)
                auto_note = f"已自動加入 {videos} 部影片到佇列（自動下載頻道）"
                if self.ctx.queue.is_paused:
                    auto_note += "，佇列目前暫停中"
            except (OSError, RuntimeError):
                log.warning("無法自動加入 AI 助理的影片", exc_info=True)
                to_input += list(dict.fromkeys(s.url for s in specs))
        if skipped:
            auto_note += ("；" if auto_note else "") + f"{skipped} 部已下載過或已在佇列中，已略過"
        self._put_mcp_urls_in_input(to_input, client, choice, auto_note)

    def _paste_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text()
        if text:
            self._append_urls(text)

    @staticmethod
    def _dropped_text(mime) -> str:
        if mime.hasUrls():
            return "\n".join(u.toString() for u in mime.urls() if u.scheme() in ("http", "https"))
        return mime.text() if mime.hasText() else ""

    @staticmethod
    def _dropped_media_files(mime) -> list[Path]:
        if not mime.hasUrls():
            return []
        return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and is_media_file(Path(u.toLocalFile()))]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._dropped_text(event.mimeData()).strip() or self._dropped_media_files(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        files = self._dropped_media_files(event.mimeData())
        if files:
            # 拖進來的是電腦裡的影音檔：開啟「本機檔案轉 MP3」
            event.acceptProposedAction()
            self.open_converter(files)
            return
        text = self._dropped_text(event.mimeData()).strip()
        if not text:
            return
        event.acceptProposedAction()
        self._append_urls(text)
        self.url_input.setFocus()
        count = len(parse_urls(text).valid)
        message = (f"已加入 {count} 個網址到輸入框，按「加入佇列」開始下載" if count
                   else "拖曳的內容中沒有可辨識的 YouTube 網址")
        self.statusBar().showMessage(message, 6000)

    def _update_detection_summary(self) -> None:
        result = parse_urls(self.url_input.toPlainText())
        if not result.valid and not result.invalid:
            self.detection_label.clear()
            return
        counts: dict[str, int] = {}
        for item in result.valid:
            counts[item.kind.label] = counts.get(item.kind.label, 0) + 1
        parts = [f"{label} {n}" for label, n in counts.items()]
        if result.invalid:
            parts.append(f"不支援 {len(result.invalid)}")
        if result.duplicates:
            parts.append(f"重複 {len(result.duplicates)}")
        self.detection_label.setText("偵測到：" + "、".join(parts))

    def _on_clip_toggled(self, checked: bool) -> None:
        for edit in (self.clip_start_edit, self.clip_end_edit):
            edit.setEnabled(checked)
        if checked:
            self.clip_start_edit.setFocus()

    def _reset_clip(self) -> None:
        self.clip_check.setChecked(False)
        self.clip_start_edit.clear()
        self.clip_end_edit.clear()

    def clip_range(self) -> tuple[float | None, float | None] | None:
        """「只下載片段」的時間範圍；未勾選時回傳 None。格式錯誤時 ValueError（訊息可直接顯示）。"""
        if not self.clip_check.isChecked():
            return None
        start = parse_clock(self.clip_start_edit.text())
        end = parse_clock(self.clip_end_edit.text())
        if start is None and end is None:
            raise ValueError("請輸入片段的開始或結束時間（例如 1:30），或取消勾選「只下載片段」。")
        if start is not None and end is not None and end <= start:
            raise ValueError("片段的結束時間必須晚於開始時間。")
        if start == 0:
            start = None
        return start, end

    def _ensure_output_dir(self) -> str | None:
        folder = self.folder_edit.text().strip()
        if not folder:
            QMessageBox.warning(self, "下載資料夾", "請先選擇下載資料夾。")
            return None
        if not Path(folder).is_absolute():
            QMessageBox.warning(self, "下載資料夾", RELATIVE_FOLDER_MESSAGE.format(folder=folder))
            return None
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "下載資料夾", f"無法使用此資料夾：\n{folder}\n\n{explain_error(exc)}")
            return None
        folder = str(Path(folder))
        if folder != self.ctx.settings.download_dir:
            # 記住使用者選的資料夾，下次開啟程式時沿用
            self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, download_dir=folder))
        return folder

    def add_from_input(self) -> None:
        if self._busy_expanding:
            return
        result = parse_urls(self.url_input.toPlainText())
        notes: list[str] = []
        if result.invalid:
            shown = result.invalid[:MAX_INVALID_SHOWN]
            more = len(result.invalid) - len(shown)
            notes.append("以下網址無法加入：\n"
                         + "\n".join(f"• {i.original}\n   原因：{i.reason}" for i in shown)
                         + (f"\n…等共 {len(result.invalid)} 個" if more > 0 else ""))
        if result.duplicates:
            notes.append(f"已略過 {len(result.duplicates)} 個重複網址。")
        if not result.valid:
            if not notes:  # 一起貼上的一般文字（歌名、留言）不當成錯誤列出，只在完全沒有網址時提醒
                notes.append("輸入的內容中找不到 YouTube 網址。\n請貼上影片、Shorts 或播放清單的網址"
                             "（例如 https://www.youtube.com/watch?v=…）。" if result.ignored
                             else "請先輸入 YouTube 網址。")
            QMessageBox.warning(self, "無法加入", plain("\n\n".join(notes)))
            return
        try:
            clip = self.clip_range()
        except ValueError as exc:
            QMessageBox.warning(self, "只下載片段", str(exc))
            return
        if clip is not None and (len(result.valid) != 1 or result.valid[0].kind is UrlKind.PLAYLIST):
            QMessageBox.warning(self, "只下載片段",
                                "「只下載片段」一次只能用於一部影片（不能用於整個播放清單）。\n"
                                "請只貼上一個影片網址，或取消勾選「只下載片段」。")
            return
        if not self.ctx.current_tools().available:
            self._refresh_dependency_banner()
            QMessageBox.warning(self, "缺少 FFmpeg", converter.FFMPEG_INSTALL_GUIDE)
            return
        output_dir = self._ensure_output_dir()
        if output_dir is None:
            return

        singles: list[str] = []
        playlists: list[ParsedUrl] = []
        for item in result.valid:
            if item.kind in (UrlKind.PLAYLIST, UrlKind.VIDEO_IN_PLAYLIST):
                playlists.append(item)  # 讀取清單後讓使用者勾選要下載的影片
            else:
                singles.append(item.video_url)  # type: ignore[arg-type]

        targets = self.selected_targets()
        if clip is not None:
            # 片段：只下載貼上的那一部影片（網址含播放清單時也不展開清單）
            if self._finish_add([result.valid[0].video_url], targets, output_dir, notes,  # type: ignore[list-item]
                                clip=clip):
                self._reset_clip()
            return
        if playlists:
            self._expand_playlists(playlists, singles, targets, output_dir, notes)
        else:
            self._finish_add(singles, targets, output_dir, notes)

    def _expand_playlists(self, playlists: list[ParsedUrl], singles: list[str], targets: Targets,
                          output_dir: str, notes: list[str]) -> None:
        downloader = self.ctx.downloader

        def work() -> list[tuple[ParsedUrl, PlaylistInfo | Exception]]:
            results: list[tuple[ParsedUrl, PlaylistInfo | Exception]] = []
            for item in playlists:
                try:
                    results.append((item, downloader.extract_playlist(item.playlist_source_url, MAX_PLAYLIST_ITEMS)))
                except Exception as exc:  # noqa: BLE001
                    results.append((item, exc))
            return results

        self._set_expanding(True)
        self._expand_context = (singles, targets, output_dir, notes)
        job = BackgroundJob(work)
        # 連接到 QObject 的方法（而非 lambda），確保結果在主執行緒處理；並保留 job 參照直到完成
        job.signals.succeeded.connect(self._on_playlists_expanded)
        job.signals.failed.connect(self._on_playlists_failed)
        self._jobs.add(job)
        QThreadPool.globalInstance().start(job)

    def _on_playlists_failed(self, exc: Exception) -> None:
        self._jobs.clear()
        self._set_expanding(False)
        QMessageBox.warning(self, "播放清單", plain(explain_error(exc)))

    def _set_expanding(self, busy: bool) -> None:
        self._busy_expanding = busy
        self.add_button.setEnabled(not busy)
        self.add_button.setText("讀取播放清單中…" if busy else "加入佇列")
        if busy:
            self.statusBar().showMessage("正在讀取播放清單內容…")
        else:
            self.statusBar().clearMessage()

    def _on_playlists_expanded(self, results) -> None:
        self._jobs.clear()
        self._set_expanding(False)
        singles, targets, output_dir, notes = self._expand_context
        if self._closing:
            return
        groups: list[PlaylistGroup] = []
        for item, outcome in results:
            if isinstance(outcome, Exception):
                notes.append(f"• 無法讀取播放清單 {item.original}\n   {explain_error(outcome)}")
                if item.kind is UrlKind.VIDEO_IN_PLAYLIST:
                    singles.append(item.video_url)
                continue
            title = outcome.title or item.playlist_id or ""
            entries = list(outcome.entries)
            preselect = item.video_id if item.kind is UrlKind.VIDEO_IN_PLAYLIST else None
            if preselect and not any(e.video_id == preselect for e in entries):
                # 貼上的影片不在讀到的清單中（例如超過上限）：放在最前面，避免使用者想要的影片消失
                entries.insert(0, PlaylistEntry(item.video_url or "", PASTED_VIDEO_TITLE, preselect))
            if not entries:
                notes.append(f"• 播放清單「{title}」中沒有可下載的影片。")
                continue
            groups.append(PlaylistGroup(title, entries, preselect, outcome.truncated,
                                        playlist_id=item.playlist_id or ""))
        if groups:
            index = self.downloaded_index()
            for group in groups:
                self._fill_group(group, targets, index)
        folders: dict[str, str] = {}
        titles = {e.url: e.title for g in groups for e in g.entries if e.title and e.title != PASTED_VIDEO_TITLE}
        picked: set[str] = set()
        have: set[tuple[str, MediaFormat]] = set()
        remembered = 0
        if groups:
            self._custom_names = {}
            chosen = self.choose_playlist_entries(groups, output_dir)
            if chosen is None:
                notes.append("已取消加入播放清單中的影片。")
            else:
                only_remember = not any(chosen)  # 沒有勾選任何影片：按的是「只記住清單」
                for group, urls in zip(groups, chosen, strict=True):
                    if not urls:
                        if only_remember or group.all_downloaded():
                            remembered += self._remember_without_download(group, output_dir, targets)
                        continue
                    folder = self._playlist_folder(output_dir, group, urls)
                    for url in urls:
                        singles.append(url)
                        picked.add(url)
                        if folder:
                            folders.setdefault(url, folder)
                    group_have = self._already_have(group, urls, targets)
                    have |= group_have
                    self._add_playlist_batches(group, urls, folder or output_dir, targets, group_have)
                    remembered += self._remember_playlist(group, urls, folder or output_dir, targets)
        self._finish_add(singles, targets, output_dir, notes, folders=folders, titles=titles,
                         names=self._custom_names, confirmed=picked, have=have,
                         status_note="已記住播放清單，之後可用「工具 → 檢查播放清單的新歌」" if remembered else "")

    def _fill_group(self, group: PlaylistGroup, targets: Targets, index: DownloadedIndex) -> None:
        """填入選歌視窗要顯示的預計檔名，以及每部影片已下載過哪些格式。"""
        group.names = {e.url: self.planned_name(e, targets[0][0]) for e in group.entries
                       if e.title != PASTED_VIDEO_TITLE and e.title not in UNAVAILABLE_TITLES}
        group.files = {fmt.value: {} for fmt, _ in targets}
        for url in group.all_urls():
            for fmt, _ in targets:
                if (found := index.find(url, fmt)) is not None:
                    group.files[fmt.value][url] = str(found)
            existing = [fmt for fmt, _ in targets if url in group.files[fmt.value]]
            if len(existing) == len(targets):
                group.downloaded[url] = group.files[existing[0].value][url]
            elif existing:
                group.partial[url] = "已有 " + "、".join(fmt.label for fmt in existing)

    @staticmethod
    def _already_have(group: PlaylistGroup, urls: list[str], targets: Targets) -> set[tuple[str, MediaFormat]]:
        """勾選的影片中已有其中一種格式的：只補下載還缺的格式（全部都有而仍勾選時，表示要重新下載）。"""
        return {(url, fmt) for url in urls if url in group.partial
                for fmt, _ in targets if url in group.files[fmt.value]}

    def _remember_playlist(self, group: PlaylistGroup, urls: list[str], folder: str, targets: Targets) -> bool:
        """記住這個播放清單，之後可檢查新歌；只下載其中一首或 YouTube 自動產生的合輯不記。"""
        if len(urls) < 2 and group.preselect_video_id is not None:
            return False
        return self._save_playlist(group, folder, targets)

    def _remember_without_download(self, group: PlaylistGroup, output_dir: str, targets: Targets) -> bool:
        """清單中的歌都已經下載過（或使用者按「只記住清單」）：不下載，只記住清單供日後檢查新歌。"""
        folder = self._playlist_subfolder(output_dir, group) or output_dir
        try:
            # 先建立資料夾：開啟程式時，資料夾不存在的清單會被當成已刪除而移除
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError:
            log.warning("無法建立播放清單資料夾 %s", folder, exc_info=True)
        return self._save_playlist(group, folder, targets)

    def _save_playlist(self, group: PlaylistGroup, folder: str, targets: Targets) -> bool:
        if not group.can_remember():
            return False
        try:
            self._saved_playlists.remember(SavedPlaylist(
                group.playlist_id, group.title, [[fmt.value, quality] for fmt, quality in targets], folder,
                available_ids(e for e in group.entries if e.title != PASTED_VIDEO_TITLE)))
        except Exception:  # 附加功能：失敗時不影響下載
            log.warning("無法記住播放清單", exc_info=True)
            return False
        return True

    def downloaded_index(self) -> DownloadedIndex:
        try:
            return DownloadedIndex(self.ctx.db.completed_downloads())
        except Exception:  # 判斷「已下載過」只是輔助功能，失敗時當作都沒下載過
            log.warning("無法讀取下載紀錄", exc_info=True)
            return DownloadedIndex([])

    def planned_name(self, entry: PlaylistEntry, fmt: MediaFormat) -> str:
        """選歌視窗顯示的預計檔名（與下載時的歌名整理規則相同；下載時有 YouTube 歌曲資訊會以其為準）。"""
        if not entry.title:
            return ""
        if self.ctx.settings.clean_titles:
            cleaned = clean_title({"title": entry.title, "channel": entry.channel},
                                  channel_fallback=fmt.is_audio)
            if cleaned is not None:
                return sanitize_filename(cleaned.display)
        return sanitize_filename(entry.title)

    def _add_playlist_batches(self, group: PlaylistGroup, urls: list[str], folder: str, targets: Targets,
                              have: set[tuple[str, MediaFormat]]) -> None:
        """記錄播放清單檔（.m3u8）批次，每種格式一個；同一個資料夾中已下載過的歌也列入，清單才會完整（播放清單同步）。"""
        if not self.ctx.settings.playlist_m3u:
            return
        for fmt, _ in targets:
            chosen = {url for url in urls if (url, fmt) not in have}
            known = {url: Path(path).name for url, path in group.files[fmt.value].items()
                     if url not in chosen and same_folder(str(Path(path).parent), folder)}
            ordered = [url for url in group.all_urls() if url in chosen or url in known]
            try:
                self._playlist_files.add_batch(folder, group.title, fmt.value, ordered, known_files=known,
                                               name_suffix=f"（{fmt.label}）" if len(targets) > 1 else "")
            except Exception:
                log.warning("無法記錄播放清單檔", exc_info=True)

    def _playlist_folder(self, output_dir: str, group: PlaylistGroup, urls: list[str]) -> str | None:
        """播放清單的影片存到以清單名稱命名的子資料夾；只下載貼上的那一支影片時不另建資料夾。"""
        if group.preselect_video_id and len(urls) == 1:
            entry = next((e for e in group.entries if e.url == urls[0]), None)
            if entry is not None and entry.video_id == group.preselect_video_id:
                return None
        return self._playlist_subfolder(output_dir, group)

    def _playlist_subfolder(self, output_dir: str, group: PlaylistGroup) -> str | None:
        """以清單名稱命名的子資料夾；設定中關閉時回傳 None。"""
        if not self.ctx.settings.playlist_subfolder:
            return None
        # YouTube 合輯的標題是「Mix - <第一首的完整標題>」：整理成「合輯 - 演出者 - 歌名」當資料夾名稱
        return str(Path(output_dir) / sanitize_filename(clean_playlist_title(group.title) or "播放清單"))

    def choose_playlist_entries(self, groups: list[PlaylistGroup], output_dir: str = "",
                                new_only: bool = False) -> list[list[str]] | None:
        """顯示播放清單選擇對話框；依清單回傳勾選的影片網址，取消時回傳 None。new_only：只列出新歌（檢查新歌）。"""
        folder = output_dir or self.folder_edit.text()
        if new_only:
            destination = "儲存位置：各播放清單原本的資料夾"
        elif self.ctx.settings.playlist_subfolder:
            destination = f"儲存位置：{Path(folder) / '（清單名稱）'}（只下載貼上的那一支時存在 {folder}）"
        else:
            destination = f"儲存位置：{folder}"
        dialog = PlaylistPickerDialog(groups, MAX_PLAYLIST_ITEMS, self, destination=destination, new_only=new_only)
        accepted = dialog.exec()
        names, selected = dialog.custom_names(), dialog.selected_by_group()
        dialog.deleteLater()
        if not accepted:
            return None
        self._custom_names = names
        return selected

    # ================= 檢查播放清單的新歌 =================
    def open_saved_playlists(self) -> None:
        downloader = self.ctx.downloader
        dialog = SavedPlaylistsDialog(
            self._saved_playlists, lambda url: downloader.extract_playlist(url, MAX_PLAYLIST_ITEMS),
            lambda playlist, info: len(playlist.new_entries(info.entries, self.downloaded_index())),
            self.add_new_songs, self)
        self._playlist_checkers.add(dialog)
        dialog.idle.connect(self._release_playlist_checkers)
        dialog.exec()
        self._release_playlist_checkers()

    def _release_playlist_checkers(self) -> None:
        for dialog in [d for d in self._playlist_checkers if d.is_closed() and not d.is_checking()]:
            self._playlist_checkers.discard(dialog)
            dialog.deleteLater()

    def add_new_songs(self, found: list[tuple[SavedPlaylist, PlaylistInfo]]) -> int | None:
        """讓使用者挑選各清單的新歌並加入佇列（沿用各清單原本的格式、品質與資料夾）。
        回傳加入的任務筆數（全部略過時為 0）；取消或無法加入時回傳 None。"""
        if not self.ctx.current_tools().available:
            self._refresh_dependency_banner()
            QMessageBox.warning(self, "缺少 FFmpeg", converter.FFMPEG_INSTALL_GUIDE)
            return None
        index = self.downloaded_index()
        ready: list[tuple[SavedPlaylist, PlaylistInfo, PlaylistGroup]] = []
        for playlist, info in found:
            group = PlaylistGroup(playlist.title, playlist.new_entries(info.entries, index), None, info.truncated,
                                  order=[e.url for e in info.entries], playlist_id=playlist.playlist_id)
            if group.entries:
                self._fill_group(group, playlist.targets, index)
                ready.append((playlist, info, group))
        if not ready:
            return 0  # 檢查之後已經從其他地方下載了
        self._custom_names = {}
        chosen = self.choose_playlist_entries([group for *_, group in ready], "", True)
        if chosen is None:
            return None
        notes: list[str] = []
        specs: list[TaskSpec] = []
        skipped = 0
        for (playlist, info, group), urls in zip(ready, chosen, strict=True):
            if urls:
                try:
                    Path(playlist.folder).mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    notes.append(f"• 播放清單「{playlist.title}」的資料夾無法使用，沒有加入：\n"
                                 f"   {playlist.folder}\n   {explain_error(exc)}")
                    continue  # 不標記為看過，之後可再檢查
                have = self._already_have(group, urls, playlist.targets)
                made, repeated = self._make_specs(urls, playlist.targets, playlist.folder,
                                                  titles={e.url: e.title for e in group.entries if e.title},
                                                  names=self._custom_names, have=have, pending=specs)
                specs += made
                skipped += repeated
                self._add_playlist_batches(group, urls, playlist.folder, playlist.targets, have)
            self._saved_playlists.mark_checked(playlist.key, available_ids(info.entries))
        if skipped:
            notes.append(f"已略過 {skipped} 個已在佇列中的相同任務。")
        return len(self._commit_specs(specs, notes, clear_input=False))

    def open_converter(self, files: list[Path] | None = None) -> ConvertDialog:
        """開啟「本機檔案轉 MP3」（非強制回應視窗，轉檔時仍可操作主視窗）。"""
        if self._convert_dialog is None or not self._convert_dialog.isVisible():
            if self._convert_dialog is not None:
                self._convert_dialog.deleteLater()
            self._convert_dialog = ConvertDialog(self.ctx.current_tools(), self.ctx.settings.default_mp3_quality, self)
        dialog = self._convert_dialog
        if files and not dialog.is_running():
            dialog.add_files(files)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def open_rename_dialog(self) -> RenameDialog:
        """整理舊檔案的歌名（預設掃描目前的下載資料夾）。"""
        dialog = RenameDialog(self.folder_edit.text(), self, on_renamed=self.on_files_renamed)
        dialog.finished.connect(dialog.deleteLater)
        dialog.show()
        dialog.scan()
        return dialog

    def on_files_renamed(self, pairs: list[tuple[Path, Path]]) -> None:
        """檔案改名後同步佇列、歷史紀錄與播放清單紀錄中的檔名。"""
        for old, new in pairs:
            if new.is_dir():
                self._on_folder_renamed(old, new)
                continue
            self.ctx.queue.rename_output_path(str(old), str(new))
            try:
                self._playlist_files.rename_file(str(old.parent), old.name, new.name)
            except Exception:  # 播放清單紀錄只是附加資訊
                log.warning("無法更新播放清單紀錄", exc_info=True)
        self._update_details()

    def _on_folder_renamed(self, old: Path, new: Path) -> None:
        self.ctx.queue.rename_folder(str(old), str(new))
        try:
            self._playlist_files.rename_folder(str(old), str(new))
            self._saved_playlists.rename_folder(str(old), str(new))
        except Exception:
            log.warning("無法更新播放清單紀錄", exc_info=True)
        moved = replace_path_prefix(self.folder_edit.text(), str(old), str(new))
        if moved:  # 「儲存至」就是（或位於）被改名的資料夾
            self.folder_edit.setText(moved)
        saved = replace_path_prefix(self.ctx.settings.download_dir, str(old), str(new))
        if saved:
            self.ctx.apply_settings(dataclasses.replace(self.ctx.settings, download_dir=saved))

    def open_history(self) -> None:
        dialog = HistoryDialog(self.ctx.db, self, on_redownload=self.redownload)
        dialog.exec()
        dialog.deleteLater()  # 以主視窗為 parent 的對話框不會自動釋放，反覆開啟會一直占用記憶體

    def redownload(self, items: list[RedownloadItem]) -> tuple[int, int] | None:
        """從歷史紀錄重新下載：以相同格式與品質加入佇列，存到目前的下載資料夾。

        一次選多筆時，檔案還在的先詢問是否略過（例如誤刪部分檔案後全選重新下載）；只選一筆時不詢問。
        回傳（加入的筆數, 略過的筆數）；無法加入或使用者取消時回傳 None。"""
        if not self.ctx.current_tools().available:
            self._refresh_dependency_banner()
            QMessageBox.warning(self, "缺少 FFmpeg", converter.FFMPEG_INSTALL_GUIDE)
            return None
        output_dir = self._ensure_output_dir()
        if output_dir is None:
            return None
        specs: list[TaskSpec] = []
        skipped = 0
        for item in items:
            made, repeated = self._make_specs([item.url], [(item.media_format, item.quality)], output_dir,
                                              titles={item.url: item.title}, pending=specs)
            specs += made
            skipped += repeated
        if len(items) > 1 and specs:
            existing = self._confirm_already_downloaded(specs)
            if existing is None:
                return None
            specs = [s for s in specs if s not in existing]
            skipped += len(existing)
        return len(self._commit_specs(specs, [], clear_input=False)), skipped

    def _finish_add(self, urls: list[str], targets: Targets, output_dir: str,
                    notes: list[str], clear_input: bool = True, folders: dict[str, str] | None = None,
                    titles: dict[str, str] | None = None, names: dict[str, str] | None = None,
                    clip: tuple[float | None, float | None] | None = None, check_downloaded: bool = True,
                    confirmed: set[str] | None = None, have: set[tuple[str, MediaFormat]] | None = None,
                    status_note: str = "") -> list[DownloadTask]:
        """加入佇列；folders 可為個別網址指定儲存資料夾（例如播放清單子資料夾），
        titles 為已知的影片名稱（下載開始前就能在佇列中顯示，開始下載後以實際名稱更新），
        names 為使用者修改過的檔名，clip 為只下載片段的（開始, 結束）秒數。
        check_downloaded：已下載過（檔案還在）的影片先詢問；confirmed 中的網址（已在選歌視窗確認）不再詢問。
        have：已經有的（網址, 格式），不再下載；status_note：加入後附加在狀態列的說明。"""
        specs, skipped = self._make_specs(urls, targets, output_dir, folders, titles, names, clip, have)
        if skipped:
            notes.append(f"已略過 {skipped} 個已在佇列中的相同任務。")
        if check_downloaded and clip is None and specs:
            unchecked = [s for s in specs if s.url not in (confirmed or set())]
            if unchecked:
                decided = self._confirm_already_downloaded(unchecked)
                if decided is None:
                    return []
                specs = [s for s in specs if s not in decided]
                if decided:
                    unit = "部" if len(targets) == 1 else "個"
                    notes.append(f"已略過 {len(decided)} {unit}已經下載過的{'影片' if len(targets) == 1 else '檔案'}。")
        return self._commit_specs(specs, notes, clear_input, status_note)

    def _make_specs(self, urls: list[str], targets: Targets, output_dir: str, folders: dict[str, str] | None = None,
                    titles: dict[str, str] | None = None, names: dict[str, str] | None = None,
                    clip: tuple[float | None, float | None] | None = None,
                    have: set[tuple[str, MediaFormat]] | None = None,
                    pending: list[TaskSpec] | None = None) -> tuple[list[TaskSpec], int]:
        """網址 × 格式 → 任務；回傳（任務, 略過的筆數）。pending：同一次操作中已準備加入的任務。

        去除重複（播放清單展開後可能與單一網址重複）並略過佇列中尚未完成的相同任務。"""
        clip_start, clip_end = clip or (None, None)
        existing = {(t.url, t.media_format, t.quality, t.output_dir, t.clip_start, t.clip_end)
                    for t in [*(t for t in self.ctx.queue.tasks() if not t.status.is_finished), *(pending or [])]}
        seen: set[str] = set()
        specs: list[TaskSpec] = []
        skipped = 0
        for url in urls:
            parsed = parse_urls(url).valid
            key = parsed[0].dedupe_key if parsed else url
            if key in seen:
                continue
            seen.add(key)
            target = (folders or {}).get(url, output_dir)
            for fmt, quality in targets:
                if (url, fmt) in (have or set()):
                    continue
                if (url, fmt, quality, target, clip_start, clip_end) in existing:
                    skipped += 1
                    continue
                specs.append(TaskSpec(url=url, media_format=fmt, quality=quality, output_dir=target,
                                      title=(titles or {}).get(url, ""), file_name=(names or {}).get(url, ""),
                                      clip_start=clip_start, clip_end=clip_end))
        return specs, skipped

    def _commit_specs(self, specs: list[TaskSpec], notes: list[str], clear_input: bool,
                      status_note: str = "") -> list[DownloadTask]:
        """把任務加入佇列，並顯示結果與略過的項目。"""
        added = self.ctx.queue.add_tasks(specs) if specs else []
        if clear_input and (added or status_note):
            self.url_input.clear()
        if status_note and not added:
            self.statusBar().showMessage(status_note, 12000)
        if added:
            paused = self.ctx.queue.is_paused and not self.ctx.queue.has_active_tasks()
            self.statusBar().showMessage(
                f"已加入 {len(added)} 筆任務" + ("（佇列目前暫停中，按「開始佇列」開始下載）" if paused else "")
                + (f"；{status_note}" if status_note else ""), 12000 if status_note else 8000 if paused else 5000)
        if notes:
            QMessageBox.information(self, "加入佇列", plain("\n\n".join(notes)))
        return added

    def _confirm_already_downloaded(self, specs: list[TaskSpec]) -> list[TaskSpec] | None:
        """已下載過（同格式、檔案還在）的影片先詢問。回傳要略過的任務；按「取消」時回傳 None。"""
        index = self.downloaded_index()
        found = [(s, index.find(s.url, s.media_format)) for s in specs]
        found = [(s, path) for s, path in found if path is not None]
        if not found:
            return []
        formats = {s.media_format for s in specs}
        answer = self.ask_already_downloaded([path for _, path in found], formats.pop() if len(formats) == 1 else None)
        if answer == "skip":
            return [s for s, _ in found]
        return [] if answer == "again" else None

    def ask_already_downloaded(self, files: list[Path], fmt: MediaFormat | None) -> str | None:
        """詢問已下載過的影片要怎麼處理：回傳 "skip"（略過）、"again"（仍要下載）或 None（取消加入）。
        fmt：這次下載的格式；同時下載兩種格式時為 None（files 可能包含兩種格式）。"""
        listed = "\n".join(f"• {path.name}" for path in files[:5])
        more = f"\n…等共 {len(files)} {'部' if fmt else '個'}" if len(files) > 5 else ""
        intro = (f"以下 {len(files)} 部影片之前已經下載成 {fmt.label}，檔案還在：" if fmt
                 else f"以下 {len(files)} 個檔案之前已經下載過，而且還在：")
        question = "要略過這些影片" if fmt else "要略過這些檔案（只下載還沒有的格式）"
        box = QMessageBox(QMessageBox.Icon.Question, "已經下載過",
                          f"{intro}\n\n{listed}{more}\n\n"
                          f"{question}，還是再下載一次？（再下載一次不會覆蓋原檔，新檔名會加上編號）", parent=self)
        skip = box.addButton("略過已下載的", QMessageBox.ButtonRole.AcceptRole)
        again = box.addButton("仍要下載", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(skip)
        box.exec()
        clicked = box.clickedButton()
        answer = "skip" if clicked is skip else "again" if clicked is again else None
        box.deleteLater()
        return answer

    # ================= 佇列操作 =================
    def _on_row_action(self, task_id: int, action: str) -> None:
        if action == ACTION_CANCEL:
            self.ctx.queue.cancel(task_id)
        elif action == ACTION_RETRY:
            self.ctx.queue.retry(task_id)
        elif action == ACTION_PLAY:
            self.play(self.ctx.queue.get(task_id))
        elif action == ACTION_OPEN:
            task = self.ctx.queue.get(task_id)
            if task:
                self._reveal(task)

    def play(self, task: DownloadTask | None) -> bool:
        """雙擊已完成的任務：以預設播放器開啟檔案。"""
        if task is None or task.status is not TaskStatus.COMPLETED or not task.output_path:
            return False
        if not Path(task.output_path).is_file():
            self.statusBar().showMessage(f"檔案已不存在（可能已被移動或刪除）：{task.output_path}", 8000)
            return False
        return system_open.open_media(Path(task.output_path))

    def _reveal(self, task: DownloadTask) -> None:
        if task.output_path and Path(task.output_path).is_file():
            system_open.reveal_file(Path(task.output_path))
            return
        # 尚未開始下載的任務，資料夾（例如播放清單子資料夾）可能還沒建立：改開最近的上層資料夾
        folder = Path(task.output_dir)
        while not folder.is_dir() and folder.parent != folder:
            folder = folder.parent
        self._open_folder(str(folder if folder.is_dir() else task.output_dir))

    def open_log_folder(self) -> None:
        """開啟記錄檔所在的資料夾（%LOCALAPPDATA%\\YT_Media_Tool\\logs）。"""
        try:
            folder = paths.log_dir()
        except OSError as exc:
            QMessageBox.warning(self, "開啟記錄檔資料夾", f"無法開啟記錄檔資料夾：\n{exc}")
            return
        self._open_folder(str(folder))

    def _open_folder(self, folder: str) -> None:
        if not system_open.open_folder(Path(folder)):
            QMessageBox.warning(self, "開啟資料夾", f"資料夾不存在或無法開啟：\n{folder}")

    def cancel_all(self) -> None:
        if not any(not t.status.is_finished for t in self.ctx.queue.tasks()):
            return
        if QMessageBox.question(self, "全部取消", "確定要取消所有等待中與下載中的任務嗎？") \
                == QMessageBox.StandardButton.Yes:
            count = self.ctx.queue.cancel_all()
            self.statusBar().showMessage(f"已取消 {count} 筆任務", 5000)

    def _retry_failed(self) -> None:
        count = self.ctx.queue.retry_failed()
        self.statusBar().showMessage(f"已重新排入 {count} 筆失敗任務" if count else "沒有失敗的任務", 5000)

    def _clear_completed(self) -> None:
        count = self.ctx.queue.clear_completed()
        self.statusBar().showMessage(f"已清除 {count} 筆已完成任務（檔案不受影響）", 5000)

    def _selected_tasks(self) -> list[DownloadTask]:
        return [t for tid in self.table.selected_task_ids() if (t := self.ctx.queue.get(tid)) is not None]

    def remove_selected(self) -> int:
        """從佇列移除所有選取的任務（不刪除檔案）；進行中的任務略過。回傳移除筆數。"""
        selected = self._selected_tasks()
        removable = [t for t in selected if not t.status.is_active]
        skipped = len(selected) - len(removable)
        if not removable:
            if skipped:
                self.statusBar().showMessage("選取的任務都在進行中，請先取消再移除", 6000)
            return 0
        if len(removable) > 1:
            note = f"\n（另有 {skipped} 筆進行中的任務不會移除）" if skipped else ""
            answer = QMessageBox.question(
                self, "移除任務", f"確定要從佇列移除 {len(removable)} 筆任務嗎？\n不會刪除已下載的檔案。{note}")
            if answer != QMessageBox.StandardButton.Yes:
                return 0
        removed = sum(1 for t in removable if self.ctx.queue.remove(t.id))  # type: ignore[arg-type]
        message = f"已從佇列移除 {removed} 筆任務（檔案不受影響）"
        if skipped:
            message += f"；{skipped} 筆進行中未移除"
        self.statusBar().showMessage(message, 6000)
        return removed

    def _move_tasks(self, tasks: list[DownloadTask], front: bool) -> None:
        count = self.ctx.queue.move_to([t.id for t in tasks], front)  # type: ignore[misc]
        place = "最前面，會優先下載" if front else "最後面"
        self.statusBar().showMessage(f"已把 {count} 筆任務移到{place}" if count else "選取的任務已經開始下載，無法移動",
                                     5000)

    def _cancel_tasks(self, tasks: list[DownloadTask]) -> None:
        count = sum(1 for t in tasks if self.ctx.queue.cancel(t.id))  # type: ignore[arg-type]
        self.statusBar().showMessage(f"已取消 {count} 筆任務", 5000)

    def _retry_tasks(self, tasks: list[DownloadTask]) -> None:
        count = sum(1 for t in tasks if self.ctx.queue.retry(t.id))  # type: ignore[arg-type]
        self.statusBar().showMessage(f"已重新排入 {count} 筆任務", 5000)

    def _toggle_pause(self) -> None:
        if self.ctx.queue.is_paused:
            self.ctx.queue.resume()
        else:
            self.ctx.queue.pause()

    def _show_context_menu(self, pos) -> None:
        task = self.table.queue_model.task_at(self.table.indexAt(pos).row())
        if task is None:
            return
        menu = self.build_context_menu(task)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def build_context_menu(self, task: DownloadTask) -> QMenu:
        selected = self._selected_tasks()
        if len(selected) > 1 and task.id in {t.id for t in selected}:
            return self._build_batch_menu(selected)
        menu = QMenu(self)
        queue = self.ctx.queue
        if not task.status.is_finished:
            menu.addAction("取消", lambda: queue.cancel(task.id))
        if task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            menu.addAction("重試", lambda: queue.retry(task.id))
        if task.status is TaskStatus.COMPLETED:
            menu.addAction("播放（雙擊）", lambda: self.play(task))
        menu.addAction("開啟檔案位置", lambda: self._reveal(task))
        menu.addAction("複製網址", lambda: QGuiApplication.clipboard().setText(task.url))
        if task.status is TaskStatus.WAITING:
            menu.addSeparator()
            menu.addAction("移到最前面（優先下載）", lambda: self._move_tasks([task], True))
            menu.addAction("上移", lambda: queue.move(task.id, -1))
            menu.addAction("下移", lambda: queue.move(task.id, 1))
            menu.addAction("移到最後面", lambda: self._move_tasks([task], False))
        if not task.status.is_active:
            menu.addSeparator()
            menu.addAction("從佇列移除（不刪除檔案）", lambda: queue.remove(task.id))
        menu.addSeparator()
        menu.addAction("全選（Ctrl+A）", self.table.selectAll)
        return menu

    def _build_batch_menu(self, selected: list[DownloadTask]) -> QMenu:
        """多選時的右鍵選單：動作套用到所有選取的任務。"""
        menu = QMenu(self)
        cancellable = [t for t in selected if not t.status.is_finished]
        retryable = [t for t in selected if t.status in (TaskStatus.FAILED, TaskStatus.CANCELLED)]
        removable = [t for t in selected if not t.status.is_active]
        waiting = [t for t in selected if t.status is TaskStatus.WAITING]
        if waiting:
            menu.addAction(f"移到最前面，優先下載（{len(waiting)} 筆）", lambda: self._move_tasks(waiting, True))
            menu.addAction(f"移到最後面（{len(waiting)} 筆）", lambda: self._move_tasks(waiting, False))
            menu.addSeparator()
        if cancellable:
            menu.addAction(f"取消所選（{len(cancellable)} 筆）", lambda: self._cancel_tasks(cancellable))
        if retryable:
            menu.addAction(f"重試所選（{len(retryable)} 筆）", lambda: self._retry_tasks(retryable))
        if removable:
            menu.addSeparator()
            menu.addAction(f"從佇列移除所選（{len(removable)} 筆，不刪除檔案）", self.remove_selected)
        menu.addSeparator()
        menu.addAction("全選（Ctrl+A）", self.table.selectAll)
        return menu

    # ================= 佇列事件（主執行緒） =================
    def _on_queue_event(self, event: str, payload) -> None:
        model = self.table.queue_model
        if event in (TASK_ADDED, TASK_UPDATED, TASK_PROGRESS):
            model.upsert(payload)
        elif event == TASK_REMOVED:
            model.remove(payload)
        elif event == QUEUE_STATE:
            model.set_tasks(self.ctx.queue.tasks())
        elif event == TASK_FINISHED:
            self._on_task_finished(payload)
        current = self.table.current_task()
        if current is not None and (not isinstance(payload, DownloadTask) or payload.id == current.id):
            self._update_details()
        self._update_queue_controls()

    def _on_task_finished(self, task: DownloadTask) -> None:
        if task.status is TaskStatus.COMPLETED:
            self._last_completed_dir = task.output_dir
            self._batch_counts["completed"] += 1
            try:
                self._playlist_files.on_task_completed(task)  # 更新播放清單檔（.m3u8）
                if self._playlist_files.has_unwritten():
                    self._playlist_retries = 0
                    self._playlist_retry_timer.start()
            except Exception:  # 清單檔只是附加功能，不可影響佇列
                log.warning("更新播放清單檔失敗", exc_info=True)
            self.statusBar().showMessage(f"完成：{task.display_title}", 5000)
        elif task.status is TaskStatus.FAILED:
            self._batch_counts["failed"] += 1
            self.statusBar().showMessage(f"失敗：{task.display_title}（選取任務可檢視詳細錯誤）", 8000)
        # 佇列事件以非同步方式送達：稍候再判斷是否全部結束，避免連續完成的任務被拆成多次通知
        self._idle_timer.start()
        queue = self.ctx.queue
        if (self.ctx.settings.open_folder_on_complete and self._last_completed_dir and not self._closing
                and (queue.is_idle() or (queue.is_paused and not queue.has_active_tasks()))):
            system_open.open_folder(Path(self._last_completed_dir))
            self._last_completed_dir = None

    def _retry_playlist_files(self) -> None:
        if self._closing:
            return
        try:
            if self._playlist_files.retry_unwritten():
                return
        except Exception:
            log.warning("重寫播放清單檔失敗", exc_info=True)
        self._playlist_retries += 1
        if self._playlist_retries < MAX_PLAYLIST_RETRIES:
            self._playlist_retry_timer.start()

    def _check_queue_idle(self) -> None:
        queue = self.ctx.queue
        if self._closing or not queue.is_idle():
            return
        completed, failed = self._batch_counts["completed"], self._batch_counts["failed"]
        self._batch_counts = {"completed": 0, "failed": 0}
        if self.ctx.settings.notify_on_complete and (completed or failed):
            self.notify_queue_finished(completed, failed)

    def notify_queue_finished(self, completed: int, failed: int) -> None:
        """佇列全部下載完成：工作列圖示閃爍，並在視窗不在前景時顯示系統通知。"""
        message = f"{completed} 部下載完成" + (f"，{failed} 部失敗" if failed else "")
        self.statusBar().showMessage(f"佇列已全部完成：{message}", 10000)
        if self.isActiveWindow():
            return
        QApplication.alert(self)  # Windows：工作列圖示閃爍直到使用者切回視窗
        self._show_notification("下載完成" if not failed else "下載結束", message)

    def _show_notification(self, title: str, message: str) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self._tray is None:
            self._tray = QSystemTrayIcon(self.windowIcon(), self)
            self._tray.setToolTip(APP_DISPLAY_NAME)
            self._tray.messageClicked.connect(self._bring_to_front)
            self._tray.activated.connect(lambda *_: self._bring_to_front())
        self._tray.show()
        self._tray.showMessage(f"{APP_DISPLAY_NAME}：{title}", message, QSystemTrayIcon.MessageIcon.Information, 8000)
        # 通知顯示後收起系統匣圖示，不常駐
        QTimer.singleShot(15000, self._tray.hide)

    def _bring_to_front(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _update_queue_controls(self) -> None:
        queue = self.ctx.queue
        self.pause_button.setText("開始佇列" if queue.is_paused else "暫停佇列")
        self.pause_button.setToolTip("暫停後不會啟動新的任務，進行中的任務會繼續完成。")
        progress = queue.progress()
        self.overall_bar.setValue(int(progress.percent * 10))
        if progress.batch_size or progress.batch_failed or progress.batch_cancelled:
            note = overall_exclusion_note(progress.batch_failed, progress.batch_cancelled)
            self.overall_bar.setFormat("整體 %p%" + note)
        else:
            self.overall_bar.setFormat("目前沒有下載")
        state = "（已暫停）" if queue.is_paused else ""
        waiting = progress.total - progress.finished - progress.active
        counts = (("進行中", progress.active), ("等待", waiting), ("完成", progress.completed),
                  ("失敗", progress.failed), ("取消", progress.cancelled))
        summary = "、".join(f"{label} {n}" for label, n in counts if n)  # 只列出有的狀態
        self.overall_label.setText((f"共 {progress.total} 筆：{summary}" if progress.total else "") + state)
        self._update_details_visibility()
        tasks = self.table.queue_model.tasks()
        total_speed = sum(t.speed or 0 for t in tasks if t.status.is_active)
        self.speed_label.setText(f"總下載速度：{format_speed(total_speed)}" if total_speed else "")
        self.retry_button.setEnabled(progress.failed > 0)
        self.clear_button.setEnabled(progress.completed > 0)
        selected = self.table.selected_task_ids()
        removable = sum(1 for tid in selected if (t := queue.get(tid)) is not None and not t.status.is_active)
        self.remove_button.setEnabled(removable > 0)
        self.remove_button.setText(f"移除所選（{removable}）" if removable > 1 else "移除所選")
        self.cancel_all_button.setEnabled(progress.total - progress.finished > 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # 視窗較矮（例如小筆電加上高縮放比例）時，把高度讓給下載佇列
        self._compact = event.size().height() < COMPACT_HEIGHT
        self.url_input.setMaximumHeight(56 if self._compact else 90)
        self.details.setMaximumHeight(60 if self._compact else QWIDGETSIZE_MAX)

    def _update_details_visibility(self) -> None:
        """佇列是空的時候收起詳細資訊欄。

        不可依「有沒有選取任務」切換：按下滑鼠選取的瞬間表格會變矮，下方幾列的按鈕在放開時就按不到了。
        """
        self.details.setVisible(self.table.queue_model.rowCount() > 0)

    def _update_details(self) -> None:
        task = self.table.current_task()
        if task is None:
            self.details.clear()
            return
        failed = task.status is TaskStatus.FAILED and task.error_message
        lines = [f"失敗原因：{task.error_message}", ""] if failed else []  # 最重要的放在最前面，不必捲動就看得到
        lines.append(f"影片名稱：{task.display_title}")
        lines.append(f"狀態：{task.status.label}" + (f"（{task.stage}）" if task.stage else "")
                     + f"　格式：{task.media_format.label} {task.quality_text}")
        if task.is_clip:
            lines.append(f"只下載片段：{task.clip_text.removeprefix('片段 ')}")
        if task.file_name:
            lines.append(f"指定檔名：{task.file_name}")
        if task.actual_quality:
            lines.append(f"實際取得：{task.actual_quality}")
        lines.append(f"儲存位置：{task.output_path or task.output_dir}")
        lines.append(f"網址：{task.url}")
        lines.append(f"建立時間：{_local_time(task.created_at)}　嘗試次數：{task.attempts}")
        if task.completed_at:
            lines.append(f"完成時間：{_local_time(task.completed_at)}")
        if task.error_message and not failed:
            lines += ["", "訊息：", task.error_message]
        text = "\n".join(lines)
        if text == self.details.toPlainText():
            return  # 下載中每秒更新多次：內容沒變就不重設，否則會清掉使用者選取的文字並捲回最上面
        bar = self.details.verticalScrollBar()
        position = bar.value() if self._details_task_id == task.id else 0
        self._details_task_id = task.id
        self.details.setPlainText(text)
        bar.setValue(position)

    # ================= 啟動與關閉 =================
    def restore_queue(self, ask: bool = True) -> int:
        """載入上次未完成的任務；有未完成任務時詢問是否繼續下載。"""
        if cleared := self.ctx.reset_if_download_dir_missing():
            folder = self.ctx.settings.download_dir
            message = f"儲存資料夾「{folder}」已不存在，已清除其中的下載清單與下載紀錄共 {cleared} 筆"
            self.statusBar().showMessage(message, 20000)
        elif forgotten := self.ctx.forget_deleted_files():
            self.statusBar().showMessage(f"有 {forgotten} 個已下載的檔案已被刪除，已從下載清單與紀錄中移除", 20000)
        self.ctx.forget_deleted_playlists()
        self._retry_playlist_files()  # 上次關閉前還沒重寫成功的播放清單檔
        unfinished = self.ctx.queue.restore()
        if unfinished and ask:
            answer = QMessageBox.question(
                self, "恢復未完成的佇列",
                f"上次有 {len(unfinished)} 筆未完成的下載任務，是否立即繼續下載？\n"
                "選擇「否」會保留在佇列中，之後可按「開始佇列」繼續。")
            if answer == QMessageBox.StandardButton.Yes:
                self.ctx.queue.resume()
        elif not unfinished:
            self.ctx.queue.resume()
        self._update_queue_controls()
        return len(unfinished)

    def _restore_geometry(self) -> None:
        geometry = self.ctx.db.get_setting("ui.geometry")
        if isinstance(geometry, str):
            self.restoreGeometry(QByteArray.fromHex(geometry.encode()))

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing:
            event.accept()
            return
        if self._convert_dialog is not None and self._convert_dialog.is_running():
            if not self._convert_dialog.close():  # 會詢問是否取消轉檔
                event.ignore()
                return
        if self.ctx.queue.has_active_tasks() and not self._closing_for_update:  # 安裝更新時已先確認過
            answer = QMessageBox.question(
                self, "結束程式",
                "仍有下載進行中。確定要結束嗎？\n進行中的任務會被中斷並清除暫存檔，下次開啟時會重新排入佇列。")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._closing = True
        if self._update_cancel is not None:
            self._update_cancel.set()  # 停止背景下載更新（下次啟動會重新下載或沿用已驗證的檔案）
        try:
            self.ctx.db.set_setting("ui.geometry", bytes(self.saveGeometry().toHex()).decode())
        except Exception:
            log.exception("無法保存視窗位置")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage("正在停止下載並清理暫存檔…")
        QApplication.processEvents()
        try:
            finished = self.ctx.close(timeout=15.0)
            if not finished:
                log.warning("部分工作執行緒未在時限內結束；其狀態已改為等待，下次啟動時恢復")
        finally:
            QApplication.restoreOverrideCursor()
            try:
                self.bridge.event.disconnect(self._on_queue_event)
            except (RuntimeError, TypeError):
                pass
        event.accept()
