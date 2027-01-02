"""GUI 測試（pytest-qt，offscreen 平台）。使用 FakeDownloader，不連線網路。"""

from itertools import pairwise
from pathlib import Path

import dataclasses
import os
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QMessageBox

from tests.fakes import FakeDownloader
from yt_media_tool.app_context import create_context
from yt_media_tool.core.converter import ToolInfo
from yt_media_tool.core.queue_manager import TaskSpec
from yt_media_tool.core.task_models import MediaFormat, TaskStatus
from yt_media_tool.gui.main_window import MainWindow, overall_exclusion_note
from yt_media_tool.gui.queue_table import COL_QUALITY, COL_STATUS, COLUMNS
from yt_media_tool.gui.settings_dialog import SettingsDialog
from yt_media_tool.storage.database import Database

BLOCK = "https://www.youtube.com/watch?v=block000001"
PLAYLIST = "https://www.youtube.com/playlist?list=PLabcdefghij123456"


class Dialogs:
    """攔截 QMessageBox，記錄訊息並回傳預設答案。"""

    def __init__(self, monkeypatch, answer=QMessageBox.StandardButton.Yes):
        self.messages: list[tuple[str, str]] = []
        self.answer = answer
        for name in ("information", "warning", "critical"):
            monkeypatch.setattr(QMessageBox, name, self._record(name))
        monkeypatch.setattr(QMessageBox, "question", self._question)

    def _record(self, kind):
        def fn(parent, title, text, *args, **kwargs):
            self.messages.append((kind, f"{title}\n{text}"))
            return QMessageBox.StandardButton.Ok
        return fn

    def _question(self, parent, title, text, *args, **kwargs):
        self.messages.append(("question", f"{title}\n{text}"))
        return self.answer

    def text(self) -> str:
        return "\n".join(m for _, m in self.messages)


@pytest.fixture
def dialogs(monkeypatch):
    return Dialogs(monkeypatch)


@pytest.fixture
def fake():
    return FakeDownloader()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "gui.sqlite3"


@pytest.fixture
def window(qtbot, tmp_path, db_path, fake, dialogs):
    ctx = create_context(db_path=db_path, downloader=fake, start_paused=True)
    ctx.tools = ToolInfo(ffmpeg=Path("/fake/ffmpeg"), ffprobe=Path("/fake/ffprobe"), source="test")
    ctx.settings.download_dir = str(tmp_path / "downloads")
    ctx.settings.auto_paste_clipboard = False  # 避免剪貼簿內容影響其他測試；剪貼簿測試中再開啟
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.show()
    yield win
    if not win._closing:
        fake.release(BLOCK)
        win.close()


def rows(win):
    return win.table.queue_model.rowCount()


def test_window_title_columns_and_theme(window):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from yt_media_tool.gui.theme import apply_dark_theme

    from yt_media_tool import __version__

    assert window.windowTitle() == f"YT Media Tool v{__version__}"  # 標題版本號與實際版本一致
    model = window.table.queue_model
    assert [model.headerData(i, Qt.Orientation.Horizontal) for i in range(len(COLUMNS))] == \
        ["編號", "影片名稱", "格式", "品質", "進度", "速度", "剩餘時間", "狀態", "操作"]
    apply_dark_theme(QApplication.instance())
    assert QApplication.instance().palette().window().color().lightness() < 80


def test_quality_options_follow_format(window):
    window.mp4_radio.setChecked(True)
    assert [window.quality_combo.itemText(i) for i in range(window.quality_combo.count())] == \
        ["720p", "1080p", "最高可用解析度"]
    window.mp3_radio.setChecked(True)
    assert [window.quality_combo.itemData(i) for i in range(window.quality_combo.count())] == ["128", "192", "320"]


def test_add_urls_dedupes_and_reports_invalid(window, dialogs, qtbot):
    window.url_input.setPlainText("\n".join([
        "https://youtu.be/aaaaaaaaaaa",
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
        "https://www.youtube.com/shorts/bbbbbbbbbbb",
        "https://example.com/video",
    ]))
    window.add_from_input()
    assert rows(window) == 2
    assert "不支援的網站" in dialogs.text()
    assert "重複" in dialogs.text()
    assert window.url_input.toPlainText() == ""
    tasks = window.ctx.queue.tasks()
    assert tasks[1].url == "https://www.youtube.com/shorts/bbbbbbbbbbb"


def test_all_invalid_shows_warning_and_adds_nothing(window, dialogs):
    window.url_input.setPlainText("https://www.youtube.com/@channel\nnot-a-url")
    window.add_from_input()
    assert rows(window) == 0
    assert "頻道" in dialogs.text()


def test_playlist_url_opens_picker_with_all_checked(window, qtbot, monkeypatch):
    shown = []

    def choose(groups, *_):
        shown.append(groups)
        return [[e.url for e in groups[0].entries[:2]]]  # 使用者只勾選前兩部

    monkeypatch.setattr(window, "choose_playlist_entries", choose)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 2, timeout=5000)
    assert len(shown[0]) == 1 and shown[0][0].preselect_video_id is None
    assert len(shown[0][0].entries) == 3
    # 存到以清單名稱命名的子資料夾
    folder = str(Path(window.folder_edit.text()) / "清單")
    assert {t.output_dir for t in window.ctx.queue.tasks()} == {folder}


def test_playlist_subfolder_can_be_disabled(window, qtbot, monkeypatch):
    window.ctx.settings.playlist_subfolder = False
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[groups[0].entries[0].url]])
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=5000)
    assert window.ctx.queue.tasks()[0].output_dir == str(Path(window.folder_edit.text()))


def test_playlist_picker_cancel_adds_nothing(window, qtbot, monkeypatch, dialogs):
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: None)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: not window._busy_expanding, timeout=5000)
    assert rows(window) == 0
    assert "已取消加入播放清單中的影片" in dialogs.text()


def test_video_in_playlist_preselects_pasted_video(window, qtbot, monkeypatch):
    shown = []

    def choose(groups, *_):
        shown.append(groups)
        return [[e.url for e in groups[0].entries if e.video_id == groups[0].preselect_video_id]]

    monkeypatch.setattr(window, "choose_playlist_entries", choose)
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000001&list=PLabcdefghij123456")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=5000)
    assert shown[0][0].preselect_video_id == "vid00000001"
    task = window.ctx.queue.tasks()[0]
    assert task.url == "https://www.youtube.com/watch?v=vid00000001"
    assert task.output_dir == str(Path(window.folder_edit.text()))  # 只下載貼上的影片：不另建子資料夾


def test_video_in_playlist_whole_list_goes_to_subfolder(window, qtbot, monkeypatch):
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[e.url for e in groups[0].entries]])
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000001&list=PLabcdefghij123456")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=5000)
    assert {t.output_dir for t in window.ctx.queue.tasks()} == {str(Path(window.folder_edit.text()) / "清單")}


def test_pasted_video_missing_from_playlist_is_listed_first(window, qtbot, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: shown.append(groups) or [[]])
    window.url_input.setPlainText("https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLabcdefghij123456")
    window.add_from_input()
    qtbot.waitUntil(lambda: bool(shown), timeout=5000)
    first = shown[0][0].entries[0]
    assert (first.video_id, first.url) == ("aaaaaaaaaaa", "https://www.youtube.com/watch?v=aaaaaaaaaaa")


def test_playlist_read_failure_falls_back_to_single_video(window, qtbot, monkeypatch, fake, dialogs):
    def broken(url, limit=500):
        raise RuntimeError("boom")

    monkeypatch.setattr(fake, "extract_playlist", broken)
    window.url_input.setPlainText("https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLabcdefghij123456")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=5000)
    assert "無法讀取播放清單" in dialogs.text()


def test_playlist_picker_dialog(qtbot):
    from PySide6.QtCore import Qt

    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import PlaylistGroup, PlaylistPickerDialog

    def entries(prefix):
        return [PlaylistEntry(f"https://www.youtube.com/watch?v={prefix}{i:010d}", f"{prefix} 歌曲 {i}",
                              f"{prefix}{i:010d}", 200.0) for i in range(3)]

    dialog = PlaylistPickerDialog([PlaylistGroup("清單 A", entries("a")),
                                   PlaylistGroup("清單 B", entries("b"), preselect_video_id="b0000000001")], 500)
    qtbot.addWidget(dialog)
    assert dialog.selected_urls() == [e.url for e in entries("a")] + ["https://www.youtube.com/watch?v=b0000000001"]
    assert dialog.selected_by_group() == [[e.url for e in entries("a")], ["https://www.youtube.com/watch?v=b0000000001"]]
    assert dialog.ok_button.text() == "加入 4 部" and dialog.count_label.text() == "已選 4 / 6 部"

    dialog.search.setText("歌曲 2")  # 搜尋後「全不選」只影響符合的影片
    dialog._set_visible_checked(False)
    assert dialog.selected_urls() == ["https://www.youtube.com/watch?v=a0000000000",
                                      "https://www.youtube.com/watch?v=a0000000001",
                                      "https://www.youtube.com/watch?v=b0000000001"]
    dialog.search.clear()
    dialog._set_visible_checked(False)
    assert dialog.selected_urls() == [] and not dialog.ok_button.isEnabled()

    group_b = dialog.tree.topLevelItem(1)  # 勾選清單本身＝整個清單
    group_b.setCheckState(0, Qt.CheckState.Checked)
    assert len(dialog.selected_urls()) == 3 and dialog.ok_button.text() == "加入 3 部"
    assert group_b.child(0).text(2) == "03:20"


def test_missing_ffmpeg_blocks_adding_with_guide(window, dialogs, monkeypatch):
    window.ctx.tools = ToolInfo()
    monkeypatch.setattr(window.ctx, "refresh_tools", lambda: ToolInfo())
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    assert rows(window) == 0
    assert "找不到 FFmpeg" in dialogs.text()


def test_progress_updates_reach_table_without_blocking(window, qtbot, fake):
    window.ctx.queue.resume()
    window.url_input.setPlainText(BLOCK)
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: model.task_at(0) and model.task_at(0).status is TaskStatus.DOWNLOADING, timeout=5000)
    qtbot.waitUntil(lambda: model.task_at(0).progress > 5, timeout=5000)
    assert model.data(model.index(0, COL_STATUS)) in ("準備中", "下載中")  # 狀態欄顯示目前階段
    fake.release(BLOCK)
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.COMPLETED, timeout=5000)
    assert model.task_at(0).progress == 100
    assert model.data(model.index(0, COL_QUALITY)) == "1080p → 720p ⚠"
    assert "完成 1" in window.overall_label.text()


def test_row_actions_cancel_and_retry(window, qtbot, fake):
    window.ctx.queue.resume()
    window.url_input.setPlainText(BLOCK)
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.DOWNLOADING, timeout=5000)
    task_id = model.task_at(0).id
    window._on_row_action(task_id, "cancel")
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.CANCELLED, timeout=5000)
    fake.release(BLOCK)
    window._on_row_action(task_id, "retry")
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.COMPLETED, timeout=5000)


def test_cancel_all_and_clear_completed_buttons(window, qtbot, fake):
    queue = window.ctx.queue
    queue.add_tasks([TaskSpec("https://youtu.be/aaaaaaaaaaa", MediaFormat.MP4, "720", window.folder_edit.text())])
    queue.resume()
    qtbot.waitUntil(lambda: queue.progress().completed == 1, timeout=5000)
    queue.pause()
    queue.add_tasks([TaskSpec(BLOCK, MediaFormat.MP3, "192", window.folder_edit.text())])
    window.cancel_all()
    qtbot.waitUntil(lambda: queue.progress().cancelled == 1, timeout=5000)
    window.clear_button.click()
    qtbot.waitUntil(lambda: rows(window) == 1)


def test_close_while_downloading_cleans_up_and_requeues(window, qtbot, fake, db_path, dialogs):
    queue = window.ctx.queue
    queue.resume()
    window.url_input.setPlainText(BLOCK)
    window.add_from_input()
    qtbot.waitUntil(lambda: fake.running == 1, timeout=5000)
    task_id = queue.tasks()[0].id

    dialogs.answer = QMessageBox.StandardButton.No
    window.close()
    assert window.isVisible()  # 使用者選擇不結束
    assert fake.running == 1

    dialogs.answer = QMessageBox.StandardButton.Yes
    window.close()
    assert not window.isVisible()
    assert fake.running == 0  # 工作執行緒已停止
    assert not queue.has_active_tasks()
    reopened = Database(db_path)
    try:
        assert reopened.get_task(task_id).status is TaskStatus.WAITING  # 下次開啟時恢復
    finally:
        reopened.close()


def test_restore_queue_on_restart(qtbot, tmp_path, db_path, dialogs):
    db = Database(db_path)
    from yt_media_tool.core.task_models import DownloadTask

    db.insert_task(DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP3, quality="320",
                                output_dir=str(tmp_path), status=TaskStatus.DOWNLOADING))
    db.close()
    fake = FakeDownloader()
    ctx = create_context(db_path=db_path, downloader=fake, start_paused=True)
    ctx.settings.download_dir = str(tmp_path)  # 儲存資料夾存在：不清除
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    dialogs.answer = QMessageBox.StandardButton.No
    assert win.restore_queue(ask=True) == 1
    assert ctx.queue.is_paused
    assert win.table.queue_model.rowCount() == 1
    assert win.pause_button.text() == "開始佇列"
    win.pause_button.click()
    qtbot.waitUntil(lambda: ctx.queue.progress().completed == 1, timeout=5000)
    win.close()


def test_restore_queue_clears_records_when_download_folder_deleted(qtbot, tmp_path, db_path, dialogs):
    """使用者刪除了儲存資料夾：開啟時自動清除下載清單與紀錄，並在狀態列說明；不詢問是否恢復。"""
    db = Database(db_path)
    from yt_media_tool.core.task_models import DownloadTask

    db.insert_task(DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP3, quality="320",
                                output_dir=str(tmp_path / "deleted"), status=TaskStatus.WAITING))
    db.close()
    ctx = create_context(db_path=db_path, downloader=FakeDownloader(), start_paused=True)
    ctx.settings.download_dir = str(tmp_path / "deleted")
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    assert win.restore_queue(ask=True) == 0
    assert win.table.queue_model.rowCount() == 0 and ctx.db.load_tasks() == []
    assert "已不存在" in win.statusBar().currentMessage() and "1 筆" in win.statusBar().currentMessage()
    assert dialogs.messages == []  # 不跳出詢問或警告
    win.close()


def test_restore_queue_forgets_completed_tasks_with_deleted_files(qtbot, tmp_path, db_path, dialogs):
    db = Database(db_path)
    from yt_media_tool.core.task_models import DownloadTask

    for name in ("deleted.mp3", "kept.mp3"):
        db.insert_task(DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP3, quality="320",
                                    output_dir=str(tmp_path), status=TaskStatus.COMPLETED,
                                    output_path=str(tmp_path / name)))
    db.close()
    (tmp_path / "kept.mp3").write_bytes(b"x")
    ctx = create_context(db_path=db_path, downloader=FakeDownloader(), start_paused=True)
    ctx.settings.download_dir = str(tmp_path)
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.restore_queue(ask=True)
    assert [t.output_path for t in ctx.queue.tasks()] == [str(tmp_path / "kept.mp3")]
    assert "1 個已下載的檔案已被刪除" in win.statusBar().currentMessage()
    win.close()


def test_settings_dialog_returns_validated_settings(qtbot, window):
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert dialog.concurrent_warning.isHidden()  # 預設 1：不顯示提醒
    dialog.max_concurrent.setValue(5)
    assert not dialog.concurrent_warning.isHidden() and "驗證" in dialog.concurrent_warning.text()
    dialog.max_concurrent.setValue(2)
    assert dialog.concurrent_warning.isHidden()
    dialog.max_concurrent.setValue(5)
    dialog.default_format.setCurrentIndex(dialog.default_format.findData("mp3"))
    dialog.mp3_quality.setCurrentIndex(dialog.mp3_quality.findData("320"))
    dialog.keep_history.setChecked(False)
    dialog.embed_metadata.setChecked(False)
    assert dialog.clean_titles.isChecked()  # 預設開啟
    dialog.clean_titles.setChecked(False)
    result = dialog.result_settings()
    assert result.max_concurrent == 5 and result.default_format == "mp3"
    assert result.default_mp3_quality == "320" and result.keep_history is False
    assert result.embed_metadata is False
    assert result.clean_titles is False and result.download_preferences().clean_titles is False
    window.ctx.apply_settings(result)
    assert window.ctx.queue.max_concurrent == 5
    assert window.ctx.queue.keep_history is False


