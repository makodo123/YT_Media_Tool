"""下載引擎：以 yt-dlp Python API 執行單一任務（於工作執行緒中呼叫）。

安全設計：
- 每個任務使用專屬的暫存資料夾（<下載資料夾>/.ytmt_tmp/task_<id>_<亂數>），
  所有 .part、分段及合併前的檔案都在其中；取消或失敗時只刪除該資料夾，
  不會動到其他任務或使用者原有檔案。
- yt-dlp 的輸出目錄（home）就是該暫存資料夾，yt-dlp 完全不接觸下載資料夾中的既有檔案。
- 成品先以 FFprobe 驗證，再以「不覆蓋」方式移到下載資料夾；同名時自動編號
  （FileNameReserver 同時避免並行任務搶到相同檔名）。
- 只有在下載、FFmpeg 後處理、驗證與移動全部完成後才回傳成功。
- 所有參數以 dict 傳給 yt-dlp API，不組合任何 shell 指令。
"""

from __future__ import annotations

import errno
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yt_dlp
import yt_dlp.downloader.external
import yt_dlp.postprocessor.ffmpeg
from yt_dlp.utils import DownloadCancelled as _YtdlpDownloadCancelled

from yt_media_tool.core import converter
from yt_media_tool.core.converter import JsRuntimeInfo, MediaInfo, ToolInfo
from yt_media_tool.core.cookies import CookieConfig, ydl_cookie_options
from yt_media_tool.core.errors import (
    LIVE_NOW_MESSAGE, LIVE_PROCESSING_MESSAGE, DownloadCancelledError, InsufficientDiskSpaceError, UserFacingError,
)
from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus, clip_text, format_clock
from yt_media_tool.core.title_cleanup import clean_title
from yt_media_tool.utils import paths, win_job
from yt_media_tool.utils.paths import FileNameReserver, sanitize_filename

log = logging.getLogger(__name__)

TEMP_ROOT_NAME = ".ytmt_tmp"
_TASK_DIR_NAME = re.compile(r"^task_\d+_[0-9a-f]{8}$")
STALE_TEMP_SECONDS = 12 * 3600
# 下載途中被 YouTube 拒絕（403）時，自動重新取得下載連結並從中斷處繼續的次數與等待秒數（第 n 次等 n 倍）
FORBIDDEN_REFRESHES = 3  # 第 1、2 次從中斷處繼續；同一格式被拒 2 次後改用其他格式
FORBIDDEN_RETRY_DELAY = 3.0
MIN_FREE_BYTES = 200 * 1024 * 1024  # 無法預估檔案大小時，至少需保留的空間
DOWNLOAD_PROGRESS_SHARE = 95.0  # 下載階段佔整體進度的比例，其餘為後處理

POSTPROCESSOR_STAGES = {
    "Merger": "影音合併中",
    "ExtractAudio": "MP3 轉檔中",
    "VideoRemuxer": "轉換封裝格式中",
    "VideoConvertor": "影片轉檔中",
    "FixupM4a": "修正音訊容器中",
    "FixupM3u8": "修正串流容器中",
    "FixupStretched": "修正影像比例中",
    "FixupDuplicateMoov": "修正影片結構中",
    "FixupTimestamp": "修正時間戳記中",
    "MoveFiles": "移動檔案中",
    "Metadata": "寫入歌曲資訊中",
    "EmbedThumbnail": "嵌入封面中",
}
# 不改變任務狀態的後處理（下載前就會執行，例如轉換縮圖格式）
SILENT_POSTPROCESSORS = {"MoveFiles", "ThumbnailsConvertor", "SubtitlesConvertor"}


class CancelToken:
    """執行緒安全的取消旗標；reason 為 "user"（使用者取消）或 "shutdown"（程式關閉）。"""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._processes: list[subprocess.Popen] = []  # 這個任務執行中的外部程序（FFmpeg）
        self.reason = "user"

    def cancel(self, reason: str = "user") -> None:
        with self._lock:
            if not self._event.is_set():
                self.reason = reason
            self._event.set()
            processes, self._processes = self._processes, []
        for process in processes:
            win_job.kill_process(process)

    def attach(self, process: subprocess.Popen) -> None:
        """登記執行中的外部程序：取消時立即終止，不必等它做完；已經取消時馬上終止。"""
        with self._lock:
            if not self._event.is_set():
                self._processes = [p for p in self._processes if p.poll() is None]
                self._processes.append(process)
                return
        win_job.kill_process(process)

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise DownloadCancelledError(self.reason)

    def wait(self, seconds: float) -> bool:
        """等待指定秒數，期間被取消會立即返回；回傳是否已取消。"""
        return self._event.wait(seconds)


_running = threading.local()  # .token：目前執行緒正在執行的任務


