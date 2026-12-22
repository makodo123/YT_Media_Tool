"""Downloader 的檔案安全行為測試（以假 yt-dlp 取代網路）。"""

from collections import namedtuple
from pathlib import Path

import pytest

from tests.fakes import FakeYDL
from yt_media_tool.core import downloader as downloader_mod
from yt_media_tool.core.converter import FFmpegNotFoundError, JsRuntimeInfo, MediaInfo, ToolInfo
from yt_media_tool.core.downloader import (
    TEMP_ROOT_NAME, CancelToken, Downloader, describe_result, describe_selection, move_no_overwrite,
)
from yt_media_tool.core.errors import DownloadCancelledError, InsufficientDiskSpaceError, MediaProbeError
from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

TOOLS = ToolInfo(ffmpeg=Path("/fake/ffmpeg"), ffprobe=Path("/fake/ffprobe"), source="test")
INFO = {
    "id": "dQw4w9WgXcQ", "title": "測試: 影片/標題?", "duration": 10,
    "formats": [{"format_id": "22", "height": 720, "vcodec": "avc1"}, {"format_id": "18", "height": 360,
                                                                      "vcodec": "avc1"}],
    "requested_formats": [{"format_id": "137", "height": 720, "filesize": 1000},
                          {"format_id": "140", "abr": 129.5, "filesize": 500}],
}


def fake_probe(path, fmt, ffprobe):
    assert Path(path).is_file()
    return MediaInfo(duration=10, has_video=fmt is MediaFormat.MP4, has_audio=True, height=720,
                     video_codec="h264", audio_codec="aac")


def make_downloader(info=INFO, on_download=None, probe=fake_probe, tools=TOOLS):
    return Downloader(tools_provider=lambda: tools, js_runtime_provider=lambda: JsRuntimeInfo(),
                      ydl_factory=FakeYDL.factory(info, on_download), probe=probe)


def make_task(out: Path, fmt=MediaFormat.MP4, quality="1080", task_id=7):
    return DownloadTask(url="https://youtu.be/dQw4w9WgXcQ", media_format=fmt, quality=quality,
                        output_dir=str(out), id=task_id)


@pytest.mark.parametrize("live,message", [
    ({"is_live": True, "live_status": "is_live"}, "正在進行中的直播"),
    ({"live_status": "post_live"}, "還在處理存檔"),
])
def test_live_streams_are_not_downloaded(tmp_path, live, message):
    """直播會一直下載到結束（數小時、檔案極大）：不開始下載，並說明原因；不留下暫存檔。"""
    from yt_media_tool.core.errors import UserFacingError, explain_error

    started = []
    d = make_downloader(info={**INFO, **live}, on_download=lambda ydl: started.append(ydl))
    with pytest.raises(UserFacingError) as caught:
        d.download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert message in explain_error(caught.value) and not explain_error(caught.value).startswith("下載失敗")
    assert started == [] and not (tmp_path / TEMP_ROOT_NAME).exists()


def test_successful_download_reports_stages_and_cleans_temp(tmp_path):
    updates = []
    result = make_downloader().download(make_task(tmp_path), CancelToken(), updates.append)
    assert result.output_path == tmp_path / "測試_ 影片_標題_.mp4"
    assert result.output_path.read_bytes() == b"final media"
    assert not (tmp_path / TEMP_ROOT_NAME).exists()
    stages = [u.stage for u in updates]
    assert "影音合併中" in stages and "檢查輸出檔案中" in stages
    assert any(u.status is TaskStatus.PROCESSING for u in updates)
    assert updates[1].title == "測試: 影片/標題?"
    # 目標 1080p 但原始素材只有 720p：必須明確標示實際品質
    assert result.actual_quality.startswith("720p")
    assert "原始素材無 1080p" in result.actual_quality
    progress = [u.progress for u in updates if u.status is TaskStatus.DOWNLOADING and u.progress]
    assert progress == sorted(progress)


def test_mp3_reports_source_bitrate(tmp_path):
    result = make_downloader().download(make_task(tmp_path, MediaFormat.MP3, "320"), CancelToken(), lambda u: None)
    assert result.output_path.suffix == ".mp3"
    assert "原始音源約 130 kbps" in result.actual_quality
    assert "實際音質不會提升" in result.actual_quality