def test_settings_dialog_cookie_options(qtbot, window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    window.ctx.settings.cookies_source = "firefox"
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert dialog.cookies_source.currentData() == "firefox"
    assert [dialog.cookies_source.itemText(i) for i in range(dialog.cookies_source.count())] == \
        ["不使用", "Firefox", "cookies.txt 檔案"]
    # 即使來源是瀏覽器，檔案欄與「瀏覽…」也必須可用
    assert dialog.cookies_file_row.isEnabled()

    # 以「瀏覽…」選擇檔案後，來源自動切換為 cookies.txt 檔案
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(cookie_file), ""))
    dialog._browse_cookies()
    assert dialog.cookies_source.currentData() == "file"
    assert dialog.cookies_file.text() == str(cookie_file)

    result = dialog.result_settings()
    assert result.cookies_source == "file" and result.cookies_file == str(cookie_file)
    window.ctx.apply_settings(result)
    assert "cookies.txt" in window.dependency_report()


def test_typing_cookie_path_switches_source(qtbot, window):
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    dialog.cookies_source.setCurrentIndex(dialog.cookies_source.findData("firefox"))
    qtbot.keyClicks(dialog.cookies_file, "D:/cookies.txt")
    assert dialog.cookies_source.currentData() == "file"


def test_qt_standard_buttons_are_translated(qtbot):
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    from yt_media_tool.gui.i18n import install_qt_translations

    app = QApplication.instance()
    assert install_qt_translations(app)
    # QMessageBox 的「是 / 否」按鈕文字來自 QPlatformTheme 翻譯
    assert QCoreApplication.translate("QPlatformTheme", "&Yes") != "&Yes"


def _add_waiting(window, count):
    urls = [f"https://www.youtube.com/watch?v=batch{i:06d}" for i in range(count)]
    window.ctx.queue.add_tasks([TaskSpec(u, MediaFormat.MP4, "720", window.folder_edit.text()) for u in urls])
    return urls


def test_remove_selected_batch(window, dialogs, qtbot):
    _add_waiting(window, 3)  # 佇列暫停中，三筆皆為等待
    assert rows(window) == 3
    assert not window.remove_button.isEnabled()
    window.table.selectAll()
    assert window.remove_button.isEnabled() and window.remove_button.text() == "移除所選（3）"

    dialogs.answer = QMessageBox.StandardButton.No
    assert window.remove_selected() == 0
    assert rows(window) == 3

    dialogs.answer = QMessageBox.StandardButton.Yes
    assert window.remove_selected() == 3
    assert rows(window) == 0
    assert "不會刪除已下載的檔案" in dialogs.text()


def test_remove_selected_skips_running(window, dialogs, qtbot, fake):
    queue = window.ctx.queue
    queue.add_tasks([TaskSpec(BLOCK, MediaFormat.MP4, "720", window.folder_edit.text())])
    _add_waiting(window, 2)
    queue.resume()  # 同時下載數為 1：BLOCK 執行中，其餘兩筆維持等待
    qtbot.waitUntil(lambda: fake.running == 1, timeout=5000)
    window.table.selectAll()
    assert window.remove_button.text() == "移除所選（2）"
    assert window.remove_selected() == 2
    assert [t.url for t in queue.tasks()] == [BLOCK]
    assert "1 筆進行中未移除" in window.statusBar().currentMessage()
    assert "另有 1 筆進行中的任務不會移除" in dialogs.text()


def test_batch_context_menu_applies_to_selection(window, dialogs, qtbot):
    _add_waiting(window, 3)
    window.table.selectAll()
    task = window.table.queue_model.task_at(0)
    labels = [a.text() for a in window.build_context_menu(task).actions() if a.text()]
    assert "取消所選（3 筆）" in labels
    assert "從佇列移除所選（3 筆，不刪除檔案）" in labels

    # 取消所選後，可對所選任務重試
    next(a for a in window.build_context_menu(task).actions() if a.text() == "取消所選（3 筆）").trigger()
    assert all(t.status is TaskStatus.CANCELLED for t in window.ctx.queue.tasks())
    window.table.selectAll()
    labels = [a.text() for a in window.build_context_menu(task).actions() if a.text()]
    assert "重試所選（3 筆）" in labels


def test_single_selection_context_menu_unchanged(window, qtbot):
    _add_waiting(window, 2)
    window.table.selectRow(0)
    labels = [a.text() for a in window.build_context_menu(window.table.queue_model.task_at(0)).actions() if a.text()]
    assert "取消" in labels and "從佇列移除（不刪除檔案）" in labels


@pytest.mark.parametrize("fmt,quality,actual,expected", [
    (MediaFormat.MP4, "720", "", "720p"),
    (MediaFormat.MP4, "720", "720p", "720p"),
    (MediaFormat.MP4, "720", "720p h264/aac", "720p"),
    (MediaFormat.MP4, "1080", "1080p vp9/opus", "1080p"),
    (MediaFormat.MP4, "1080", "720p h264/aac（原始素材無 1080p，可用解析度：360p、720p）", "1080p → 720p ⚠"),
    (MediaFormat.MP4, "720", "720p h264/aac（最高 1080p，可用解析度：360p、720p、1080p）", "720p（最高 1080p）"),
    (MediaFormat.MP4, "720", "720p（最高 1080p，可用解析度：360p、720p、1080p）", "720p（最高 1080p）"),
    (MediaFormat.MP4, "best", "2160p vp9/opus", "最高可用解析度 → 2160p"),
    (MediaFormat.MP4, "1080", "解析度未知", "1080p → 解析度未知"),
    (MediaFormat.MP3, "192", "MP3 192 kbps（原始音源約 130 kbps，輸出位元率高於原始音源，實際音質不會提升）",
     "192 kbps → 130 kbps ⚠"),
    (MediaFormat.MP3, "128", "MP3 128 kbps（原始音源約 130 kbps）", "128 kbps"),
    (MediaFormat.MP3, "320", "MP3 320 kbps（原始音源位元率未知）", "320 kbps"),
])
def test_quality_text_shows_target_once_unless_different(fmt, quality, actual, expected):
    from yt_media_tool.core.task_models import DownloadTask
    from yt_media_tool.gui.queue_table import quality_text

    task = DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=fmt, quality=quality,
                        output_dir="/tmp", actual_quality=actual)
    assert quality_text(task) == expected


@pytest.mark.parametrize(("status", "stage", "expected"), [
    (TaskStatus.PROCESSING, "MP3 轉檔中", "MP3 轉檔中"),
    (TaskStatus.PROCESSING, "", "轉檔中"),
    (TaskStatus.DOWNLOADING, "取得影片資訊中", "取得影片資訊中"),
    (TaskStatus.DOWNLOADING, "下載中", "下載中"),
    (TaskStatus.WAITING, "", "等待中"),
    (TaskStatus.CANCELLED, "", "已取消"),
])
def test_status_text_does_not_repeat_stage(status, stage, expected):
    from yt_media_tool.core.task_models import DownloadTask
    from yt_media_tool.gui.queue_table import status_text

    task = DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP4, quality="1080",
                        output_dir="/tmp", status=status, stage=stage)
    assert status_text(task) == expected


def test_overall_label_counts_waiting_tasks(window):
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa\nhttps://youtu.be/bbbbbbbbbbb")
    window.add_from_input()
    assert window.overall_label.text().startswith("共 2 筆：等待 2")


def test_overall_exclusion_note():
    assert overall_exclusion_note(0, 0) == ""
    assert overall_exclusion_note(2, 0) == "（不計失敗 2 筆）"
    assert overall_exclusion_note(0, 1) == "（不計取消 1 筆）"
    assert overall_exclusion_note(2, 1) == "（不計失敗 2、取消 1 筆）"


def test_overall_bar_says_failed_tasks_are_not_counted(window):
    window._update_queue_controls()
    assert window.overall_bar.format() == "目前沒有下載"
    tasks = window.ctx.queue.add_tasks([
        TaskSpec(url=f"https://youtu.be/{c * 11}", media_format=MediaFormat.MP4, quality="1080",
                 output_dir=window.folder_edit.text()) for c in "ab"])
    window._update_queue_controls()
    assert window.overall_bar.format() == "整體 %p%"
    window.ctx.queue._tasks[tasks[0].id].status = TaskStatus.FAILED
    window._update_queue_controls()
    assert window.overall_bar.format() == "整體 %p%（不計失敗 1 筆）"
    assert window.overall_bar.text().startswith("整體 ") and "不計失敗 1 筆" in window.overall_bar.text()


def test_failed_reason_shown_first_in_details(window, qtbot):
    task = window.ctx.queue.add_tasks([TaskSpec(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP4,
                                                quality="1080", output_dir=window.folder_edit.text())])[0]
    task.status, task.error_message = TaskStatus.FAILED, "這是私人影片，無法下載。"
    window.table.queue_model.upsert(task)
    window.table.selectRow(0)
    window._update_details()
    lines = window.details.toPlainText().splitlines()
    assert lines[0] == "失敗原因：這是私人影片，無法下載。"


def test_saving_settings_keeps_current_choices(window, monkeypatch, tmp_path):
    import dataclasses

    import yt_media_tool.gui.main_window as main_window

    window.mp3_radio.setChecked(True)
    window.quality_combo.setCurrentIndex(window.quality_combo.findData("320"))
    window.folder_edit.setText(str(tmp_path / "chosen"))

    class FakeDialog:
        def __init__(self, settings, parent, **kwargs):
            self.settings = settings

        def exec(self):
            return True

        def result_settings(self):
            return dataclasses.replace(self.settings, max_concurrent=3)

        def deleteLater(self):
            pass

    monkeypatch.setattr(main_window, "SettingsDialog", FakeDialog)
    window.open_settings()
    assert window.selected_formats() == [MediaFormat.MP3]
    assert window.quality_combo.currentData() == "320"
    assert window.folder_edit.text() == str(tmp_path / "chosen")
    assert window.ctx.settings.max_concurrent == 3


def test_download_folder_is_remembered(window, tmp_path, db_path):
    from yt_media_tool.storage.settings import SettingsStore

    chosen = tmp_path / "my videos"
    window.folder_edit.setText(str(chosen))
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    assert window.ctx.settings.download_dir == str(chosen)
    assert SettingsStore(window.ctx.db).load().download_dir == str(chosen)


def _history_task(tmp_path, n, status, title="", output="", error="", fmt=MediaFormat.MP3, quality="320"):
    from yt_media_tool.core.task_models import DownloadTask

    return DownloadTask(url=f"https://www.youtube.com/watch?v=hist0000{n:03d}", media_format=fmt, quality=quality,
                        output_dir=str(tmp_path), id=n, title=title, status=status, output_path=output,
                        error_message=error)


def test_history_dialog_shows_file_name_search_and_actions(window, qtbot, tmp_path, monkeypatch, dialogs):
    from yt_media_tool.gui.history_dialog import HistoryDialog
    from yt_media_tool.utils import system_open

    song = tmp_path / "晴天.mp3"
    song.write_bytes(b"x")
    db = window.ctx.db
    db.add_history(_history_task(tmp_path, 1, TaskStatus.COMPLETED, "晴天", str(song)))
    db.add_history(_history_task(tmp_path, 2, TaskStatus.FAILED, "私人影片",
                                 error="這是私人影片，無法下載。\n詳細資訊：x", fmt=MediaFormat.MP4, quality="1080"))
    db.add_history(_history_task(tmp_path, 3, TaskStatus.COMPLETED, "已刪除", str(tmp_path / "gone.mp3")))
    dialog = HistoryDialog(db, window, on_redownload=window.redownload)
    qtbot.addWidget(dialog)

    rows = {dialog.table.item(r, 1).text(): r for r in range(dialog.table.rowCount())}
    assert dialog.table.item(rows["晴天"], 5).text() == "晴天.mp3"  # 只顯示檔名，完整路徑在提示
    assert dialog.table.item(rows["晴天"], 5).toolTip() == str(song)
    assert dialog.table.item(rows["私人影片"], 5).text() == "這是私人影片，無法下載。"

    dialog.search.setText("晴天")
    assert dialog.visible_rows() == [rows["晴天"]]
    dialog.search.clear()

    revealed = []
    monkeypatch.setattr(system_open, "reveal_file", lambda path: revealed.append(path) or True)
    assert dialog.reveal(rows["晴天"]) and revealed == [song]
    assert not dialog.reveal(rows["已刪除"])
    assert "檔案已不存在" in dialogs.text()

    played = []
    monkeypatch.setattr(system_open, "open_media", lambda path: played.append(path) or True)
    assert dialog.play(rows["晴天"]) and played == [song]
    assert not dialog.play(rows["已刪除"]) and not dialog.play(rows["私人影片"])

    labels = [a.text() for a in dialog.build_context_menu(rows["私人影片"]).actions()]
    assert labels == ["複製網址", "重新下載（以相同格式加入佇列）"]
    window.url_input.setPlainText("https://youtu.be/keepthis01")
    dialog.redownload([rows["私人影片"]])
    task = window.ctx.queue.tasks()[0]
    assert (task.url, task.media_format, task.quality, task.title) == (
        "https://www.youtube.com/watch?v=hist0000002", MediaFormat.MP4, "1080", "私人影片")
    assert window.url_input.toPlainText() == "https://youtu.be/keepthis01"  # 不清除使用者正在輸入的網址


def test_drop_urls_appends_to_input(window):
    from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent

    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    mime = QMimeData()
    mime.setUrls([QUrl("https://www.youtube.com/watch?v=bbbbbbbbbbb"), QUrl("file:///C:/x.txt")])
    enter = QDragEnterEvent(QPoint(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    drop = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier)
    window.dropEvent(drop)
    assert window.url_input.toPlainText() == "https://youtu.be/aaaaaaaaaaa\nhttps://www.youtube.com/watch?v=bbbbbbbbbbb"
    assert "已加入 1 個網址" in window.statusBar().currentMessage()

    text_only = QMimeData()
    text_only.setText("沒有網址")
    enter = QDragEnterEvent(QPoint(1, 1), Qt.DropAction.CopyAction, text_only, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    enter.ignore()
    window.dragEnterEvent(enter)
    window.dropEvent(QDropEvent(QPointF(1, 1), Qt.DropAction.CopyAction, text_only, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier))
    assert "沒有可辨識的 YouTube 網址" in window.statusBar().currentMessage()


def test_double_click_completed_task_plays_file(window, qtbot, fake, monkeypatch):
    from yt_media_tool.utils import system_open

    played = []
    monkeypatch.setattr(system_open, "_open_with_default_app", lambda path: played.append(path) or True)
    window.ctx.queue.resume()
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.COMPLETED, timeout=5000)
    task = model.task_at(0)
    window.table.doubleClicked.emit(model.index(0, 1))
    assert played == [Path(task.output_path)]
    assert "播放（雙擊）" in [a.text() for a in window.build_context_menu(task).actions()]

    Path(task.output_path).unlink()
    assert not window.play(task)
    assert "檔案已不存在" in window.statusBar().currentMessage()


def test_open_media_only_opens_mp3_and_mp4(tmp_path, monkeypatch):
    from yt_media_tool.utils import system_open

    opened = []
    monkeypatch.setattr(system_open, "_open_with_default_app", lambda path: opened.append(path.name) or True)
    for name in ("a.mp3", "b.MP4", "c.exe", "d.bat"):
        (tmp_path / name).write_bytes(b"x")
        system_open.open_media(tmp_path / name)
    assert not system_open.open_media(tmp_path / "missing.mp3")
    assert opened == ["a.mp3", "b.MP4"]


def test_notify_once_when_whole_queue_finishes(window, qtbot, fake, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    monkeypatch.setattr(window, "_show_notification", lambda title, message: shown.append((title, message)))
    window.ctx.queue.resume()
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa\nhttps://youtu.be/bbbbbbbbbbb")
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: all(model.task_at(i).status is TaskStatus.COMPLETED for i in range(2)), timeout=5000)
    qtbot.waitUntil(lambda: bool(shown), timeout=3000)
    qtbot.wait(1000)  # 確認不會再發出第二次通知
    assert shown == [("下載完成", "2 部下載完成")]
    assert "佇列已全部完成" in window.statusBar().currentMessage()


def test_no_notification_when_disabled_or_window_active(window, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "_show_notification", lambda title, message: shown.append(message))
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    window.notify_queue_finished(1, 1)
    assert shown == []  # 使用者正在看視窗時只更新狀態列
    assert "1 部下載完成，1 部失敗" in window.statusBar().currentMessage()


def test_playlist_tasks_show_titles_before_download(window, qtbot, monkeypatch):
    seen_destination = []

    def choose(groups, output_dir):
        seen_destination.append(output_dir)
        return [[e.url for e in groups[0].entries]]

    monkeypatch.setattr(window, "choose_playlist_entries", choose)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=5000)
    assert [t.title for t in window.ctx.queue.tasks()] == ["影片 0", "影片 1", "影片 2"]  # 不必等開始下載
    assert seen_destination == [str(Path(window.folder_edit.text()))]