class _CancellablePopen(yt_dlp.utils.Popen):
    """yt-dlp 啟動外部程序（FFmpeg）用的類別：行為完全相同，只多了向目前任務登記，讓取消能立即終止它。

    yt-dlp 會一直等到 FFmpeg 結束，期間不會呼叫任何 hook；長音訊轉 MP3 時，按取消要等整首轉完才會停。
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        token = getattr(_running, "token", None)
        if token is not None:
            token.attach(self)


def _use_cancellable_popen() -> None:
    """讓 yt-dlp 的轉檔 / 合併與「只下載片段」使用 _CancellablePopen。

    yt-dlp 改版而找不到原本的類別時不更動：下載照常，只是取消要等該步驟做完（測試會發現）。
    """
    for module in (yt_dlp.postprocessor.ffmpeg, yt_dlp.downloader.external):
        if getattr(module, "Popen", None) is yt_dlp.utils.Popen:
            module.Popen = _CancellablePopen  # type: ignore[attr-defined]


_use_cancellable_popen()


@contextmanager
def _cancellable(token: CancelToken) -> Iterator[None]:
    """範圍內由目前執行緒啟動的 FFmpeg 屬於這個任務（各任務在自己的執行緒執行，不會互相影響）。"""
    _running.token = token
    try:
        yield
    finally:
        _running.token = None


class _HookCancelled(_YtdlpDownloadCancelled):
    """在 yt-dlp hook 中拋出，yt-dlp 會將其視為取消並向上傳遞。"""

    msg = "Download cancelled by user"


@dataclass
class ProgressUpdate:
    status: TaskStatus
    progress: float | None = None
    speed: float | None = None
    eta: int | None = None
    stage: str = ""
    title: str | None = None
    actual_quality: str | None = None


ProgressCallback = Callable[[ProgressUpdate], None]


@dataclass
class DownloadResult:
    output_path: Path
    title: str
    actual_quality: str
    media_info: MediaInfo | None = None


@dataclass
class SourceAudio:
    """下載到的原始音訊（轉檔前）。"""

    kbps: float | None = None
    codec: str = ""  # FFprobe 的編碼名稱，例如 aac、opus；空白表示未知


@dataclass(frozen=True)
class DownloadPreferences:
    """每個任務開始時讀取一次的下載偏好設定。"""

    embed_metadata: bool = False  # 寫入歌名、演出者並嵌入封面
    rate_limit: int | None = None  # 所有下載合計的速度上限（bytes/s）；None 表示不限制
    subtitles: bool = False  # MP4 一併下載字幕（.srt）
    # 自動整理歌名（檔名「演出者 - 歌名」，並寫入歌曲資訊）；MP4 只在標題中找得到演出者時整理
    clean_titles: bool = False


class SharedRateLimit:
    """所有下載合計的速度上限：平均分給「目前正在下載」的任務。

    任務開始或結束時重新分配，只剩一個任務時它可以用到全部的上限。
    yt-dlp 每下載一段就重新讀取 `params["ratelimit"]`，且 YoutubeDL 直接使用傳入的 dict，
    所以改這個 dict 就能調整進行中任務的速度。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._total: int | None = None
        self._active: dict[int, dict[str, Any]] = {}

    @contextmanager
    def share(self, params: dict[str, Any], total: int | None) -> Iterator[None]:
        with self._lock:
            self._total = total or None  # 以最新開始的任務讀到的設定為準（設定變更後立即套用到所有任務）
            self._active[id(params)] = params
            self._redistribute()
        try:
            yield
        finally:
            with self._lock:
                self._active.pop(id(params), None)
                self._redistribute()

    def set_total(self, total: int | None) -> None:
        """設定變更時呼叫：正在下載的任務也立即套用新的上限。"""
        with self._lock:
            self._total = total or None
            self._redistribute()

    def current(self) -> int | None:
        with self._lock:
            return self._per_task()

    def _per_task(self) -> int | None:
        return max(1, self._total // max(1, len(self._active))) if self._total else None

    def _redistribute(self) -> None:
        per_task = self._per_task()
        for params in self._active.values():
            if per_task is None:
                params.pop("ratelimit", None)
            else:
                params["ratelimit"] = per_task


@dataclass(frozen=True)
class SubtitleChoice:
    lang: str
    automatic: bool  # True：YouTube 自動產生的字幕
    label: str


# 字幕語言優先順序：繁體中文 → 中文 → 簡體中文 → 英文
SUBTITLE_PREFERENCES: list[tuple[str, str]] = [
    ("zh-Hant", "繁體中文"), ("zh-TW", "繁體中文"), ("zh-HK", "繁體中文"), ("zh", "中文"),
    ("zh-Hans", "簡體中文"), ("zh-CN", "簡體中文"), ("en", "英文"), ("en-US", "英文"), ("en-GB", "英文"),
]


def choose_subtitle(info: dict) -> SubtitleChoice | None:
    """選一種字幕：優先使用上傳者提供的字幕（依語言優先順序，其次任何語言），
    沒有時才使用 YouTube 自動產生的字幕（依語言優先順序）。"""
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if v and k != "live_chat"}
    automatic = {k: v for k, v in (info.get("automatic_captions") or {}).items() if v}
    for lang, label in SUBTITLE_PREFERENCES:
        if lang in manual:
            return SubtitleChoice(lang, False, label)
    if manual:
        lang = next(iter(manual))
        return SubtitleChoice(lang, False, lang)
    for lang, label in SUBTITLE_PREFERENCES:
        if lang in automatic:
            return SubtitleChoice(lang, True, f"{label}（自動產生）")
    return None


@dataclass
class PlaylistEntry:
    url: str
    title: str
    video_id: str = ""
    duration: float | None = None  # 秒；播放清單未提供時為 None
    channel: str = ""  # 頻道名稱（歌名整理時補演出者用）


@dataclass(frozen=True)
class ChannelInfo:
    channel_id: str  # 例如「UCxxxxxxxxxxxxxxxxxxxxxx」（不會變；頻道名稱與 @帳號可能改）
    name: str


CHANNEL_ID = re.compile(r"^UC[0-9A-Za-z_-]{22}$")


@dataclass
class PlaylistInfo:
    title: str
    entries: list[PlaylistEntry] = field(default_factory=list)
    truncated: bool = False


class _YdlLogger:
    """把 yt-dlp 的輸出導向 logging，避免在無主控台的 EXE 中寫入 None stdout。"""

    def __init__(self, task_id: int | None) -> None:
        self._prefix = f"[task {task_id}] " if task_id is not None else ""
        self.warnings: list[str] = []

    def debug(self, msg: str) -> None:
        if not msg.startswith("[debug] "):
            log.debug("%s%s", self._prefix, msg)

    def info(self, msg: str) -> None:
        log.info("%s%s", self._prefix, msg)

    def warning(self, msg: str) -> None:
        self.warnings.append(msg)
        log.warning("%s%s", self._prefix, msg)

    def error(self, msg: str) -> None:
        log.error("%s%s", self._prefix, msg)


