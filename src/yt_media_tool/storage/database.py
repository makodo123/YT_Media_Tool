"""SQLite 資料存取層。

- 所有 SQL 一律使用參數化查詢。
- 以 PRAGMA user_version 記錄 schema 版本，依序執行 MIGRATIONS 升級。
- 單一連線搭配鎖，可由多個工作執行緒安全存取。
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from yt_media_tool.core.task_models import DownloadTask, TaskStatus, now_iso
from yt_media_tool.utils.paths import replace_path_prefix

log = logging.getLogger(__name__)

# (版本, SQL 陳述式清單)。新增 schema 變更時只能附加新版本，不可修改既有版本。
MIGRATIONS: list[tuple[int, list[str]]] = [
    (1, [
        """
        CREATE TABLE download_tasks (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            url           TEXT    NOT NULL,
            media_format  TEXT    NOT NULL CHECK (media_format IN ('mp4', 'mp3')),
            quality       TEXT    NOT NULL,
            output_dir    TEXT    NOT NULL,
            status        TEXT    NOT NULL,
            title         TEXT    NOT NULL DEFAULT '',
            sort_order    INTEGER NOT NULL DEFAULT 0,
            error_message TEXT    NOT NULL DEFAULT '',
            output_path   TEXT    NOT NULL DEFAULT '',
            created_at    TEXT    NOT NULL,
            updated_at    TEXT    NOT NULL
        )
        """,
        """
        CREATE TABLE download_history (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id       INTEGER,
            url           TEXT NOT NULL,
            title         TEXT NOT NULL DEFAULT '',
            media_format  TEXT NOT NULL,
            quality       TEXT NOT NULL,
            output_path   TEXT NOT NULL DEFAULT '',
            status        TEXT NOT NULL,
            error_message TEXT NOT NULL DEFAULT '',
            finished_at   TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE application_settings (
            key        TEXT PRIMARY KEY,
            value      TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ]),
    (2, [
        "ALTER TABLE download_tasks ADD COLUMN actual_quality TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE download_tasks ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE download_tasks ADD COLUMN completed_at TEXT NOT NULL DEFAULT ''",
        "CREATE INDEX idx_tasks_status_order ON download_tasks (status, sort_order)",
        "CREATE INDEX idx_history_finished ON download_history (finished_at)",
    ]),
    (3, [
        # 選歌視窗修改的檔名、只下載片段的開始 / 結束秒數
        "ALTER TABLE download_tasks ADD COLUMN file_name TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE download_tasks ADD COLUMN clip_start REAL",
        "ALTER TABLE download_tasks ADD COLUMN clip_end REAL",
        # 片段不算「已下載過」整部影片
        "ALTER TABLE download_history ADD COLUMN is_clip INTEGER NOT NULL DEFAULT 0",
    ]),
    (4, [
        # 新增 M4A 格式：SQLite 不能直接修改 CHECK，須重建資料表。格式改由程式（MediaFormat）檢查，
        # 之後新增格式不必再重建
        """
        CREATE TABLE download_tasks_v4 (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            url            TEXT    NOT NULL,
            media_format   TEXT    NOT NULL,
            quality        TEXT    NOT NULL,
            output_dir     TEXT    NOT NULL,
            status         TEXT    NOT NULL,
            title          TEXT    NOT NULL DEFAULT '',
            sort_order     INTEGER NOT NULL DEFAULT 0,
            error_message  TEXT    NOT NULL DEFAULT '',
            output_path    TEXT    NOT NULL DEFAULT '',
            created_at     TEXT    NOT NULL,
            updated_at     TEXT    NOT NULL,
            actual_quality TEXT    NOT NULL DEFAULT '',
            attempts       INTEGER NOT NULL DEFAULT 0,
            completed_at   TEXT    NOT NULL DEFAULT '',
            file_name      TEXT    NOT NULL DEFAULT '',
            clip_start     REAL,
            clip_end       REAL
        )
        """,
        """
        INSERT INTO download_tasks_v4 (
            id, url, media_format, quality, output_dir, status, title, sort_order, error_message, output_path,
            created_at, updated_at, actual_quality, attempts, completed_at, file_name, clip_start, clip_end)
        SELECT
            id, url, media_format, quality, output_dir, status, title, sort_order, error_message, output_path,
            created_at, updated_at, actual_quality, attempts, completed_at, file_name, clip_start, clip_end
        FROM download_tasks
        """,
        # 沿用原本的流水號：已刪除任務的編號不重複使用（歷史紀錄以編號對應任務）
        "DELETE FROM sqlite_sequence WHERE name = 'download_tasks_v4'",
        "INSERT INTO sqlite_sequence (name, seq) "
        "SELECT 'download_tasks_v4', seq FROM sqlite_sequence WHERE name = 'download_tasks'",
        "DROP TABLE download_tasks",
        "ALTER TABLE download_tasks_v4 RENAME TO download_tasks",
        "CREATE INDEX idx_tasks_status_order ON download_tasks (status, sort_order)",
    ]),
]
SCHEMA_VERSION = MIGRATIONS[-1][0]
BUSY_TIMEOUT_MS = 10_000  # 資料庫正被其他程式使用時最多等待的時間