def test_help_menu_opens_log_folder(window, monkeypatch):
    from yt_media_tool.utils import paths, system_open

    opened = []
    monkeypatch.setattr(system_open, "open_folder", lambda folder: opened.append(folder) or True)
    help_menu = next(a.menu() for a in window.menuBar().actions() if a.text().startswith("說明"))
    assert window.log_folder_action in help_menu.actions()
    window.log_folder_action.trigger()
    assert opened == [paths.log_dir()] and opened[0].name == "logs"


def test_reveal_waiting_task_opens_nearest_existing_folder(window, tmp_path, monkeypatch):
    from yt_media_tool.core.task_models import DownloadTask
    from yt_media_tool.utils import system_open

    opened = []
    monkeypatch.setattr(system_open, "open_folder", lambda folder: opened.append(folder) or True)
    task = DownloadTask(url="https://youtu.be/aaaaaaaaaaa", media_format=MediaFormat.MP3, quality="192",
                        output_dir=str(tmp_path / "清單" / "尚未建立"))
    window._reveal(task)
    assert opened == [tmp_path]  # 子資料夾還沒建立：開啟最近的上層資料夾，不顯示錯誤


def test_playlist_dialog_shows_destination(window, qtbot):
    from PySide6.QtWidgets import QLabel

    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import PlaylistGroup, PlaylistPickerDialog

    dialog = PlaylistPickerDialog([PlaylistGroup("清單", [PlaylistEntry("https://youtu.be/aaaaaaaaaaa", "歌")])], 500,
                                  window, destination="儲存位置：D:\\音樂\\（清單名稱）")
    qtbot.addWidget(dialog)
    assert any("儲存位置：D:\\音樂" in label.text() for label in dialog.findChildren(QLabel))


def test_settings_dialog_fits_screen(qtbot, window):
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    available = dialog.screen().availableGeometry().height()
    assert dialog.height() <= available


def test_subtitles_checkbox_only_for_mp4_and_saved(window):
    window.mp4_radio.setChecked(True)
    assert not window.subtitles_check.isHidden()
    window.subtitles_check.setChecked(True)
    assert window.ctx.settings.download_subtitles is True
    from yt_media_tool.storage.settings import SettingsStore

    assert SettingsStore(window.ctx.db).load().download_subtitles is True
    window.mp3_radio.setChecked(True)
    assert window.subtitles_check.isHidden()


def test_settings_dialog_rate_limit(qtbot, window):
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert dialog.rate_limit.text() == "不限制"
    dialog.rate_limit.setValue(2.5)
    assert dialog.result_settings().rate_limit_mbps == 2.5



def test_auto_paste_clipboard_urls(window):
    from PySide6.QtGui import QGuiApplication

    window.ctx.settings.auto_paste_clipboard = True
    window._last_clipboard = None
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("看這個 https://youtu.be/aaaaaaaaaaa 和 https://example.com/x")
    window._last_clipboard = None  # 模擬在其他程式中複製
    assert window.auto_paste_clipboard() == 1
    assert window.url_input.toPlainText() == "https://youtu.be/aaaaaaaaaaa"
    assert "已從剪貼簿帶入 1 個網址" in window.statusBar().currentMessage()
    assert window.auto_paste_clipboard() == 0  # 同一份剪貼簿內容只帶入一次

    window.url_input.clear()
    window._last_clipboard = None
    clipboard.setText("https://www.youtube.com/watch?v=aaaaaaaaaaa")  # 與輸入框中重複 → 不帶入
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window._last_clipboard = None
    assert window.auto_paste_clipboard() == 0

    window.ctx.settings.auto_paste_clipboard = False
    clipboard.setText("https://youtu.be/bbbbbbbbbbb")
    window._last_clipboard = None
    assert window.auto_paste_clipboard() == 0


def test_auto_paste_skips_urls_already_in_queue(window):
    from PySide6.QtGui import QGuiApplication

    window.url_input.setPlainText("https://youtu.be/ccccccccccc")
    window.add_from_input()
    window.ctx.settings.auto_paste_clipboard = True
    QGuiApplication.clipboard().setText("https://youtu.be/ccccccccccc")
    window._last_clipboard = None
    assert window.auto_paste_clipboard() == 0


def test_copy_inside_app_is_not_auto_pasted(window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    active = Qt.ApplicationState.ApplicationActive
    monkeypatch.setattr(QGuiApplication, "applicationState", staticmethod(lambda: active))
    window.ctx.settings.auto_paste_clipboard = True
    QGuiApplication.clipboard().setText("https://youtu.be/ddddddddddd")  # 在程式中「複製網址」
    window._on_clipboard_changed()
    assert window.auto_paste_clipboard() == 0


def _release(version="99.0.0"):
    from yt_media_tool.core import updates

    return updates.LatestRelease(version, f"YT_Media_Tool-{version}-win64-setup.exe", None)


def test_update_banner_portable_build_links_to_download_page(window, dialogs, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    from yt_media_tool.core import updates

    monkeypatch.setattr(updates, "is_installed_build", lambda: False)
    monkeypatch.setattr(updates, "download_update", lambda *a, **k: pytest.fail("免安裝版不可自動下載"))
    assert window.update_banner.isHidden()
    window._on_update_checked(_release())
    text = window.update_banner.text()
    assert not window.update_banner.isHidden() and "99.0.0" in text and "免安裝版" in text
    assert dialogs.messages == []  # 自動檢查不跳對話框

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    window._on_update_link("download")
    assert opened == [updates.RELEASES_PAGE]  # 固定網址，不使用 API 回傳的連結

    window._on_update_link("skip")
    assert window.update_banner.isHidden()
    assert window.ctx.settings.skipped_update_version == "99.0.0"
    window._on_update_checked(_release())
    assert window.update_banner.isHidden()  # 已略過的版本不再自動提醒
    window._on_update_checked(_release("99.0.1"))
    assert not window.update_banner.isHidden()  # 更新的版本仍會提醒


def test_installed_build_downloads_then_installs(window, qtbot, dialogs, monkeypatch, tmp_path):
    from yt_media_tool.core import updates

    setup = tmp_path / "YT_Media_Tool-99.0.0-win64-setup.exe"
    setup.write_bytes(b"MZ")
    launched = []

    def fake_download(release, on_progress=None, cancel=None, **kwargs):
        on_progress(50.0)
        return setup

    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    monkeypatch.setattr(updates, "download_update", fake_download)
    monkeypatch.setattr(updates, "launch_installer", lambda path: launched.append(path))
    monkeypatch.setattr(updates, "ensure_unchanged", lambda path: None)  # 檢查碼核對另有測試
    window._on_update_checked(_release())
    qtbot.waitUntil(lambda: "已下載完成並通過檢查" in window.update_banner.text(), timeout=5000)
    assert "立即安裝並重新開啟" in window.update_banner.text()

    dialogs.answer = QMessageBox.StandardButton.No
    window._on_update_link("install")
    assert launched == [] and not window._closing  # 使用者取消：不安裝

    dialogs.answer = QMessageBox.StandardButton.Yes
    window._on_update_link("install")
    assert launched == [setup] and window._closing  # 啟動安裝程式並關閉程式
    assert window.ctx.settings.pending_update_version == "99.0.0"  # 下次啟動時確認是否更新成功
    assert "安裝完成後會自動重新開啟" in dialogs.text()


def test_update_download_failure_shows_retry(window, qtbot, monkeypatch):
    from yt_media_tool.core import updates

    attempts = []

    def failing(release, **kwargs):
        attempts.append(1)
        raise updates.UpdateError("檢查碼不符")

    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    monkeypatch.setattr(updates, "download_update", failing)
    window._on_update_checked(_release())
    qtbot.waitUntil(lambda: "自動下載失敗" in window.update_banner.text(), timeout=5000)
    assert "檢查碼不符" in window.update_banner.text() and 'href="update"' in window.update_banner.text()
    window._on_update_link("update")
    qtbot.waitUntil(lambda: len(attempts) == 2, timeout=5000)


def test_auto_download_can_be_disabled(window, monkeypatch):
    from yt_media_tool.core import updates

    window.ctx.settings.auto_download_updates = False
    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    monkeypatch.setattr(updates, "download_update", lambda *a, **k: pytest.fail("不應自動下載"))
    window._on_update_checked(_release())
    assert "下載並安裝" in window.update_banner.text()


def test_manual_update_check_shows_progress_and_result(window, qtbot, monkeypatch, dialogs):
    import threading

    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    gate = threading.Event()

    def slow_fetch():
        gate.wait(5)
        return _release("0.0.1")

    monkeypatch.setattr(updates, "fetch_latest_release", slow_fetch)
    window.check_for_updates(manual=True)
    dialog = window._update_dialog
    assert dialog.isVisible() and dialog.state == ud.CHECKING  # 按下就出現「正在檢查」
    assert not dialog.bar.isHidden() and dialog.bar.maximum() == 0  # 來回跑動的進度條
    gate.set()
    qtbot.waitUntil(lambda: dialog.state == ud.LATEST, timeout=5000)
    assert "目前已是最新的正式版" in dialog.message.text() and "測試版" in dialog.message.text()
    assert dialog.heading.text().startswith("✓") and dialog.bar.isHidden()
    assert dialogs.messages == []  # 結果顯示在同一個視窗，不另跳訊息


@pytest.mark.parametrize("error,expected", [
    (OSError("offline"), "無法連線到 GitHub"),
    ("rate", "GitHub 暫時限制查詢次數"),
])
def test_manual_update_check_failure_is_shown_with_retry(window, monkeypatch, error, expected):
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    if error == "rate":
        error = updates.UpdateCheckError(updates.RATE_LIMIT_MESSAGE)
    monkeypatch.setattr(window, "_on_update_checked", lambda *a: None)
    window._update_manual = True
    window._update_check_error = ""
    window.open_update_dialog()
    window._on_update_failed(error)
    dialog = window._update_dialog
    assert dialog.state == ud.CHECK_FAILED and expected in dialog.message.text()
    assert dialog.heading.text().startswith("✕") and "retry_check" in dialog.button_widgets


def test_auto_check_failure_does_not_open_window(window):
    window._on_update_failed(OSError("offline"))
    assert window._update_dialog is None


def test_manual_check_downloads_with_progress_then_ready(window, qtbot, monkeypatch, tmp_path):
    import threading

    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    setup = tmp_path / "setup.exe"
    setup.write_bytes(b"MZ")
    halfway, finish = threading.Event(), threading.Event()

    def fake_download(release, on_progress=None, cancel=None, **kwargs):
        on_progress(42.0)
        halfway.set()
        finish.wait(5)
        return setup

    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    monkeypatch.setattr(updates, "download_update", fake_download)
    monkeypatch.setattr(updates, "fetch_latest_release", lambda: _release())
    window.check_for_updates(manual=True)
    dialog = window._update_dialog
    qtbot.waitUntil(lambda: dialog.state == ud.DOWNLOADING and dialog.bar.value() == 42, timeout=5000)
    assert dialog.bar.maximum() == 100 and "cancel" in dialog.button_widgets
    finish.set()
    qtbot.waitUntil(lambda: dialog.state == ud.READY, timeout=5000)
    assert "立即安裝並重新開啟" in dialog.button_widgets["install"].text()


def test_cancel_download_from_window(window, qtbot, monkeypatch):
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    def cancellable(release, on_progress=None, cancel=None, **kwargs):
        cancel.wait(5)
        raise updates.UpdateCancelledError()

    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    monkeypatch.setattr(updates, "download_update", cancellable)
    window._on_update_checked(_release())
    dialog = window.open_update_dialog()
    assert dialog.state == ud.DOWNLOADING
    dialog.button_widgets["cancel"].click()
    qtbot.waitUntil(lambda: dialog.state == ud.AVAILABLE, timeout=5000)  # 可以再按「下載並安裝」
    assert "download" in dialog.button_widgets


def test_download_failure_shown_in_window(window, qtbot, monkeypatch):
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    monkeypatch.setattr(updates, "is_installed_build", lambda: True)
    def failing(*args, **kwargs):
        raise updates.UpdateError("檢查碼不符")

    monkeypatch.setattr(updates, "download_update", failing)
    window._on_update_checked(_release())
    dialog = window.open_update_dialog()
    qtbot.waitUntil(lambda: dialog.state == ud.DOWNLOAD_FAILED, timeout=5000)
    assert "檢查碼不符" in dialog.message.text() and dialog.heading.text().startswith("✕")


def test_check_for_updates_runs_in_background(window, qtbot, monkeypatch):
    from yt_media_tool.core import updates

    monkeypatch.setattr(updates, "is_installed_build", lambda: False)
    monkeypatch.setattr(updates, "fetch_latest_release", lambda: _release("99.1.0"))
    window.check_for_updates()
    qtbot.waitUntil(lambda: not window.update_banner.isHidden(), timeout=3000)
    assert window._update_job is None


needs_ffmpeg = pytest.mark.skipif(not (__import__("shutil").which("ffmpeg") and __import__("shutil").which("ffprobe")),
                                  reason="需要 FFmpeg / FFprobe")


@pytest.fixture
def local_media(tmp_path):
    import shutil
    import subprocess

    src = tmp_path / "來源"
    src.mkdir()
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:a", "aac", str(src / "錄音.m4a")], check=True)
    (src / "說明.txt").write_text("x", encoding="utf-8")
    return src


@needs_ffmpeg
def test_convert_dialog_converts_files(qtbot, window, local_media, tmp_path):
    from yt_media_tool.core import converter
    from yt_media_tool.gui.convert_dialog import COL_STATUS, ConvertDialog

    dialog = ConvertDialog(converter.find_ffmpeg(), "128", window)
    qtbot.addWidget(dialog)
    assert dialog.add_files([local_media / "錄音.m4a", local_media / "說明.txt", local_media / "錄音.m4a"]) == 1
    assert "說明.txt" in dialog.summary.text()  # 不支援的檔案會被略過並提示

    out = tmp_path / "輸出"
    dialog.other_folder.setChecked(True)
    dialog.folder_edit.setText(str(out))
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.table.item(0, COL_STATUS).text().startswith("完成"), timeout=20000)
    # 工作執行緒結束（is_running 變 False）後，「轉檔結束」的訊號才在主執行緒處理：等摘要更新，避免時序不穩
    qtbot.waitUntil(lambda: not dialog.is_running() and "完成 1 個" in dialog.summary.text(), timeout=5000)
    assert (out / "錄音.mp3").is_file()
    assert sorted(p.name for p in local_media.iterdir()) == ["說明.txt", "錄音.m4a"]  # 來源資料夾不變
    dialog.start_button.click()
    assert "都已轉好" in dialog.summary.text()  # 已轉好的不重複轉


def test_convert_dialog_requires_output_folder(qtbot, window, tmp_path, dialogs):
    from yt_media_tool.core.converter import ToolInfo
    from yt_media_tool.gui.convert_dialog import ConvertDialog

    media = tmp_path / "a.mp4"
    media.write_bytes(b"x")
    dialog = ConvertDialog(ToolInfo(ffmpeg=Path("/fake/ffmpeg"), ffprobe=Path("/fake/ffprobe"), source="test"),
                           "192", window, files=[media])
    qtbot.addWidget(dialog)
    dialog.other_folder.setChecked(True)
    dialog.start_button.click()
    assert "請選擇要存放 MP3 的資料夾" in dialogs.text()
    assert not dialog.is_running()


def test_dropping_local_media_opens_converter(window, tmp_path):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    media = tmp_path / "影片.mp4"
    media.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(media)), QUrl.fromLocalFile(str(tmp_path / "x.exe"))])
    window.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier))
    dialog = window._convert_dialog
    assert dialog is not None and dialog.isVisible()
    assert dialog.files() == [media]
    assert window.url_input.toPlainText() == ""  # 本機檔案不放進網址輸入框
    dialog.close()


def test_playlist_download_writes_m3u8_in_order(window, qtbot, monkeypatch):
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[e.url for e in groups[0].entries]])
    window.ctx.queue.resume()
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: rows(window) == 3 and all(model.task_at(i).status is TaskStatus.COMPLETED
                                                     for i in range(3)), timeout=10000)
    folder = Path(window.folder_edit.text()) / "清單"
    m3u = folder / "清單.m3u8"
    qtbot.waitUntil(lambda: m3u.is_file() and m3u.read_text(encoding="utf-8").count("#EXTINF") == 3, timeout=5000)
    names = [line for line in m3u.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    assert names == [Path(t.output_path).name for t in window.ctx.queue.tasks()]


def test_playlist_m3u_can_be_disabled(window, qtbot, monkeypatch):
    window.ctx.settings.playlist_m3u = False
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[e.url for e in groups[0].entries]])
    window.ctx.queue.resume()
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: rows(window) == 3 and all(model.task_at(i).status is TaskStatus.COMPLETED
                                                     for i in range(3)), timeout=10000)
    assert not list((Path(window.folder_edit.text()) / "清單").glob("*.m3u8"))