class _ProgressAggregator:
    """整合影片、音訊分開下載的多段進度為單一百分比（各分段依序下載）。"""

    def __init__(self, expected_sizes: list[int | None]) -> None:
        self.expected = list(expected_sizes) or [None]
        self.parts: dict[str, tuple[float, float | None]] = {}
        self.order: list[str] = []

    def update(self, key: str, downloaded: float, total: float | None) -> float:
        if key not in self.parts:
            self.order.append(key)
        self.parts[key] = (downloaded, total)
        index = self.order.index(key)
        n = max(len(self.expected), len(self.order))
        sizes = [self.expected[i] if i < len(self.expected) else None for i in range(n)]
        for i, k in enumerate(self.order):
            if self.parts[k][1]:
                sizes[i] = self.parts[k][1]
        if all(sizes):
            done = sum(sizes[i] for i in range(index))  # 先前的分段已完成
            done += min(downloaded, sizes[index])
            pct = done / sum(sizes) * 100
        else:
            fraction = min(downloaded / total, 1.0) if total else 0.0
            pct = (index + fraction) / n * 100
        return max(0.0, min(100.0, pct))


def _remove_tree(path: Path, attempts: int = 5) -> None:
    """刪除暫存資料夾；Windows 上檔案可能短暫被鎖定，因此重試數次。"""
    for i in range(attempts):
        if not path.exists():
            return
        try:
            shutil.rmtree(path)
            return
        except OSError:
            if i == attempts - 1:
                log.warning("無法完全刪除暫存資料夾 %s", path, exc_info=True)
            time.sleep(0.3 * (i + 1))