def test_same_name_files_are_not_overwritten(tmp_path):
    existing = tmp_path / "測試_ 影片_標題_.mp4"
    existing.write_bytes(b"user's own file")
    # 與 yt-dlp 中繼檔名相同的使用者檔案也不得被讀取或刪除
    (tmp_path / "media.mp4").write_bytes(b"user media")
    result = make_downloader().download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert result.output_path.name == "測試_ 影片_標題_ (1).mp4"
    assert existing.read_bytes() == b"user's own file"
    assert (tmp_path / "media.mp4").read_bytes() == b"user media"


def test_cancel_during_download_removes_only_own_temp(tmp_path):
    other_temp = tmp_path / TEMP_ROOT_NAME / "task_99_deadbeef"
    other_temp.mkdir(parents=True)
    (other_temp / "media.mp4.part").write_bytes(b"other task")
    user_file = tmp_path / "keep.mp4"
    user_file.write_bytes(b"keep")
    token = CancelToken()
    seen_temp = []

    def cancel_midway(ydl):
        seen_temp.append(Path(ydl.params["paths"]["home"]))
        token.cancel("user")
        for hook in ydl.params["progress_hooks"]:
            hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 10})

    with pytest.raises(DownloadCancelledError) as info:
        make_downloader(on_download=cancel_midway).download(make_task(tmp_path), token, lambda u: None)
    assert info.value.reason == "user"
    assert not seen_temp[0].exists()  # 本任務暫存資料夾已刪除
    assert (other_temp / "media.mp4.part").read_bytes() == b"other task"  # 其他任務不受影響
    assert user_file.read_bytes() == b"keep"
    assert sorted(p.name for p in tmp_path.iterdir()) == [TEMP_ROOT_NAME, "keep.mp4"]


def test_cancel_during_postprocessing(tmp_path):
    token = CancelToken()

    def cancel_before_pp(ydl):
        token.cancel("shutdown")

    with pytest.raises(DownloadCancelledError) as info:
        make_downloader(on_download=cancel_before_pp).download(make_task(tmp_path), token, lambda u: None)
    assert info.value.reason == "shutdown"
    assert list(tmp_path.iterdir()) == []


def test_cancel_before_start_does_nothing(tmp_path):
    token = CancelToken()
    token.cancel()
    with pytest.raises(DownloadCancelledError):
        make_downloader().download(make_task(tmp_path), token, lambda u: None)
    assert list(tmp_path.iterdir()) == []


def test_missing_ffmpeg_fails_before_network(tmp_path):
    def explode(params):
        raise AssertionError("不應呼叫 yt-dlp")

    d = Downloader(tools_provider=lambda: ToolInfo(), js_runtime_provider=lambda: JsRuntimeInfo(),
                   ydl_factory=explode)
    with pytest.raises(FFmpegNotFoundError) as info:
        d.download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert "FFmpeg" in str(info.value) and "winget" in str(info.value)


def test_insufficient_disk_space(tmp_path, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(downloader_mod.shutil, "disk_usage", lambda p: usage(10, 9, 1))
    with pytest.raises(InsufficientDiskSpaceError):
        make_downloader().download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert not (tmp_path / TEMP_ROOT_NAME).exists()


def test_failed_verification_leaves_no_output(tmp_path):
    def bad_probe(path, fmt, ffprobe):
        raise MediaProbeError("沒有影像串流")

    with pytest.raises(MediaProbeError):
        make_downloader(probe=bad_probe).download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert list(tmp_path.iterdir()) == []


def test_playlist_url_task_is_rejected(tmp_path):
    with pytest.raises(RuntimeError, match="播放清單"):
        make_downloader(info={"_type": "playlist", "entries": []}).download(
            make_task(tmp_path), CancelToken(), lambda u: None)


def test_ydl_options_are_safe(tmp_path):
    captured = []

    def factory(params):
        captured.append(params)
        return FakeYDL(params, INFO)

    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=lambda: JsRuntimeInfo("deno", Path("/d")),
                   ydl_factory=factory, probe=fake_probe)
    d.download(make_task(tmp_path), CancelToken(), lambda u: None)
    dl_opts = captured[-1]
    assert dl_opts["noplaylist"] is True
    assert dl_opts["overwrites"] is False
    assert dl_opts["ffmpeg_location"] == str(TOOLS.ffmpeg.parent)
    assert dl_opts["js_runtimes"] == {"deno": {"path": str(Path("/d"))}}
    assert Path(dl_opts["paths"]["home"]).parent.name == TEMP_ROOT_NAME
    assert dl_opts["merge_output_format"] == "mp4"