def test_youtube_mix_is_read_from_watch_page(window, qtbot, fake, monkeypatch):
    requested = []
    original = fake.extract_playlist

    def record(url, limit=500):
        requested.append(url)
        return original(url, limit)

    monkeypatch.setattr(fake, "extract_playlist", record)
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[groups[0].entries[0].url]])
    window.url_input.setPlainText("https://www.youtube.com/watch?v=uzVdsZbYibQ&list=RDuzVdsZbYibQ&start_radio=1")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=5000)
    assert requested == ["https://www.youtube.com/watch?v=uzVdsZbYibQ&list=RDuzVdsZbYibQ"]


def test_rename_dialog_renames_and_syncs_queue_history(window, qtbot, dialogs, monkeypatch):
    from PySide6.QtCore import Qt

    from yt_media_tool.gui.rename_dialog import COL_NEW, COL_OLD
    from yt_media_tool.utils import system_open

    messy = "周深 ZHOU SHEN × MAYDAY 五月天 [ 如煙 Like Smoke ] 5525+2版 Official Stage Video"
    clean = "周深 × 五月天 - 如煙 (5525+2版)"
    window.ctx.queue.resume()
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.COMPLETED, timeout=5000)
    task = model.task_at(0)
    folder = Path(task.output_path).parent
    # 模擬之前下載、檔名很長的檔案（佇列與歷史都指向它）
    messy_path = folder / f"{messy}.mp4"
    Path(task.output_path).rename(messy_path)
    window.ctx.queue.rename_output_path(task.output_path, str(messy_path))
    (folder / "其他 [ 笑忘歌 Song ] Official Live Video.mp3").write_bytes(b"x")

    dialog = window.open_rename_dialog()
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 2
    rows = {dialog.table.item(r, COL_OLD).text(): r for r in range(2)}
    assert dialog.table.item(rows[f"{messy}.mp4"], COL_NEW).text() == clean
    other = rows["其他 [ 笑忘歌 Song ] Official Live Video.mp3"]
    dialog.table.item(other, COL_OLD).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.apply_button.text() == "改名（1 個）"

    assert dialog.apply() == 1
    new_path = folder / f"{clean}.mp4"
    assert new_path.is_file() and (folder / "其他 [ 笑忘歌 Song ] Official Live Video.mp3").is_file()
    assert model.task_at(0).output_path == str(new_path)  # 佇列跟著更新
    history = window.ctx.db.list_history()
    assert history[0]["output_path"] == str(new_path)  # 歷史紀錄跟著更新
    played = []
    monkeypatch.setattr(system_open, "_open_with_default_app", lambda path: played.append(path) or True)
    assert window.play(model.task_at(0)) and played == [new_path]  # 雙擊播放仍找得到檔案

    assert dialog.undo() == 1
    assert messy_path.is_file() and model.task_at(0).output_path == str(messy_path)
    assert window.ctx.db.list_history()[0]["output_path"] == str(messy_path)


def test_rename_dialog_user_edited_name(window, qtbot, dialogs, tmp_path):
    from yt_media_tool.gui.rename_dialog import COL_NEW, RenameDialog

    folder = tmp_path / "舊檔案"
    folder.mkdir()
    (folder / "告白氣球 (Official Music Video) [HD].mp3").write_bytes(b"x")
    dialog = RenameDialog(str(folder), window)
    qtbot.addWidget(dialog)
    assert dialog.scan() == 1
    dialog.table.item(0, COL_NEW).setText("周杰倫 - 告白氣球")  # 使用者自己補上演出者
    dialog.apply()
    assert sorted(p.name for p in folder.iterdir()) == ["周杰倫 - 告白氣球.mp3"]
    assert "已改名 1 個項目" in dialog.summary.text()
    assert dialog.scan() == 0 and "掃描了 1 個 MP3 / M4A / MP4，檔名都已經整理好了" in dialog.summary.text()


def test_playlist_store_follows_renamed_files(db, tmp_path):
    from yt_media_tool.core.playlist_files import PlaylistFileStore
    from yt_media_tool.core.task_models import DownloadTask

    music = tmp_path / "清單"
    music.mkdir()
    urls = ["https://www.youtube.com/watch?v=aaaaaaaaaaa", "https://www.youtube.com/watch?v=bbbbbbbbbbb"]
    store = PlaylistFileStore(db)
    store.add_batch(str(music), "清單", "mp3", urls)
    (music / "舊.mp3").write_bytes(b"x")
    store.on_task_completed(DownloadTask(url=urls[0], media_format=MediaFormat.MP3, quality="192",
                                         output_dir=str(music), status=TaskStatus.COMPLETED,
                                         output_path=str(music / "舊.mp3")))
    (music / "舊.mp3").rename(music / "新.mp3")
    store.rename_file(str(music), "舊.mp3", "新.mp3")
    (music / "二.mp3").write_bytes(b"x")
    store.on_task_completed(DownloadTask(url=urls[1], media_format=MediaFormat.MP3, quality="192",
                                         output_dir=str(music), status=TaskStatus.COMPLETED,
                                         output_path=str(music / "二.mp3")))
    text = (music / "清單.m3u8").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    assert lines == ["新.mp3", "二.mp3"]  # 改名後的檔案沒有從清單中消失


def test_rename_mix_folder_syncs_queue_history_and_download_folder(window, qtbot, dialogs, monkeypatch):
    from yt_media_tool.utils import system_open

    mix = "Mix - 周深 ZHOU SHEN × MAYDAY 五月天 [ 如煙 Like Smoke ] 5525+2版 Official Stage Video"
    window.ctx.queue.resume()
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    model = window.table.queue_model
    qtbot.waitUntil(lambda: model.task_at(0).status is TaskStatus.COMPLETED, timeout=5000)
    task = model.task_at(0)
    base = Path(task.output_path).parent
    # 重現使用者的情況：歌曲在舊版建立的「Mix - …」資料夾裡，「儲存至」也是這個資料夾
    old_dir = base / mix
    old_dir.mkdir()
    song = old_dir / "周深 × 五月天 - 如煙 (5525+2版).mp4"
    Path(task.output_path).rename(song)
    window.ctx.queue.rename_output_path(task.output_path, str(song))
    window.folder_edit.setText(str(old_dir))

    dialog = window.open_rename_dialog()
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 1 and dialog.table.item(0, 0).text().startswith("📁 Mix - ")
    assert "掃描了 1 個 MP3 / M4A / MP4：可以整理 1 個合輯資料夾；另有 1 個已經整理好" in dialog.summary.text()
    assert dialog.apply() == 1

    new_dir = base / "合輯 - 周深 × 五月天 - 如煙 (5525+2版)"
    new_song = new_dir / song.name
    assert new_song.is_file() and not old_dir.exists()
    assert dialog.folder_edit.text() == str(new_dir)  # 對話框跟著換到新名稱
    assert window.folder_edit.text() == str(new_dir)  # 主視窗「儲存至」也跟著更新
    assert model.task_at(0).output_path == str(new_song)
    assert window.ctx.db.list_history()[0]["output_path"] == str(new_song)
    played = []
    monkeypatch.setattr(system_open, "_open_with_default_app", lambda path: played.append(path) or True)
    assert window.play(model.task_at(0)) and played == [new_song]

    assert dialog.undo() == 1
    assert song.is_file() and model.task_at(0).output_path == str(song)
    assert window.folder_edit.text() == str(old_dir)
    assert window.ctx.db.list_history()[0]["output_path"] == str(song)


def test_mix_playlist_folder_name_is_cleaned_on_download(window, qtbot, fake, monkeypatch):
    from yt_media_tool.core.downloader import PlaylistEntry, PlaylistInfo

    url = "https://www.youtube.com/watch?v=uzVdsZbYibQ&list=RDuzVdsZbYibQ"
    fake.playlists[url] = PlaylistInfo(
        "Mix - 周深 ZHOU SHEN × MAYDAY 五月天 [ 如煙 Like Smoke ] 5525+2版 Official Stage Video",
        [PlaylistEntry(f"https://www.youtube.com/watch?v=vid{i:08d}", f"歌 {i}", f"vid{i:08d}") for i in range(2)])
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[e.url for e in groups[0].entries]])
    window.url_input.setPlainText(url)
    window.add_from_input()
    # 貼上的那首不在讀到的清單中，會排在最前面：共 3 首
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=5000)
    assert {Path(t.output_dir).name for t in window.ctx.queue.tasks()} == {"合輯 - 周深 × 五月天 - 如煙 (5525+2版)"}


def test_failed_auto_update_is_reported_on_next_start(qtbot, tmp_path, db_path, fake, dialogs, monkeypatch):
    import dataclasses

    from PySide6.QtGui import QGuiApplication

    from yt_media_tool import __version__
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    log_file = tmp_path / "install.log"
    log_file.write_text("2026-11-01 15:59:21.155   Log opened.\n"
                        "2026-11-01 15:59:22.001   Message box (OK):\n"
                        "                          無法存取檔案 YT_Media_Tool.exe，檔案正在使用中。\n"
                        "2026-11-01 15:59:22.002   Defaulting to OK for suppressed message box (OK):\n"
                        "2026-11-01 15:59:22.010   Log closed.\n", encoding="utf-8")
    monkeypatch.setattr(updates, "install_log_path", lambda: log_file)
    ctx = create_context(db_path=db_path, downloader=fake, start_paused=True)
    ctx.apply_settings(dataclasses.replace(ctx.settings, pending_update_version="99.0.0"))
    win = MainWindow(ctx)  # 模擬安裝沒有完成：重新開啟後版本仍是舊的
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: win._update_dialog is not None and win._update_dialog.isVisible(), timeout=3000)
    dialog = win._update_dialog
    text = dialog.message.text()
    assert dialog.state == ud.INSTALL_FAILED and "99.0.0" in text and __version__ in text
    assert "原因：安裝程式顯示：無法存取檔案 YT_Media_Tool.exe，檔案正在使用中。" in text  # 不必自己看記錄檔
    assert "沒有完成" in win.update_banner.text() and 'href="details"' in win.update_banner.text()
    assert ctx.settings.pending_update_version == ""  # 只提示一次
    dialog.button_widgets["copy"].click()
    copied = QGuiApplication.clipboard().text()
    assert "無法存取檔案" in copied and "Log closed." in copied
    assert dialog.button_widgets["copy"].text() == "已複製 ✓"
    win.close()


def test_successful_auto_update_shows_result(qtbot, db_path, fake, dialogs):
    import dataclasses

    from yt_media_tool import __version__
    from yt_media_tool.gui import update_dialog as ud

    ctx = create_context(db_path=db_path, downloader=fake, start_paused=True)
    ctx.apply_settings(dataclasses.replace(ctx.settings, pending_update_version=__version__))
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: win._update_dialog is not None and win._update_dialog.isVisible(), timeout=3000)
    assert win._update_dialog.state == ud.UPDATED and f"已成功更新到 YT Media Tool {__version__}" in \
        win._update_dialog.message.text()
    assert win.update_banner.isHidden() and ctx.settings.pending_update_version == ""
    win.close()


def test_install_failure_to_launch_is_shown(window, monkeypatch, dialogs, tmp_path):
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    setup = tmp_path / "setup.exe"
    setup.write_bytes(b"MZ")
    window._available_update, window._update_path = _release(), setup

    def broken(path):
        raise OSError("存取被拒")

    monkeypatch.setattr(updates, "launch_installer", broken)
    monkeypatch.setattr(updates, "ensure_unchanged", lambda path: None)
    assert not window.install_update()
    dialog = window._update_dialog
    assert dialog.state == ud.INSTALL_FAILED and "存取被拒" in dialog.message.text()
    assert window.ctx.settings.pending_update_version == "" and not window._closing


# ---- v2.8.0：只下載片段、已下載過提醒、播放清單同步、選歌時修改檔名 ----

VIDEO = "https://www.youtube.com/watch?v=aaaaaaaaaaa"


def _history(window, url, fmt, path, is_clip=False):
    from yt_media_tool.core.task_models import DownloadTask

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    done = DownloadTask(url=url, media_format=fmt, quality="192" if fmt is MediaFormat.MP3 else "720",
                        output_dir=str(path.parent), status=TaskStatus.COMPLETED, output_path=str(path))
    if is_clip:
        done.clip_start = 10.0
    window.ctx.db.add_history(done)


def test_clip_adds_one_task_with_range_and_resets(window, dialogs):
    window.url_input.setPlainText(VIDEO)
    window.clip_check.setChecked(True)
    assert window.clip_start_edit.isEnabled()
    window.clip_start_edit.setText("1:20")
    window.clip_end_edit.setText("4:35")
    window.add_from_input()
    task = window.ctx.queue.tasks()[0]
    assert (task.clip_start, task.clip_end) == (80.0, 275.0)
    model = window.table.queue_model
    assert model.data(model.index(0, COL_QUALITY)).endswith("｜片段 1:20～4:35")
    assert not window.clip_check.isChecked() and window.clip_start_edit.text() == ""
    # 同一部影片的完整版不算重複
    window.url_input.setPlainText(VIDEO)
    window.add_from_input()
    assert rows(window) == 2 and window.ctx.queue.tasks()[1].clip_start is None


def test_clip_with_only_end_starts_from_beginning(window):
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.clip_check.setChecked(True)
    window.clip_end_edit.setText("90")
    window.add_from_input()
    task = window.ctx.queue.tasks()[0]
    assert (task.clip_start, task.clip_end) == (None, 90.0)
    assert task.clip_text == "片段 0:00～1:30"


@pytest.mark.parametrize("start,end,urls,message", [
    ("", "", VIDEO, "請輸入片段的開始或結束時間"),
    ("1:61", "", VIDEO, "時間格式不正確"),
    ("2:00", "1:00", VIDEO, "結束時間必須晚於開始時間"),
    ("0:10", "", f"{VIDEO}\nhttps://youtu.be/bbbbbbbbbbb", "一次只能用於一部影片"),
    ("0:10", "", PLAYLIST, "一次只能用於一部影片"),
])
def test_invalid_clip_is_rejected(window, dialogs, start, end, urls, message):
    window.url_input.setPlainText(urls)
    window.clip_check.setChecked(True)
    window.clip_start_edit.setText(start)
    window.clip_end_edit.setText(end)
    window.add_from_input()
    assert rows(window) == 0 and message in dialogs.text()
    assert window.clip_check.isChecked()  # 讓使用者修正，不清除


def test_clip_of_video_in_playlist_does_not_open_picker(window, monkeypatch):
    monkeypatch.setattr(window, "choose_playlist_entries", lambda *a: pytest.fail("片段不展開播放清單"))
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000001&list=PLabcdefghij123456")
    window.clip_check.setChecked(True)
    window.clip_start_edit.setText("30")
    window.add_from_input()
    task = window.ctx.queue.tasks()[0]
    assert task.url == "https://www.youtube.com/watch?v=vid00000001" and task.clip_start == 30.0


@pytest.mark.parametrize("answer,expected_rows", [("skip", 1), ("again", 2), (None, 0)])
def test_already_downloaded_asks_before_adding(window, tmp_path, monkeypatch, dialogs, answer, expected_rows):
    _history(window, "https://youtu.be/aaaaaaaaaaa", MediaFormat.MP3, tmp_path / "music" / "歌手 - 歌.mp3")
    asked = []
    monkeypatch.setattr(window, "ask_already_downloaded", lambda files, fmt: asked.append(files) or answer)
    window.mp3_radio.setChecked(True)
    window.url_input.setPlainText(f"{VIDEO}&t=30s\nhttps://youtu.be/bbbbbbbbbbb")
    window.add_from_input()
    assert [p.name for p in asked[0]] == ["歌手 - 歌.mp3"]
    assert rows(window) == expected_rows
    assert (window.url_input.toPlainText() == "") is (answer is not None)  # 取消時保留輸入的網址
    if answer == "skip":
        assert "已略過 1 部已經下載過的影片" in dialogs.text()


def test_already_downloaded_ignores_other_format_deleted_files_and_clips(window, tmp_path, monkeypatch):
    monkeypatch.setattr(window, "ask_already_downloaded", lambda *a: pytest.fail("不應詢問"))
    _history(window, VIDEO, MediaFormat.MP4, tmp_path / "v" / "影片.mp4")  # 格式不同
    _history(window, VIDEO, MediaFormat.MP3, tmp_path / "v" / "片段.mp3", is_clip=True)  # 只下載過片段
    gone = tmp_path / "v" / "已刪除.mp3"
    _history(window, VIDEO, MediaFormat.MP3, gone)
    gone.unlink()  # 檔案已被使用者刪除
    window.mp3_radio.setChecked(True)
    window.url_input.setPlainText(VIDEO)
    window.add_from_input()
    assert rows(window) == 1


