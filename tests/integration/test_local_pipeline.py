"""使用真實 yt-dlp 與 FFmpeg 的整合測試。

媒體檔由本機 HTTP 伺服器提供（yt-dlp generic extractor），不連線 YouTube 或其他外部網站。
"""

from __future__ import annotations

import functools
import http.server
import itertools
import shutil
import subprocess
import threading
import time

import pytest

from yt_media_tool.core import converter
from yt_media_tool.core.downloader import TEMP_ROOT_NAME, CancelToken, DownloadPreferences, Downloader
from yt_media_tool.core.errors import DownloadCancelledError
from yt_media_tool.core.queue_manager import QueueManager, TaskSpec
from yt_media_tool.core.task_models import DownloadTask, MediaFormat, TaskStatus

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg / FFprobe"),
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    delay = 0.0

    def log_message(self, *args):  # 不輸出存取紀錄
        pass

    def copyfile(self, source, outputfile):
        try:
            while chunk := source.read(16 * 1024):
                outputfile.write(chunk)
                if self.delay:
                    time.sleep(self.delay)
        except (BrokenPipeError, ConnectionResetError):
            pass


@pytest.fixture(scope="module")
def media_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("srv")
    ffmpeg = shutil.which("ffmpeg")
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=640x360:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", str(root / "sample.mp4")], check=True)
    # 只下載片段：FFmpeg 會跳到指定時間讀取；本機伺服器不支援 Range，索引需放在檔案開頭（YouTube 支援 Range）
    subprocess.run([ffmpeg, "-v", "error", "-i", str(root / "sample.mp4"), "-c", "copy", "-movflags", "+faststart",
                    str(root / "clip.mp4")], check=True)
    # 較大的檔案供取消測試使用
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=20:size=1280x720:rate=30",
                    "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "4M", "-pix_fmt", "yuv420p",
                    str(root / "large.mp4")], check=True)

    # 轉成 MP3 需要一段時間的長音訊（雜訊壓縮最慢）：測試轉檔途中取消
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "anoisesrc=duration=1500:sample_rate=44100",
                    "-c:a", "pcm_u8", str(root / "long.wav")], check=True)

    # 只有音訊的檔案：M4A（AAC）與 WebM（Opus）
    subprocess.run([ffmpeg, "-v", "error", "-i", str(root / "sample.mp4"), "-vn", "-c", "copy",
                    str(root / "audio.m4a")], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-i", str(root / "sample.mp4"), "-vn", "-c:a", "libopus",
                    str(root / "opus.webm")], check=True)

    # 影片縮圖（YouTube 多為 WebP；本機 FFmpeg 不一定有 WebP 編碼器，改用 PNG 一樣需經過轉檔）
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=red:size=320x180", "-frames:v", "1",
                    str(root / "thumb.png")], check=True)

    (root / "sub.vtt").write_text("WEBVTT\n\n00:00:00.500 --> 00:00:02.000\n測試字幕\n", encoding="utf-8")

    slow = type("SlowHandler", (_QuietHandler,), {"delay": 0.02})
    servers = []
    for handler in (_QuietHandler, slow):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(root)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
    fast, slow_server = (f"http://127.0.0.1:{s.server_address[1]}" for s in servers)
    yield {"fast": fast, "slow": slow_server}
    for server in servers:
        server.shutdown()


@pytest.fixture
def real_downloader():
    tools = converter.find_ffmpeg()
    # proxy="" 讓 yt-dlp 直接連線本機伺服器，不經過環境中的代理伺服器
    return Downloader(tools_provider=lambda: tools, js_runtime_provider=converter.JsRuntimeInfo,
                      extra_options={"proxy": ""})


def task(url, out, fmt=MediaFormat.MP4, quality="720", task_id=1):
    return DownloadTask(url=url, media_format=fmt, quality=quality, output_dir=str(out), id=task_id)


