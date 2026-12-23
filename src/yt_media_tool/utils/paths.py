"""路徑相關工具：AppData 位置、隨附執行檔位置、安全檔名與同名檔案處理。

資料庫、設定與日誌一律寫入使用者 AppData（Windows）或 XDG 資料目錄（其他平台），
絕不寫入 EXE 所在的安裝目錄。
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from yt_media_tool import APP_ID

# Windows 不允許的檔名字元與保留名稱
_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *(f"COM{i}" for i in (*range(1, 10), "¹", "²", "³")),
    *(f"LPT{i}" for i in (*range(1, 10), "¹", "²", "³")),
}
MAX_STEM_LENGTH = 150
MIN_STEM_LENGTH = 20  # 資料夾路徑太長、剩下的檔名長度不到這個字數時，不開始下載


def is_windows() -> bool:
    return sys.platform.startswith("win")


def harden_executable_search() -> None:
    """Windows 尋找執行檔（shutil.which、CreateProcess）時預設會先找「目前資料夾」。

    免安裝版從「下載」資料夾執行時，目前資料夾可能有不明來源的 ffmpeg.exe / deno.exe；
    設定這個環境變數後只搜尋 PATH（隨附版本與設定中指定的位置不受影響）。
    """
    if is_windows():
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"


def is_frozen() -> bool:
    """是否為 PyInstaller 打包後的執行環境。"""
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """隨附資源所在目錄（打包後為 _internal，開發時為專案根目錄）。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    # src/yt_media_tool/utils/paths.py -> 專案根目錄
    return Path(__file__).resolve().parents[3]


def executable_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return bundle_dir()


def app_data_dir() -> Path:
    """應用程式資料目錄；可用環境變數 YTMT_DATA_DIR 覆寫（測試用）。"""
    override = os.environ.get("YTMT_DATA_DIR")
    if override:
        base = Path(override)
    elif is_windows():
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        base = Path(root) / APP_ID if root else Path.home() / "AppData" / "Local" / APP_ID
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = (Path(xdg) if xdg else Path.home() / ".local" / "share") / APP_ID
    base.mkdir(parents=True, exist_ok=True)
    return base


def database_path() -> Path:
    return app_data_dir() / "yt_media_tool.sqlite3"


def private_temp_dir() -> Path:
    """只有本程式使用的暫存資料夾（位於 AppData），用來放 cookies.txt 副本等不該出現在下載資料夾的檔案。

    下載資料夾可能是隨身碟、網路磁碟或雲端同步資料夾；登入資訊的副本不可放在那裡，
    否則程式被強制結束時會把副本留在外部裝置上。
    """
    path = app_data_dir() / "tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


_LEGACY_TEMP_NAME = re.compile(r"ytmt_(playlist|info)_[a-z0-9_]{8}")


def use_private_temp() -> None:
    """啟動時呼叫：清除上次留下的私有暫存資料，並讓本程式（含 yt-dlp）的暫存檔都放進私有暫存資料夾。

    yt-dlp 讀取 Firefox 登入資訊時，會把 Firefox 的 cookies 資料庫複製到系統暫存資料夾；讀取途中程式被結束時，
    副本會一直留在那裡。改放在私有暫存資料夾，下次啟動時就能清除。
    """
    clear_private_temp()
    try:  # v2.12.4 以前讀取播放清單時的 cookies.txt 副本放在系統暫存資料夾，可能留有來不及刪除的
        clear_private_temp([item for item in Path(tempfile.gettempdir()).iterdir()
                            if _LEGACY_TEMP_NAME.fullmatch(item.name)])
    except OSError:
        pass
    tempfile.tempdir = str(private_temp_dir())


