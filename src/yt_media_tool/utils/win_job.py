"""Windows Job Object：程式結束時一併終止所有子程序（ffmpeg.exe、deno.exe）。

FFmpeg 合併 / 轉檔進行中關閉程式時，yt-dlp 啟動的 ffmpeg.exe 不會隨 Python 結束；
將本程序加入設定 JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE 的 Job，子程序會繼承 Job 成員資格，
程式結束（Job 最後一個 handle 關閉）時由系統一併終止，不會殘留背景程序鎖住檔案。

自動更新時則相反：安裝程式必須在本程式結束後繼續執行，因此先以 allow_children_to_outlive()
取消 KILL_ON_JOB_CLOSE 並允許子程序脫離 Job（JOB_OBJECT_LIMIT_BREAKAWAY_OK）。
注意 KILL_ON_JOB_CLOSE、BREAKAWAY_OK 屬於「延伸」限制，必須以 JobObjectExtendedLimitInformation 設定；
用 JobObjectBasicLimitInformation 設定時這些旗標不會被清除（v2.6.0 的自動更新因此失敗）。
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

log = logging.getLogger(__name__)

_job_handle = None  # 保持 handle 直到程序結束

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


def _kernel32():
    """回傳 (ctypes, kernel32, JOBOBJECT_EXTENDED_LIMIT_INFORMATION 類別)；只在 Windows 呼叫。"""
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return ctypes, kernel32, JOBOBJECT_EXTENDED_LIMIT_INFORMATION


def _set_job_flags(flags: int) -> None:
    ctypes, kernel32, extended = _kernel32()
    info = extended()
    info.BasicLimitInformation.LimitFlags = flags
    if not kernel32.SetInformationJobObject(_job_handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                            ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]


def kill_children_on_exit() -> bool:
    global _job_handle
    if not sys.platform.startswith("win") or _job_handle is not None:
        return _job_handle is not None
    try:
        ctypes, kernel32, _ = _kernel32()
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
        _job_handle = job
        _set_job_flags(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
        return True
    except Exception:  # 失敗時僅記錄，不影響程式啟動
        _job_handle = None
        log.warning("無法建立 Windows Job Object，關閉時可能殘留 ffmpeg 子程序", exc_info=True)
        return False


APP_MUTEX_NAME = "YTMediaTool_AppMutex"  # 須與 packaging/installer.iss 的 AppMutex 相同
SETUP_MUTEX_NAME = "YTMediaTool_SetupMutex"  # 須與 packaging/installer.iss 的 SetupMutex 相同（安裝程式執行中）
SYNCHRONIZE = 0x00100000
_mutex_handle = None


def create_app_mutex(name: str = APP_MUTEX_NAME) -> bool:
    """建立具名 mutex，讓安裝 / 解除安裝程式能偵測程式是否仍在執行並提示使用者關閉。"""
    global _mutex_handle
    if not sys.platform.startswith("win") or _mutex_handle is not None:
        return _mutex_handle is not None
    try:
        ctypes, kernel32, _ = _kernel32()
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
        _mutex_handle = handle  # 保持 handle 直到程序結束
        return True
    except Exception:
        log.warning("無法建立程式 mutex，安裝程式將無法偵測程式是否執行中", exc_info=True)
        return False


def allow_children_to_outlive() -> bool:
    """取消「程式結束時終止子程序」並允許子程序脫離 Job，讓自動更新的安裝程式在本程式結束後繼續執行。

    只在即將關閉程式並安裝更新時呼叫；此時佇列已停止，不會再有 ffmpeg 子程序。
    """
    if not sys.platform.startswith("win") or _job_handle is None:
        return True
    try:
        _set_job_flags(JOB_OBJECT_LIMIT_BREAKAWAY_OK)  # 不含 KILL_ON_JOB_CLOSE
        return True
    except Exception:
        log.warning("無法取消 Job Object 的子程序終止設定", exc_info=True)
        return False


def mutex_exists(name: str) -> bool:
    """具名 mutex 是否存在（例如安裝程式正在執行）。非 Windows 或無法判斷時回傳 False。"""
    if not sys.platform.startswith("win"):
        return False
    try:
        ctypes, kernel32, _ = _kernel32()
        kernel32.OpenMutexW.restype = ctypes.c_void_p
        kernel32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        handle = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
        if not handle:
            return False
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return True
    except Exception:
        log.debug("無法檢查 mutex %s", name, exc_info=True)
        return False


def release_app_mutex() -> None:
    """釋放程式 mutex，讓自動更新的安裝程式不會因「程式執行中」而停止。"""
    global _mutex_handle
    if not sys.platform.startswith("win") or _mutex_handle is None:
        return
    try:
        _, kernel32, _ = _kernel32()
        kernel32.CloseHandle(_mutex_handle)
    except Exception:
        log.warning("無法釋放程式 mutex", exc_info=True)
    _mutex_handle = None


def kill_process(process: subprocess.Popen) -> None:
    """立即終止外部程序（FFmpeg）；已經結束的不受影響。

    Chocolatey、Scoop 等安裝的 ffmpeg.exe 只是轉接程式，會再啟動真正的 ffmpeg.exe；只終止轉接程式時，
    真正的 FFmpeg 會繼續執行並占用檔案。因此在 Windows 上連同它（一層層）啟動的「同名」程序一起終止。
    """
    children: list[int] = []
    if sys.platform.startswith("win") and process.poll() is None:
        try:
            args = process.args
            executable = args if isinstance(args, (str, bytes)) else next(iter(args))  # type: ignore[arg-type]
            children = descendants(process.pid, os.path.basename(os.fsdecode(executable)), _process_list())
        except Exception:  # 找不到子程序時仍要終止程序本身
            log.warning("無法列出程序 %s 的子程序", process.pid, exc_info=True)
    try:
        process.kill()
    except OSError:
        log.warning("無法終止程序 %s", process.pid, exc_info=True)
    for pid in children:
        _terminate_pid(pid)


def descendants(root: int, name: str, processes: list[tuple[int, int, str]]) -> list[int]:
    """root 啟動的程序，以及那些程序再啟動的程序（轉接程式可能不只一層）；只包含執行檔名稱為 name 的，
    避免誤終止其他程式。processes 為（程序 ID, 上層程序 ID, 執行檔名稱）。"""
    wanted = {name.lower(), f"{name.lower()}.exe"}
    found: list[int] = []
    parents = {root}
    while parents:
        level = {pid for pid, parent, exe in processes
                 if parent in parents and exe.lower() in wanted and pid != root and pid not in found}
        found += sorted(level)
        parents = level
    return found


def _process_list() -> list[tuple[int, int, str]]:
    """目前所有程序的（程序 ID, 上層程序 ID, 執行檔名稱）。只在 Windows 呼叫。"""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    for function in (kernel32.Process32FirstW, kernel32.Process32NextW):
        function.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
        function.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return []
    found = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID), str(entry.szExeFile)))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def _terminate_pid(pid: int) -> None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if not handle:
        return  # 已經結束
    try:
        kernel32.TerminateProcess(handle, 1)
    finally:
        kernel32.CloseHandle(handle)
