import sqlite3
from pathlib import Path

import pytest

from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus
from yt_media_tool.storage.database import (
    MIGRATIONS, SCHEMA_VERSION, Database, DatabaseError, DatabaseTooNewError,
)
from yt_media_tool.storage.settings import AppSettings, SettingsStore


def make_task(url="https://youtu.be/dQw4w9WgXcQ", **kw):
    return DownloadTask(url=url, media_format=kw.pop("fmt", MediaFormat.MP4), quality=kw.pop("quality", "720"),
                        output_dir=kw.pop("output_dir", "C:/Downloads"), **kw)


def test_creates_all_tables_with_schema_version(db):
    tables = {r[0] for r in db._query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"download_tasks", "download_history", "application_settings"} <= tables
    assert db.schema_version == SCHEMA_VERSION


def test_task_round_trip(db):
    task = db.insert_task(make_task(title="測試影片", sort_order=3))
    task.status = TaskStatus.FAILED
    task.error_message = "網路錯誤"
    task.actual_quality = "480p"
    db.save_task(task)
    loaded = db.get_task(task.id)
    assert loaded.url == task.url
    assert loaded.media_format is MediaFormat.MP4
    assert loaded.status is TaskStatus.FAILED
    assert loaded.error_message == "網路錯誤"
    assert loaded.actual_quality == "480p"
    assert loaded.created_at == task.created_at


def test_sql_injection_strings_are_stored_literally(db):
    evil = "https://youtu.be/dQw4w9WgXcQ'); DROP TABLE download_tasks; --"
    task = db.insert_task(make_task(url=evil, title="'; DELETE FROM download_history; --"))
    db.set_setting("x'; DROP TABLE application_settings; --", "v")
    assert db.get_task(task.id).url == evil
    assert len(db.load_tasks()) == 1
    assert db.get_setting("x'; DROP TABLE application_settings; --") == "v"


def test_update_task_rejects_unknown_columns(db):
    task = db.insert_task(make_task())
    with pytest.raises(DatabaseError):
        db.update_task(task.id, **{"status = 'x' --": "1"})


def test_load_tasks_ordered_by_sort_order(db):
    for order in (3, 1, 2):
        db.insert_task(make_task(title=str(order), sort_order=order))
    assert [t.title for t in db.load_tasks()] == ["1", "2", "3"]
    assert db.next_sort_order() == 4


def test_history_and_clear(db):
    task = db.insert_task(make_task(title="a"))
    task.status = TaskStatus.COMPLETED
    task.output_path = "C:/Downloads/a.mp4"
    db.add_history(task)
    history = db.list_history()
    assert history[0]["title"] == "a" and history[0]["status"] == "completed"
    db.clear_history()
    assert db.list_history() == []


def test_migration_from_v1_preserves_data(tmp_path):
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    for statement in MIGRATIONS[0][1]:
        conn.execute(statement)
    conn.execute(
        "INSERT INTO download_tasks (url, media_format, quality, output_dir, status, title, sort_order, "
        "error_message, output_path, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("https://youtu.be/dQw4w9WgXcQ", "mp3", "192", "D:/music", "waiting", "舊任務", 1, "", "",
         "2025-01-01T00:00:00+00:00", "2025-01-01T00:00:00+00:00"))
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    database = Database(path)
    try:
        assert database.schema_version == SCHEMA_VERSION
        task = database.load_tasks()[0]
        assert task.title == "舊任務" and task.media_format is MediaFormat.MP3 and task.attempts == 0
        assert task.actual_quality == ""
    finally:
        database.close()


def test_newer_schema_is_rejected(tmp_path):
    path = tmp_path / "future.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(DatabaseTooNewError):  # 也是 DatabaseError；啟動時會顯示「請安裝最新版」的說明
        Database(path)


def test_settings_round_trip_and_validation(db):
    store = SettingsStore(db)
    defaults = store.load()
    assert defaults.max_concurrent == 1
    saved = store.save(AppSettings(download_dir="D:/影片", max_concurrent=3, default_format="mp3",
                                   default_mp3_quality="320", default_mp4_quality="720",
                                   open_folder_on_complete=True, keep_history=False))
    loaded = store.load()
    assert loaded == saved
    assert loaded.download_dir == "D:/影片" and loaded.max_concurrent == 3

    # 不合法的值會被修正為合法範圍或預設值
    db.set_setting("settings.max_concurrent", 99)
    db.set_setting("settings.default_mp3_quality", "999")
    db.set_setting("settings.default_format", "avi")
    loaded = store.load()
    assert loaded.max_concurrent == 5
    assert loaded.default_mp3_quality == "192"
    assert loaded.default_format == "mp4"


def test_clip_and_file_name_round_trip(db):
    task = DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP3, quality="192",
                        output_dir="D:/music", file_name="五月天 - 倔強", clip_start=80.0, clip_end=None)
    db.insert_task(task)
    loaded = db.load_tasks()[0]
    assert (loaded.file_name, loaded.clip_start, loaded.clip_end) == ("五月天 - 倔強", 80.0, None)