def test_move_no_overwrite(tmp_path):
    src = tmp_path / "a"
    src.write_text("new")
    dst = tmp_path / "b"
    dst.write_text("old")
    assert move_no_overwrite(src, dst) is False
    assert dst.read_text() == "old" and src.exists()
    dst.unlink()
    assert move_no_overwrite(src, dst) is True
    assert dst.read_text() == "new" and not src.exists()


def test_describe_selection_lists_available_resolutions():
    text = describe_selection(INFO, MediaFormat.MP4, "1080")
    assert text.startswith("720p") and "360p、720p" in text
    assert describe_selection(INFO, MediaFormat.MP4, "720") == "720p"
    # 素材有更高解析度時附上最高解析度
    info_1080 = {**INFO, "formats": INFO["formats"] + [{"format_id": "137", "height": 1080, "vcodec": "avc1"}]}
    assert describe_selection(info_1080, MediaFormat.MP4, "720") == "720p（最高 1080p，可用解析度：360p、720p、1080p）"
    # FFprobe 實測後保留最高解析度附註
    media = MediaInfo(duration=10, has_video=True, has_audio=True, height=720, video_codec="h264", audio_codec="aac")
    assert describe_result(media, MediaFormat.MP4, "720", "720p（最高 1080p，可用解析度：360p、720p、1080p）") == \
        "720p h264/aac（最高 1080p，可用解析度：360p、720p、1080p）"
    assert describe_result(media, MediaFormat.MP4, "720", "720p") == "720p h264/aac"
    assert describe_result(media, MediaFormat.MP4, "1080", "720p") == "720p h264/aac（原始素材無 1080p）"
    assert "未知" in describe_selection({"requested_formats": [{}]}, MediaFormat.MP3, "128")
    assert "不會提升" not in describe_selection(INFO, MediaFormat.MP3, "128")


def test_extract_playlist_builds_watch_urls():
    info = {"title": "我的清單", "entries": [{"id": "aaaaaaaaaaa", "url": "aaaaaaaaaaa", "title": "A", "duration": 212},
                                           {"id": "bbbbbbbbbbb", "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb"},
                                           None]}
    d = make_downloader(info=info)
    result = d.extract_playlist("https://www.youtube.com/playlist?list=PLxxxxxxxxxx", limit=1)
    assert result.title == "我的清單"
    assert [e.url for e in result.entries] == ["https://www.youtube.com/watch?v=aaaaaaaaaaa"]
    assert result.truncated
    assert (result.entries[0].video_id, result.entries[0].duration) == ("aaaaaaaaaaa", 212.0)


def test_task_dir_creation_retries_on_pending_delete(tmp_path, monkeypatch):
    """Windows 上 .ytmt_tmp 處於「等待刪除」時建立子資料夾會暫時得到存取被拒，須重試而非讓任務失敗。"""
    from yt_media_tool.core import downloader as mod

    denied = []
    real_mkdir = Path.mkdir

    def flaky_mkdir(self, *args, **kwargs):
        if len(denied) < 2:
            denied.append(self)
            raise PermissionError(13, "Access is denied", str(self))
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(Path, "mkdir", flaky_mkdir)
    target = tmp_path / TEMP_ROOT_NAME / "task_1_abc"
    mod._make_task_dir(target)
    monkeypatch.undo()
    assert target.is_dir() and len(denied) == 2  # 前兩次存取被拒，之後重試成功


def test_task_dir_creation_gives_up_eventually(tmp_path, monkeypatch):
    from yt_media_tool.core import downloader as mod

    def always_denied(self, *args, **kwargs):
        raise PermissionError(13, "Access is denied", str(self))

    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(Path, "mkdir", always_denied)
    with pytest.raises(PermissionError):
        mod._make_task_dir(tmp_path / "x", attempts=3)