def test_redownload_from_history_does_not_ask(window, tmp_path, monkeypatch):
    from yt_media_tool.gui.history_dialog import RedownloadItem

    _history(window, VIDEO, MediaFormat.MP3, tmp_path / "m" / "歌.mp3")
    monkeypatch.setattr(window, "ask_already_downloaded", lambda *a: pytest.fail("重新下載不應詢問"))
    assert window.redownload([RedownloadItem(VIDEO, MediaFormat.MP3, "192")]) == (1, 0)


def test_playlist_sync_marks_downloaded_and_skips_question(window, qtbot, tmp_path, monkeypatch):
    folder = Path(window.folder_edit.text()) / "清單"
    _history(window, "https://www.youtube.com/watch?v=vid00000001", MediaFormat.MP3, folder / "影片 1.mp3")
    window.mp3_radio.setChecked(True)
    shown = []

    def choose(groups, *_):
        shown.append(groups)
        return [[e.url for e in groups[0].entries]]  # 使用者仍勾選全部（包含已下載的）

    monkeypatch.setattr(window, "choose_playlist_entries", choose)
    monkeypatch.setattr(window, "ask_already_downloaded", lambda *a: pytest.fail("選歌視窗已確認，不再詢問"))
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=5000)
    group = shown[0][0]
    assert group.downloaded == {"https://www.youtube.com/watch?v=vid00000001": str(folder / "影片 1.mp3")}
    assert group.names["https://www.youtube.com/watch?v=vid00000000"] == "影片 0"


def test_playlist_sync_keeps_downloaded_songs_in_m3u(window, qtbot, tmp_path, monkeypatch):
    folder = Path(window.folder_edit.text()) / "清單"
    _history(window, "https://www.youtube.com/watch?v=vid00000001", MediaFormat.MP3, folder / "舊的歌.mp3")
    window.mp3_radio.setChecked(True)
    monkeypatch.setattr(window, "choose_playlist_entries",
                        lambda groups, *_: [[e.url for e in groups[0].entries if e.url not in groups[0].downloaded]])
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 2, timeout=5000)
    window.ctx.queue.resume()
    qtbot.waitUntil(lambda: all(t.status is TaskStatus.COMPLETED for t in window.ctx.queue.tasks()), timeout=5000)
    m3u = folder / "清單.m3u8"

    def names():
        lines = m3u.read_text(encoding="utf-8").splitlines() if m3u.is_file() else []
        return [line for line in lines if not line.startswith("#")]

    qtbot.waitUntil(lambda: len(names()) == 3, timeout=5000)
    assert names()[1] == "舊的歌.mp3"  # 依播放清單順序，已下載的歌也在清單中


def test_custom_names_from_picker_become_task_file_names(window, qtbot, monkeypatch):
    def choose(groups, *_):
        window._custom_names = {groups[0].entries[0].url: "五月天 - 倔強"}
        return [[e.url for e in groups[0].entries[:2]]]

    monkeypatch.setattr(window, "choose_playlist_entries", choose)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 2, timeout=5000)
    tasks = window.ctx.queue.tasks()
    assert [t.file_name for t in tasks] == ["五月天 - 倔強", ""]
    window.table.selectRow(0)
    window._update_details()
    assert "指定檔名：五月天 - 倔強" in window.details.toPlainText()


def test_planned_name_follows_title_cleanup_setting(window):
    from yt_media_tool.core.downloader import PlaylistEntry

    entry = PlaylistEntry(VIDEO, "周杰倫 Jay Chou【晴天 Sunny Day】Official MV", "aaaaaaaaaaa", None, "周杰倫")
    vlog = PlaylistEntry(VIDEO, "我的日常 vlog", "aaaaaaaaaaa", None, "某某頻道")
    window.ctx.settings.clean_titles = True
    assert window.planned_name(entry, MediaFormat.MP3) == "周杰倫 - 晴天"
    assert window.planned_name(vlog, MediaFormat.MP3) == "某某 - 我的日常 vlog"  # 頻道名稱去掉「頻道」等字
    assert window.planned_name(vlog, MediaFormat.MP4) == "我的日常 vlog"  # MP4 不用頻道名稱補
    window.ctx.settings.clean_titles = False
    assert window.planned_name(entry, MediaFormat.MP3) == "周杰倫 Jay Chou【晴天 Sunny Day】Official MV"


def test_picker_names_downloaded_and_select_new(qtbot):
    from PySide6.QtCore import Qt

    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import COL_NAME, COL_STATUS, PlaylistGroup, PlaylistPickerDialog

    urls = [f"https://www.youtube.com/watch?v=v{i:010d}" for i in range(3)]
    entries = [PlaylistEntry(u, f"歌曲 {i} Official MV", u[-11:], 200.0) for i, u in enumerate(urls)]
    group = PlaylistGroup("清單", entries, names={u: f"歌手 - 歌曲 {i}" for i, u in enumerate(urls)},
                          downloaded={urls[1]: "D:\\音樂\\歌手 - 歌曲 1.mp3"})
    dialog = PlaylistPickerDialog([group], 500)
    qtbot.addWidget(dialog)
    item = dialog.tree.topLevelItem(0).child
    assert dialog.selected_urls() == [urls[0], urls[2]]  # 已下載的預設不勾選
    assert item(1).text(COL_STATUS) == "✓ 已下載" and item(0).text(COL_NAME) == "歌手 - 歌曲 0"
    assert dialog.select_new.isVisibleTo(dialog)

    dialog._set_visible_checked(True)
    assert len(dialog.selected_urls()) == 3
    dialog._select_not_downloaded()
    assert dialog.selected_urls() == [urls[0], urls[2]]

    # 修改檔名：只回傳勾選且真的改過的
    item(0).setText(COL_NAME, "五月天 - 倔強")
    item(2).setText(COL_NAME, "  歌手 - 歌曲 2 ")
    item(1).setText(COL_NAME, "沒勾選的")
    assert dialog.custom_names() == {urls[0]: "五月天 - 倔強"}
    item(0).setCheckState(0, Qt.CheckState.Unchecked)
    assert dialog.custom_names() == {}

    dialog.search.setText("倔強")  # 也能搜尋預計檔名
    assert not item(0).isHidden() and item(1).isHidden()


def test_picker_hides_select_new_without_downloaded(qtbot):
    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import PlaylistGroup, PlaylistPickerDialog

    dialog = PlaylistPickerDialog([PlaylistGroup("清單", [PlaylistEntry(VIDEO, "歌")])], 500)
    qtbot.addWidget(dialog)
    assert not dialog.select_new.isVisibleTo(dialog)


def test_help_menu_opens_user_guide(window, dialogs, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    from yt_media_tool.core import updates

    help_menu = next(a.menu() for a in window.menuBar().actions() if a.text().startswith("說明"))
    assert help_menu.actions()[0] is window.help_action
    assert window.help_action.shortcut().toString() == "F1"

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    window.help_action.trigger()
    assert opened == [updates.HELP_PAGE] and dialogs.messages == []

    # 無法開啟瀏覽器時顯示網址，讓使用者自行前往
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
    window.help_action.trigger()
    assert updates.HELP_PAGE in dialogs.text()


def test_pasted_text_around_urls_is_not_reported(window, dialogs):
    """連同歌名、留言一起貼上時，只加入其中的網址，不把一般文字列為「無法加入的網址」。"""
    window.url_input.setPlainText("周杰倫 - 晴天\n推薦這首https://youtu.be/aaaaaaaaaaa。\n"
                                  "2. (https://www.youtube.com/watch?v=bbbbbbbbbbb&list=WL)")
    window._update_detection_summary()  # 平常由輸入後的計時器觸發
    assert window.detection_label.text() == "偵測到：影片 1、播放清單中的影片 1"
    window.url_input.setPlainText("周杰倫 - 晴天\n推薦這首https://youtu.be/aaaaaaaaaaa。")
    window.add_from_input()
    assert rows(window) == 1 and dialogs.messages == []


def test_text_without_any_url_explains_what_to_paste(window, dialogs):
    window.url_input.setPlainText("周杰倫 晴天")
    window._update_detection_summary()
    assert window.detection_label.text() == ""
    window.add_from_input()
    assert rows(window) == 0 and "找不到 YouTube 網址" in dialogs.text()
    dialogs.messages.clear()
    window.url_input.setPlainText("   ")
    window.add_from_input()
    assert "請先輸入 YouTube 網址" in dialogs.text()


def test_long_list_of_unsupported_urls_is_shortened(window, dialogs):
    window.url_input.setPlainText("\n".join(f"https://example.com/{i}" for i in range(30)))
    window.add_from_input()
    text = dialogs.text()
    assert "https://example.com/7" in text and "https://example.com/8" not in text and "等共 30 個" in text


def test_newer_database_message_tells_user_to_install_latest():
    from yt_media_tool.app import TOO_NEW_DATA_MESSAGE
    from yt_media_tool.core import updates

    assert updates.RELEASES_PAGE in TOO_NEW_DATA_MESSAGE and "較新版本" in TOO_NEW_DATA_MESSAGE


def test_installer_changed_after_download_is_not_run(window, monkeypatch, dialogs, tmp_path):
    """背景下載後、按下安裝前，安裝程式若被換掉（檢查碼不同）就不執行並刪除，可重新下載。"""
    from yt_media_tool.core import updates
    from yt_media_tool.gui import update_dialog as ud

    setup = tmp_path / "setup.exe"
    setup.write_bytes(b"verified installer")
    updates._remember_verified(setup, updates._sha256_of(setup))
    setup.write_bytes(b"something else")
    window._available_update, window._update_path = _release(), setup
    monkeypatch.setattr(updates, "launch_installer", lambda path: pytest.fail("不可執行被變更的安裝程式"))
    assert not window.install_update()
    assert window._update_dialog.state == ud.INSTALL_FAILED and "已停止安裝" in window._update_dialog.message.text()
    assert not setup.exists() and window._update_path is None and not window._closing


@pytest.mark.parametrize("text,changed", [
    ('<b>粗體</b> 標題\nhttps://youtu.be/x', True),
    ('• 播放清單「<a href="http://example.com">點我</a>」中沒有可下載的影片。', True),
    ('<img src="C:/x.png">', True),
    ("一般標題 <3", False),
    ("周杰倫 - 晴天 (Official MV)", False),
    ("", False),
])
def test_external_text_is_never_shown_as_html(qapp, text, changed):
    """影片標題由上傳者決定：不可讓它在提示或訊息視窗中變成連結、圖片或格式。"""
    from PySide6.QtGui import Qt as QtGuiQt

    from yt_media_tool.gui.safe_text import plain

    result = plain(text)
    assert (result != text) is changed
    assert not QtGuiQt.mightBeRichText(result)


def test_title_tooltip_is_plain_text(window):
    from PySide6.QtGui import Qt as QtGuiQt

    from yt_media_tool.gui.queue_table import COL_TITLE

    window.ctx.queue.add_tasks([TaskSpec("https://youtu.be/aaaaaaaaaaa", MediaFormat.MP4, "720",
                                         window.folder_edit.text(), title='<a href="http://example.com">免費下載</a>')])
    model = window.table.queue_model
    tip = model.data(model.index(0, COL_TITLE), QtGuiQt.ItemDataRole.ToolTipRole)
    assert "免費下載" in tip and not QtGuiQt.mightBeRichText(tip)


def test_mcp_urls_go_into_input_box_not_queue(window, dialogs):
    """AI 助理帶入的網址只放進輸入框、預先選好格式與品質；不會自己開始下載。"""
    from yt_media_tool import mcp_server

    window.ctx.settings.mcp_enabled = True
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    mcp_server.write_inbox(["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"], "mp3", "320",
                           '<a href="x">Claude</a>')
    assert window.check_mcp_inbox() == 1  # 輸入框已有的網址不重複帶入
    assert window.url_input.toPlainText().splitlines() == ["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"]
    assert window.mp3_radio.isChecked() and window.quality_combo.currentData() == "320"
    assert rows(window) == 0 and "加入佇列" in window.statusBar().currentMessage()
    assert "<a" not in window.statusBar().currentMessage()  # 用戶端名稱以純文字顯示
    assert window.check_mcp_inbox() == 0  # 已取出


def test_mcp_requests_are_discarded_when_disabled(window):
    from yt_media_tool import mcp_server

    window.ctx.settings.mcp_enabled = False
    mcp_server.write_inbox(["https://youtu.be/aaaaaaaaaaa"], None, None, "Claude")
    assert window.check_mcp_inbox() == 0 and window.url_input.toPlainText() == ""
    window.ctx.settings.mcp_enabled = True
    assert window.check_mcp_inbox() == 0  # 關閉期間收到的不會在開啟後冒出來


def test_settings_dialog_mcp_option(qtbot, window):
    from PySide6.QtWidgets import QApplication, QPushButton

    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert not dialog.mcp_enabled.isChecked() and "--mcp" in dialog.mcp_command.text()
    copy = next(b for b in dialog.mcp_command.parentWidget().findChildren(QPushButton) if b.text() == "複製")
    copy.click()
    assert QApplication.clipboard().text() == dialog.mcp_command.text()
    dialog.mcp_enabled.setChecked(True)
    assert dialog.result_settings().mcp_enabled is True


def test_settings_dialog_adds_detected_ai_clients(qtbot, window, dialogs, tmp_path, monkeypatch):
    import json
    import tomllib

    from yt_media_tool.core import ai_clients

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setattr(ai_clients.Path, "home", lambda: tmp_path / "home")
    (tmp_path / "Roaming" / "Claude").mkdir(parents=True)

    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert dialog.claude_desktop_status.text() == "已偵測到，尚未加入" and not dialog.claude_desktop_button.isHidden()
    assert dialog.codex_status.text().startswith("未偵測到") and dialog.codex_button.isHidden()
    assert "claude mcp add" in dialog.claude_code_command.text()

    dialog.claude_desktop_button.click()
    config = json.loads((tmp_path / "Roaming" / "Claude" / "claude_desktop_config.json").read_text(encoding="utf-8"))
    assert config["mcpServers"]["yt-media-tool"]["args"][-1] == "--mcp"
    assert dialog.claude_desktop_status.text() == "✔ 已加入" and dialog.claude_desktop_button.isHidden()
    assert dialog.mcp_enabled.isChecked() and "完全結束 Claude Desktop" in dialogs.text()

    (tmp_path / "home" / ".codex").mkdir(parents=True)
    (tmp_path / "home" / ".codex" / "config.toml").write_text("[broken\n", encoding="utf-8")
    dialog._refresh_ai_clients()
    assert dialog.codex_status.text().startswith("設定檔格式有誤") and dialog.codex_button.isHidden()
    (tmp_path / "home" / ".codex" / "config.toml").write_text('model = "x"\n', encoding="utf-8")
    dialog._refresh_ai_clients()
    dialog.codex_button.click()
    data = tomllib.loads((tmp_path / "home" / ".codex" / "config.toml").read_text(encoding="utf-8"))
    assert data["model"] == "x" and data["mcp_servers"]["yt-media-tool"]["args"][-1] == "--mcp"


AUTO_CHANNEL = "UCaaaaaaaaaaaaaaaaaaaaaa"


def _auto_window(window, fake):
    from yt_media_tool.core.downloader import ChannelInfo

    window.ctx.settings.mcp_enabled = True
    window.ctx.settings.mcp_auto_channels = [{"id": AUTO_CHANNEL, "name": "我的頻道"}]
    fake.channels["https://www.youtube.com/watch?v=aaaaaaaaaaa"] = ChannelInfo(AUTO_CHANNEL, "我的頻道")
    fake.channels["https://www.youtube.com/watch?v=bbbbbbbbbbb"] = ChannelInfo("UCbbbbbbbbbbbbbbbbbbbbbb", "別人")


def test_mcp_whitelisted_channel_is_queued_directly(window, fake, qtbot, dialogs):
    """白名單頻道的影片直接加入佇列；其他頻道、讀不到頻道、播放清單放進輸入框等使用者確認。"""
    from yt_media_tool import mcp_server

    _auto_window(window, fake)
    mcp_server.write_inbox(["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb",
                            "https://youtu.be/nochannel01", "https://www.youtube.com/playlist?list=PLabcdefghij123456"],
                           "mp3", "320", "Claude")
    assert window.check_mcp_inbox() == 1  # 播放清單立即放進輸入框
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=5000)
    task = window.ctx.queue.tasks()[0]
    assert task.url == "https://www.youtube.com/watch?v=aaaaaaaaaaa" and task.media_format is MediaFormat.MP3
    assert task.quality == "320" and task.output_dir == window.ctx.settings.download_dir
    qtbot.waitUntil(lambda: "youtu.be/bbbbbbbbbbb" in window.url_input.toPlainText(), timeout=5000)
    text = window.url_input.toPlainText()
    assert "youtu.be/nochannel01" in text and "playlist?list=" in text and "aaaaaaaaaaa" not in text
    assert "已自動加入 1 部" in window.statusBar().currentMessage()
    assert dialogs.messages == []


