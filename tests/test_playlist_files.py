"""播放清單檔（.m3u8）的產生與更新。"""

import os
from pathlib import Path

import pytest

from yt_media_tool.core.playlist_files import PlaylistFileStore
from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus
from yt_media_tool.storage.database import Database

URLS = [f"https://www.youtube.com/watch?v=song{i:07d}" for i in range(3)]


def done(folder: Path, i: int, name: str, fmt=MediaFormat.MP3) -> DownloadTask:
    out = folder / name
    out.write_bytes(b"x")
    return DownloadTask(url=URLS[i], media_format=fmt, quality="192" if fmt is MediaFormat.MP3 else "1080",
                        output_dir=str(folder), status=TaskStatus.COMPLETED, output_path=str(out))


@pytest.fixture
def music(tmp_path):
    folder = tmp_path / "音樂"  # db fixture 的資料庫檔也在 tmp_path，另用子資料夾
    folder.mkdir()
    return folder


def read(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_m3u_follows_playlist_order_and_updates(db, music):
    store = PlaylistFileStore(db)
    assert store.add_batch(str(music), "我的最愛", "mp3", URLS)
    # 第 3 首先下載完成
    [m3u] = store.on_task_completed(done(music, 2, "稻香.mp3"))
    assert m3u == music / "我的最愛.m3u8"
    assert read(m3u) == ["#EXTM3U", "#EXTINF:-1,稻香", "稻香.mp3"]
    store.on_task_completed(done(music, 0, "晴天.mp3"))
    assert read(m3u) == ["#EXTM3U", "#EXTINF:-1,晴天", "晴天.mp3", "#EXTINF:-1,稻香", "稻香.mp3"]  # 依清單順序
    assert sorted(p.name for p in music.iterdir()) == ["我的最愛.m3u8", "晴天.mp3", "稻香.mp3"]  # 沒有暫存檔


def test_survives_restart_and_skips_deleted_files(db, music):
    PlaylistFileStore(db).add_batch(str(music), "清單", "mp3", URLS)
    store = PlaylistFileStore(db)  # 模擬重新開啟程式
    store.on_task_completed(done(music, 0, "一.mp3"))
    (music / "一.mp3").unlink()
    [m3u] = store.on_task_completed(done(music, 1, "二.mp3"))
    assert read(m3u) == ["#EXTM3U", "#EXTINF:-1,二", "二.mp3"]


def test_does_not_overwrite_user_file(db, music):
    (music / "清單.m3u8").write_text("使用者自己的清單", encoding="utf-8")
    store = PlaylistFileStore(db)
    store.add_batch(str(music), "清單", "mp3", URLS)
    [m3u] = store.on_task_completed(done(music, 0, "一.mp3"))
    assert m3u.name == "清單 (1).m3u8"
    assert (music / "清單.m3u8").read_text(encoding="utf-8") == "使用者自己的清單"
    [again] = store.on_task_completed(done(music, 1, "二.mp3"))
    assert again == m3u  # 之後更新同一個（本程式建立的）檔案


def test_ignores_single_song_other_format_and_other_folder(db, music):
    store = PlaylistFileStore(db)
    assert not store.add_batch(str(music), "只有一首", "mp3", URLS[:1])
    store.add_batch(str(music), "清單", "mp3", URLS)
    assert store.on_task_completed(done(music, 0, "影片.mp4", MediaFormat.MP4)) == []
    other = music / "其他"
    other.mkdir()
    assert store.on_task_completed(done(other, 0, "一.mp3")) == []
    assert not list(music.glob("*.m3u8"))


def test_same_playlist_again_reuses_m3u_and_keeps_known_songs(db, music):
    store = PlaylistFileStore(db)
    store.add_batch(str(music), "我的最愛", "mp3", URLS[:2])
    store.on_task_completed(done(music, 0, "晴天.mp3"))
    store.on_task_completed(done(music, 1, "稻香.mp3"))
    # 清單新增了第 3 首；再次加入時只下載新歌，已下載的兩首以 known_files 帶入
    assert store.add_batch(str(music), "我的最愛", "mp3", URLS, known_files={URLS[0]: "晴天.mp3", URLS[1]: "稻香.mp3"})
    [m3u] = store.on_task_completed(done(music, 2, "七里香.mp3"))
    assert m3u == music / "我的最愛.m3u8"  # 沿用同一個清單檔，不產生「我的最愛 (1).m3u8」
    assert [line for line in read(m3u) if not line.startswith("#")] == ["晴天.mp3", "稻香.mp3", "七里香.mp3"]
    assert len(db.get_setting("playlist_files.batches")) == 1


def test_known_files_for_new_batch(db, music):
    (music / "晴天.mp3").write_bytes(b"x")
    store = PlaylistFileStore(db)
    store.add_batch(str(music), "清單", "mp3", URLS[:2], known_files={URLS[0]: "晴天.mp3"})
    [m3u] = store.on_task_completed(done(music, 1, "稻香.mp3"))
    assert [line for line in read(m3u) if not line.startswith("#")] == ["晴天.mp3", "稻香.mp3"]


def test_names_starting_with_hash_are_not_comments(tmp_path):
    """「#」開頭的行是註解，播放器會略過那首歌：加上「./」。改名時也要認得舊版沒有加「./」的清單檔。"""
    from yt_media_tool.core import batch_rename

    store = PlaylistFileStore(Database(tmp_path / "db.sqlite3"))
    urls = ["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"]
    store.add_batch(str(tmp_path), "歌單", "mp3", urls)
    for url, name in zip(urls, ("#1 開場.mp3", "第二首.mp3"), strict=True):
        (tmp_path / name).write_bytes(b"x")
        store.on_task_completed(DownloadTask(url=url, media_format=MediaFormat.MP3, quality="192",
                                             output_dir=str(tmp_path), status=TaskStatus.COMPLETED,
                                             output_path=str(tmp_path / name)))
    playlist = tmp_path / "歌單.m3u8"
    lines = playlist.read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if not line.startswith("#")] == ["./#1 開場.mp3", "第二首.mp3"]
    for old_line in ("./#1 開場.mp3", "#1 開場.mp3"):
        playlist.write_text(f"#EXTM3U\n#EXTINF:-1,#1 開場\n{old_line}\n", encoding="utf-8")
        batch_rename._update_playlists(tmp_path, {"#1 開場.mp3": "#1 樂團 - 開場.mp3"})
        assert playlist.read_text(encoding="utf-8").splitlines()[1:] == ["#EXTINF:-1,#1 樂團 - 開場",
                                                                        "./#1 樂團 - 開場.mp3"]