def test_mp4_download_with_real_ytdlp(media_server, real_downloader, tmp_path):
    (tmp_path / "sample.mp4").write_bytes(b"user's existing file")
    (tmp_path / "media.mp4").write_bytes(b"user's other file")
    updates = []
    result = real_downloader.download(task(f"{media_server['fast']}/sample.mp4", tmp_path), CancelToken(),
                                      updates.append)
    assert result.output_path.name == "sample (1).mp4"
    assert (tmp_path / "sample.mp4").read_bytes() == b"user's existing file"
    assert (tmp_path / "media.mp4").read_bytes() == b"user's other file"
    assert result.media_info.has_video and result.media_info.has_audio
    assert result.actual_quality.startswith("360p") and "原始素材無 720p" in result.actual_quality
    assert not (tmp_path / TEMP_ROOT_NAME).exists()
    assert any(u.status is TaskStatus.PROCESSING for u in updates)


def test_mp3_conversion_with_real_ffmpeg(media_server, real_downloader, tmp_path):
    result = real_downloader.download(task(f"{media_server['fast']}/sample.mp4", tmp_path, MediaFormat.MP3, "192"),
                                      CancelToken(), lambda u: None)
    assert result.output_path.suffix == ".mp3"
    info = converter.probe_media(result.output_path, converter.find_ffmpeg().ffprobe)
    assert info.has_audio and info.audio_codec == "mp3" and not info.has_video
    assert "原始音源約" in result.actual_quality
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sample.mp3"]


def test_real_cancellation_cleans_temp(media_server, real_downloader, tmp_path):
    token = CancelToken()
    started = threading.Event()

    def on_progress(update):
        if update.progress and update.progress > 1:
            started.set()

    def cancel_later():
        started.wait(20)
        token.cancel("user")

    threading.Thread(target=cancel_later, daemon=True).start()
    with pytest.raises(DownloadCancelledError):
        real_downloader.download(task(f"{media_server['slow']}/large.mp4", tmp_path), token, on_progress)
    assert started.is_set()
    assert list(tmp_path.iterdir()) == []


def test_unreachable_url_fails_with_message(real_downloader, tmp_path):
    from yt_media_tool.core.errors import explain_error

    with pytest.raises(Exception) as info:
        real_downloader.download(task("http://127.0.0.1:9/nothing.mp4", tmp_path), CancelToken(), lambda u: None)
    assert "網路" in explain_error(info.value) or "下載失敗" in explain_error(info.value)
    assert not (tmp_path / TEMP_ROOT_NAME).exists()


def test_queue_with_real_engine(media_server, real_downloader, db, tmp_path):
    tmp_path = tmp_path / "out"
    queue = QueueManager(db, real_downloader, max_concurrent=2)
    base = media_server["fast"]
    queue.add_tasks([
        TaskSpec(f"{base}/sample.mp4", MediaFormat.MP4, "best", str(tmp_path)),
        TaskSpec(f"{base}/sample.mp4", MediaFormat.MP3, "128", str(tmp_path)),
        TaskSpec(f"{base}/missing.mp4", MediaFormat.MP4, "720", str(tmp_path)),
        TaskSpec(f"{base}/sample.mp4", MediaFormat.MP4, "1080", str(tmp_path)),
    ])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not queue.is_idle():
        time.sleep(0.1)
    statuses = [t.status for t in queue.tasks()]
    details = [(t.status.value, t.error_message) for t in queue.tasks()]
    assert statuses == [TaskStatus.COMPLETED, TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.COMPLETED], details
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["sample (1).mp4", "sample.mp3", "sample.mp4"]
    assert "404" in queue.tasks()[2].error_message
    queue.shutdown(5)


def _probe_json(path):
    import json

    ffprobe = str(converter.find_ffmpeg().ffprobe)
    out = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.parametrize(("fmt", "quality"), [(MediaFormat.MP3, "192"), (MediaFormat.M4A, "original"),
                                               (MediaFormat.MP4, "720")])
