"""組合應用程式各元件（資料庫、設定、下載引擎、佇列），供 GUI 與測試共用。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from yt_media_tool.core import converter
from yt_media_tool.core.converter import JsRuntimeInfo, ToolInfo
from yt_media_tool.core.downloader import Downloader
from yt_media_tool.core.playlist_files import SETTING_KEY as PLAYLIST_BATCHES_KEY
from yt_media_tool.core.queue_manager import QueueManager
from yt_media_tool.core.saved_playlists import SavedPlaylistStore
from yt_media_tool.core.task_models import TaskStatus
from yt_media_tool.storage.database import Database
from yt_media_tool.storage.settings import AppSettings, SettingsStore
from yt_media_tool.utils import paths
from yt_media_tool.utils.paths import replace_path_prefix

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    db: Database
    settings_store: SettingsStore
    settings: AppSettings
    downloader: Downloader
    queue: QueueManager
    tools: ToolInfo
    js_runtime: JsRuntimeInfo

    def refresh_tools(self) -> ToolInfo:
        self.tools = converter.find_ffmpeg(self.settings.ffmpeg_dir or None)
        log.info("FFmpeg：%s", f"{self.tools.ffmpeg}（{self.tools.source}）" if self.tools.available else "未找到")
        return self.tools

    def current_tools(self) -> ToolInfo:
        # 先前找不到時重新偵測一次，讓使用者安裝 FFmpeg 後不必重新啟動
        return self.tools if self.tools.available else self.refresh_tools()

    def apply_settings(self, new_settings: AppSettings) -> AppSettings:
        old_ffmpeg = self.settings.ffmpeg_dir
        self.settings = self.settings_store.save(new_settings)
        self.queue.set_max_concurrent(self.settings.max_concurrent)
        self.queue.keep_history = self.settings.keep_history
        if hasattr(self.downloader, "rate_limit"):  # 測試用的假下載器沒有速度上限
            self.downloader.rate_limit.set_total(self.settings.download_preferences().rate_limit)
        if self.settings.ffmpeg_dir != old_ffmpeg:
            self.refresh_tools()
        return self.settings

    def download_folders(self) -> set[str]:
        """可能有本程式暫存資料夾的下載資料夾：目前設定、佇列中的任務與最近的下載紀錄。"""
        folders = {self.settings.download_dir}
        folders.update(task.output_dir for task in self.db.load_tasks())
        folders.update(str(Path(row["output_path"]).parent)
                       for row in self.db.list_history(500) if row.get("output_path"))
        return {f for f in folders if f}

    def reset_if_download_dir_missing(self) -> int:
        """開啟時檢查儲存資料夾：使用者已刪除時清除其中的下載清單、下載紀錄與播放清單檔紀錄；回傳清除的筆數。

        「儲存資料夾」是最近一次使用的資料夾；先前存在其他資料夾、檔案還在的紀錄與任務不受影響。

        必須在佇列載入任務（queue.restore）之前呼叫。磁碟本身不在（隨身碟拔掉、網路磁碟沒連線）時
        不算刪除，不清除；設定（包括儲存資料夾）保留，下次下載時會自動重新建立資料夾。
        """
        folder = Path(self.settings.download_dir)
        try:
            if not folder.is_absolute() or folder.exists():
                return 0
            if not Path(folder.anchor).exists():
                log.info("儲存資料夾所在的磁碟目前無法存取（%s），不清除紀錄", folder.anchor)
                return 0
        except OSError:
            return 0
        removed = self.db.clear_records_of_folder(str(folder), _file_is_gone)
        batches = self.db.get_setting(PLAYLIST_BATCHES_KEY, [])
        if isinstance(batches, list):
            kept = [b for b in batches if isinstance(b, dict)
                    and replace_path_prefix(str(b.get("folder") or ""), str(folder), "") is None]
            self.db.set_setting(PLAYLIST_BATCHES_KEY, kept)
        log.info("儲存資料夾 %s 已不存在，清除下載清單與紀錄 %d 筆", folder, removed)
        return removed

    def forget_deleted_files(self) -> int:
        """開啟時移除檔案已被刪除的「已完成」任務與下載紀錄；回傳從下載清單移除的筆數。

        必須在 queue.restore() 之前呼叫。只處理已完成的項目（失敗、取消、等待中的任務本來就沒有檔案，
        保留讓使用者重試）；檔案所在的磁碟不在（隨身碟、網路磁碟）時不算刪除。不刪除任何檔案，只刪資料庫紀錄。
        """
        removed = self.db.forget_completed_files(_file_is_gone)
        if removed:
            log.info("已移除 %d 筆檔案已不存在的已完成任務", removed)
        return removed

    def forget_deleted_playlists(self) -> int:
        """開啟時移除存放資料夾已被刪除的播放清單（不再檢查新歌）；回傳移除的數量。需在 queue.restore() 之前呼叫。"""
        unfinished = [t.output_dir for t in self.db.load_tasks() if t.status is not TaskStatus.COMPLETED]
        removed = SavedPlaylistStore(self.db).forget_deleted_folders(_file_is_gone, unfinished)
        if removed:
            log.info("已移除 %d 個資料夾已不存在的播放清單", removed)
        return removed

    def close(self, timeout: float = 15.0) -> bool:
        finished = self.queue.shutdown(timeout)
        self.db.close()
        return finished


def _file_is_gone(path: str) -> bool:
    """檔案確定已被刪除：路徑是絕對路徑、所在磁碟可以存取，但檔案不存在。"""
    try:
        p = Path(path)
        return p.is_absolute() and Path(p.anchor).exists() and not p.exists()
    except (OSError, ValueError):
        return False


def create_context(db_path: Path | str | None = None, downloader: Downloader | None = None,
                   start_paused: bool = True) -> AppContext:
    db = Database(db_path or paths.database_path())
    store = SettingsStore(db)
    settings = store.load()
    tools = converter.find_ffmpeg(settings.ffmpeg_dir or None)
    js_runtime = converter.find_js_runtime()
    ctx_holder: dict[str, AppContext] = {}
    if downloader is None:
        downloader = Downloader(tools_provider=lambda: ctx_holder["ctx"].current_tools(),
                                js_runtime_provider=lambda: ctx_holder["ctx"].js_runtime,
                                cookies_provider=lambda: ctx_holder["ctx"].settings.cookie_config(),
                                preferences_provider=lambda: ctx_holder["ctx"].settings.download_preferences())
    queue = QueueManager(db, downloader, max_concurrent=settings.max_concurrent,
                         keep_history=settings.keep_history, paused=start_paused)
    ctx = AppContext(db, store, settings, downloader, queue, tools, js_runtime)
    ctx_holder["ctx"] = ctx
    return ctx
