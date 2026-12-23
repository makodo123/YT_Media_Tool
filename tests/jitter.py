"""pytest 外掛：在佇列、資料庫、事件與背景工作的關鍵步驟隨機插入短暫延遲，讓時序不穩的測試現形。

一般測試不會載入；由 scripts/stability_check.py 以「-p tests.jitter」啟用。
背景：v2.13.0 曾兩次因為「剛好慢了一點」的測試而發布失敗，平常卻都通過。
"""

from __future__ import annotations

import functools
import os
import random
import sys
import threading
import time

from tests.fakes import FakeDownloader
from yt_media_tool.core.playlist_files import PlaylistFileStore
from yt_media_tool.core.queue_manager import QueueManager
from yt_media_tool.gui.qt_bridge import QueueEventBridge
from yt_media_tool.gui.workers import BackgroundJob
from yt_media_tool.storage.database import Database

_random = random.Random(int(os.environ.get("YTMT_JITTER_SEED", "1")))
PROBABILITY, MAX_DELAY = 0.35, 0.03


def _pause() -> None:
    if _random.random() < PROBABILITY:
        time.sleep(_random.random() * MAX_DELAY)


def _slow(cls: type, *names: str, background_only: bool = False) -> None:
    def wrap(original):
        @functools.wraps(original)
        def slowed(*args, **kwargs):
            active = not background_only or threading.current_thread() is not threading.main_thread()
            if active:
                _pause()
            try:
                return original(*args, **kwargs)
            finally:
                if active:
                    _pause()
        return slowed

    for name in names:
        setattr(cls, name, wrap(getattr(cls, name)))


sys.setswitchinterval(1e-4)  # 讓執行緒更頻繁地交錯
_slow(QueueManager, "_emit", "_finish", "_on_progress", "_worker", "_schedule", background_only=True)
_slow(QueueEventBridge, "__call__", background_only=True)
_slow(Database, "save_task", "insert_task", "update_task", "add_history", "_query", "set_setting")
_slow(BackgroundJob, "run")
_slow(FakeDownloader, "download", "extract_playlist")
_slow(PlaylistFileStore, "_write")