def test_choose_subtitle_prefers_traditional_chinese_then_manual_then_automatic():
    from yt_media_tool.core.downloader import choose_subtitle

    sub = [{"url": "x", "ext": "vtt"}]
    assert choose_subtitle({"subtitles": {"en": sub, "zh-Hant": sub, "zh-Hans": sub}}).lang == "zh-Hant"
    assert choose_subtitle({"subtitles": {"en": sub, "zh-Hans": sub}}).label == "簡體中文"
    # 上傳者提供的任何語言字幕優先於自動產生的字幕
    info = {"subtitles": {"ja": sub, "live_chat": sub}, "automatic_captions": {"zh-Hant": sub}}
    assert choose_subtitle(info).lang == "ja"
    auto = choose_subtitle({"subtitles": {"live_chat": sub}, "automatic_captions": {"en": sub, "zh-Hant": sub}})
    assert (auto.lang, auto.automatic, auto.label) == ("zh-Hant", True, "繁體中文（自動產生）")
    assert choose_subtitle({"subtitles": {}, "automatic_captions": {"ja": sub}}) is None


def test_rate_limit_is_passed_to_ytdlp(tmp_path):
    from yt_media_tool.core.downloader import DownloadPreferences

    captured = []

    def on_download(ydl):
        captured.append(ydl.params.get("ratelimit"))

    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=lambda: JsRuntimeInfo(),
                   ydl_factory=FakeYDL.factory(INFO, on_download), probe=fake_probe,
                   preferences_provider=lambda: DownloadPreferences(rate_limit=512 * 1024))
    d.download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert captured == [512 * 1024]
    captured.clear()
    make_downloader(on_download=on_download).download(make_task(tmp_path, task_id=8), CancelToken(), lambda u: None)
    assert captured == [None]  # 預設不限制


def test_rate_limit_is_shared_by_concurrent_tasks():
    from yt_media_tool.storage.settings import AppSettings

    assert AppSettings(rate_limit_mbps=0).download_preferences().rate_limit is None
    # 設定傳的是合計上限，由 Downloader 依實際正在下載的任務數平均分配
    assert AppSettings(rate_limit_mbps=3, max_concurrent=3).download_preferences().rate_limit == 3 * 1024 * 1024
    assert AppSettings(rate_limit_mbps=-5).validated().rate_limit_mbps == 0
    assert AppSettings(rate_limit_mbps="abc").validated().rate_limit_mbps == 0  # type: ignore[arg-type]
    prefs = AppSettings(embed_metadata=False, download_subtitles=True).download_preferences()
    assert (prefs.embed_metadata, prefs.subtitles) == (False, True)


def test_shared_rate_limit_follows_running_tasks():
    from yt_media_tool.core.downloader import SharedRateLimit

    limit = SharedRateLimit()
    first, second, third = {}, {}, {}
    with limit.share(first, 6000):
        assert first["ratelimit"] == 6000  # 只有一個任務：可用到全部上限
        with limit.share(second, 6000):
            assert first["ratelimit"] == second["ratelimit"] == 3000
            with limit.share(third, 6000):
                assert {first["ratelimit"], second["ratelimit"], third["ratelimit"]} == {2000}
            assert first["ratelimit"] == second["ratelimit"] == 3000  # 有任務結束：其餘任務分回去
        assert first["ratelimit"] == 6000
        limit.set_total(1000)  # 在設定中改了上限：正在下載的任務立即套用
        assert first["ratelimit"] == 1000
        with limit.share(second, None):  # 設定改成不限制：進行中的任務也一併解除
            assert "ratelimit" not in first and "ratelimit" not in second
    assert limit.current() is None


def test_running_download_speeds_up_when_others_finish(tmp_path):
    from yt_media_tool.core.downloader import DownloadPreferences

    captured = []
    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=lambda: JsRuntimeInfo(),
                   ydl_factory=FakeYDL.factory(INFO, lambda ydl: captured.append(dict(ydl.params))), probe=fake_probe,
                   preferences_provider=lambda: DownloadPreferences(rate_limit=4000))
    other = {}
    with d.rate_limit.share(other, 4000):  # 另一個任務正在下載
        d.download(make_task(tmp_path), CancelToken(), lambda u: None)
        assert other["ratelimit"] == 4000  # 這個任務結束後，另一個任務拿回全部上限
    assert captured[0]["ratelimit"] == 2000