def test_completed_downloads_excludes_clips_and_failures(db):
    def finished(url, status, is_clip=False, path="D:/m/a.mp3"):
        t = DownloadTask(url=url, media_format=MediaFormat.MP3, quality="192", output_dir="D:/m", status=status,
                         output_path=path, clip_start=5.0 if is_clip else None)
        db.add_history(t)

    finished("https://youtu.be/aaaaaaaaaaa", TaskStatus.COMPLETED)
    finished("https://youtu.be/bbbbbbbbbbb", TaskStatus.COMPLETED, is_clip=True)
    finished("https://youtu.be/ccccccccccc", TaskStatus.FAILED, path="")
    finished("https://youtu.be/ddddddddddd", TaskStatus.COMPLETED, path="D:/m/new.mp3")
    assert [r["url"][-11:] for r in db.completed_downloads()] == ["ddddddddddd", "aaaaaaaaaaa"]  # 新 → 舊


def test_migrates_v2_database_to_add_clip_columns(tmp_path):
    path = tmp_path / "v2.sqlite3"
    conn = sqlite3.connect(path)
    for _, statements in MIGRATIONS[:2]:
        for statement in statements:
            conn.execute(statement)
    conn.execute(
        "INSERT INTO download_history (url, title, media_format, quality, output_path, status, finished_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("https://youtu.be/dQw4w9WgXcQ", "舊歌", "mp3", "192", "D:/m/舊歌.mp3", "completed", "2026-01-01"))
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()
    database = Database(path)
    try:
        assert database.schema_version == SCHEMA_VERSION == 3
        assert [r["output_path"] for r in database.completed_downloads()] == ["D:/m/舊歌.mp3"]  # 舊紀錄不是片段
    finally:
        database.close()


def test_context_lists_download_folders(tmp_path):
    """啟動時清除殘留暫存檔要檢查的資料夾：設定的下載資料夾、佇列任務與下載紀錄的資料夾。"""
    from yt_media_tool.app_context import create_context
    from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

    ctx = create_context(tmp_path / "db.sqlite3")
    try:
        ctx.db.insert_task(DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP3,
                                        quality="192", output_dir=str(tmp_path / "queue")))
        done = DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP3, quality="192",
                            output_dir=str(tmp_path / "x"), status=TaskStatus.COMPLETED,
                            output_path=str(tmp_path / "歌單" / "a.mp3"))
        ctx.db.add_history(done)
        folders = ctx.download_folders()
        assert {ctx.settings.download_dir, str(tmp_path / "queue"), str(tmp_path / "歌單")} <= folders
    finally:
        ctx.close(timeout=1)


def test_context_clears_records_when_download_folder_deleted(tmp_path, monkeypatch):
    """儲存資料夾被刪除：清除下載清單、下載紀錄與播放清單檔紀錄；設定保留。資料夾還在或磁碟不在時不清除。"""
    from yt_media_tool.app_context import create_context
    from yt_media_tool.core.playlist_files import SETTING_KEY
    from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

    ctx = create_context(tmp_path / "db.sqlite3")
    try:
        folder = tmp_path / "YT_Media_Tool"
        folder.mkdir()
        ctx.settings.download_dir = str(folder)
        ctx.settings_store.save(ctx.settings)

        def fill():
            ctx.db.insert_task(DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP3,
                                            quality="192", output_dir=str(folder)))
            ctx.db.add_history(DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP3,
                                            quality="192", output_dir=str(folder), status=TaskStatus.COMPLETED,
                                            output_path=str(folder / "a.mp3")))
            ctx.db.set_setting(SETTING_KEY, [{"id": "x", "folder": str(folder)}])

        fill()
        assert ctx.reset_if_download_dir_missing() == 0  # 資料夾還在
        assert len(ctx.db.load_tasks()) == 1 and len(ctx.db.list_history()) == 1

        folder.rmdir()
        assert ctx.reset_if_download_dir_missing() == 2
        assert ctx.db.load_tasks() == [] and ctx.db.list_history() == [] and ctx.db.get_setting(SETTING_KEY) == []
        assert ctx.settings_store.load().download_dir == str(folder)  # 設定保留

        # 隨身碟拔掉 / 網路磁碟沒連線：磁碟本身不在，不算刪除
        fill()
        monkeypatch.setattr(Path, "exists", lambda self: False)
        assert ctx.reset_if_download_dir_missing() == 0
        monkeypatch.undo()
        assert len(ctx.db.load_tasks()) == 1
    finally:
        ctx.close(timeout=1)