def test_mcp_auto_download_is_limited_and_skips_downloaded(window, fake, qtbot):
    from yt_media_tool import mcp_server
    from yt_media_tool.core.downloader import ChannelInfo

    _auto_window(window, fake)
    urls = [f"https://youtu.be/vid{i:08d}" for i in range(12)]
    for i in range(12):
        fake.channels[f"https://www.youtube.com/watch?v=vid{i:08d}"] = ChannelInfo(AUTO_CHANNEL, "我的頻道")
    mcp_server.write_inbox(urls, None, None, "Claude")
    window.check_mcp_inbox()
    qtbot.waitUntil(lambda: rows(window) == 10, timeout=5000)  # 每批最多 10 部
    qtbot.waitUntil(lambda: window.url_input.toPlainText().count("youtu.be") == 2, timeout=5000)
    # 同一批再送一次：已在佇列中的不重複加入
    window.url_input.clear()
    mcp_server.write_inbox(urls[:3], None, None, "Claude")
    window.check_mcp_inbox()
    qtbot.waitUntil(lambda: "已略過" in window.statusBar().currentMessage(), timeout=5000)
    assert rows(window) == 10


def test_mcp_without_whitelist_never_queues(window, fake, qtbot):
    from yt_media_tool import mcp_server

    _auto_window(window, fake)
    window.ctx.settings.mcp_auto_channels = []
    mcp_server.write_inbox(["https://youtu.be/aaaaaaaaaaa"], None, None, "Claude")
    assert window.check_mcp_inbox() == 1 and rows(window) == 0


def test_settings_dialog_manages_auto_channels(qtbot, window, monkeypatch, dialogs):
    from yt_media_tool.core.downloader import ChannelInfo

    channel = ChannelInfo(AUTO_CHANNEL, "我的頻道")
    dialog = SettingsDialog(window.ctx.settings, window,
                            channel_resolver=lambda url: channel if url.endswith("@mine") else None)
    qtbot.addWidget(dialog)
    dialog.add_channel("https://vimeo.com/x")
    assert "YouTube 頻道網址" in dialogs.text() and dialog.channels() == []
    dialog.add_channel("@mine")
    qtbot.waitUntil(lambda: dialog.channels() != [], timeout=5000)
    assert dialog.channels() == [{"id": AUTO_CHANNEL, "name": "我的頻道"}]
    assert "不再需要您確認" in dialogs.text()  # 加入前先確認
    dialog.add_channel("https://www.youtube.com/@mine/videos")
    qtbot.waitUntil(lambda: "已經在清單中" in dialogs.text(), timeout=5000)
    assert dialog.result_settings().mcp_auto_channels == [{"id": AUTO_CHANNEL, "name": "我的頻道"}]
    dialog.auto_channels.selectAll()
    dialog._remove_channels()
    assert dialog.result_settings().mcp_auto_channels == []


@pytest.mark.parametrize("exc,expected", [
    (RuntimeError("ERROR: [youtube:tab] @nosuch: This channel does not exist."), "讀不到這個頻道"),
    (RuntimeError("讀不到這個頻道的資訊，請確認網址是否正確。"), "讀不到這個頻道"),
    (RuntimeError("ERROR: Unable to download webpage: <urlopen error timed out>"), "無法連線到 YouTube"),
])
def test_channel_error_messages_are_about_channels(exc, expected):
    """讀取頻道失敗時不可顯示「影片不存在」「下載失敗：」等下載用的說明。"""
    from yt_media_tool.gui.settings_dialog import channel_error_message

    message = channel_error_message(exc)
    assert expected in message and "影片不存在" not in message and "下載失敗" not in message


def test_mcp_disabled_message_points_to_the_right_setting():
    from yt_media_tool import mcp_server

    assert "設定 → AI 助理（MCP）" in mcp_server.DISABLED_MESSAGE


def _add(window, n=3):
    return window.ctx.queue.add_tasks([TaskSpec(url=f"https://youtu.be/{c * 11}", media_format=MediaFormat.MP4,
                                                quality="1080", output_dir=window.folder_edit.text())
                                       for c in "abcdefgh"[:n]])


def test_row_progress_bar_fills_horizontally(window):
    """每列的進度條要由左到右填滿（原本漏設水平方向，由下往上填：2% 時只有底部一條線）。"""
    from yt_media_tool.gui.queue_table import COL_PROGRESS

    task = window.ctx.queue._tasks[_add(window, 1)[0].id]
    task.status, task.progress = TaskStatus.COMPLETED, 50.0
    window.table.queue_model.upsert(task.snapshot())
    window.table.clearSelection()
    rect = window.table.visualRect(window.table.queue_model.index(0, COL_PROGRESS))
    image = window.table.viewport().grab(rect).toImage()

    def green(x, y):
        color = image.pixelColor(int(image.width() * x), int(image.height() * y))
        return color.green() > color.red() + 40

    assert green(0.15, 0.35) and green(0.15, 0.65)
    assert not green(0.85, 0.35) and not green(0.85, 0.65)


def test_selection_survives_reordering_and_pause(window, qtbot):
    tasks = _add(window)
    qtbot.waitUntil(lambda: rows(window) == 3)
    window.table.selectRow(2)
    window.ctx.queue.move(tasks[2].id, -1)
    window.ctx.queue.pause()
    assert window.table.selected_task_ids() == [tasks[2].id]
    assert window.table.current_task().id == tasks[2].id and window.table.currentIndex().row() == 1


def test_details_keep_scroll_position_while_downloading(window):
    task = window.ctx.queue._tasks[_add(window, 1)[0].id]
    task.error_message = "很長的訊息\n" * 60
    window.table.queue_model.upsert(task.snapshot())
    window.table.selectRow(0)
    window._update_details()
    bar = window.details.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    position = bar.value()
    assert position > 0
    task.stage = "下載中"
    window._on_queue_event("task_progress", task.snapshot())
    assert bar.value() == position


def test_tab_leaves_url_box(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(window.url_input, Qt.Key.Key_Tab)
    assert window.url_input.toPlainText() == ""


def test_relative_download_folder_is_rejected(window, dialogs, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    window.folder_edit.setText("我的影片")
    assert window._ensure_output_dir() is None
    assert "完整的資料夾路徑" in dialogs.text() and not (tmp_path / "我的影片").exists()


def test_main_window_fits_small_or_scaled_screens(window):
    """1366 像素寬的筆電在 125～150% 縮放時，可用寬度只有約 911～1093；原本最小寬度 1159，會超出螢幕。"""
    from yt_media_tool.gui.queue_table import COL_TITLE, MIN_TITLE_WIDTH

    _add(window, 1)
    assert window.minimumSizeHint().width() <= 900
    window.resize(900, 560)
    assert window.table.columnWidth(COL_TITLE) >= MIN_TITLE_WIDTH


def test_settings_wheel_does_not_change_unfocused_fields(window, qtbot):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    before = dialog.result_settings()
    for field in (dialog.max_concurrent, dialog.mp4_quality, dialog.default_format, dialog.rate_limit):
        for delta in (120, -120):
            QApplication.sendEvent(field, QWheelEvent(
                QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    assert dialog.result_settings() == before


def test_closed_dialogs_are_released(window, qtbot, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from yt_media_tool.gui.history_dialog import HistoryDialog

    monkeypatch.setattr(HistoryDialog, "exec", lambda self: 0)
    for _ in range(5):
        window.open_history()
    qtbot.waitUntil(lambda: len(window.findChildren(QDialog)) == 0, timeout=2000)


@pytest.mark.parametrize("key,keypad", [("Key_Return", False), ("Key_Enter", True)])
def test_ctrl_enter_adds_to_queue_from_both_enter_keys(window, qtbot, key, keypad):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow, timeout=2000)
    window.url_input.setFocus()
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    modifiers = Qt.KeyboardModifier.ControlModifier
    if keypad:
        modifiers |= Qt.KeyboardModifier.KeypadModifier
    QTest.keyClick(window.url_input, getattr(Qt.Key, key), modifiers)
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=2000)


def test_rename_and_convert_reject_incomplete_folder(window, qtbot, dialogs, tmp_path, monkeypatch):
    """空白或不完整的路徑會變成「程式目前所在的資料夾」：整理歌名會掃到不相干的檔案，轉檔會存到找不到的地方。"""
    from yt_media_tool.gui.convert_dialog import ConvertDialog
    from yt_media_tool.gui.rename_dialog import RenameDialog

    monkeypatch.chdir(tmp_path)
    (tmp_path / "五月天【倔強】Official MV.mp3").write_bytes(b"x")
    rename = RenameDialog("", window)
    qtbot.addWidget(rename)
    assert rename.scan() == 0 and rename.table.rowCount() == 0
    rename.folder_edit.setText(".")
    assert rename.scan() == 0
    convert = ConvertDialog(window.ctx.tools, "192", window)
    qtbot.addWidget(convert)
    convert.add_files([tmp_path / "五月天【倔強】Official MV.mp3"])
    convert.other_folder.setChecked(True)
    convert.folder_edit.setText("輸出")
    convert.start_button.click()
    assert not convert.is_running() and not (tmp_path / "輸出").exists()
    assert dialogs.text().count("完整的資料夾路徑") == 2


def test_input_fields_have_accessible_names(window, qtbot):
    """螢幕報讀軟體需要知道每個欄位的名稱（欄位與按鈕放在同一列時，不會自動對應到左邊的標題）。"""
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QAbstractItemView, QAbstractSpinBox, QComboBox, QLineEdit

    from yt_media_tool.gui.convert_dialog import ConvertDialog
    from yt_media_tool.gui.history_dialog import HistoryDialog
    from yt_media_tool.gui.rename_dialog import RenameDialog

    for dialog in (SettingsDialog(window.ctx.settings, window), HistoryDialog(window.ctx.db, window),
                   RenameDialog("", window), ConvertDialog(window.ctx.tools, "192", window)):
        qtbot.addWidget(dialog)
        for field in dialog.findChildren(QLineEdit) + dialog.findChildren(QComboBox) \
                + dialog.findChildren(QAbstractSpinBox) + dialog.findChildren(QAbstractItemView):
            if isinstance(field.parentWidget(), (QComboBox, QAbstractSpinBox)) or field.objectName().startswith("qt_") \
                    or type(field).__name__ in ("QHeaderView", "QComboBoxListView", "QListView"):
                continue
            name = QAccessible.queryAccessibleInterface(field).text(QAccessible.Text.Name)
            assert name.strip(), f"{type(dialog).__name__}: {type(field).__name__} {field.accessibleName()!r}"


# ---- MP4＋MP3 同時下載 ----
VIDEO_A = "https://www.youtube.com/watch?v=aaaaaaaaaaa"


def choose_all(monkeypatch, window, shown=None):
    def choose(groups, *_):
        if shown is not None:
            shown.append(groups)
        return [[e.url for e in g.entries] for g in groups]
    monkeypatch.setattr(window, "choose_playlist_entries", choose)


def finish_queue(window, qtbot):
    window.ctx.queue.resume()
    # 只是上限：時間取決於資料庫寫入次數，CI 的磁碟較慢時會明顯變長
    qtbot.waitUntil(lambda: all(t.status.is_finished for t in window.ctx.queue.tasks()), timeout=20000)


def test_both_formats_add_two_tasks_with_own_quality(window, qtbot):
    window.both_radio.setChecked(True)
    assert window.mp3_quality_combo.isVisible() and window.subtitles_check.isVisible()
    window.quality_combo.setCurrentIndex(window.quality_combo.findData("720"))
    window.mp3_quality_combo.setCurrentIndex(window.mp3_quality_combo.findData("320"))
    window.url_input.setPlainText(VIDEO_A)
    window.add_from_input()
    assert [(t.media_format, t.quality) for t in window.ctx.queue.tasks()] == [(MediaFormat.MP4, "720"),
                                                                             (MediaFormat.MP3, "320")]
    window.mp3_radio.setChecked(True)
    assert not window.mp3_quality_combo.isVisible() and not window.subtitles_check.isVisible()
    assert [window.quality_combo.itemData(i) for i in range(window.quality_combo.count())] == ["128", "192", "320"]


def test_both_formats_only_adds_missing_format(window, qtbot, monkeypatch):
    window.mp3_radio.setChecked(True)
    window.url_input.setPlainText(VIDEO_A)
    window.add_from_input()
    finish_queue(window, qtbot)
    asked = []
    monkeypatch.setattr(window, "ask_already_downloaded", lambda files, fmt: asked.append((files, fmt)) or "skip")
    window.both_radio.setChecked(True)
    window.url_input.setPlainText(VIDEO_A)
    window.add_from_input()
    assert len(asked) == 1 and asked[0][1] is None and [p.suffix for p in asked[0][0]] == [".mp3"]
    assert [t.media_format for t in window.ctx.queue.tasks()] == [MediaFormat.MP3, MediaFormat.MP4]


def test_both_formats_playlist_marks_partial_and_writes_two_lists(window, qtbot, monkeypatch, tmp_path):
    shown = []
    choose_all(monkeypatch, window, shown)
    window.mp3_radio.setChecked(True)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    finish_queue(window, qtbot)
    window.both_radio.setChecked(True)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 6, timeout=3000)  # 只補 3 個 MP4
    group = shown[-1][0]
    assert set(group.partial.values()) == {"已有 MP3"} and not group.downloaded
    finish_queue(window, qtbot)
    folder = tmp_path / "downloads" / "清單"
    listed = folder / "清單（MP4）.m3u8"
    # 清單檔由主視窗在每首完成後寫入，比任務狀態稍晚：等內容完整，不能只等檔案出現
    qtbot.waitUntil(lambda: listed.is_file() and listed.read_text(encoding="utf-8").count("#EXTINF") == 3,
                    timeout=5000)
    # 先前只下載 MP3 時建立的清單檔沿用原檔名
    assert {p.name for p in folder.glob("*.m3u8")} == {"清單.m3u8", "清單（MP4）.m3u8"}


def test_partial_entries_are_preselected_in_picker(qtbot):
    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import COL_STATUS, PlaylistGroup, PlaylistPickerDialog

    urls = [f"https://www.youtube.com/watch?v={c * 11}" for c in "abc"]
    group = PlaylistGroup("清單", [PlaylistEntry(u, "歌") for u in urls[1:]], partial={urls[1]: "已有 MP3"},
                          downloaded={urls[2]: "x.mp3"}, order=urls)
    dialog = PlaylistPickerDialog([group], 500)
    qtbot.addWidget(dialog)
    assert dialog.selected_urls() == [urls[1]]
    assert [i.text(COL_STATUS) for i in dialog._entry_items()] == ["已有 MP3", "✓ 已下載"]
    assert [i.text(0)[:2] for i in dialog._entry_items()] == ["2.", "3."]  # 只列出部分影片時仍顯示在清單中的位置


def test_default_both_formats_from_settings(window, qtbot):
    from yt_media_tool.storage.settings import BOTH_FORMATS

    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    dialog.default_format.setCurrentIndex(dialog.default_format.findData(BOTH_FORMATS))
    previous = window.ctx.settings
    window.ctx.apply_settings(dialog.result_settings())
    window._apply_settings_to_ui(previous)
    assert window.both_radio.isChecked() and len(window.selected_targets()) == 2


# ---- 優先下載 ----
def test_context_menu_moves_tasks_to_front(window, qtbot):
    window.url_input.setPlainText("\n".join(f"https://youtu.be/{c * 11}" for c in "abcd"))
    window.add_from_input()
    tasks = window.ctx.queue.tasks()
    menu = window.build_context_menu(tasks[3])
    next(a for a in menu.actions() if a.text().startswith("移到最前面")).trigger()
    assert [t.id for t in window.ctx.queue.tasks()] == [tasks[i].id for i in (3, 0, 1, 2)]
    batch = window._build_batch_menu([tasks[3], tasks[0]])
    next(a for a in batch.actions() if a.text().startswith("移到最後面（2 筆）")).trigger()
    assert [t.id for t in window.ctx.queue.tasks()] == [tasks[i].id for i in (1, 2, 3, 0)]


# ---- 檢查播放清單的新歌 ----
def playlist_info(count, title="清單", truncated=False):
    from yt_media_tool.core.downloader import PlaylistEntry, PlaylistInfo

    return PlaylistInfo(title, [PlaylistEntry(f"https://www.youtube.com/watch?v=vid{i:08d}", f"影片 {i}",
                                              f"vid{i:08d}", 185.0) for i in range(count)], truncated)


def open_checker(window, qtbot):
    from yt_media_tool.gui.saved_playlists_dialog import SavedPlaylistsDialog

    dialog = SavedPlaylistsDialog(
        window._saved_playlists, lambda url: window.ctx.downloader.extract_playlist(url, 500),
        lambda p, info: len(p.new_entries(info.entries, window.downloaded_index())), window.add_new_songs, window)
    qtbot.addWidget(dialog)
    return dialog


def test_new_songs_are_found_and_added_to_original_folder(window, qtbot, fake, monkeypatch, tmp_path):
    from yt_media_tool.gui.saved_playlists_dialog import COL_RESULT

    shown = []
    choose_all(monkeypatch, window, shown)
    window.mp3_radio.setChecked(True)
    window.quality_combo.setCurrentIndex(window.quality_combo.findData("320"))
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    assert "已記住播放清單" in window.statusBar().currentMessage()
    finish_queue(window, qtbot)
    # 之後主視窗改用別的格式與資料夾，不影響檢查新歌時使用原本的設定
    window.mp4_radio.setChecked(True)
    window.folder_edit.setText(str(tmp_path / "other"))
    window.url_input.setPlainText("還沒處理的文字")

    dialog = open_checker(window, qtbot)
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    assert dialog.table.item(0, COL_RESULT).text() == "沒有新歌" and rows(window) == 3

    fake.playlists[PLAYLIST] = playlist_info(5, "改了名稱的清單")
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: rows(window) == 5, timeout=3000)
    assert [e.title for e in shown[-1][0].entries] == ["影片 3", "影片 4"]
    new = window.ctx.queue.tasks()[3:]
    folder = tmp_path / "downloads" / "清單"
    assert {(t.media_format, t.quality, t.output_dir) for t in new} == {(MediaFormat.MP3, "320", str(folder))}
    assert window.url_input.toPlainText() == "還沒處理的文字"
    finish_queue(window, qtbot)
    qtbot.waitUntil(lambda: (folder / "清單.m3u8").read_text(encoding="utf-8").count("#EXTINF") == 5, timeout=3000)
    assert len(list(folder.glob("*.m3u8"))) == 1
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    assert dialog.table.item(0, COL_RESULT).text() == "沒有新歌"


def test_cancelled_pick_keeps_new_songs_and_unselected_are_not_repeated(window, qtbot, fake, monkeypatch):
    choose_all(monkeypatch, window)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    fake.playlists[PLAYLIST] = playlist_info(5)
    dialog = open_checker(window, qtbot)
    monkeypatch.setattr(window, "choose_playlist_entries", lambda *_: None)
    dialog.check(dialog._playlists)
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    assert rows(window) == 3 and dialog.pick_button.isEnabled() and "2 首" in dialog.pick_button.text()
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[groups[0].entries[0].url]])
    dialog.pick_button.click()
    assert rows(window) == 4 and not dialog.pick_button.isEnabled()
    dialog.check(dialog._playlists)
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    assert "沒有新歌" in dialog.status.text()  # 沒有勾選的那首不再列出