def test_clip_passes_download_ranges_and_names_file(tmp_path):
    captured = []

    def factory(params):
        captured.append(params)
        return FakeYDL(params, INFO)

    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=lambda: JsRuntimeInfo(),
                   ydl_factory=factory, probe=fake_probe)
    task = make_task(tmp_path, MediaFormat.MP3, "192")
    task.clip_start, task.clip_end = 2.0, 30.0  # 結束超過影片長度（10 秒）：下載到結尾
    result = d.download(task, CancelToken(), lambda u: None)
    ranges = list(captured[-1]["download_ranges"]({}, None))
    assert ranges == [{"start_time": 2.0, "end_time": float("inf")}]
    assert "download_ranges" not in captured[0]  # 取得影片資訊時不需要
    assert result.output_path.name == "測試_ 影片_標題_（片段 0.02-結尾）.mp3"
    assert result.actual_quality.endswith("；片段 0:02～結尾")


@pytest.mark.parametrize("start,end,message", [(10.0, None, "超過影片長度 0:10"), (5.0, 3.0, "結束時間必須晚於")])
def test_invalid_clip_fails_before_download(tmp_path, start, end, message):
    task = make_task(tmp_path)
    task.clip_start, task.clip_end = start, end
    with pytest.raises(RuntimeError, match=message):
        make_downloader().download(task, CancelToken(), lambda u: None)
    assert list(tmp_path.iterdir()) == []


def test_extract_playlist_keeps_channel_for_name_preview():
    info = {"title": "清單", "entries": [{"id": "aaaaaaaaaaa", "title": "A", "channel": "周杰倫 Jay Chou"},
                                         {"id": "bbbbbbbbbbb", "title": "B", "uploader": "五月天"}]}
    entries = make_downloader(info=info).extract_playlist("https://www.youtube.com/playlist?list=PLxxxxxxxxxx").entries
    assert [e.channel for e in entries] == ["周杰倫 Jay Chou", "五月天"]


def test_channel_lookups(tmp_path):
    from yt_media_tool.core.downloader import ChannelInfo

    captured = []

    def factory(info):
        def make(params):
            captured.append(params)
            return FakeYDL(params, info)
        return make

    video = {"id": "aaaaaaaaaaa", "channel_id": "UCaaaaaaaaaaaaaaaaaaaaaa", "channel": "我的頻道"}
    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=JsRuntimeInfo, ydl_factory=factory(video))
    assert d.video_channel("https://www.youtube.com/watch?v=aaaaaaaaaaa") == ChannelInfo(
        "UCaaaaaaaaaaaaaaaaaaaaaa", "我的頻道")
    assert captured[-1]["noplaylist"] is True
    page = {"id": "UCbbbbbbbbbbbbbbbbbbbbbb", "title": "別人 - Videos", "entries": []}
    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=JsRuntimeInfo, ydl_factory=factory(page))
    assert d.resolve_channel("https://www.youtube.com/@x") == ChannelInfo("UCbbbbbbbbbbbbbbbbbbbbbb", "別人")
    d = Downloader(tools_provider=lambda: TOOLS, js_runtime_provider=JsRuntimeInfo, ydl_factory=factory({"id": "x"}))
    assert d.video_channel("https://www.youtube.com/watch?v=x") is None
    with pytest.raises(RuntimeError, match="讀不到"):
        d.resolve_channel("https://www.youtube.com/@x")