def test_embed_title_artist_and_cover(media_server, tmp_path, fmt, quality):
    """寫入歌名、演出者並以縮圖作為封面；暫存的縮圖不得殘留在下載資料夾。"""
    import yt_dlp

    base = media_server["fast"]

    class WithThumbnail(yt_dlp.YoutubeDL):
        def extract_info(self, url, *args, **kwargs):
            info = super().extract_info(url, *args, **kwargs)
            info.update({"title": "晴天", "uploader": "周杰倫",
                         "thumbnails": [{"url": f"{base}/thumb.png", "id": "0"}]})
            return info

    tools = converter.find_ffmpeg()
    downloader = Downloader(tools_provider=lambda: tools, js_runtime_provider=converter.JsRuntimeInfo,
                            extra_options={"proxy": ""}, ydl_factory=WithThumbnail,
                            preferences_provider=lambda: DownloadPreferences(embed_metadata=True))
    stages = []
    result = downloader.download(task(f"{base}/sample.mp4", tmp_path, fmt, quality), CancelToken(),
                                 lambda u: stages.append(u.stage))
    data = _probe_json(result.output_path)
    tags = {k.lower(): v for k, v in data["format"].get("tags", {}).items()}
    assert tags.get("title") == "晴天" and tags.get("artist") == "周杰倫"
    covers = [s for s in data["streams"] if s.get("disposition", {}).get("attached_pic")]
    assert covers and covers[0]["codec_name"] == "mjpeg"
    assert result.media_info.has_audio and result.media_info.has_video is (fmt is MediaFormat.MP4)
    assert "嵌入封面中" in stages
    assert sorted(p.name for p in tmp_path.iterdir()) == [result.output_path.name]


def _downloader_with_info(base, extra: dict, prefs):
    import yt_dlp

    class Injected(yt_dlp.YoutubeDL):
        def extract_info(self, url, *args, **kwargs):
            info = super().extract_info(url, *args, **kwargs)
            info.update(extra)
            return info

    tools = converter.find_ffmpeg()
    return Downloader(tools_provider=lambda: tools, js_runtime_provider=converter.JsRuntimeInfo,
                      extra_options={"proxy": ""}, ydl_factory=Injected, preferences_provider=lambda: prefs)


def test_subtitle_saved_next_to_video_as_srt(media_server, tmp_path):
    base = media_server["fast"]
    subs = {"title": "有字幕的影片", "subtitles": {"en": [{"url": f"{base}/sub.vtt", "ext": "vtt"}],
                                                   "zh-TW": [{"url": f"{base}/sub.vtt", "ext": "vtt"}]}}
    downloader = _downloader_with_info(base, subs, DownloadPreferences(subtitles=True))
    (tmp_path / "有字幕的影片.srt").write_text("使用者既有的字幕", encoding="utf-8")  # 同名檔不可被覆蓋
    stages = []
    result = downloader.download(task(f"{base}/sample.mp4", tmp_path), CancelToken(), lambda u: stages.append(u.stage))
    assert result.output_path.name == "有字幕的影片.mp4"
    assert (tmp_path / "有字幕的影片.srt").read_text(encoding="utf-8") == "使用者既有的字幕"
    srt = (tmp_path / "有字幕的影片.zh-TW.srt").read_text(encoding="utf-8")
    assert "00:00:00,500 --> 00:00:02,000" in srt and "測試字幕" in srt  # 已轉成 SRT，且選了繁體中文
    assert result.actual_quality.endswith("；字幕：繁體中文")
    assert "下載字幕中" in stages
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["有字幕的影片.mp4", "有字幕的影片.srt", "有字幕的影片.zh-TW.srt"]


def test_subtitle_failure_does_not_fail_video(media_server, tmp_path):
    base = media_server["fast"]
    extra = {"title": "字幕壞掉", "subtitles": {"zh-TW": [{"url": f"{base}/missing.vtt", "ext": "vtt"}]}}
    result = _downloader_with_info(base, extra, DownloadPreferences(subtitles=True)).download(
        task(f"{base}/sample.mp4", tmp_path), CancelToken(), lambda u: None)
    assert result.output_path.is_file() and result.actual_quality.endswith("；字幕下載失敗（影片不受影響）")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["字幕壞掉.mp4"]


def test_no_subtitles_available_is_noted(media_server, tmp_path):
    base = media_server["fast"]
    result = _downloader_with_info(base, {"title": "沒字幕"}, DownloadPreferences(subtitles=True)).download(
        task(f"{base}/sample.mp4", tmp_path), CancelToken(), lambda u: None)
    assert result.actual_quality.endswith("；此影片沒有可用字幕")