class Downloader:
    def __init__(
        self,
        tools_provider: Callable[[], ToolInfo],
        js_runtime_provider: Callable[[], JsRuntimeInfo] | None = None,
        reserver: FileNameReserver | None = None,
        ydl_factory: Callable[[dict[str, Any]], Any] = yt_dlp.YoutubeDL,
        extra_options: dict[str, Any] | None = None,
        probe: Callable[[Path, MediaFormat, Path], MediaInfo] = converter.verify_output,
        cookies_provider: Callable[[], CookieConfig] | None = None,
        preferences_provider: Callable[[], DownloadPreferences] | None = None,
    ) -> None:
        self._tools_provider = tools_provider
        self._js_runtime_provider = js_runtime_provider or converter.find_js_runtime
        self.reserver = reserver or FileNameReserver()
        self._ydl_factory = ydl_factory
        self._extra_options = dict(extra_options or {})
        self._probe = probe
        self._cookies_provider = cookies_provider or CookieConfig
        self._preferences_provider = preferences_provider or DownloadPreferences
        self.rate_limit = SharedRateLimit()

    # ---- 共用設定 ----
    def _base_options(self, logger: _YdlLogger, tools: ToolInfo | None,
                      cookie_options: dict[str, Any] | None = None) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": False,
            "noprogress": True,
            "logger": logger,
            "noplaylist": True,
            "retries": 5,
            "fragment_retries": 5,
            "socket_timeout": 30,
            "continuedl": True,
            "overwrites": False,
            "windowsfilenames": True,
            "consoletitle": False,
        }
        if tools and tools.location:
            opts["ffmpeg_location"] = tools.location
        opts.update(self._js_runtime_provider().ydl_option())
        opts.update(cookie_options or {})
        opts.update(self._extra_options)
        return opts

    # ---- 頻道（AI 助理自動下載白名單）----
    def _extract_without_download(self, url: str, extra: dict[str, Any]) -> dict[str, Any]:
        logger = _YdlLogger(None)
        with tempfile.TemporaryDirectory(prefix="ytmt_info_", dir=paths.private_temp_dir()) as work_dir:
            cookie_options = ydl_cookie_options(self._cookies_provider(), Path(work_dir))
            opts = self._base_options(logger, None, cookie_options)
            opts.update(extra)
            with self._ydl_factory(opts) as ydl:
                return ydl.extract_info(url, download=False) or {}

    @staticmethod
    def _channel_of(info: dict[str, Any]) -> ChannelInfo | None:
        channel_id = str(info.get("channel_id") or "")
        if not CHANNEL_ID.match(channel_id) and CHANNEL_ID.match(str(info.get("id") or "")):
            channel_id = str(info["id"])  # 頻道頁面本身的 id 就是頻道 ID
        if not CHANNEL_ID.match(channel_id):
            return None
        name = str(info.get("channel") or info.get("uploader") or info.get("title") or channel_id)
        return ChannelInfo(channel_id, name.removesuffix(" - Videos").strip()[:100])

    def video_channel(self, url: str) -> ChannelInfo | None:
        """影片所屬的頻道；讀不到時回傳 None。不下載影片。"""
        return self._channel_of(self._extract_without_download(url, {"noplaylist": True}))

    def resolve_channel(self, url: str) -> ChannelInfo:
        """頻道網址（@帳號、/channel/UC…、/c/…、/user/…）→ 頻道 ID 與名稱。"""
        info = self._extract_without_download(url, {"noplaylist": False, "extract_flat": "in_playlist",
                                                    "playlistend": 1})
        channel = self._channel_of(info)
        if channel is None:
            raise RuntimeError("讀不到這個頻道的資訊，請確認網址是否正確。")
        return channel

    # ---- 播放清單展開 ----
    def extract_playlist(self, url: str, limit: int = 500) -> PlaylistInfo:
        logger = _YdlLogger(None)
        # cookies.txt 副本放在 AppData 的私有暫存資料夾：讀取途中關閉程式時來不及刪除的，下次啟動會清除
        with tempfile.TemporaryDirectory(prefix="ytmt_playlist_", dir=paths.private_temp_dir()) as work_dir:
            cookie_options = ydl_cookie_options(self._cookies_provider(), Path(work_dir))
            opts = self._base_options(logger, None, cookie_options)
            opts.update({"noplaylist": False, "extract_flat": "in_playlist", "playlistend": limit + 1})
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        entries_raw = list(info.get("entries") or []) if info else []
        entries: list[PlaylistEntry] = []
        for entry in entries_raw:
            if not entry:
                continue
            video_id = entry.get("id")
            entry_url = entry.get("url") or entry.get("webpage_url")
            if video_id and (not entry_url or not str(entry_url).startswith("http")):
                entry_url = f"https://www.youtube.com/watch?v={video_id}"
            if entry_url:
                duration = entry.get("duration")
                entries.append(PlaylistEntry(str(entry_url), entry.get("title") or "", str(video_id or ""),
                                             float(duration) if isinstance(duration, (int, float)) else None,
                                             str(entry.get("channel") or entry.get("uploader") or "")))
        truncated = len(entries) > limit
        return PlaylistInfo(title=(info or {}).get("title") or "", entries=entries[:limit], truncated=truncated)

    # ---- 單一任務下載 ----
    def download(self, task: DownloadTask, token: CancelToken, on_progress: ProgressCallback) -> DownloadResult:
        try:
            with _cancellable(token):
                return self._download(task, token, on_progress)
        except DownloadCancelledError:
            raise
        except Exception as exc:
            if token.cancelled:  # FFmpeg 被終止時會以各種錯誤結束（例如轉檔失敗）：是取消，不是失敗
                raise DownloadCancelledError(token.reason) from exc
            raise

    def _download(self, task: DownloadTask, token: CancelToken, on_progress: ProgressCallback) -> DownloadResult:
        tools = self._tools_provider().require()
        token.raise_if_cancelled()

        output_dir = Path(task.output_dir)
        stem_limit = paths.max_stem_length(output_dir)
        if stem_limit < paths.MIN_STEM_LENGTH:  # 下載完才發現存不了就太晚了
            raise OSError(errno.ENAMETOOLONG, "File name too long", str(output_dir))
        output_dir.mkdir(parents=True, exist_ok=True)
        self._check_writable(output_dir)

        temp_root = output_dir / TEMP_ROOT_NAME
        temp_dir = temp_root / f"task_{task.id}_{uuid.uuid4().hex[:8]}"
        cookie_dir: Path | None = None
        reserved: Path | None = None
        logger = _YdlLogger(task.id)
        success = False
        try:
            _make_task_dir(temp_dir)
            _hide_on_windows(temp_root)
            on_progress(ProgressUpdate(TaskStatus.DOWNLOADING, progress=0.0, stage="取得影片資訊中"))
            cookie_config = self._cookies_provider()
            if cookie_config.source == "file":
                # cookies.txt 副本放在 AppData 的私有暫存資料夾，不放進下載資料夾（可能是隨身碟或雲端同步資料夾）；
                # 任務結束時刪除，異常結束留下的副本在下次啟動時清除
                cookie_dir = paths.private_temp_dir() / f"cookies_{task.id}_{uuid.uuid4().hex[:8]}"
                cookie_dir.mkdir(parents=True, exist_ok=False)
            cookie_options = ydl_cookie_options(cookie_config, cookie_dir or temp_dir)
            prefs = self._preferences_provider()

            info_opts = self._base_options(logger, tools, cookie_options)
            info_opts["format"] = converter.format_selector(task.media_format, task.quality)
            if task.media_format is MediaFormat.MP4:
                info_opts["merge_output_format"] = "mp4"
            with self._ydl_factory(info_opts) as ydl:
                info = ydl.extract_info(task.url, download=False)
            token.raise_if_cancelled()
            if not info:
                raise RuntimeError("無法取得影片資訊")
            if info.get("_type") == "playlist":
                raise RuntimeError("此任務為播放清單，請重新貼上播放清單網址加入佇列")
            # 進行中的直播會一直下載到直播結束（可能數小時、檔案極大，進度也無法估計）：不下載
            if info.get("is_live") or info.get("live_status") == "is_live":
                raise UserFacingError(LIVE_NOW_MESSAGE)
            if info.get("live_status") == "post_live":
                raise UserFacingError(LIVE_PROCESSING_MESSAGE)

            title = str(info.get("title") or info.get("id") or "untitled")
            file_stem = title
            if prefs.clean_titles:
                # MP4 常不是歌曲（vlog、教學）：只在標題或 YouTube 歌曲資訊中找得到演出者時才整理，不用頻道名稱補
                cleaned = clean_title(info, channel_fallback=task.media_format.is_audio)
                if cleaned is not None:
                    # 歌曲資訊（FFmpegMetadata 優先使用 track / artist）與檔名都用整理後的名稱；佇列仍顯示原標題
                    info["track"] = cleaned.track
                    if cleaned.artist:
                        info["artist"] = cleaned.artist
                        info["artists"] = [cleaned.artist]
                    file_stem = cleaned.display
            if task.file_name.strip():
                # 使用者在選歌視窗修改的名稱：「演出者 - 歌名」拆成歌曲資訊，否則整個當歌名
                file_stem = task.file_name.strip()
                artist, sep, track = file_stem.partition(" - ")
                info["track"] = track.strip() if sep and track.strip() else file_stem
                if sep and artist.strip() and track.strip():
                    info["artist"] = artist.strip()
                    info["artists"] = [artist.strip()]
            clip = clip_range(task, info.get("duration"))
            if clip is not None and not task.file_name.strip():
                file_stem += clip_file_suffix(*clip)
            actual = describe_selection(info, task.media_format, task.quality)
            on_progress(ProgressUpdate(TaskStatus.DOWNLOADING, progress=0.0, stage="下載中",
                                       title=title, actual_quality=actual))
            self._check_disk_space(info, task, output_dir)

            refreshes = 0
            failures: dict[str, int] = {}  # 被 403 拒絕的格式 → 次數
            expected_sizes = _format_sizes(info)
            while True:
                finished: set[str] = set()
                try:
                    produced, source_audio = self._run_download(task, info, tools, logger, token, on_progress,
                                                               temp_dir, cookie_options, prefs, clip, finished,
                                                               expected_sizes)
                    break
                except yt_dlp.utils.DownloadError as exc:
                    if token.cancelled or refreshes >= FORBIDDEN_REFRESHES or not _is_forbidden(exc):
                        raise
                    failed_format = _first_unfinished_format(info, finished)
                    if failed_format:
                        failures[failed_format] = failures.get(failed_format, 0) + 1
                    log.warning("任務 %s 的格式 %s 被 YouTube 拒絕（403；已完成：%s）", task.id,
                                failed_format or "?", ", ".join(sorted(finished)) or "無")
                    # 下載途中 YouTube 拒絕（403）：下載連結失效或被暫時拒絕。重新取得連結後，yt-dlp 會從
                    # 暫存資料夾中下載到一半的 .part 檔接著下載（continuedl），不必從頭開始
                    refreshes += 1
                    log.warning("任務 %s 下載途中被 YouTube 拒絕（403），重新取得下載連結（第 %d 次）",
                                task.id, refreshes)
                    stage = f"連線被 YouTube 中斷，重新連線後從中斷處繼續（第 {refreshes} 次）"
                    on_progress(ProgressUpdate(TaskStatus.DOWNLOADING, speed=None, eta=None, stage=stage))
                    token.wait(FORBIDDEN_RETRY_DELAY * refreshes)
                    token.raise_if_cancelled()
                    with self._ydl_factory(info_opts) as ydl:
                        fresh = ydl.extract_info(task.url, download=False)
                    token.raise_if_cancelled()
                    if not fresh:
                        raise
                    for key in ("track", "artist", "artists"):  # 保留整理後的歌曲資訊
                        if key in info:
                            fresh[key] = info[key]
                    # 同一個格式（常見是影片下載完後的音訊）連續被拒：換一個格式。下載時 yt-dlp 會依格式條件
                    # 從剩下的格式重新挑選，已下載完成的另一個分段（例如影片）仍可沿用
                    banned = {fid for fid, n in failures.items() if n >= 2}
                    expected_sizes = _format_sizes(fresh)
                    reselect = False
                    if banned and fresh.get("formats"):
                        remaining = [f for f in fresh["formats"] if str(f.get("format_id")) not in banned]
                        if remaining:
                            log.warning("任務 %s 改用其他格式（略過 %s）", task.id, ", ".join(sorted(banned)))
                            fresh["formats"] = remaining
                            fresh.pop("requested_formats", None)
                            reselect = True
                    if reselect or _format_ids(fresh) != _format_ids(info):
                        # 單一檔案（MP3、已合併的影片）的暫存檔名不含格式編號：換成別的格式時若接著舊格式的
                        # 半截檔案下載，兩種格式會混在同一個檔案而損壞，必須先刪除
                        _drop_single_file_parts(temp_dir)
                    info = fresh
            token.raise_if_cancelled()
            if task.media_format is MediaFormat.MP3 and source_audio.kbps and "未知" in actual:
                actual = describe_mp3(task.quality, source_audio.kbps)
            elif task.media_format is MediaFormat.M4A:
                actual = describe_m4a(source_audio)

            # 先在暫存資料夾中驗證，確認無誤才移到下載資料夾
            on_progress(ProgressUpdate(TaskStatus.PROCESSING, progress=98.0, stage="檢查輸出檔案中"))
            media_info = self._probe(produced, task.media_format, tools.ffprobe)  # type: ignore[arg-type]
            token.raise_if_cancelled()

            subtitle: tuple[Path, SubtitleChoice] | None = None
            subtitle_note = ""
            if prefs.subtitles and task.media_format is MediaFormat.MP4 and clip is not None:
                subtitle_note = "；字幕：片段不下載字幕"
            elif prefs.subtitles and task.media_format is MediaFormat.MP4:
                on_progress(ProgressUpdate(TaskStatus.PROCESSING, progress=98.5, stage="下載字幕中"))
                subtitle, subtitle_note = self._download_subtitle(info, tools, logger, temp_dir, cookie_options)
                token.raise_if_cancelled()

            on_progress(ProgressUpdate(TaskStatus.PROCESSING, progress=99.0, stage="移動檔案中"))
            ext = task.media_format.value
            # 太長時截短標題；片段的時間後綴在最後面，要保留下來才能分辨不同片段
            suffix = clip_file_suffix(*clip) if clip is not None and not task.file_name.strip() else ""
            stem = sanitize_filename(file_stem.removesuffix(suffix), stem_limit - len(suffix)) + suffix
            while True:
                reserved = self.reserver.reserve(output_dir, stem, ext)
                if move_no_overwrite(produced, reserved):
                    break
                # 保留後到移動前被其他程式建立了同名檔案：改用下一個編號
                self.reserver.release(reserved)
                reserved = None
            final_path = reserved
            if subtitle is not None:
                subtitle_note = _move_subtitle(subtitle[0], final_path, subtitle[1])
            actual = describe_result(media_info, task.media_format, task.quality, actual) + subtitle_note
            if clip is not None:
                actual += f"；{clip_text(*clip)}"  # 實際下載的範圍（超過影片長度時為「結尾」）
            success = True
            return DownloadResult(final_path, title, actual, media_info)
        except _YtdlpDownloadCancelled as exc:
            raise DownloadCancelledError(token.reason) from exc
        finally:
            if cookie_dir is not None:
                _remove_tree(cookie_dir)
            _remove_tree(temp_dir)
            try:
                temp_root.rmdir()  # 只有在沒有其他任務使用時（空資料夾）才會成功
            except OSError:
                pass
            if reserved is not None:
                self.reserver.release(reserved)
            if not success:
                log.info("任務 %s 未成功，已清除暫存資料夾 %s", task.id, temp_dir)

    def _run_download(self, task, info, tools, logger, token, on_progress, temp_dir: Path,
                      cookie_options: dict[str, Any] | None = None,
                      prefs: DownloadPreferences | None = None,
                      clip: tuple[float, float | None] | None = None,
                      finished_formats: set[str] | None = None,
                      expected_sizes: list[int | None] | None = None) -> tuple[Path, SourceAudio]:
        """在暫存資料夾內完成下載與 FFmpeg 後處理，回傳（暫存資料夾中的成品路徑, 原始音訊的位元率與編碼）。

        yt-dlp 的 home 路徑設為任務專屬暫存資料夾，因此 yt-dlp 不會讀取、覆蓋或刪除
        下載資料夾中的任何既有檔案（例如誤把同名的既有檔案當成「已下載」再刪除）。
        """
        aggregator = _ProgressAggregator(expected_sizes or _format_sizes(info))
        last_emit = [0.0]
        source_audio = SourceAudio()

        def progress_hook(d: dict) -> None:
            if token.cancelled:
                raise _HookCancelled()
            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                key = str((d.get("info_dict") or {}).get("format_id") or d.get("filename") or "0")
                pct = aggregator.update(key, float(d.get("downloaded_bytes") or 0), total)
                now = time.monotonic()
                if now - last_emit[0] >= 0.2:
                    last_emit[0] = now
                    eta = d.get("eta")
                    on_progress(ProgressUpdate(
                        TaskStatus.DOWNLOADING, progress=pct * DOWNLOAD_PROGRESS_SHARE / 100,
                        speed=d.get("speed"), eta=int(eta) if eta is not None else None, stage="下載中"))
            elif status == "finished":
                format_id = (d.get("info_dict") or {}).get("format_id")
                if format_id:
                    # 續傳時已下載好的分段只會收到 finished（沒有 downloading）：一樣要計入，否則進度會從 0% 重來
                    size = d.get("total_bytes") or d.get("downloaded_bytes")
                    if size:
                        aggregator.update(str(format_id), float(size), size)
                    if finished_formats is not None:
                        finished_formats.add(str(format_id))
            elif status == "error":
                log.warning("任務 %s 下載分段發生錯誤", task.id)

        def postprocessor_hook(d: dict) -> None:
            if token.cancelled:
                raise _HookCancelled()
            name = d.get("postprocessor") or ""
            if name == "ExtractAudio" and d.get("status") == "started" and source_audio.kbps is None:
                if task.media_format is MediaFormat.M4A:
                    self._probe_source_audio(d.get("info_dict") or {}, tools, source_audio)
                else:
                    source_audio.kbps = self._source_audio_kbps(d.get("info_dict") or {}, tools)
            if d.get("status") == "started" and name not in SILENT_POSTPROCESSORS:
                stage = POSTPROCESSOR_STAGES.get(name, f"後處理中（{name}）")
                if name == "ExtractAudio" and task.media_format is MediaFormat.M4A:
                    stage = "存成 M4A 中"
                on_progress(ProgressUpdate(TaskStatus.PROCESSING, progress=DOWNLOAD_PROGRESS_SHARE,
                                           speed=None, eta=None, stage=stage))

        prefs = prefs or DownloadPreferences()
        embed_metadata = prefs.embed_metadata
        opts = self._base_options(logger, tools, cookie_options)
        opts.update({
            "format": converter.format_selector(task.media_format, task.quality),
            # 縮圖也寫在暫存資料夾（media.jpg），嵌入後由 yt-dlp 刪除，殘留的會隨暫存資料夾清除
            "writethumbnail": embed_metadata,
            # 固定的 ASCII 暫存檔名：避免標題中的特殊字元與過長路徑問題
            "outtmpl": {"default": "media.%(ext)s"},
            "paths": {"home": str(temp_dir)},
            "postprocessors": converter.postprocessors(task.media_format, task.quality, embed_metadata),
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        })
        if task.media_format is MediaFormat.MP4:
            opts["merge_output_format"] = "mp4"
        if clip is not None:
            # 只下載片段：yt-dlp 交給 FFmpeg 只抓指定時間範圍（不必下載整部影片）
            start, end = clip
            opts["download_ranges"] = yt_dlp.utils.download_range_func(
                None, [(start, end if end is not None else float("inf"))])
            opts["force_keyframes_at_cuts"] = False  # 不重新編碼影片，速度快；MP4 開頭可能提早到前一個關鍵影格

        with self.rate_limit.share(opts, prefs.rate_limit), self._ydl_factory(opts) as ydl:
            result = ydl.process_ie_result(info, download=True)
        token.raise_if_cancelled()

        ext = f".{task.media_format.value}"
        candidates = [Path(item.get("filepath") or "") for item in (result or {}).get("requested_downloads") or []]
        candidates.append(temp_dir / f"media{ext}")
        temp_resolved = temp_dir.resolve()
        for path in candidates:
            if path.suffix.lower() == ext and path.is_file() and path.resolve().parent == temp_resolved:
                return path, source_audio
        raise RuntimeError("下載程序結束但找不到輸出檔案")

    def _download_subtitle(self, info: dict, tools: ToolInfo, logger, temp_dir: Path,
                           cookie_options: dict[str, Any] | None) -> tuple[tuple[Path, SubtitleChoice] | None, str]:
        """另外下載一種字幕並轉成 SRT（在暫存資料夾中）。字幕是附加項目：失敗只回傳附註，不影響影片。"""
        choice = choose_subtitle(info)
        if choice is None:
            return None, "；此影片沒有可用字幕"
        opts = self._base_options(logger, tools, cookie_options)
        opts.update({
            "skip_download": True,
            "writesubtitles": not choice.automatic,
            "writeautomaticsub": choice.automatic,
            "subtitleslangs": [choice.lang],
            "subtitlesformat": "srt/vtt/best",
            "outtmpl": {"default": "media.%(ext)s"},
            "paths": {"home": str(temp_dir)},
            "postprocessors": [{"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"}],
        })
        try:
            with self._ydl_factory(opts) as ydl:
                ydl.process_ie_result(dict(info), download=True)
        except Exception:  # 字幕失敗不可讓整個任務失敗
            log.warning("字幕下載失敗（%s）", choice.lang, exc_info=True)
            return None, "；字幕下載失敗（影片不受影響）"
        produced = temp_dir / f"media.{choice.lang}.srt"
        if not produced.is_file():
            return None, "；字幕下載失敗（影片不受影響）"
        return (produced, choice), ""

    @staticmethod
    def _source_audio_kbps(info: dict, tools: ToolInfo) -> float | None:
        """MP3 轉檔前以 FFprobe 量測原始音訊位元率（yt-dlp 未提供 abr 時使用）。"""
        abr = info.get("abr")
        if abr:
            return float(abr)
        source = info.get("filepath")
        if not source or tools.ffprobe is None:
            return None
        try:
            bitrate = converter.probe_media(Path(source), tools.ffprobe).audio_bitrate
        except converter.MediaProbeError:
            return None
        return bitrate / 1000 if bitrate else None

    @staticmethod
    def _probe_source_audio(info: dict, tools: ToolInfo, audio: SourceAudio) -> None:
        """M4A：以 FFprobe 確認下載到的音訊編碼（不是 AAC 就會被轉換）與位元率；讀不到時改用 yt-dlp 的資訊。"""
        source = info.get("filepath")
        if source and tools.ffprobe is not None:
            try:
                media = converter.probe_media(Path(source), tools.ffprobe)
                audio.codec = media.audio_codec
                audio.kbps = media.audio_bitrate / 1000 if media.audio_bitrate else None
            except converter.MediaProbeError:
                log.warning("無法讀取原始音訊的編碼", exc_info=True)
        audio.kbps = audio.kbps or info.get("abr")

    @staticmethod
    def _check_writable(directory: Path) -> None:
        probe = directory / f".ytmt_write_test_{uuid.uuid4().hex[:8]}"
        try:
            with open(probe, "wb") as fh:
                fh.write(b"0")
        finally:
            _safe_unlink(probe)

    @staticmethod
    def _check_disk_space(info: dict, task: DownloadTask, directory: Path) -> None:
        requested = info.get("requested_formats") or [info]
        sizes = [f.get("filesize") or f.get("filesize_approx") for f in requested]
        free = shutil.disk_usage(directory).free
        if all(sizes):
            size = sum(sizes)  # type: ignore[arg-type]
            if task.media_format is MediaFormat.MP3:
                duration = float(info.get("duration") or 0)
                needed = size + int(duration * int(task.quality) * 1000 / 8)
            else:
                needed = size * 2  # 合併時暫存檔與成品會同時存在
            needed = int(needed * 1.05) + 20 * 1024 * 1024
        else:
            needed = MIN_FREE_BYTES
        if free < needed:
            raise InsufficientDiskSpaceError(needed, free, str(directory))