def test_clean_stale_temp_dirs_only_removes_old_task_folders(tmp_path):
    """強制結束留下的暫存資料夾在下次啟動時清除；新的（可能正在下載）、名稱不符與使用者的檔案一律不動。"""
    import os
    import time

    from yt_media_tool.core.downloader import STALE_TEMP_SECONDS, clean_stale_temp_dirs

    now = time.time()
    old = now - STALE_TEMP_SECONDS - 60
    root = tmp_path / TEMP_ROOT_NAME

    def make(name, mtime, filename="media.mp4.part"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / filename).write_bytes(b"x" * 10)
        for p in (folder / filename, folder):
            os.utime(p, (mtime, mtime))
        return folder

    stale = make("task_12_0123abcd", old)
    active = make("task_13_89abcdef", old)
    os.utime(active / "media.mp4.part", (now, now))  # 資料夾很舊，但檔案還在寫入：正在下載
    other = make("my_files", old, "important.txt")  # 名稱不是本程式的格式
    user_file = tmp_path / "song.mp3"
    user_file.write_bytes(b"keep")

    assert clean_stale_temp_dirs([tmp_path, str(tmp_path), tmp_path / "missing", ""], now=now) == 1
    assert not stale.exists() and active.exists() and other.exists() and user_file.exists()

    # 全部清除後連 .ytmt_tmp 也移除
    for folder in (active, other):
        for p in (*folder.iterdir(), folder):
            os.utime(p, (old, old))
    import shutil
    shutil.rmtree(other)
    assert clean_stale_temp_dirs([tmp_path], now=now) == 1
    assert not root.exists() and user_file.read_bytes() == b"keep"


def test_clean_stale_temp_dirs_skips_linked_temp_root(tmp_path, monkeypatch):
    """.ytmt_tmp 本身是捷徑（symlink / Windows junction）時不進去刪，避免刪到捷徑指向的其他資料夾。"""
    import os
    import time

    from yt_media_tool.core import downloader
    from yt_media_tool.core.downloader import STALE_TEMP_SECONDS, clean_stale_temp_dirs

    old = time.time() - STALE_TEMP_SECONDS - 60
    elsewhere = tmp_path / "elsewhere"
    victim = elsewhere / "task_1_0123abcd"
    victim.mkdir(parents=True)
    (victim / "keep.txt").write_bytes(b"keep")
    for p in (victim / "keep.txt", victim):
        os.utime(p, (old, old))

    folder = tmp_path / "downloads"
    folder.mkdir()
    (folder / TEMP_ROOT_NAME).symlink_to(elsewhere, target_is_directory=True)
    assert clean_stale_temp_dirs([folder]) == 0 and victim.exists()

    # junction：Path.is_symlink() 判斷不出來（Linux 無法建立，以 isjunction 模擬）
    real = tmp_path / "real"
    (real / TEMP_ROOT_NAME).mkdir(parents=True)
    task = real / TEMP_ROOT_NAME / "task_2_89abcdef"
    task.mkdir()
    os.utime(task, (old, old))
    monkeypatch.setattr(downloader.os.path, "isjunction", lambda p: Path(p).name == TEMP_ROOT_NAME, raising=False)
    assert clean_stale_temp_dirs([real]) == 0 and task.exists()


def test_forbidden_mid_download_refreshes_link_and_resumes(tmp_path, monkeypatch):
    """使用者回報：下載到 91% 時 YouTube 回 403 而失敗。自動重新取得下載連結，用同一個暫存資料夾
    （下載到一半的 .part 檔）接著下載，不從頭開始。"""
    import yt_dlp

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    homes: list[str] = []
    calls = {"n": 0}

    def on_download(ydl):
        calls["n"] += 1
        homes.append(ydl.params["paths"]["home"])
        if calls["n"] == 1:
            raise yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

    stages: list[str] = []
    d = make_downloader(on_download=on_download)
    result = d.download(make_task(tmp_path), CancelToken(), lambda u: stages.append(u.stage))
    assert result.output_path.is_file() and calls["n"] == 2
    assert len(homes) == 2 and homes[0] == homes[1]  # 同一個暫存資料夾：yt-dlp 從 .part 檔接著下載
    assert any("從中斷處繼續" in s for s in stages)
    assert not (tmp_path / TEMP_ROOT_NAME).exists()  # 成功後暫存資料夾照常清除