def test_clean_title_used_for_mp3_filename_and_tags(media_server, tmp_path):
    base = media_server["fast"]
    extra = {"title": "周杰倫 Jay Chou【晴天 Sunny Day】Official MV", "uploader": "周杰倫 Jay Chou",
             "channel": "周杰倫 Jay Chou"}
    prefs = DownloadPreferences(embed_metadata=True, clean_titles=True)
    result = _downloader_with_info(base, extra, prefs).download(
        task(f"{base}/sample.mp4", tmp_path, MediaFormat.MP3, "192"), CancelToken(), lambda u: None)
    assert result.output_path.name == "周杰倫 - 晴天.mp3"
    assert result.title == "周杰倫 Jay Chou【晴天 Sunny Day】Official MV"  # 佇列仍顯示原標題
    tags = {k.lower(): v for k, v in _probe_json(result.output_path)["format"].get("tags", {}).items()}
    assert tags.get("title") == "晴天" and tags.get("artist") == "周杰倫"

    # 關閉時維持原標題
    off = _downloader_with_info(base, extra, DownloadPreferences(clean_titles=False)).download(
        task(f"{base}/sample.mp4", tmp_path, MediaFormat.MP3, "192", task_id=2), CancelToken(), lambda u: None)
    assert off.output_path.name.startswith("周杰倫 Jay Chou【晴天 Sunny Day】Official MV")
    # MP4：標題中找得到演出者時整理；只能用頻道名稱時（vlog 等）維持原標題
    mp4 = _downloader_with_info(base, extra, prefs).download(
        task(f"{base}/sample.mp4", tmp_path, MediaFormat.MP4, "720", task_id=3), CancelToken(), lambda u: None)
    assert mp4.output_path.name == "周杰倫 - 晴天.mp4"
    vlog = {"title": "我的日常 vlog", "uploader": "某某頻道", "channel": "某某頻道"}
    kept = _downloader_with_info(base, vlog, prefs).download(
        task(f"{base}/sample.mp4", tmp_path, MediaFormat.MP4, "720", task_id=4), CancelToken(), lambda u: None)
    assert kept.output_path.name == "我的日常 vlog.mp4"


@pytest.mark.parametrize("fmt,quality", [(MediaFormat.MP3, "192"), (MediaFormat.M4A, "original"),
                                         (MediaFormat.MP4, "720")])
def test_clip_downloads_only_the_requested_range(media_server, real_downloader, tmp_path, fmt, quality):
    t = task(f"{media_server['fast']}/clip.mp4", tmp_path, fmt, quality)
    t.clip_start, t.clip_end = 1.0, 2.5
    result = real_downloader.download(t, CancelToken(), lambda u: None)
    duration = float(_probe_json(result.output_path)["format"]["duration"])
    assert 1.0 <= duration <= 2.2  # 約 1.5 秒（MP4 從關鍵影格開始，可能稍長）
    assert result.output_path.name == f"clip（片段 0.01-0.02.5）.{fmt.value}"
    assert result.actual_quality.endswith("；片段 0:01～0:02.5")
    assert not (tmp_path / TEMP_ROOT_NAME).exists()


def test_clip_start_after_end_of_video_fails_clearly(media_server, tmp_path):
    base = media_server["fast"]
    t = task(f"{base}/clip.mp4", tmp_path, MediaFormat.MP3, "192")
    t.clip_start = 10.0
    with pytest.raises(RuntimeError, match="超過影片長度 0:03"):
        _downloader_with_info(base, {"duration": 3.0}, DownloadPreferences()).download(t, CancelToken(), lambda u: None)
    assert list(tmp_path.iterdir()) == []


def test_custom_file_name_sets_filename_and_tags(media_server, tmp_path):
    base = media_server["fast"]
    prefs = DownloadPreferences(embed_metadata=True, clean_titles=True)
    t = task(f"{base}/sample.mp4", tmp_path, MediaFormat.MP3, "192")
    t.file_name = "五月天 - 倔強 (2024 live)"
    result = _downloader_with_info(base, {"title": "亂七八糟的標題"}, prefs).download(t, CancelToken(), lambda u: None)
    assert result.output_path.name == "五月天 - 倔強 (2024 live).mp3"
    assert result.title == "亂七八糟的標題"
    tags = {k.lower(): v for k, v in _probe_json(result.output_path)["format"].get("tags", {}).items()}
    assert tags.get("title") == "倔強 (2024 live)" and tags.get("artist") == "五月天"