_TASK_COLUMNS = (
    "url", "media_format", "quality", "output_dir", "status", "title", "sort_order",
    "error_message", "output_path", "actual_quality", "attempts", "created_at", "updated_at", "completed_at",
    "file_name", "clip_start", "clip_end",
)
_UPDATABLE_TASK_COLUMNS = frozenset(_TASK_COLUMNS) - {"created_at"}


class DatabaseError(RuntimeError):
    pass


class DatabaseTooNewError(DatabaseError):
    """資料庫是由較新版本的程式建立的（例如裝回舊版）；需安裝新版才能開啟。"""


class DatabaseCorruptError(DatabaseError):
    """資料庫檔案已損毀（例如停電、磁碟錯誤）；需改名保留後重新建立。"""


def _as_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return "" if value is None else str(value)


def set_aside(path: Path) -> Path:
    """把損毀的資料庫（含 -wal / -shm）改名保留，讓程式可以重新建立；回傳改名後的主檔。不刪除任何檔案。"""
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    target = path.with_name(f"{path.name}.corrupt-{stamp}")
    os.replace(path, target)
    for suffix in ("-wal", "-shm"):
        extra = path.with_name(path.name + suffix)
        if extra.exists():
            os.replace(extra, target.with_name(target.name + suffix))
    return target


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path) if str(path) != ":memory:" else path
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._erase_all_pending = False  # 清除紀錄時資料庫正被讀取、還沒抹除完成：關閉程式時再試一次
        try:
            # isolation_level=None：交易由 transaction() 明確控制
            self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=BUSY_TIMEOUT_MS / 1000,
                                         isolation_level=None)
        except sqlite3.Error as exc:
            raise DatabaseError(f"無法開啟資料庫 {path}：{exc}") from exc
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            # SQLite 預設只把刪除的資料標成可重複使用，內容仍留在檔案中：刪除紀錄時一併抹掉
            self._conn.execute("PRAGMA secure_delete = ON")
            if isinstance(self.path, Path):
                self._conn.execute("PRAGMA journal_mode = WAL")
            check = self._conn.execute("PRAGMA quick_check(1)").fetchone()
            if check is None or check[0] != "ok":
                raise DatabaseCorruptError(f"資料庫檔案已損毀：{path}")
            self.migrate()
        except sqlite3.Error as exc:
            self._conn.close()  # 不關閉的話，Windows 上無法改名
            damaged = isinstance(exc, sqlite3.DatabaseError) and not isinstance(exc, sqlite3.OperationalError)
            raise (DatabaseCorruptError if damaged else DatabaseError)(f"無法開啟資料庫 {path}：{exc}") from exc
        except DatabaseError:
            self._conn.close()
            raise

    # ---- 基礎 ----
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN")
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:  # BEGIN 就失敗時沒有交易，ROLLBACK 會蓋掉真正的錯誤
                    self._conn.execute("ROLLBACK")
                raise

    def _query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            if self._erase_all_pending:
                self._erase_deleted(None)
            self._conn.close()

    @property
    def schema_version(self) -> int:
        return int(self._query("PRAGMA user_version")[0][0])

    def migrate(self, target: int = SCHEMA_VERSION) -> None:
        current = self.schema_version
        if current > SCHEMA_VERSION:
            raise DatabaseTooNewError(f"資料庫版本 {current} 比程式支援的版本 {SCHEMA_VERSION} 新，請更新程式")
        if 0 < current < target:
            self._backup_before_migration(current)
        for version, statements in MIGRATIONS:
            if current < version <= target:
                log.info("資料庫 migration：%s -> %s", current, version)
                with self.transaction() as conn:
                    for statement in statements:
                        conn.execute(statement)
                    # PRAGMA 無法參數化，version 為程式內常數整數
                    conn.execute(f"PRAGMA user_version = {int(version)}")
                current = version

    def _backup_before_migration(self, version: int) -> None:
        """升級後舊版程式無法開啟資料庫：先保留一份升級前的副本，需要裝回舊版時可以還原。失敗時不影響升級。"""
        if not isinstance(self.path, Path):
            return
        backup = self.path.with_name(f"{self.path.name}.v{version}-backup")
        temp = backup.with_name(backup.name + ".tmp")
        try:
            temp.unlink(missing_ok=True)
            copy = sqlite3.connect(str(temp))
            try:
                self._conn.backup(copy)
                copy.execute("PRAGMA journal_mode = DELETE")  # 副本只留一個檔案，不產生 -wal / -shm
            finally:
                copy.close()
            os.replace(temp, backup)
            log.info("已備份升級前的資料庫：%s", backup.name)
        except (OSError, sqlite3.Error):
            log.warning("無法備份升級前的資料庫", exc_info=True)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    # ---- download_tasks ----
    @staticmethod
    def _task_values(task: DownloadTask) -> dict[str, Any]:
        return {
            "url": task.url,
            "media_format": task.media_format.value,
            "quality": task.quality,
            "output_dir": task.output_dir,
            "status": task.status.value,
            "title": task.title,
            "sort_order": task.sort_order,
            "error_message": task.error_message,
            "output_path": task.output_path,
            "actual_quality": task.actual_quality,
            "attempts": task.attempts,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "completed_at": task.completed_at,
            "file_name": task.file_name,
            "clip_start": task.clip_start,
            "clip_end": task.clip_end,
        }

    def next_sort_order(self) -> int:
        row = self._query("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM download_tasks")
        return int(row[0][0])

    def insert_task(self, task: DownloadTask) -> DownloadTask:
        values = self._task_values(task)
        columns = ", ".join(_TASK_COLUMNS)
        placeholders = ", ".join(f":{c}" for c in _TASK_COLUMNS)
        with self.transaction() as conn:
            # 欄位名稱來自程式內常數 _TASK_COLUMNS，值以具名參數綁定
            cur = conn.execute(f"INSERT INTO download_tasks ({columns}) VALUES ({placeholders})", values)  # noqa: S608
            task.id = int(cur.lastrowid)
        return task

    def save_task(self, task: DownloadTask) -> None:
        """將任務的可保存欄位寫回資料庫。"""
        if task.id is None:
            raise DatabaseError("任務尚未寫入資料庫")
        values = self._task_values(task)
        values.pop("created_at")
        self.update_task(task.id, **values)

    def update_task(self, task_id: int, **fields: Any) -> None:
        unknown = set(fields) - _UPDATABLE_TASK_COLUMNS
        if unknown:
            raise DatabaseError(f"不允許更新的欄位：{', '.join(sorted(unknown))}")
        if not fields:
            return
        fields.setdefault("updated_at", now_iso())
        # 欄位名稱來自白名單，值一律參數化
        assignments = ", ".join(f"{name} = :{name}" for name in fields)
        params = {name: (v.value if isinstance(v, TaskStatus) else v) for name, v in fields.items()}
        params["_id"] = task_id
        with self.transaction() as conn:
            conn.execute(f"UPDATE download_tasks SET {assignments} WHERE id = :_id", params)  # noqa: S608

    def set_sort_orders(self, orders: dict[int, int]) -> None:
        """一次更新多個任務的順序（任務編號 → 順序）。"""
        with self.transaction() as conn:
            conn.executemany("UPDATE download_tasks SET sort_order = ? WHERE id = ?",
                             [(order, task_id) for task_id, order in orders.items()])

    def delete_task(self, task_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM download_tasks WHERE id = ?", (task_id,))

    def delete_tasks_with_status(self, status: TaskStatus) -> int:
        with self.transaction() as conn:
            return conn.execute("DELETE FROM download_tasks WHERE status = ?", (status.value,)).rowcount

    def forget_completed_files(self, is_gone: Callable[[str], bool]) -> int:
        """刪除檔案已不存在的「已完成」任務與下載紀錄（is_gone 判斷檔案是否確定已被刪除）；回傳刪除的任務筆數。"""
        removed_tasks = 0
        with self.transaction() as conn:
            for table in ("download_tasks", "download_history"):
                # 資料表名稱來自程式內常數，值以參數綁定
                rows = conn.execute(f"SELECT id, output_path FROM {table} "  # noqa: S608
                                    "WHERE status = ? AND output_path != ''", (TaskStatus.COMPLETED.value,)).fetchall()
                gone = [(row["id"],) for row in rows if is_gone(row["output_path"])]
                conn.executemany(f"DELETE FROM {table} WHERE id = ?", gone)  # noqa: S608
                if table == "download_tasks":
                    removed_tasks = len(gone)
        return removed_tasks

    def clear_records_of_folder(self, folder: str, is_gone: Callable[[str], bool]) -> int:
        """儲存資料夾已被刪除：清除位於該資料夾的任務與紀錄，以及檔案已不存在或沒有檔案的紀錄；回傳總筆數。

        存在其他資料夾、檔案還在的紀錄與等待中的任務保留（使用者可能只刪了最近一次使用的資料夾）。
        """
        def inside(path: str) -> bool:
            return replace_path_prefix(path, folder, folder) is not None

        with self.transaction() as conn:
            tasks = [(r["id"],) for r in conn.execute("SELECT id, output_dir, output_path FROM download_tasks")
                     if inside(r["output_dir"]) or (r["output_path"] and is_gone(r["output_path"]))]
            history = [(r["id"],) for r in conn.execute("SELECT id, output_path FROM download_history")
                       if not r["output_path"] or inside(r["output_path"]) or is_gone(r["output_path"])]
            conn.executemany("DELETE FROM download_tasks WHERE id = ?", tasks)
            conn.executemany("DELETE FROM download_history WHERE id = ?", history)
        return len(tasks) + len(history)

    def get_task(self, task_id: int) -> DownloadTask | None:
        rows = self._query("SELECT * FROM download_tasks WHERE id = ?", (task_id,))
        return self._row_to_task(rows[0]) if rows else None

    def load_tasks(self) -> list[DownloadTask]:
        rows = self._query("SELECT * FROM download_tasks ORDER BY sort_order, id")
        tasks = []
        for row in rows:
            try:
                tasks.append(self._row_to_task(row))
            except ValueError:
                log.warning("略過無法解析的任務資料 id=%s", row["id"])
        return tasks

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> DownloadTask:
        data = {key: row[key] for key in row.keys()}
        task = DownloadTask(**data)
        if task.status is TaskStatus.COMPLETED:
            task.progress = 100.0  # 進度只在執行時記錄，不寫入資料庫；已完成的任務重新開啟後應顯示 100%
        return task

    # ---- download_history ----
    def add_history(self, task: DownloadTask) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO download_history
                   (task_id, url, title, media_format, quality, output_path, status, error_message, finished_at,
                    is_clip)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (task.id, task.url, task.title, task.media_format.value, task.quality,
                 task.output_path, task.status.value, task.error_message, now_iso(), int(task.is_clip)),
            )
            return int(cur.lastrowid)

    def rename_output_path(self, old: str, new: str) -> int:
        """檔案改名後更新佇列與歷史紀錄中的檔案位置（路徑比對不分大小寫與斜線方向）。回傳更新筆數。"""
        def same(path: str) -> bool:
            return bool(path) and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(old))

        updated = 0
        with self.transaction() as conn:
            for table in ("download_tasks", "download_history"):
                # 資料表名稱來自程式內常數，值以參數綁定
                rows = conn.execute(f"SELECT id, output_path FROM {table} WHERE output_path != ''").fetchall()  # noqa: S608
                for row in rows:
                    if same(row["output_path"]):
                        conn.execute(f"UPDATE {table} SET output_path = ? WHERE id = ?", (new, row["id"]))  # noqa: S608
                        updated += 1
        return updated

    def rename_folder(self, old: str, new: str) -> int:
        """資料夾改名後更新佇列與歷史紀錄中位於該資料夾內的路徑。回傳更新筆數。"""
        updated = 0
        with self.transaction() as conn:
            for row in conn.execute("SELECT id, output_dir, output_path FROM download_tasks").fetchall():
                new_dir = replace_path_prefix(row["output_dir"], old, new)
                new_path = replace_path_prefix(row["output_path"], old, new)
                if new_dir or new_path:
                    conn.execute("UPDATE download_tasks SET output_dir = ?, output_path = ? WHERE id = ?",
                                 (new_dir or row["output_dir"], new_path or row["output_path"], row["id"]))
                    updated += 1
            for row in conn.execute("SELECT id, output_path FROM download_history").fetchall():
                new_path = replace_path_prefix(row["output_path"], old, new)
                if new_path:
                    conn.execute("UPDATE download_history SET output_path = ? WHERE id = ?", (new_path, row["id"]))
                    updated += 1
        return updated

    def completed_downloads(self) -> list[dict[str, Any]]:
        """所有下載完成的整部影片紀錄（新 → 舊，不含片段）：判斷「已下載過」用。"""
        rows = self._query("SELECT url, media_format, output_path FROM download_history "
                           "WHERE status = ? AND output_path != '' AND is_clip = 0 ORDER BY id DESC",
                           (TaskStatus.COMPLETED.value,))
        return [dict(row) for row in rows]

    def list_history(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self._query("SELECT * FROM download_history ORDER BY id DESC LIMIT ?", (int(limit),))
        # 資料損壞時文字欄位可能是其他型別：轉成文字，讓歷史紀錄仍可開啟、刪除
        return [{key: value if key in ("id", "task_id", "is_clip") else _as_text(value)
                 for key, value in dict(row).items()} for row in rows]

    def delete_history(self, history_ids: list[int]) -> int:
        """刪除指定的歷史紀錄（不影響檔案與佇列）；回傳刪除的筆數。"""
        ids = [(int(i),) for i in history_ids]
        with self.transaction() as conn:
            removed = conn.executemany("DELETE FROM download_history WHERE id = ?", ids).rowcount
        self._erase_deleted(ids)
        return removed

    def clear_history(self) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM download_history")
        self._erase_deleted(None)

    def _erase_deleted(self, ids: list[tuple[int]] | None) -> None:
        """使用者刪除紀錄後，不讓內容留在 WAL、檔案的空白頁與升級前的備份中（備份的其他資料保留，仍可還原）。

        ids 為 None 表示全部清除。只是善後：失敗（例如 AI 助理正在讀取）不影響已完成的刪除。"""
        if not isinstance(self.path, Path):
            return
        with self._lock:
            try:
                self._conn.execute("PRAGMA busy_timeout = 300")  # 在主執行緒執行：不可讓視窗停住
                if ids is None:
                    self._erase_all_pending = True
                    self._conn.execute("VACUUM")  # 一併清掉舊版程式刪除時留下的內容
                    self._erase_all_pending = False
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            except sqlite3.Error:
                log.warning("無法清除資料庫中已刪除的內容", exc_info=True)
            finally:
                self._conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        for backup in self.path.parent.glob(f"{self.path.name}.v*-backup"):
            try:
                conn = sqlite3.connect(str(backup), timeout=0.3, isolation_level=None)
                try:
                    conn.execute("PRAGMA secure_delete = ON")
                    if ids is None:
                        conn.execute("DELETE FROM download_history")
                        conn.execute("VACUUM")
                    else:
                        conn.executemany("DELETE FROM download_history WHERE id = ?", ids)
                finally:
                    conn.close()
            except sqlite3.Error:
                log.warning("無法清除備份 %s 中的歷史紀錄", backup.name, exc_info=True)

    # ---- application_settings ----
    def get_setting(self, key: str, default: Any = None) -> Any:
        rows = self._query("SELECT value FROM application_settings WHERE key = ?", (key,))
        if not rows:
            return default
        try:
            return json.loads(rows[0]["value"])
        except json.JSONDecodeError:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO application_settings (key, value, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                (key, json.dumps(value, ensure_ascii=False), now_iso()),
            )

    def all_settings(self) -> dict[str, Any]:
        result = {}
        for row in self._query("SELECT key, value FROM application_settings"):
            try:
                result[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                continue
        return result