def clip_range(task: DownloadTask, duration: object) -> tuple[float, float | None] | None:
    """任務的片段範圍（開始, 結束或 None=到結尾）；不是片段時回傳 None。依影片長度檢查並修正。"""
    if not task.is_clip:
        return None
    start = max(0.0, float(task.clip_start or 0))
    end = float(task.clip_end) if task.clip_end is not None else None
    length = float(duration) if isinstance(duration, (int, float)) and duration > 0 else None
    if length is not None:
        if start >= length:
            raise RuntimeError(f"片段的開始時間 {format_clock(start)} 超過影片長度 {format_clock(length)}")
        if end is not None and end >= length:
            end = None  # 超過影片長度：下載到結尾
    if end is not None and end <= start:
        raise RuntimeError("片段的結束時間必須晚於開始時間")
    return start, end


def _clock_for_filename(seconds: float) -> str:
    return format_clock(seconds).replace(":", ".")  # Windows 檔名不能有「:」


def clip_file_suffix(start: float, end: float | None) -> str:
    """片段的檔名後綴，例如「（片段 1.20-4.35）」，避免與完整版同名。"""
    return f"（片段 {_clock_for_filename(start)}-{_clock_for_filename(end) if end is not None else '結尾'}）"


def describe_selection(info: dict, media_format: MediaFormat, quality: str) -> str:
    """依 yt-dlp 選定的格式說明實際可取得的品質，原始素材不足時明確標示；
    素材有更高解析度時附上最高解析度，讓使用者知道還有更高畫質可選。"""
    formats = info.get("formats") or []
    requested = info.get("requested_formats") or [info]
    if media_format is MediaFormat.MP4:
        heights = sorted({int(f["height"]) for f in formats
                          if f.get("height") and f.get("vcodec") not in (None, "none")})
        chosen = next((f.get("height") for f in requested if f.get("height")), None) or info.get("height")
        if not chosen:
            return "解析度未知"
        text = f"{int(chosen)}p"
        available = "、".join(f"{h}p" for h in heights) if heights else "未知"
        if quality != "best" and int(chosen) < int(quality):
            text += f"（原始素材無 {quality}p，可用解析度：{available}）"
        elif heights and heights[-1] > int(chosen):
            text += f"（最高 {heights[-1]}p，可用解析度：{available}）"
        return text
    abr = next((f.get("abr") for f in requested if f.get("abr")), None) or info.get("abr")
    if media_format is MediaFormat.M4A:
        return describe_m4a(SourceAudio(kbps=abr))
    return describe_mp3(quality, abr)


