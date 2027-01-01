"""應用程式設定：以 application_settings 資料表保存，載入時驗證並套用預設值。"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from yt_media_tool.core.cookies import COOKIE_SOURCES, CookieConfig
from yt_media_tool.core.downloader import CHANNEL_ID, DownloadPreferences
from yt_media_tool.core.task_models import M4A_ORIGINAL, MP3_QUALITIES, MP4_QUALITIES, MediaFormat
from yt_media_tool.storage.database import Database
from yt_media_tool.utils import paths

BOTH_FORMATS = "mp4+mp3"  # 預設格式：同一部影片兩種格式都下載
BOTH_WITH_M4A = "mp4+m4a"  # 同上，音樂保留原始音質
MIN_CONCURRENT = 1
MAX_CONCURRENT = 5
WARN_CONCURRENT = 3  # 達到這個數量時在設定畫面提醒：較容易被 YouTube 要求驗證
MAX_RATE_LIMIT_MBPS = 100.0


@dataclass
class AppSettings:
    download_dir: str = field(default_factory=lambda: str(paths.default_download_dir()))
    max_concurrent: int = 1
    default_format: str = MediaFormat.MP4.value
    default_mp3_quality: str = "192"
    default_mp4_quality: str = "1080"
    open_folder_on_complete: bool = False
    keep_history: bool = True
    ffmpeg_dir: str = ""  # 自訂 FFmpeg 位置（空白表示自動偵測）
    cookies_source: str = "none"  # YouTube 登入資訊來源：none / firefox / file
    cookies_file: str = ""  # cookies_source 為 file 時的 cookies.txt 路徑
    embed_metadata: bool = True  # 寫入標題、演出者並以影片縮圖作為封面
    playlist_subfolder: bool = True  # 播放清單的影片存到以清單名稱命名的子資料夾
    playlist_m3u: bool = True  # 播放清單下載後產生依原順序排列的清單檔（.m3u8）
    clean_titles: bool = True  # MP3 自動整理歌名（「演出者 - 歌名」）
    notify_on_complete: bool = True  # 佇列全部完成時通知（工作列閃爍、系統通知）
    rate_limit_mbps: float = 0.0  # 全部任務合計的下載速度上限（MB/s）；0 表示不限制
    download_subtitles: bool = False  # MP4 一併下載字幕
    auto_paste_clipboard: bool = True  # 切回程式時自動帶入剪貼簿中的 YouTube 網址
    check_updates: bool = True  # 啟動時檢查 GitHub 是否有新的正式版
    auto_download_updates: bool = True  # 有新版本時自動在背景下載（安裝前會先詢問；僅安裝版）
    skipped_update_version: str = ""  # 使用者選擇「略過這個版本」的版本號
    pending_update_version: str = ""  # 已啟動自動更新、等待安裝完成的版本（下次啟動時確認是否成功）
    mcp_enabled: bool = False  # 允許 AI 助理透過 MCP 查詢紀錄、佇列並把網址帶入輸入框（mcp_server 直接讀取此值）
    # AI 助理帶入的影片屬於這些頻道時直接加入佇列（不需確認）：[{"id": "UC…", "name": "頻道名稱"}]
    mcp_auto_channels: list = field(default_factory=list)

    def validated(self) -> AppSettings:
        defaults = AppSettings()
        s = dataclasses.replace(self)
        try:
            s.max_concurrent = min(MAX_CONCURRENT, max(MIN_CONCURRENT, int(s.max_concurrent)))
        except (TypeError, ValueError):
            s.max_concurrent = defaults.max_concurrent
        if s.default_format not in (*(fmt.value for fmt in MediaFormat), BOTH_FORMATS, BOTH_WITH_M4A):
            s.default_format = defaults.default_format
        if not isinstance(s.default_mp3_quality, str) or s.default_mp3_quality not in MP3_QUALITIES:
            s.default_mp3_quality = defaults.default_mp3_quality
        if not isinstance(s.default_mp4_quality, str) or s.default_mp4_quality not in MP4_QUALITIES:
            s.default_mp4_quality = defaults.default_mp4_quality
        if not isinstance(s.download_dir, str) or not s.download_dir.strip():
            s.download_dir = defaults.download_dir
        s.open_folder_on_complete = bool(s.open_folder_on_complete)
        s.keep_history = bool(s.keep_history)
        s.embed_metadata = bool(s.embed_metadata)
        s.playlist_subfolder = bool(s.playlist_subfolder)
        s.playlist_m3u = bool(s.playlist_m3u)
        s.clean_titles = bool(s.clean_titles)
        s.notify_on_complete = bool(s.notify_on_complete)
        try:
            s.rate_limit_mbps = min(MAX_RATE_LIMIT_MBPS, max(0.0, round(float(s.rate_limit_mbps), 1)))
        except (TypeError, ValueError):
            s.rate_limit_mbps = defaults.rate_limit_mbps
        s.download_subtitles = bool(s.download_subtitles)
        s.auto_paste_clipboard = bool(s.auto_paste_clipboard)
        s.check_updates = bool(s.check_updates)
        s.auto_download_updates = bool(s.auto_download_updates)
        s.mcp_enabled = s.mcp_enabled is True  # 只接受明確的 True（與 mcp_server.McpServer.enabled 相同）
        s.mcp_auto_channels = valid_channels(s.mcp_auto_channels)
        s.skipped_update_version = s.skipped_update_version if isinstance(s.skipped_update_version, str) else ""
        s.pending_update_version = s.pending_update_version if isinstance(s.pending_update_version, str) else ""
        s.ffmpeg_dir = s.ffmpeg_dir if isinstance(s.ffmpeg_dir, str) else ""
        if not isinstance(s.cookies_source, str) or s.cookies_source not in COOKIE_SOURCES:
            s.cookies_source = defaults.cookies_source
        s.cookies_file = s.cookies_file if isinstance(s.cookies_file, str) else ""
        return s

    def download_preferences(self) -> DownloadPreferences:
        # 速度上限是全部任務合計；由 Downloader.rate_limit 平均分給正在下載的任務
        total = int(self.rate_limit_mbps * 1024 * 1024) if self.rate_limit_mbps else None
        return DownloadPreferences(self.embed_metadata, total, self.download_subtitles, self.clean_titles)

    def cookie_config(self) -> CookieConfig:
        return CookieConfig(self.cookies_source, self.cookies_file)

    def default_formats(self) -> list[MediaFormat]:
        if self.default_format == BOTH_FORMATS:
            return [MediaFormat.MP4, MediaFormat.MP3]
        if self.default_format == BOTH_WITH_M4A:
            return [MediaFormat.MP4, MediaFormat.M4A]
        return [MediaFormat(self.default_format)]

    def default_quality_for(self, media_format: MediaFormat) -> str:
        return {MediaFormat.MP4: self.default_mp4_quality, MediaFormat.MP3: self.default_mp3_quality,
                MediaFormat.M4A: M4A_ORIGINAL}[media_format]


MAX_AUTO_CHANNELS = 50


def valid_channels(value: object) -> list[dict[str, str]]:
    """自動下載白名單：只保留格式正確、不重複的頻道（頻道 ID 為 UC 開頭的 24 碼）。"""
    channels: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        channel_id, name = item.get("id"), item.get("name")
        if isinstance(channel_id, str) and CHANNEL_ID.match(channel_id) and channel_id not in seen:
            seen.add(channel_id)
            channels.append({"id": channel_id, "name": name[:100] if isinstance(name, str) and name else channel_id})
    return channels[:MAX_AUTO_CHANNELS]


class SettingsStore:
    PREFIX = "settings."

    def __init__(self, db: Database) -> None:
        self._db = db

    def load(self) -> AppSettings:
        stored = self._db.all_settings()
        kwargs = {}
        for f in dataclasses.fields(AppSettings):
            key = self.PREFIX + f.name
            if key in stored:
                kwargs[f.name] = stored[key]
        return AppSettings(**kwargs).validated()

    def save(self, settings: AppSettings) -> AppSettings:
        settings = settings.validated()
        for f in dataclasses.fields(AppSettings):
            self._db.set_setting(self.PREFIX + f.name, getattr(settings, f.name))
        return settings
