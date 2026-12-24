"""記住的播放清單與新歌判斷。"""

import json

from yt_media_tool.core.download_index import DownloadedIndex
from yt_media_tool.core.downloader import PlaylistEntry
from yt_media_tool.core.saved_playlists import (
    MAX_SEEN, SETTING_KEY, SavedPlaylist, SavedPlaylistStore, available_ids, is_mix,
)


def entry(i: int, title: str = "") -> PlaylistEntry:
    vid = f"song{i:07d}"
    return PlaylistEntry(f"https://www.youtube.com/watch?v={vid}", title or f"歌 {i}", vid)


def saved(folder="D:/Music/歌單", formats=None, seen=(), pid="PLabcdefghij") -> SavedPlaylist:
    return SavedPlaylist(pid, "歌單", formats or [["mp3", "320"]], folder, list(seen))


def test_new_entries_skip_seen_downloaded_and_unavailable(tmp_path):
    file = tmp_path / "a.mp3"
    file.write_bytes(b"x")
    index = DownloadedIndex([{"url": entry(2).url, "media_format": "mp3", "output_path": str(file)}])
    entries = [entry(0), entry(1), entry(2), entry(3, "[Private video]"), entry(4)]
    only_mp3 = saved(seen=[entry(0).video_id])
    assert [e.video_id for e in only_mp3.new_entries(entries, index)] == [entry(1).video_id, entry(4).video_id]
    both = saved(formats=[["mp4", "1080"], ["mp3", "320"]], seen=[entry(0).video_id])
    assert entry(2) in both.new_entries(entries, index)  # 還缺 MP4
    assert entry(3).video_id not in available_ids(entries)  # 之後公開時才會算成新歌


def test_store_updates_same_playlist_and_keeps_formats_apart(db):
    store = SavedPlaylistStore(db)
    store.remember(saved(seen=["a"]))
    store.remember(saved(formats=[["mp4", "720"]], seen=["a"]))
    store.remember(saved(folder="E:/新位置", formats=[["mp3", "128"]], seen=["b"]))  # 同清單同格式：更新
    first, second = store.load()
    assert (first.folder, first.formats, first.seen) == ("E:/新位置", [["mp3", "128"]], ["b", "a"])
    assert second.formats == [["mp4", "720"]] and first.checked_at
    store.mark_checked(first.key, ["c"])
    assert store.load()[0].seen == ["c", "b", "a"]
    assert store.forget([first.key]) == 1 and len(store.load()) == 1


def test_store_ignores_damaged_records(db):
    good = json.loads(json.dumps(saved().__dict__))
    bad = [None, 5, {}, {**good, "formats": [["avi", "1"]]}, {**good, "formats": [["mp3", "1080"]]},
           {**good, "formats": []}, {**good, "folder": ""}, {**good, "playlist_id": 3},
           {**good, "playlist_id": "PL&list=other#"}, {**good, "playlist_id": "../x"}]
    db.set_setting(SETTING_KEY, [*bad, {**good, "seen": ["a", 1, None]}])
    assert [p.seen for p in SavedPlaylistStore(db).load()] == [["a"]]
    db.set_setting(SETTING_KEY, "壞掉")
    assert SavedPlaylistStore(db).load() == []


def test_seen_is_limited_and_mix_detected(db):
    store = SavedPlaylistStore(db)
    store.remember(saved(seen=[str(i) for i in range(MAX_SEEN + 50)]))
    assert len(store.load()[0].seen) == MAX_SEEN
    assert is_mix("RDdQw4w9WgXcQ") and is_mix("RDMM") and not is_mix("RDCLAK5uy_abc") and not is_mix("PLx")


def test_folder_rename_and_deleted_folder(db, tmp_path):
    store = SavedPlaylistStore(db)
    kept, gone, waiting = (tmp_path / n for n in ("kept", "gone", "waiting"))
    kept.mkdir()
    for i, folder in enumerate((kept, gone, waiting)):
        store.remember(saved(folder=str(folder), pid=f"PLlist{i}"))
    is_gone = lambda p: not __import__("pathlib").Path(p).exists()  # noqa: E731
    assert store.forget_deleted_folders(is_gone, [str(waiting)]) == 1  # 還有任務要存入的資料夾可能只是還沒建立
    assert {p.folder for p in store.load()} == {str(kept), str(waiting)}
    store.rename_folder(str(kept), str(tmp_path / "新名稱"))
    assert str(tmp_path / "新名稱") in {p.folder for p in store.load()}