def describe_m4a(audio: SourceAudio) -> str:
    kbps = f"約 {round(float(audio.kbps))} kbps" if audio.kbps else ""
    if audio.codec and audio.codec != "aac":
        source = "，".join(filter(None, (audio.codec.upper(), kbps)))
        return f"M4A {converter.M4A_CONVERT_KBPS} kbps（影片沒有 M4A 音訊，已由 {source} 轉換）"
    return "M4A 原始音質（" + "，".join(filter(None, (kbps, "未重新壓縮"))) + "）"


def describe_mp3(quality: str, source_kbps: float | None) -> str:
    if not source_kbps:
        return f"MP3 {quality} kbps（原始音源位元率未知）"
    abr = round(float(source_kbps))
    text = f"MP3 {quality} kbps（原始音源約 {abr} kbps"
    if int(quality) > abr:
        text += "，輸出位元率高於原始音源，實際音質不會提升"
    return text + "）"


def describe_result(media: MediaInfo, media_format: MediaFormat, quality: str, selection: str) -> str:
    """以 FFprobe 實測結果更新品質說明，保留選擇格式時的附註（原始素材不足、最高解析度）。"""
    if media_format is MediaFormat.MP4 and media.height:
        codecs = "/".join(c for c in (media.video_codec, media.audio_codec) if c)
        text = f"{media.height}p" + (f" {codecs}" if codecs else "")
        if "（" in selection:
            text += selection[selection.index("（"):]
        elif quality != "best" and media.height < int(quality):
            text += f"（原始素材無 {quality}p）"
        return text
    return selection