def test_check_reports_failure_and_continues(window, qtbot, fake, monkeypatch):
    from yt_media_tool.core.saved_playlists import SavedPlaylist
    from yt_media_tool.gui.saved_playlists_dialog import COL_RESULT

    for pid in ("PLgood000000", "PLbroken0000"):
        window._saved_playlists.remember(SavedPlaylist(pid, pid, [["mp3", "192"]], "D:/x", ["vid00000000"]))
    real = fake.extract_playlist

    def extract(url, limit=500):
        if "broken" in url:
            raise RuntimeError("ERROR: [youtube:tab] The playlist does not exist.")
        return real(url, limit)

    monkeypatch.setattr(fake, "extract_playlist", extract)
    monkeypatch.setattr(window, "choose_playlist_entries", lambda *_: None)
    dialog = open_checker(window, qtbot)
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    results = [dialog.table.item(r, COL_RESULT).text() for r in range(2)]
    assert results[0].startswith("讀取失敗") and results[1] == "2 首新歌"
    assert "1 個清單讀取失敗" in dialog.status.text()


def test_closing_checker_while_reading_stops_safely(window, qtbot, fake, monkeypatch):
    import threading

    from PySide6.QtCore import QTimer
    from yt_media_tool.core.saved_playlists import SavedPlaylist

    for i in range(3):
        window._saved_playlists.remember(SavedPlaylist(f"PLlist00000{i}", "x", [["mp3", "192"]], "D:/x"))
    gate, calls = threading.Event(), []

    def extract(url, limit=500):
        calls.append(url)
        gate.wait(5)
        return playlist_info(2)

    monkeypatch.setattr(fake, "extract_playlist", extract)
    monkeypatch.setattr(window, "choose_playlist_entries", lambda *_: pytest.fail("已關閉，不應開啟選歌視窗"))

    def start_and_close():
        dialog = next(iter(window._playlist_checkers))
        dialog.check_all_button.click()
        QTimer.singleShot(100, dialog.reject)

    QTimer.singleShot(0, start_and_close)
    window.open_saved_playlists()
    assert len(window._playlist_checkers) == 1  # 還在讀取：先不釋放
    gate.set()
    qtbot.waitUntil(lambda: not window._playlist_checkers, timeout=3000)
    assert len(calls) == 1  # 其餘清單不再讀取


def test_single_song_and_mix_are_not_remembered(window, qtbot, monkeypatch):
    monkeypatch.setattr(window, "choose_playlist_entries", lambda groups, *_: [[groups[0].entries[0].url]])
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000000&list=PLabcdefghij123456")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=3000)
    choose_all(monkeypatch, window)
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000001&list=RDvid00000001")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 4, timeout=3000)
    assert window._saved_playlists.load() == []


def test_deleted_playlist_folder_is_forgotten_on_start(window, qtbot, monkeypatch, tmp_path):
    import shutil

    choose_all(monkeypatch, window)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    assert window.ctx.forget_deleted_playlists() == 0  # 還沒開始下載，資料夾尚未建立
    finish_queue(window, qtbot)
    assert window.ctx.forget_deleted_playlists() == 0
    shutil.rmtree(tmp_path / "downloads" / "清單")
    window.ctx.forget_deleted_files()
    assert window.ctx.forget_deleted_playlists() == 1


def test_mcp_auto_download_uses_both_default_formats(window, qtbot, fake, monkeypatch):
    from yt_media_tool.core.downloader import ChannelInfo
    from yt_media_tool.storage.settings import BOTH_FORMATS
    from yt_media_tool import mcp_server

    channel = "UC" + "a" * 22
    fake.channels[VIDEO_A] = ChannelInfo(channel, "頻道")
    window.ctx.settings.mcp_enabled = True
    window.ctx.settings.mcp_auto_channels = [{"id": channel, "name": "頻道"}]
    window.ctx.settings.default_format = BOTH_FORMATS
    mcp_server.write_inbox([VIDEO_A], None, None, "Claude")
    window.check_mcp_inbox()
    qtbot.waitUntil(lambda: rows(window) == 2, timeout=3000)
    assert "已自動加入 1 部影片" in window.statusBar().currentMessage()


# ---- 只記住清單、清單檔重寫 ----
def accept_picker(monkeypatch, texts, uncheck_all=False):
    """不替換選歌流程，實際操作選歌視窗；記錄按下時的按鈕文字與說明。"""
    from PySide6.QtWidgets import QLabel

    from yt_media_tool.gui.playlist_dialog import PlaylistPickerDialog

    def fake_exec(dialog):
        if uncheck_all:
            dialog._set_visible_checked(False)
        texts.append((dialog.ok_button.text(), dialog.ok_button.isEnabled(), dialog.findChild(QLabel).text()))
        dialog.ok_button.click()
        return dialog.result()

    monkeypatch.setattr(PlaylistPickerDialog, "exec", fake_exec)


def test_fully_downloaded_playlist_can_be_remembered_without_download(window, qtbot, fake, monkeypatch, tmp_path):
    for i in range(3):
        _history(window, f"https://www.youtube.com/watch?v=vid{i:08d}", MediaFormat.MP3, tmp_path / "舊" / f"{i}.mp3")
    texts = []
    accept_picker(monkeypatch, texts)
    window.mp3_radio.setChecked(True)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: bool(window._saved_playlists.load()), timeout=3000)
    text, enabled, hint = texts[0]
    assert text == "只記住清單" and enabled and "不必重新下載" in hint
    assert rows(window) == 0 and window.url_input.toPlainText() == ""
    assert "已記住播放清單" in window.statusBar().currentMessage()
    saved = window._saved_playlists.load()[0]
    folder = tmp_path / "downloads" / "清單"
    assert saved.folder == str(folder) and [f for f, _ in saved.targets] == [MediaFormat.MP3]
    assert window.ctx.forget_deleted_playlists() == 0  # 還沒下載過任何歌，下次開啟時也不會被當成已刪除
    fake.playlists[PLAYLIST] = playlist_info(4)
    choose_all(monkeypatch, window)
    dialog = open_checker(window, qtbot)
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: rows(window) == 1, timeout=3000)
    assert window.ctx.queue.tasks()[0].output_dir == str(folder)


def test_remember_only_is_not_offered_for_mix(window, qtbot, monkeypatch):
    texts = []
    accept_picker(monkeypatch, texts, uncheck_all=True)
    window.url_input.setPlainText("https://www.youtube.com/watch?v=vid00000001&list=RDvid00000001")
    window.add_from_input()
    qtbot.waitUntil(lambda: bool(texts), timeout=3000)
    assert texts[0][:2] == ("加入 0 部", False) and window._saved_playlists.load() == []


def test_second_playlist_left_unselected_is_not_remembered(window, qtbot, monkeypatch):
    """一次貼兩個清單、只勾選其中一個：另一個沒有下載過，是使用者不要的，不記住。"""
    monkeypatch.setattr(window, "choose_playlist_entries",
                        lambda groups, *_: [[e.url for e in groups[0].entries], []])
    window.url_input.setPlainText(f"{PLAYLIST} https://www.youtube.com/playlist?list=PLother0000000000")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    assert [p.playlist_id for p in window._saved_playlists.load()] == ["PLabcdefghij123456"]


def test_skipping_all_new_songs_does_not_list_them_again(window, qtbot, fake, monkeypatch):
    from yt_media_tool.core.saved_playlists import SavedPlaylist

    window._saved_playlists.remember(SavedPlaylist("PLabcdefghij123456", "清單", [["mp3", "192"]],
                                                   window.folder_edit.text(), ["vid00000000"]))
    texts = []
    accept_picker(monkeypatch, texts, uncheck_all=True)
    dialog = open_checker(window, qtbot)
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: bool(texts) and not dialog.is_checking(), timeout=3000)
    assert texts[0][:2] == ("全部略過", True) and rows(window) == 0
    assert dialog.status.text() == "沒有加入新的下載。"
    dialog.check_all_button.click()
    qtbot.waitUntil(lambda: not dialog.is_checking(), timeout=3000)
    assert "沒有新歌" in dialog.status.text() and len(texts) == 1


def test_locked_playlist_file_is_rewritten_later(window, qtbot, monkeypatch, tmp_path):
    from yt_media_tool.core import playlist_files

    real, locked = playlist_files.os.replace, [True]

    def replace(src, dst):
        if locked and str(dst).endswith(".m3u8"):
            raise PermissionError(13, "檔案使用中")
        return real(src, dst)

    monkeypatch.setattr(playlist_files.os, "replace", replace)
    window._playlist_retry_timer.setInterval(50)
    choose_all(monkeypatch, window)
    window.url_input.setPlainText(PLAYLIST)
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) == 3, timeout=3000)
    finish_queue(window, qtbot)
    qtbot.waitUntil(lambda: window._playlist_retries >= 2, timeout=3000)
    m3u = tmp_path / "downloads" / "清單" / "清單.m3u8"
    assert not m3u.exists()
    locked.clear()
    qtbot.waitUntil(lambda: m3u.is_file() and m3u.read_text(encoding="utf-8").count("#EXTINF") == 3, timeout=3000)
    qtbot.waitUntil(lambda: not window._playlist_retry_timer.isActive(), timeout=1000)


def test_folder_is_not_opened_between_two_tasks(window, qtbot, monkeypatch):
    """完成一首、下一首剛要開始時，不可當成全部完成而提早開啟資料夾。"""
    from yt_media_tool.gui import main_window

    opened = []
    monkeypatch.setattr(main_window.system_open, "open_folder", lambda folder: opened.append(folder) or True)
    window.ctx.settings.open_folder_on_complete = True
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa https://youtu.be/bbbbbbbbbbb")
    window.add_from_input()
    queue = window.ctx.queue
    finished = queue.tasks()[0]
    finished.status, finished.output_path = TaskStatus.COMPLETED, "x.mp4"
    # 重現最不巧的時間點：先看到「沒有進行中」，接著下一首開始，再看到「沒有等待中」
    monkeypatch.setattr(queue, "has_active_tasks", lambda: False)
    monkeypatch.setattr(queue, "pending_count", lambda: 0)
    queue._paused = False
    window._on_task_finished(finished)
    queue._paused = True
    assert opened == []


# ---- 版面 ----
def _add_mixed_tasks(window):
    """加入各種狀態的任務（不實際下載）。"""
    states = (TaskStatus.COMPLETED, TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.FAILED,
              TaskStatus.CANCELLED, TaskStatus.WAITING)
    queue = window.ctx.queue
    tasks = queue.add_tasks([TaskSpec(f"https://www.youtube.com/watch?v=mix{i:08d}", MediaFormat.MP4, "1080",
                                      window.folder_edit.text(), title=f"影片名稱 {i}") for i in range(len(states))])
    for task, status in zip(tasks, states, strict=True):
        stored = queue._tasks[task.id]
        stored.status, stored.progress = status, 100 if status is TaskStatus.COMPLETED else 0
    window.table.queue_model.set_tasks(queue.tasks())
    window._update_queue_controls()
    return queue.tasks()


@pytest.mark.parametrize("size", [None, (910, 512), (1180, 760)])
def test_layout_does_not_overlap_and_shows_actions(window, qtbot, size):
    """縮到最小或在小筆電上：元件不可重疊、至少看得到兩筆任務，操作按鈕不必水平捲動就看得到。"""
    from PySide6.QtWidgets import QApplication

    from yt_media_tool.gui.queue_table import COL_ACTIONS

    tasks = _add_mixed_tasks(window)
    window.overall_label.setText("共 6 筆：進行中 1、等待 2、完成 1、失敗 1、取消 1（已暫停）")
    window.resize(*size) if size else window.resize(window.minimumSizeHint())
    qtbot.wait(50)
    window.resize(*size) if size else window.resize(window.minimumSizeHint())
    QApplication.processEvents()

    def area(widget):
        return widget.rect().translated(widget.mapTo(window, widget.rect().topLeft()))

    boxes = [window.url_input, window.clip_check, window.quality_combo, window.folder_edit, window.table,
             window.details, window.pause_button]
    for upper, lower in pairwise(boxes):
        assert area(upper).bottom() < area(lower).top(), (upper, lower)
    assert window.overall_label.height() < 60  # 不可換行成直的一長條
    table = window.table
    assert table.viewport().height() >= 2 * table.rowHeight(0)
    assert table.visualRect(table.queue_model.index(0, COL_ACTIONS)).right() <= table.viewport().width()
    assert len(tasks) == 6


def test_narrow_table_hides_minor_columns_and_restores_widths(window, qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from yt_media_tool.gui.queue_table import COL_ETA, COL_ID, COL_QUALITY, COL_SPEED, COL_TITLE

    tasks = _add_mixed_tasks(window)
    table = window.table
    window.resize(1300, 760)
    qtbot.wait(20)
    table.setColumnWidth(COL_QUALITY, 200)  # 使用者調整過的欄寬
    window.resize(window.minimumSizeHint())
    qtbot.wait(20)
    assert all(table.isColumnHidden(c) for c in (COL_ETA, COL_ID, COL_SPEED)) and table.columnWidth(COL_QUALITY) < 200
    # 隱藏第一欄後，點選、鍵盤移動與多選仍正常
    position = table.visualRect(table.queue_model.index(0, COL_TITLE)).center()
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=position)
    assert table.selected_task_ids() == [tasks[0].id]
    QTest.keyClick(table, Qt.Key.Key_Down)
    assert table.selected_task_ids() == [tasks[1].id] and table.current_task().id == tasks[1].id
    window.resize(1300, 760)
    qtbot.wait(20)
    assert not any(table.isColumnHidden(c) for c in (COL_ETA, COL_ID, COL_SPEED))
    assert table.columnWidth(COL_QUALITY) == 200