def test_forbidden_gives_up_after_limited_refreshes(tmp_path, monkeypatch):
    import yt_dlp

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    calls = {"n": 0}

    def always_forbidden(ydl):
        calls["n"] += 1
        raise yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

    with pytest.raises(yt_dlp.utils.DownloadError, match="403"):
        make_downloader(on_download=always_forbidden).download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert calls["n"] == 1 + downloader_mod.FORBIDDEN_REFRESHES
    assert not (tmp_path / TEMP_ROOT_NAME).exists()  # 最後失敗時仍清除暫存檔

    # 其他錯誤（例如 404）不自動重試
    calls["n"] = 0

    def not_found(ydl):
        calls["n"] += 1
        raise yt_dlp.utils.DownloadError("ERROR: HTTP Error 404: Not Found")

    with pytest.raises(yt_dlp.utils.DownloadError):
        make_downloader(on_download=not_found).download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert calls["n"] == 1


def test_forbidden_retry_stops_when_cancelled(tmp_path, monkeypatch):
    import yt_dlp

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    token = CancelToken()

    def forbidden_then_cancel(ydl):
        token.cancel("user")
        raise yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

    with pytest.raises(DownloadCancelledError):
        make_downloader(on_download=forbidden_then_cancel).download(make_task(tmp_path), token, lambda u: None)


def test_forbidden_same_format_twice_switches_to_another_format(tmp_path, monkeypatch):
    """使用者回報：重新連線後仍在影片下載完、音訊開始時被拒（1080p 約 91%、720p 約 84~88%）。
    同一個格式被拒 2 次後，從可選格式中拿掉它，讓 yt-dlp 改選其他音訊；已下載完的影片沿用。"""
    import yt_dlp

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    info = {**INFO, "formats": [{"format_id": "137", "height": 1080, "vcodec": "avc1"},
                                {"format_id": "140", "acodec": "mp4a", "vcodec": "none"},
                                {"format_id": "139", "acodec": "mp4a", "vcodec": "none"}]}
    offered: list[list[str]] = []

    def on_download(ydl):
        offered.append([f["format_id"] for f in ydl.processed.get("formats", [])])
        if len(offered) <= 2:
            for hook in ydl.params["progress_hooks"]:  # 影片（137）下載完成，接著音訊（140）被拒
                hook({"status": "finished", "info_dict": {"format_id": "137"}})
            raise yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

    result = make_downloader(info=info, on_download=on_download).download(
        make_task(tmp_path), CancelToken(), lambda u: None)
    assert result.output_path.is_file()
    assert offered == [["137", "140", "139"], ["137", "140", "139"], ["137", "139"]]


def test_ytdlp_uses_cancellable_popen():
    """yt-dlp 改版後若不再用這個類別啟動 FFmpeg，取消會退回「等轉檔做完」：更新 yt-dlp 時由這個測試發現。"""
    import yt_dlp

    assert yt_dlp.postprocessor.ffmpeg.Popen is downloader_mod._CancellablePopen
    assert yt_dlp.downloader.external.Popen is downloader_mod._CancellablePopen


def test_cancel_kills_only_processes_of_that_task():
    import sys
    import threading
    import time

    from yt_dlp.postprocessor import ffmpeg

    command = [sys.executable, "-c", "import time; time.sleep(60)"]
    tokens = [CancelToken(), CancelToken()]
    finished: dict[int, float] = {}

    def work(index):
        with downloader_mod._cancellable(tokens[index]):
            ffmpeg.Popen.run(command)
        finished[index] = time.monotonic()

    threads = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(2)]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not all(t._processes for t in tokens):
        time.sleep(0.01)
    tokens[0].cancel()
    threads[0].join(10)
    assert 0 in finished and 1 not in finished  # 只終止被取消的任務，另一個繼續
    tokens[1].cancel("shutdown")
    threads[1].join(10)
    assert 1 in finished

    # 按取消後才啟動的程序也要立即終止
    started = time.monotonic()
    with downloader_mod._cancellable(tokens[0]):
        ffmpeg.Popen.run(command)
    assert time.monotonic() - started < 10


def test_error_after_cancel_is_reported_as_cancelled(tmp_path):
    """FFmpeg 被終止後 yt-dlp 會拋出各種錯誤（轉檔失敗、IndexError…）：要顯示「已取消」，不是「失敗」。"""
    for reason in ("user", "shutdown"):
        token = CancelToken()

        def on_download(ydl, token=token, reason=reason):
            token.cancel(reason)
            raise IndexError("list index out of range")

        with pytest.raises(DownloadCancelledError) as info:
            make_downloader(on_download=on_download).download(make_task(tmp_path), token, lambda u: None)
        assert info.value.reason == reason