def clear_private_temp(items: list[Path] | None = None) -> int:
    """清除上次異常結束留下的私有暫存資料（例如 cookies.txt 副本）；回傳清除的項目數。items：只清除這些項目。"""
    removed = 0
    for item in list(private_temp_dir().iterdir()) if items is None else items:
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed += 1
        except OSError:
            pass  # 仍被占用時留到下次啟動
    return removed


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _windows_downloads_folder() -> Path | None:
    """透過 SHGetKnownFolderPath 取得使用者實際的「下載」資料夾（可能被重新導向）。"""
    try:
        import ctypes
        from ctypes import wintypes
        import uuid

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        raw = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}").bytes_le
        guid = GUID.from_buffer_copy(raw)
        out = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32  # type: ignore[attr-defined]
        ole32 = ctypes.windll.ole32  # type: ignore[attr-defined]
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0:
            return None
        try:
            return Path(out.value) if out.value else None
        finally:
            ole32.CoTaskMemFree(out)
    except Exception:  # noqa: BLE001 - 任何失敗都回退至預設路徑
        return None


def default_download_dir() -> Path:
    downloads = _windows_downloads_folder() if is_windows() else None
    if downloads is None:
        downloads = Path.home() / "Downloads"
    return downloads / APP_ID


def sanitize_filename(name: str, max_length: int = MAX_STEM_LENGTH) -> str:
    """將影片標題轉為 Windows 合法的檔名主體（不含副檔名）。"""
    cleaned = _INVALID_CHARS.sub("_", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.rstrip(". ")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". ")
    if not cleaned:
        cleaned = "untitled"
    # Windows 比對裝置名稱時會忽略點號前的空白（例如「CON .mp3」也是 CON）
    if cleaned.split(".")[0].rstrip(" ").upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def max_stem_length(directory: Path | str) -> int:
    """在 directory 中可用的檔名長度上限（不含副檔名）。

    Windows 的完整路徑上限是 259 個字元：播放清單子資料夾名稱與影片標題都很長時會超過，而搬移檔案是最後
    一步，整部下載完才失敗。預留「 (9999)」編號與字幕副檔名（「.zh-Hant.srt」）的空間。
    """
    if not is_windows():
        return MAX_STEM_LENGTH
    available = 259 - len(os.path.abspath(directory)) - 1 - len(" (9999)") - len(".zh-Hant.srt")
    return min(MAX_STEM_LENGTH, available)


class FileNameReserver:
    """跨執行緒的檔名保留機制，確保多個同時進行的任務不會取得相同的輸出路徑。

    與磁碟上既有檔案或其他任務已保留的路徑同名時，會自動加上「 (1)」「 (2)」…，
    從不覆蓋使用者原有檔案。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reserved: set[str] = set()

    @staticmethod
    def _key(path: Path) -> str:
        # Windows 檔名不分大小寫
        return os.path.normcase(os.path.abspath(path))

    def reserve(self, directory: Path, stem: str, extension: str) -> Path:
        ext = extension if extension.startswith(".") else f".{extension}"
        with self._lock:
            counter = 0
            while True:
                suffix = f" ({counter})" if counter else ""
                candidate = directory / f"{stem}{suffix}{ext}"
                key = self._key(candidate)
                if key not in self._reserved and not candidate.exists():
                    self._reserved.add(key)
                    return candidate
                counter += 1
                if counter > 9999:
                    raise FileExistsError(f"無法為 {stem}{ext} 找到可用的檔名")

    def release(self, path: Path) -> None:
        with self._lock:
            self._reserved.discard(self._key(path))

    def is_reserved(self, path: Path) -> bool:
        with self._lock:
            return self._key(path) in self._reserved


def replace_path_prefix(path: str, old: str, new: str) -> str | None:
    """path 位於 old 資料夾（或就是 old）時，回傳把 old 換成 new 的路徑；否則回傳 None。比對不分大小寫與斜線方向。"""
    if not path:
        return None
    full, base = os.path.abspath(path), os.path.abspath(old)
    if os.path.normcase(full) == os.path.normcase(base):
        return str(new)
    prefix = os.path.normcase(base).rstrip("\\/") + os.sep
    if os.path.normcase(full).startswith(prefix):
        return os.path.join(str(new), os.path.relpath(full, base))
    return None