def _lock(monkeypatch, locked):
    """模擬清單檔被播放器或防毒軟體鎖住：Windows 會拒絕取代檔案。"""
    import os as real_os

    from yt_media_tool.core import playlist_files

    replace = real_os.replace

    def fake_replace(src, dst):
        if locked and str(dst).endswith(".m3u8"):
            raise PermissionError(13, "檔案使用中", str(dst))
        return replace(src, dst)

    monkeypatch.setattr(playlist_files.os, "replace", fake_replace)


def _songs(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]


def test_song_is_not_lost_when_playlist_file_is_locked(tmp_path, monkeypatch):
    """寫入的瞬間檔案被鎖住：這首歌不可從清單檔消失，之後重寫要補齊（包括剛好是最後一首的情況）。"""
    locked: list[bool] = []
    _lock(monkeypatch, locked)
    store = PlaylistFileStore(Database(tmp_path / "db.sqlite3"))
    store.add_batch(str(tmp_path), "歌單", "mp3", URLS)
    m3u = tmp_path / "歌單.m3u8"
    store.on_task_completed(done(tmp_path, 0, "a.mp3"))
    locked.append(True)
    assert store.on_task_completed(done(tmp_path, 1, "b.mp3")) == [] and store.has_unwritten()
    assert not store.retry_unwritten() and store.has_unwritten()  # 還鎖著
    assert _songs(m3u) == ["a.mp3"] and not list(tmp_path.glob(".ytmt_m3u_*"))
    locked.clear()
    store.on_task_completed(done(tmp_path, 2, "c.mp3"))
    assert _songs(m3u) == ["a.mp3", "b.mp3", "c.mp3"] and not store.has_unwritten()


def test_locked_on_last_song_is_retried(tmp_path, monkeypatch):
    locked: list[bool] = []
    _lock(monkeypatch, locked)
    db = Database(tmp_path / "db.sqlite3")
    store = PlaylistFileStore(db)
    store.add_batch(str(tmp_path), "歌單", "mp3", URLS[:2])
    store.on_task_completed(done(tmp_path, 0, "a.mp3"))
    locked.append(True)
    store.on_task_completed(done(tmp_path, 1, "b.mp3"))
    locked.clear()
    assert PlaylistFileStore(db).retry_unwritten()  # 重新開啟程式後也能補寫
    assert _songs(tmp_path / "歌單.m3u8") == ["a.mp3", "b.mp3"]


def test_failed_first_write_does_not_claim_the_name(tmp_path, monkeypatch):
    """第一次就寫入失敗時不可佔用檔名：之後使用者自己建立的同名檔案不可被覆蓋。"""
    locked = [True]
    _lock(monkeypatch, locked)
    store = PlaylistFileStore(Database(tmp_path / "db.sqlite3"))
    store.add_batch(str(tmp_path), "歌單", "mp3", URLS[:2])
    store.on_task_completed(done(tmp_path, 0, "a.mp3"))
    locked.clear()
    (tmp_path / "歌單.m3u8").write_text("使用者的檔案", encoding="utf-8")
    assert store.retry_unwritten()
    assert (tmp_path / "歌單.m3u8").read_text(encoding="utf-8") == "使用者的檔案"
    assert _songs(tmp_path / "歌單 (1).m3u8") == ["a.mp3"]


@pytest.mark.skipif(os.name != "nt", reason="只有 Windows 會拒絕取代開啟中的檔案")
def test_playlist_file_opened_by_another_program(tmp_path):
    """真的把清單檔開著（像播放器正在讀取）：不可少歌，關閉後能補齊。"""
    store = PlaylistFileStore(Database(tmp_path / "db.sqlite3"))
    store.add_batch(str(tmp_path), "歌單", "mp3", URLS[:2])
    store.on_task_completed(done(tmp_path, 0, "a.mp3"))
    m3u = tmp_path / "歌單.m3u8"
    with m3u.open(encoding="utf-8"):
        store.on_task_completed(done(tmp_path, 1, "b.mp3"))
        assert store.has_unwritten()
    assert store.retry_unwritten() and _songs(m3u) == ["a.mp3", "b.mp3"]