class _RangeHandler(http.server.BaseHTTPRequestHandler):
    """支援續傳（Range）並可指定拒絕（403）或中途斷線的伺服器。"""

    root = None
    rules: dict  # 檔名 → 函式（第幾次請求 → 403、下載比例或 None）；由 fixture 為每個測試建立
    requests: list

    def log_message(self, *args):
        pass

    def do_GET(self):
        import re

        name = self.path.strip("/")
        data = (self.root / name).read_bytes()
        match = re.match(r"bytes=(\d+)-", self.headers.get("Range") or "")
        start = int(match[1]) if match else 0
        self.requests.append((name, start))
        rule = self.rules.get(name, lambda n: None)(sum(1 for n, _ in self.requests if n == name))
        if rule == 403:
            self.send_error(403)
            return
        self.send_response(206 if match else 200)
        if match:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        body = data[start:int(len(data) * rule)] if rule else data[start:]
        try:
            for i in range(0, len(body), 16384):
                self.wfile.write(body[i:i + 16384])
                time.sleep(0.03)  # 夠慢才會送出多次進度
        except OSError:
            pass
        if rule:
            self.close_connection = True


@pytest.fixture
def forbidden_server(tmp_path):
    root = tmp_path / "srv"
    root.mkdir()
    ffmpeg = shutil.which("ffmpeg")
    for name, freq in (("a140.m4a", 440), ("a139.m4a", 880)):
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=10", "-c:a", "aac",
                        "-b:a", "128k", str(root / name)], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=10:size=640x360:rate=25", "-c:v",
                    "libx264", "-pix_fmt", "yuv420p", "-b:v", "600k", str(root / "v137.mp4")], check=True)
    handler = type("Handler", (_RangeHandler,), {"root": root, "rules": {}, "requests": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield handler, f"http://127.0.0.1:{server.server_address[1]}", root
    server.shutdown()


def _formats_downloader(base, root, names):
    import yt_dlp

    def fmt(name):
        audio = name.startswith("a")
        return {"format_id": name[1:4], "url": f"{base}/{name}", "ext": name.rsplit(".", 1)[1], "protocol": "http",
                "filesize": (root / name).stat().st_size, "vcodec": "none" if audio else "avc1.4d",
                "acodec": "mp4a.40.2" if audio else "none", "quality": int(name[1:4]),  # 讓 yt-dlp 優先選 140
                **({"abr": int(name[1:4])} if audio else {"height": 360})}

    class WithFormats(yt_dlp.YoutubeDL):
        def extract_info(self, url, *args, **kwargs):
            return self.process_ie_result({"id": "x", "title": "t", "extractor": "x", "extractor_key": "X",
                                           "webpage_url": url, "duration": 10, "formats": [fmt(n) for n in names]},
                                          download=False)

    tools = converter.find_ffmpeg()
    no_wait = {"http": lambda n: 0}
    return Downloader(tools_provider=lambda: tools, js_runtime_provider=converter.JsRuntimeInfo,
                      ydl_factory=WithFormats, extra_options={"proxy": "", "retry_sleep_functions": no_wait})


def test_mp3_switching_format_does_not_mix_two_sources(forbidden_server, tmp_path, monkeypatch):
    """音訊下載到一半後一直被拒（403）→ 改用另一種格式：必須從頭下載，不可接在舊格式的半截檔案後面。"""
    from yt_media_tool.core import downloader as downloader_mod

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    handler, base, root = forbidden_server
    handler.rules["a140.m4a"] = lambda n: 0.6 if n == 1 else 403
    out = tmp_path / "out"
    result = _formats_downloader(base, root, ["a139.m4a", "a140.m4a"]).download(
        task("u", out, MediaFormat.MP3, "192"), CancelToken(), lambda u: None)
    # 先下載到 60% 斷線、續傳被拒、重新取得連結後再被拒 → 換格式並從頭下載
    assert [name for name, _ in handler.requests] == ["a140.m4a"] * 3 + ["a139.m4a"]
    assert handler.requests[1][1] > 0 and handler.requests[-1][1] == 0, handler.requests
    pcm = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-ss", "1", "-t", "1", "-i", str(result.output_path),
                          "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    samples = memoryview(pcm).cast("h")
    crossings = sum(1 for i in range(1, len(samples)) if samples[i - 1] < 0 <= samples[i])
    assert crossings > 700  # 開頭就是新音源（880 Hz），不是舊的 440 Hz


def test_progress_does_not_restart_after_forbidden(forbidden_server, tmp_path, monkeypatch):
    """影片下載完、音訊被拒一次後續傳：進度從中斷處繼續，不從 0% 重來；影片不重新下載。"""
    from yt_media_tool.core import downloader as downloader_mod

    monkeypatch.setattr(downloader_mod, "FORBIDDEN_RETRY_DELAY", 0)
    handler, base, root = forbidden_server
    handler.rules["a140.m4a"] = lambda n: 403 if n == 1 else None
    seen = []
    _formats_downloader(base, root, ["a140.m4a", "v137.mp4"]).download(
        task("u", tmp_path / "out"), CancelToken(), lambda u: seen.append(u.progress))
    values = [p for p in seen if p]
    assert len(values) > 5 and all(b >= a - 1 for a, b in itertools.pairwise(values)), values
    assert [r for r in handler.requests if r[0] == "v137.mp4"] == [("v137.mp4", 0)]


def test_cancel_during_long_mp3_conversion_is_immediate(media_server, real_downloader, tmp_path):
    """長音訊轉 MP3 時按取消要立即停止（原本要等整首轉完：40 分鐘的音訊約 30 秒）；
    同時進行的另一個任務不受影響。"""
    from yt_media_tool.core.downloader import CancelToken

    token, pressed = CancelToken(), []

    def on_progress(update):
        if update.stage == "MP3 轉檔中" and not pressed:
            pressed.append(None)

            def press():
                pressed[0] = time.monotonic()
                token.cancel("user")

            threading.Timer(0.3, press).start()

    other = []
    out, other_out = tmp_path / "a", tmp_path / "b"
    thread = threading.Thread(target=lambda: other.append(real_downloader.download(
        task(f"{media_server['slow']}/sample.mp4", other_out, MediaFormat.MP3, "192", task_id=2), CancelToken(),
        lambda u: None)))
    thread.start()
    with pytest.raises(DownloadCancelledError):
        real_downloader.download(task(f"{media_server['fast']}/long.wav", out, MediaFormat.MP3, "320"),
                                 token, on_progress)
    elapsed = time.monotonic() - pressed[0]
    assert elapsed < 4, elapsed
    assert list(out.iterdir()) == []
    thread.join(30)
    assert other and other[0].output_path.is_file()


def _audio_packets(path):
    """音訊封包內容的雜湊：重新壓縮過就會不同。"""
    return subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy",
                           "-f", "streamhash", "-hash", "md5", "-"], capture_output=True, text=True, check=True).stdout