def _is_junction(path: Path) -> bool:
    """Windows 的目錄連接（junction）：Path.is_symlink() 不會判定為捷徑，需另外檢查。"""
    return getattr(os.path, "isjunction", lambda _p: False)(path)


def _newest_mtime(folder: Path) -> float:
    newest = folder.stat().st_mtime
    for root, dirs, files in os.walk(folder, followlinks=False):
        for name in (*dirs, *files):
            newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
    return newest


def clean_stale_temp_dirs(folders: Iterable[str | Path], max_age: float = STALE_TEMP_SECONDS,
                          now: float | None = None) -> int:
    """清除上次異常結束（停電、從工作管理員強制結束）留下的任務暫存資料夾；回傳刪除的資料夾數。

    正常結束、失敗或取消時暫存資料夾都會立即刪除；只有程式被強制中斷時才會留下下載到一半的檔案，
    而 .ytmt_tmp 是隱藏資料夾，使用者看不到也不知道要刪。為了不誤刪：
    - 只處理下載資料夾中 .ytmt_tmp 裡、名稱符合 task_<編號>_<8 碼> 的資料夾（本程式建立的格式），不碰其他檔案；
    - 其中所有檔案都超過 max_age 沒有變動才刪除（正在下載的任務會持續寫入；同一個資料夾也可能有
      另一位 Windows 使用者正在下載）；
    - 不跟隨捷徑（symlink / junction）。
    """
    now = time.time() if now is None else now
    removed = 0
    seen: set[str] = set()
    for folder in folders:
        if not folder:
            continue
        root = Path(folder) / TEMP_ROOT_NAME
        key = os.path.normcase(os.path.abspath(root))
        if key in seen:
            continue
        seen.add(key)
        try:
            if not root.is_dir() or root.is_symlink() or _is_junction(root):
                continue  # .ytmt_tmp 本身是捷徑（例如被換成指向其他資料夾的 junction）時不處理
            entries = list(root.iterdir())
        except OSError:
            continue  # 例如網路磁碟或隨身碟沒有連線
        for entry in entries:
            try:
                if (not _TASK_DIR_NAME.match(entry.name) or entry.is_symlink() or not entry.is_dir()
                        or _is_junction(entry)):
                    continue
                if now - _newest_mtime(entry) < max_age:
                    continue
                shutil.rmtree(entry)
                removed += 1
                log.info("已清除上次異常結束留下的暫存資料夾 %s", entry)
            except OSError:
                log.warning("無法清除暫存資料夾 %s", entry, exc_info=True)
        try:
            root.rmdir()  # 空了才會成功
        except OSError:
            pass
    return removed