def test_context_forgets_completed_tasks_whose_files_were_deleted(tmp_path, monkeypatch):
    """使用者回報：資料夾只剩 2 個檔案，清單卻還有其他已完成的影片。開啟時移除檔案已被刪除的已完成項目。"""
    from yt_media_tool.app_context import create_context
    from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

    ctx = create_context(tmp_path / "db.sqlite3")
    try:
        kept_file = tmp_path / "kept.mp4"
        kept_file.write_bytes(b"x")

        def completed(path):
            task = DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP4, quality="1080",
                                output_dir=str(tmp_path), status=TaskStatus.COMPLETED, output_path=str(path))
            ctx.db.insert_task(task)
            ctx.db.add_history(task)
            return task

        kept = completed(kept_file)
        completed(tmp_path / "deleted.mp4")
        failed = DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP4, quality="1080",
                              output_dir=str(tmp_path), status=TaskStatus.FAILED, error_message="403")
        ctx.db.insert_task(failed)
        ctx.db.add_history(failed)

        assert ctx.forget_deleted_files() == 1
        assert {t.id for t in ctx.db.load_tasks()} == {kept.id, failed.id}  # 失敗的任務保留讓使用者重試
        assert sorted(r["status"] + r["output_path"] for r in ctx.db.list_history()) == sorted(
            ["completed" + str(kept_file), "failed"])
        assert kept_file.exists()  # 不刪任何檔案

        # 檔案所在磁碟不在（隨身碟拔掉）時不算刪除
        completed(tmp_path / "usb.mp4")
        monkeypatch.setattr(Path, "exists", lambda self: False)
        assert ctx.forget_deleted_files() == 0
    finally:
        monkeypatch.undo()
        ctx.close(timeout=1)


def test_corrupt_database_is_reported_and_can_be_set_aside(tmp_path):
    """資料庫損毀（停電、磁碟錯誤）：原本拋出未處理的 sqlite3 錯誤，程式打不開。改名保留後可重新建立。"""
    from yt_media_tool.storage.database import DatabaseCorruptError, set_aside

    path = tmp_path / "db.sqlite3"
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(DatabaseCorruptError):
        Database(path)
    kept = set_aside(path)
    assert kept.read_bytes().startswith(b"not a database") and not path.exists()
    Database(path).close()

    # 被截斷的資料庫：開得起來但內容已損毀，也要在啟動時就發現
    big = Database(tmp_path / "cut.sqlite3")
    for i in range(50):
        big.set_setting(f"k{i}", "v" * 3000)
    big._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    big.close()
    data = (tmp_path / "cut.sqlite3").read_bytes()
    (tmp_path / "cut.sqlite3").write_bytes(data[:len(data) // 3])
    with pytest.raises(DatabaseCorruptError):
        Database(tmp_path / "cut.sqlite3")


def test_deleting_one_folder_keeps_records_of_other_folders(tmp_path):
    """使用者換過下載資料夾：刪掉最近用的 B 時，A 的檔案還在，A 的紀錄與等待中的任務不可一起清掉。"""
    from yt_media_tool.app_context import create_context
    from yt_media_tool.core.playlist_files import SETTING_KEY
    from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

    ctx = create_context(tmp_path / "db.sqlite3")
    try:
        a, b = tmp_path / "A", tmp_path / "B"
        a.mkdir()
        kept_file = a / "keep.mp4"
        kept_file.write_bytes(b"x")

        def task(folder, name="", status=TaskStatus.COMPLETED):
            t = DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=MediaFormat.MP4, quality="720",
                             output_dir=str(folder), status=status, output_path=str(folder / name) if name else "")
            ctx.db.insert_task(t)
            if name:
                ctx.db.add_history(t)
            return t.id

        keep = {task(a, "keep.mp4"), task(a, status=TaskStatus.WAITING)}
        task(b, "gone.mp4")
        task(b / "歌單", status=TaskStatus.FAILED)
        ctx.db.set_setting(SETTING_KEY, [{"id": "1", "folder": str(a)}, {"id": "2", "folder": str(b / "歌單")}])
        ctx.settings.download_dir = str(b)
        assert ctx.reset_if_download_dir_missing() == 3
        assert {t.id for t in ctx.db.load_tasks()} == keep
        assert [r["output_path"] for r in ctx.db.list_history()] == [str(kept_file)]
        assert [x["id"] for x in ctx.db.get_setting(SETTING_KEY)] == ["1"]
    finally:
        ctx.close(timeout=1)


@pytest.mark.parametrize("key,value", [("default_mp3_quality", ["x"]), ("default_mp4_quality", {}),
                                       ("cookies_source", {"a": 1}), ("max_concurrent", None)])
def test_settings_with_wrong_types_fall_back_to_defaults(tmp_path, key, value):
    from yt_media_tool.storage.settings import AppSettings, SettingsStore

    db = Database(tmp_path / "db.sqlite3")
    db.set_setting(f"settings.{key}", value)
    assert getattr(SettingsStore(db).load(), key) == getattr(AppSettings(), key)
    db.close()


def test_both_formats_can_be_default(db):
    from yt_media_tool.core.task_models import MediaFormat
    from yt_media_tool.storage.settings import BOTH_FORMATS, AppSettings, SettingsStore

    store = SettingsStore(db)
    store.save(AppSettings(default_format=BOTH_FORMATS))
    assert store.load().default_formats() == [MediaFormat.MP4, MediaFormat.MP3]
    assert AppSettings(default_format="mp3").default_formats() == [MediaFormat.MP3]