@pytest.mark.parametrize("source", ["audio.m4a", "sample.mp4"])
def test_m4a_keeps_original_audio_without_reencoding(media_server, real_downloader, tmp_path, source):
    from urllib.request import ProxyHandler, build_opener

    url = f"{media_server['fast']}/{source}"
    original = tmp_path / "來源"
    original.write_bytes(build_opener(ProxyHandler({})).open(url).read())
    stages = []
    result = real_downloader.download(task(url, tmp_path / "out", MediaFormat.M4A, "original"), CancelToken(),
                                      lambda u: stages.append(u.stage))
    assert result.output_path.suffix == ".m4a"
    assert result.media_info.audio_codec == "aac" and not result.media_info.has_video
    assert _audio_packets(result.output_path) == _audio_packets(original)
    assert result.actual_quality.startswith("M4A 原始音質（約 ") and "未重新壓縮" in result.actual_quality
    assert "存成 M4A 中" in stages and "MP3 轉檔中" not in stages


def test_m4a_converted_source_is_reported(media_server, real_downloader, tmp_path):
    """影片沒有 AAC 音訊時要轉換：必須說清楚，不可標示成原始音質。"""
    result = real_downloader.download(task(f"{media_server['fast']}/opus.webm", tmp_path, MediaFormat.M4A, "original"),
                                      CancelToken(), lambda u: None)
    assert result.output_path.name == "opus.m4a" and result.media_info.audio_codec == "aac"
    assert "原始音質" not in result.actual_quality
    assert "已由 OPUS" in result.actual_quality and "轉換" in result.actual_quality