def test_row_buttons_and_progress_match_status(window, qtbot, monkeypatch):
    from yt_media_tool.gui.queue_table import (
        ACTION_CANCEL, ACTION_LABELS, ACTION_OPEN, ACTION_PLAY, ACTION_RETRY, actions_for, progress_text,
    )

    tasks = _add_mixed_tasks(window)
    assert [actions_for(t) for t in tasks] == [[ACTION_PLAY, ACTION_OPEN], [ACTION_CANCEL], [ACTION_CANCEL],
                                               [ACTION_RETRY], [ACTION_RETRY], [ACTION_CANCEL]]
    assert [progress_text(t) for t in tasks] == ["100%", "0.0%", "", "", "", ""]
    assert "開啟檔案位置" in [a.text() for a in window.build_context_menu(tasks[2]).actions()]  # 右鍵仍可開啟資料夾
    played = []
    monkeypatch.setattr(window, "play", lambda task: played.append(task.id))
    window._on_row_action(tasks[0].id, ACTION_PLAY)
    assert played == [tasks[0].id] and ACTION_LABELS[ACTION_PLAY] == "播放"


def test_button_in_last_visible_row_works_in_small_window(window, qtbot):
    """按下滑鼠會先選取該列：版面不可因此移動，否則放開時按不到按鈕。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from yt_media_tool.gui.queue_table import COL_ACTIONS

    _add_mixed_tasks(window)
    window.resize(910, 512)
    qtbot.wait(50)
    table = window.table
    table.scrollToBottom()
    row = table.queue_model.rowCount() - 1
    cell = table.visualRect(table.queue_model.index(row, COL_ACTIONS))
    point = cell.topLeft() + type(cell.topLeft())(14, cell.height() // 2)
    clicked = []
    table.actionTriggered.connect(lambda task_id, action: clicked.append(action))
    QTest.mousePress(table.viewport(), Qt.MouseButton.LeftButton, pos=point)
    qtbot.wait(50)  # 讓版面有時間重新排列
    QTest.mouseRelease(table.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert clicked == ["cancel"]


def test_empty_queue_hides_details_and_counts(window, qtbot):
    assert not window.details.isVisible() and not window.overall_label.text().startswith("共")
    window.url_input.setPlainText("https://youtu.be/aaaaaaaaaaa")
    window.add_from_input()
    qtbot.waitUntil(lambda: window.details.isVisible(), timeout=1000)
    window.table.selectAll()
    window.remove_selected()
    qtbot.waitUntil(lambda: not window.details.isVisible(), timeout=1000)


def test_settings_are_grouped_in_tabs(window, qtbot):
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == \
        ["下載", "一般", "YouTube 登入資訊", "AI 助理（MCP）"]
    where = {name: next(i for i in range(4) if dialog.tabs.widget(i).isAncestorOf(getattr(dialog, name)))
             for name in ("download_dir", "clean_titles", "notify", "check_updates", "ffmpeg_dir", "cookies_source",
                          "mcp_enabled", "auto_channels")}
    assert where == {"download_dir": 0, "clean_titles": 0, "notify": 1, "check_updates": 1, "ffmpeg_dir": 1,
                     "cookies_source": 2, "mcp_enabled": 3, "auto_channels": 3}
    assert dialog.claude_code_command.cursorPosition() == 0


# ---- 歷史紀錄：多選 ----
@pytest.fixture
def history(window, qtbot, tmp_path):
    """三筆已完成的紀錄（舊 → 新：歌1、歌2、歌3），其中歌2 的檔案還在。"""
    from yt_media_tool.gui.history_dialog import HistoryDialog

    for n in (1, 2, 3):
        file = tmp_path / f"歌{n}.mp3"
        window.ctx.db.add_history(_history_task(tmp_path, n, TaskStatus.COMPLETED, f"歌{n}", str(file)))
    (tmp_path / "歌2.mp3").write_bytes(b"x")
    dialog = HistoryDialog(window.ctx.db, window, on_redownload=window.redownload)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def _history_titles(window):
    return [row["title"] for row in window.ctx.db.list_history()]


def test_history_redownloads_selected_and_offers_to_skip_existing(window, history, monkeypatch):
    asked = []
    monkeypatch.setattr(window, "ask_already_downloaded", lambda files, fmt: asked.append(files) or "skip")
    history.table.selectAll()
    assert history.redownload_button.text() == "重新下載（3 筆）" and not history.play_button.isEnabled()
    history.redownload_button.click()
    assert [[p.name for p in files] for files in asked] == [["歌2.mp3"]]
    assert [t.title for t in window.ctx.queue.tasks()] == ["歌1", "歌3"]  # 依當初下載的順序
    assert "已加入 2 筆" in history.result_label.text() and "略過 1 筆" in history.result_label.text()

    monkeypatch.setattr(window, "ask_already_downloaded", lambda *a: None)  # 按「取消」：什麼都不加入
    history.redownload(history.selected_rows())
    assert rows(window) == 2


def test_history_actions_ignore_rows_hidden_by_search(window, history, monkeypatch):
    """搜尋後按 Ctrl+A 也會選到看不見的列：刪除與重新下載都不可影響它們。"""
    history.search.setText("歌2")
    history.table.selectAll()
    assert history.selected_rows() == [1] and history.delete_button.text() == "刪除所選紀錄"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    history.delete_button.click()
    assert _history_titles(window) == ["歌3", "歌2", "歌1"]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    history.delete_button.click()
    assert _history_titles(window) == ["歌3", "歌1"]


def test_history_delete_key_keeps_files(window, history, qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    history.activateWindow()
    qtbot.waitUntil(history.isActiveWindow, timeout=2000)
    history.table.setFocus()
    history.table.selectRow(1)
    QTest.keyClick(history.table, Qt.Key.Key_Delete)
    qtbot.waitUntil(lambda: _history_titles(window) == ["歌3", "歌1"], timeout=2000)
    assert (tmp_path / "歌2.mp3").is_file()
    assert not history.delete_button.isEnabled()  # 刪除後沒有選取任何一筆


def test_enter_in_history_search_does_not_press_a_button(window, history, qtbot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("按 Enter 不應觸發按鈕"))
    history.table.selectRow(0)
    QTest.keyClick(history.search, Qt.Key.Key_Return)
    assert history.isVisible() and rows(window) == 0


# ---- M4A 原始音質 ----
def test_m4a_can_be_selected_and_queued(window):
    window.m4a_radio.setChecked(True)
    assert window.selected_targets() == [(MediaFormat.M4A, "original")]
    assert not window.quality_combo.isEnabled() and window.subtitles_check.isHidden()
    window.url_input.setPlainText(VIDEO_A)
    window.add_from_input()
    task = window.ctx.queue.tasks()[0]
    assert (task.media_format, task.quality) == (MediaFormat.M4A, "original")
    window.mp3_radio.setChecked(True)
    assert window.quality_combo.isEnabled() and window.quality_combo.count() == 3


def test_m4a_as_default_format(window, qtbot):
    from yt_media_tool.gui.settings_dialog import SettingsDialog

    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    dialog.default_format.setCurrentIndex(dialog.default_format.findData("m4a"))
    assert dialog.default_format.currentText().startswith("M4A")
    window.ctx.settings.default_format = "m4a"
    assert window.ctx.settings.validated().default_format == "m4a"
    window._apply_settings_to_ui()
    assert window.m4a_radio.isChecked()


@pytest.mark.parametrize("actual,shown", [
    ("", "原始音質"),
    ("M4A 原始音質（約 129 kbps，未重新壓縮）", "原始音質（129 kbps）"),
    ("M4A 192 kbps（影片沒有 M4A 音訊，已由 OPUS，約 130 kbps 轉換）", "已轉換 ⚠"),
])
def test_m4a_quality_text(actual, shown):
    from yt_media_tool.core.task_models import DownloadTask
    from yt_media_tool.gui.queue_table import quality_text

    assert quality_text(DownloadTask("u", "m4a", "original", "x", actual_quality=actual)) == shown


def test_history_redownload_only_accepts_youtube(window, qtbot, tmp_path):
    """紀錄被竄改時，重新下載不可接受其他網址。"""
    from yt_media_tool.gui.history_dialog import HistoryDialog

    for n, url in enumerate(("file:///C:/x", "http://127.0.0.1/", "--exec calc", "ytsearch:x", VIDEO_A), 1):
        record = _history_task(tmp_path, n, TaskStatus.COMPLETED, f"歌{n}")
        record.url = url
        window.ctx.db.add_history(record)
    dialog = HistoryDialog(window.ctx.db, window, on_redownload=window.redownload)
    qtbot.addWidget(dialog)
    dialog.redownload([1, 2, 3, 4])  # 列表是新 → 舊：第 0 列是正常的紀錄
    assert rows(window) == 0 and "無法重新下載" in dialog.result_label.text()
    dialog.redownload([0, 1, 2])
    assert [t.url for t in window.ctx.queue.tasks()] == [VIDEO_A]


# ---- 播放清單中無法下載的影片 ----
def _group_with_private(downloaded=()):
    from yt_media_tool.core.downloader import PlaylistEntry
    from yt_media_tool.gui.playlist_dialog import PlaylistGroup

    titles = {"a": "歌A", "b": "[Private video]", "c": "[Deleted video]", "d": "歌D"}
    entries = [PlaylistEntry(f"https://www.youtube.com/watch?v={k * 11}", t, k * 11) for k, t in titles.items()]
    return PlaylistGroup("清單", entries, playlist_id="PLabcdefgh",
                         downloaded={e.url: "D:/x.mp3" for e in entries if e.video_id[0] in downloaded})


def test_private_and_deleted_videos_are_never_selected(qtbot):
    from PySide6.QtCore import Qt
    from yt_media_tool.gui.playlist_dialog import COL_NAME, COL_STATUS, COL_TITLE, PlaylistPickerDialog

    dialog = PlaylistPickerDialog([_group_with_private()], 500)
    qtbot.addWidget(dialog)
    songs = [f"https://www.youtube.com/watch?v={k * 11}" for k in "ad"]
    assert dialog.selected_urls() == songs and dialog.count_label.text() == "已選 2 / 2 部"
    top = dialog.tree.topLevelItem(0)
    private = top.child(1)
    assert private.text(COL_STATUS) == "無法觀看" and private.isDisabled()
    dialog._set_visible_checked(False)
    assert dialog.selected_urls() == []
    dialog._set_visible_checked(True)
    assert dialog.selected_urls() == songs
    top.setCheckState(COL_TITLE, Qt.CheckState.Unchecked)
    top.setCheckState(COL_TITLE, Qt.CheckState.Checked)  # 直接勾選整個清單
    assert dialog.selected_urls() == songs and dialog.selected_by_group() == [songs]
    dialog._edit_name(private, COL_NAME)
    assert dialog.tree.state() != dialog.tree.State.EditingState
    assert dialog.ok_button.text() == "加入 2 部"


def test_playlist_counts_as_downloaded_despite_private_videos(qtbot):
    """清單中有私人影片時，其餘都下載過也要能提示「只記住清單」。"""
    from PySide6.QtWidgets import QLabel
    from yt_media_tool.gui.playlist_dialog import PlaylistPickerDialog

    assert _group_with_private("ad").all_downloaded()
    assert not _group_with_private("a").all_downloaded() and not _group_with_private().all_downloaded()
    assert _group_with_private("abd").unavailable() == {"https://www.youtube.com/watch?v=" + "c" * 11}  # 有檔案的不算
    dialog = PlaylistPickerDialog([_group_with_private("ad")], 500)
    qtbot.addWidget(dialog)
    hint = "\n".join(label.text() for label in dialog.findChildren(QLabel))
    assert "其中 2 部是私人或已刪除的影片" in hint and "請按「只記住清單」" in hint


def test_clearing_history_warns_about_reminders(window, history, dialogs):
    history._clear()
    assert "清除後無法復原" in dialogs.text() and "不會再提醒「已經下載過」" in dialogs.text()
    assert history.result_label.text() == "已清除全部紀錄" and _history_titles(window) == []


def test_remove_channel_needs_a_selection(window, qtbot):
    from PySide6.QtWidgets import QPushButton
    from yt_media_tool.gui.settings_dialog import SettingsDialog

    window.ctx.settings.mcp_auto_channels = [{"id": "UC" + "a" * 22, "name": "我的頻道"}]
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    button = next(b for b in dialog.findChildren(QPushButton) if b.text() == "移除")
    assert not button.isEnabled()
    dialog.auto_channels.item(0).setSelected(True)
    assert button.isEnabled()
    button.click()
    assert dialog.auto_channels.count() == 0 and not button.isEnabled()


# ---- MP4＋M4A 同時下載 ----
def test_mp4_with_m4a(window, qtbot, tmp_path):
    window.both_radio.setChecked(True)
    assert window.mp3_quality_combo.isVisible() and window.mp3_quality_combo.findData("original") == -1
    window.both_m4a_radio.setChecked(True)
    assert window.mp3_quality_combo.isHidden() and window.subtitles_check.isVisible()  # 只需要選影片的解析度
    assert window.selected_targets() == [(MediaFormat.MP4, "1080"), (MediaFormat.M4A, "original")]
    window.url_input.setPlainText(VIDEO_A)
    window.add_from_input()
    assert [(t.media_format, t.quality) for t in window.ctx.queue.tasks()] == [
        (MediaFormat.MP4, "1080"), (MediaFormat.M4A, "original")]


def test_mp4_with_m4a_as_default(window, qtbot):
    from yt_media_tool.gui.settings_dialog import SettingsDialog
    from yt_media_tool.storage.settings import BOTH_WITH_M4A

    window.both_radio.setChecked(True)  # 原本已選 MP4＋MP3：改設定後也要更新
    previous = dataclasses.replace(window.ctx.settings)
    window.ctx.settings = dataclasses.replace(previous, default_format=BOTH_WITH_M4A).validated()
    assert window.ctx.settings.default_format == BOTH_WITH_M4A
    assert window.ctx.settings.default_formats() == [MediaFormat.MP4, MediaFormat.M4A]
    window._apply_settings_to_ui(previous)
    assert window.selected_targets()[1] == (MediaFormat.M4A, "original") and window.both_m4a_radio.isChecked()
    dialog = SettingsDialog(window.ctx.settings, window)
    qtbot.addWidget(dialog)
    assert dialog.default_format.currentText().startswith("MP4＋M4A")


def test_mp4_with_m4a_playlist_files_and_missing_formats(window, qtbot, tmp_path, monkeypatch):
    """播放清單：兩種格式各有清單檔；已有 MP4 的只補下載 M4A。"""
    window.both_m4a_radio.setChecked(True)
    window.ctx.settings.playlist_subfolder = False
    folder = Path(window.folder_edit.text())
    _history(window, "https://www.youtube.com/watch?v=vid00000001", MediaFormat.MP4, folder / "影片 1.mp4")
    shown = []

    def choose_two(groups, *_):
        shown.append(groups)
        return [[e.url for e in groups[0].entries[:2]]]

    monkeypatch.setattr(window, "choose_playlist_entries", choose_two)
    window.url_input.setPlainText("https://www.youtube.com/playlist?list=PLabcdefgh")
    window.add_from_input()
    qtbot.waitUntil(lambda: rows(window) > 0, timeout=5000)
    assert shown[0][0].partial == {"https://www.youtube.com/watch?v=vid00000001": "已有 MP4"}
    first = [t.media_format for t in window.ctx.queue.tasks() if t.url.endswith("vid00000001")]
    assert first == [MediaFormat.M4A]
    finish_queue(window, qtbot)

    def songs(mark):  # 清單檔在每首完成後更新，比任務狀態稍晚：等內容完整，不能只等檔案出現
        return [line for p in folder.glob(f"*（{mark}）.m3u8") for line in p.read_text(encoding="utf-8").splitlines()
                if not line.startswith("#")]
    qtbot.waitUntil(lambda: len(songs("MP4")) == 2 and len(songs("M4A")) == 2, timeout=20000)
    assert songs("MP4") == ["video-1.mp4", "影片 1.mp4"]  # 依清單順序，包含之前已下載的那一首
    assert songs("M4A") == ["video-2.m4a", "video-3.m4a"]


def test_format_row_fits_small_laptop_screens(window, qtbot):
    """1366×768 螢幕放大 150% 時只有約 911 寬：格式選項最多的時候也要放得下，且選單文字不可被截斷。

    Windows 的 offscreen 沒有載入任何字型，量到的寬度沒有意義：CI 另外以真正的 Windows 字型執行
    （windows-ci.yml「以 Windows 字型檢查版面」），那一步不可略過。"""
    if not window.fontInfo().family():
        assert os.environ.get("QT_QPA_PLATFORM") == "offscreen", "應該要有字型"
        pytest.skip("這個環境沒有字型，由 CI 的「以 Windows 字型檢查版面」檢查")
    window.both_radio.setChecked(True)
    qtbot.waitUntil(window.mp3_quality_combo.isVisible, timeout=2000)
    width = window.centralWidget().minimumSizeHint().width()
    print(f"\n::notice title=主視窗最小寬度::{width}（上限 890，字型 {window.fontInfo().family()}）")
    assert width <= 890
    for combo in (window.quality_combo, window.mp3_quality_combo):
        longest = max(combo.fontMetrics().horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))
        assert combo.width() >= longest + 36, combo.accessibleName()  # 36：左右留白與下拉箭頭