@pytest.mark.skipif(not __import__("sys").platform.startswith("win"), reason="轉接程式（shim）只在 Windows")
def test_cancel_also_kills_process_started_by_shim(tmp_path):
    """Chocolatey / Scoop 的 ffmpeg.exe 是轉接程式，會再啟動同名的真正程式：全部都要終止。

    這裡用兩層轉接程式；在虛擬環境中執行時 python.exe 本身也是轉接程式，實際層數更多。"""
    import subprocess
    import sys
    import threading
    import time

    from yt_dlp.postprocessor import ffmpeg

    marker = tmp_path / "started"
    child = f"import pathlib, time; pathlib.Path({str(marker)!r}).touch(); time.sleep(60)"
    inner = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    shim = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {inner!r}])"
    token, done = CancelToken(), []

    def work():
        with downloader_mod._cancellable(token):
            ffmpeg.Popen.run([sys.executable, "-c", shim], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        done.append(time.monotonic())

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and not marker.exists():
        time.sleep(0.05)
    assert marker.exists()
    token.cancel()
    thread.join(10)  # 真正的程式還在執行時會占用輸出管線，Popen.run 不會返回
    assert done


def test_only_same_named_descendants_are_terminated():
    from yt_media_tool.utils.win_job import descendants

    processes = [
        (10, 1, "ffmpeg.exe"), (11, 10, "FFmpeg.exe"), (12, 11, "ffmpeg.exe"),  # 轉接程式 → 轉接程式 → 真正的程式
        (13, 10, "notepad.exe"), (14, 13, "ffmpeg.exe"),  # 不同名的程式與它啟動的，不可終止
        (20, 1, "ffmpeg.exe"), (21, 20, "ffmpeg.exe"),  # 另一個下載任務的 FFmpeg
        (30, 30, "ffmpeg.exe"),
    ]
    assert descendants(10, "ffmpeg.exe", processes) == [11, 12]
    assert descendants(10, "ffmpeg", processes) == [11, 12]
    assert descendants(30, "ffmpeg.exe", processes) == [] and descendants(99, "ffmpeg.exe", processes) == []


def test_long_title_is_shortened_to_fit_folder(tmp_path, monkeypatch):
    """播放清單資料夾與標題都很長時，在 Windows 會超過路徑上限：縮短檔名，不可整部下載完才失敗。"""
    monkeypatch.setattr(downloader_mod.paths, "max_stem_length", lambda directory: 40)
    long_title = {**INFO, "title": "歌" * 100, "duration": 600}
    result = make_downloader(info=long_title).download(make_task(tmp_path), CancelToken(), lambda u: None)
    assert result.output_path.stem == "歌" * 40 and result.title == "歌" * 100
    clip = make_task(tmp_path, task_id=8)
    clip.clip_start, clip.clip_end = 80.0, 275.0
    result = make_downloader(info=long_title).download(clip, CancelToken(), lambda u: None)
    assert result.output_path.stem.endswith("（片段 1.20-4.35）") and len(result.output_path.stem) == 40


def test_folder_path_too_long_fails_before_downloading(tmp_path, monkeypatch):
    from yt_media_tool.core.errors import explain_error

    monkeypatch.setattr(downloader_mod.paths, "max_stem_length", lambda directory: 5)
    started = []
    with pytest.raises(OSError) as info:
        make_downloader(on_download=started.append).download(make_task(tmp_path / "x"), CancelToken(), lambda u: None)
    assert "檔案路徑過長" in explain_error(info.value) and not started and not (tmp_path / "x").exists()


def test_long_playlist_folder_and_title_can_be_saved(tmp_path):
    """在 Windows CI 上會真的碰到 260 字元上限（資料夾 195 字＋標題 100 字）。"""
    base = tmp_path / "out"
    folder = base / ("p" * max(1, 194 - len(str(base))))
    long_title = {**INFO, "title": "s" * 100}
    first, second = (make_downloader(info=long_title).download(make_task(folder, task_id=i), CancelToken(),
                                                               lambda u: None).output_path for i in (1, 2))
    assert first.is_file() and second.is_file() and first != second
