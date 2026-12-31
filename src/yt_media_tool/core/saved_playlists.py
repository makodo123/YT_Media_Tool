"""記住下載過的播放清單，之後可以一次檢查每個清單有沒有新歌。

- 從播放清單加入影片時自動記錄（清單 ID、名稱、格式與品質、存放資料夾、當時清單中的所有影片 ID）。
- 「新歌」＝上次之後才加進清單、而且還沒下載過的影片；上次看過但沒有勾選的歌不會一直重複出現。
- 存在資料庫的 application_settings（不改資料表，裝回舊版時資料庫仍能開啟）。
- 同一個清單用不同格式下載時分開記錄（格式、資料夾與看過的影片各自獨立）。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from yt_media_tool.core.download_index import DownloadedIndex, video_key
from yt_media_tool.core.downloader import PlaylistEntry
from yt_media_tool.core.task_models import MediaFormat, now_iso, quality_options
from yt_media_tool.core.url_parser import ParsedUrl, UrlKind
from yt_media_tool.storage.database import Database
from yt_media_tool.utils.paths import replace_path_prefix

SETTING_KEY = "playlists.saved"
MAX_SAVED = 100
MAX_SEEN = 2000  # 每個清單最多記住幾部看過的影片
UNAVAILABLE_TITLES = {"[Private video]", "[Deleted video]"}  # 清單中已無法觀看的影片，不算新歌


MEDIA_FORMATS = tuple(fmt.value for fmt in MediaFormat)
_PLAYLIST_ID = re.compile(r"[A-Za-z0-9_-]{2,64}")


def is_mix(playlist_id: str) -> bool:
    """YouTube 自動產生的「合輯」（RD 開頭）每次內容都不同，檢查新歌沒有意義；RDCLAK 是官方編輯的固定歌單。"""
    return playlist_id.startswith("RD") and not playlist_id.startswith("RDCLAK")


@dataclass
class SavedPlaylist:
    playlist_id: str
    title: str
    formats: list[list[str]]  # [[格式, 品質], …]，例如 [["mp4", "1080"], ["mp3", "320"]]
    folder: str  # 實際存放的資料夾（含清單名稱的子資料夾）
    seen: list[str] = field(default_factory=list)
    checked_at: str = ""

    @property
    def key(self) -> str:
        return f"{self.playlist_id}|{'+'.join(fmt for fmt, _ in self.formats)}"

    @property
    def targets(self) -> list[tuple[MediaFormat, str]]:
        return [(MediaFormat(fmt), quality) for fmt, quality in self.formats]

    @property
    def source_url(self) -> str:
        return ParsedUrl("", UrlKind.PLAYLIST, None, self.playlist_id).playlist_source_url or ""

    def new_entries(self, entries: Iterable[PlaylistEntry], index: DownloadedIndex) -> list[PlaylistEntry]:
        """清單中的新歌：上次沒看過，而且所選的格式沒有全部下載過。"""
        seen = set(self.seen)
        return [e for e in entries if e.title not in UNAVAILABLE_TITLES and entry_id(e) not in seen
                and not all(index.find(e.url, fmt) for fmt, _ in self.targets)]


def entry_id(entry: PlaylistEntry) -> str:
    return entry.video_id or video_key(entry.url)


def available_ids(entries: Iterable[PlaylistEntry]) -> list[str]:
    """清單中可觀看的影片 ID（目前是私人的影片之後公開時，才會算成新歌）。"""
    return [entry_id(e) for e in entries if e.title not in UNAVAILABLE_TITLES]


def _parse(item: Any) -> SavedPlaylist | None:
    """讀取一筆紀錄；格式不符（例如資料損壞）時回傳 None。"""
    if not isinstance(item, dict):
        return None
    texts = [item.get(name) for name in ("playlist_id", "title", "folder")]
    if not isinstance(texts[0], str) or not _PLAYLIST_ID.fullmatch(texts[0]):
        return None  # 會組成網址：只接受清單 ID 的字元
    formats, seen, checked = item.get("formats"), item.get("seen"), item.get("checked_at")
    if not all(isinstance(t, str) and t for t in texts) or not isinstance(formats, list) or not formats:
        return None
    for pair in formats:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(v, str) for v in pair)
                and pair[0] in MEDIA_FORMATS and pair[1] in quality_options(MediaFormat(pair[0]))):
            return None
    ids = [v for v in seen if isinstance(v, str)] if isinstance(seen, list) else []
    return SavedPlaylist(texts[0], texts[1], formats, texts[2], ids, checked if isinstance(checked, str) else "")


class SavedPlaylistStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def load(self) -> list[SavedPlaylist]:
        """記住的播放清單，最近使用的在前。"""
        items = self._db.get_setting(SETTING_KEY, [])
        return [p for p in map(_parse, items if isinstance(items, list) else []) if p is not None]

    def _save(self, playlists: list[SavedPlaylist]) -> None:
        self._db.set_setting(SETTING_KEY, [asdict(p) for p in playlists[:MAX_SAVED]])

    def remember(self, playlist: SavedPlaylist) -> None:
        """記錄（或更新）一個播放清單；看過的影片與先前的紀錄合併。"""
        playlists = self.load()
        previous = next((p for p in playlists if p.key == playlist.key), None)
        playlist.seen = _merge(playlist.seen, previous.seen if previous else [])
        playlist.checked_at = playlist.checked_at or now_iso()
        self._save([playlist, *(p for p in playlists if p.key != playlist.key)])

    def mark_checked(self, key: str, seen: Iterable[str] = ()) -> None:
        """記錄檢查時間；seen 為這次已處理過、之後不再算新歌的影片。"""
        playlists = self.load()
        for playlist in playlists:
            if playlist.key == key:
                playlist.checked_at = now_iso()
                playlist.seen = _merge(seen, playlist.seen)
        self._save(playlists)

    def forget(self, keys: Iterable[str]) -> int:
        """不再檢查這些清單（只刪除紀錄，不刪除任何檔案）；回傳移除的數量。"""
        drop, playlists = set(keys), self.load()
        kept = [p for p in playlists if p.key not in drop]
        if len(kept) != len(playlists):
            self._save(kept)
        return len(playlists) - len(kept)

    def forget_deleted_folders(self, is_gone: Callable[[str], bool], in_use: Iterable[str] = ()) -> int:
        """存放資料夾已被使用者刪除的清單不再檢查；in_use 為還有任務要存入的資料夾（可能只是還沒建立）。"""
        busy = set(in_use)
        return self.forget(p.key for p in self.load() if p.folder not in busy and is_gone(p.folder))

    def rename_folder(self, old: str, new: str) -> None:
        playlists, changed = self.load(), False
        for playlist in playlists:
            moved = replace_path_prefix(playlist.folder, old, new)
            if moved:
                playlist.folder, changed = moved, True
        if changed:
            self._save(playlists)


def _merge(first: Iterable[str], second: Iterable[str]) -> list[str]:
    return list(dict.fromkeys([*first, *second]))[:MAX_SEEN]