_SINGLE_FILE_PART = re.compile(r"^media\.[^.]+\.(part|ytdl)")  # 分開下載的影音為 media.f<格式>.<副檔名>.part


def _format_sizes(info: dict) -> list[int | None]:
    return [f.get("filesize") or f.get("filesize_approx") for f in info.get("requested_formats") or [info]]


def _format_ids(info: dict) -> list[str]:
    return [str(f.get("format_id")) for f in info.get("requested_formats") or [info]]


def _drop_single_file_parts(temp_dir: Path) -> None:
    for item in temp_dir.iterdir():
        if _SINGLE_FILE_PART.match(item.name):
            _safe_unlink(item)


def _first_unfinished_format(info: dict, finished: set[str]) -> str | None:
    """依下載順序（影片 → 音訊）找出第一個還沒下載完成的格式：被拒絕的就是它。"""
    for fmt in info.get("requested_formats") or [info]:
        format_id = fmt.get("format_id")
        if format_id and "+" not in str(format_id) and str(format_id) not in finished:
            return str(format_id)
    return None


def _is_forbidden(exc: BaseException) -> bool:
    """yt-dlp 下載影片資料時收到 HTTP 403（下載連結失效或被暫時拒絕）。"""
    return "HTTP Error 403" in str(exc)


def _make_task_dir(path: Path, attempts: int = 15) -> None:
    """建立任務暫存資料夾。

    Windows 上剛被其他任務刪除的 .ytmt_tmp 若仍被防毒軟體或索引服務開啟，會暫時處於「等待刪除」狀態，
    此時在其中建立資料夾會得到「存取被拒」；稍候重試即可。
    """
    for attempt in range(attempts):
        try:
            path.mkdir(parents=True, exist_ok=False)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2)


def _move_subtitle(source: Path, video: Path, choice: SubtitleChoice) -> str:
    """把字幕移到影片旁（同檔名 .srt，播放器會自動載入）；同名檔已存在時改用「檔名.語言.srt」，仍存在則不儲存。"""
    for target in (video.with_suffix(".srt"), video.with_name(f"{video.stem}.{choice.lang}.srt")):
        if move_no_overwrite(source, target):
            return f"；字幕：{choice.label}"
    return "；字幕檔名已被使用，未儲存字幕"


def move_no_overwrite(src: Path, dst: Path) -> bool:
    """將 src 移到 dst；dst 已存在時不覆蓋並回傳 False。src 與 dst 位於同一磁碟區。"""
    if os.name == "nt":
        try:
            os.rename(src, dst)  # Windows 上目的檔存在時會拋出 FileExistsError
        except FileExistsError:
            return False
        return True
    try:
        os.link(src, dst)  # POSIX：link 在目的檔存在時失敗，不會覆蓋
    except FileExistsError:
        return False
    except OSError:
        # 不支援硬連結的檔案系統（例如 exFAT）
        if dst.exists():
            return False
        os.rename(src, dst)
        return True
    src.unlink()
    return True


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("無法刪除檔案 %s", path, exc_info=True)


def _hide_on_windows(path: Path) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)  # type: ignore[attr-defined]
    except Exception:  # 隱藏屬性僅為美觀，失敗不影響功能
        log.debug("無法設定隱藏屬性 %s", path, exc_info=True)
