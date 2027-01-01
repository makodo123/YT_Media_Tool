"""發行設定的一致性檢查：版本號、安裝程式設定與程式碼中的名稱必須一致。"""

import re
import tomllib
from pathlib import Path

import pytest

from yt_media_tool import APP_ID, __version__
from yt_media_tool.utils.win_job import APP_MUTEX_NAME, SETUP_MUTEX_NAME

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8-sig")


def test_version_is_consistent_everywhere():
    bat = (ROOT / "scripts" / "build_exe.bat").read_text(encoding="utf-8")
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert re.search(r'set "VERSION=([^"]+)"', bat).group(1) == __version__
    assert pyproject["project"]["version"] == __version__


def test_release_notes_describe_current_version():
    """Release 頁面的說明取自 docs/RELEASE_NOTES.md：每次升版都要在「最近更新」寫這一版改了什麼。"""
    notes = (ROOT / "docs" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    recent = notes.split("## 最近更新", 1)[1].split("\n## ", 1)[0]
    first = re.search(r"^### v(\d+\.\d+\.\d+)", recent, re.MULTILINE)
    assert first and first.group(1) == __version__, "請在 RELEASE_NOTES.md「最近更新」最上面加上這一版的說明"


def test_official_release_hides_superseded_betas():
    """正式版發布後，舊的 beta 改成草稿（不是刪除）；beta 本身發布時不執行，也不受「已發布，略過」影響。"""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    step = workflow.split("- name: 隱藏已被正式版取代的預先發行版本", 1)[1].split("\n      - name:", 1)[0]
    assert "if: ${{ !contains(env.RELEASE_TAG, '-') }}" in step and "RELEASE_EXISTS" not in step
    assert "continue-on-error: true" in step  # 隱藏失敗不影響已完成的發布
    assert "-F draft=true" in step and "DELETE" not in step.upper().replace("DELETED", "")
    assert "-gt $official" in step  # 比正式版新的 beta 不隱藏


def test_release_recovers_from_half_created_release():
    """建立 Release 中途失敗會留下草稿：正式版的草稿刪除後重新發布；beta 的草稿是刻意隱藏的，視為已發布。"""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    check = workflow.split("- name: 檢查是否已發布", 1)[1].split("\n      - name:", 1)[0]
    create = workflow.split("- name: 建立 GitHub Release", 1)[1].split("\n      - name:", 1)[0]
    for step in (check, create):
        assert "--json isDraft" in step and "gh release delete" in step and 'Contains("-")' in step
    assert "::error title=建立 Release 失敗::" in create


def _pins(path: Path) -> dict[str, str]:
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", line):
            pins[re.sub(r"[-_.]+", "-", m.group(1)).lower()] = m.group(2)
    return pins


def test_lock_file_matches_requirements():
    """requirements-lock.txt（含 SHA256）必須與 requirements*.txt 的固定版本一致，且每個套件都有雜湊。"""
    lock = _pins(ROOT / "requirements-lock.txt")
    for name in ("requirements.txt", "requirements-dev.txt"):
        for pkg, version in _pins(ROOT / name).items():
            assert lock.get(pkg) == version, f"{name} 的 {pkg}=={version} 與鎖定檔不同，請重新產生鎖定檔"
    blocks = re.split(r"\n(?=[A-Za-z])", (ROOT / "requirements-lock.txt").read_text(encoding="utf-8"))
    for block in blocks:
        if re.match(r"^[A-Za-z]", block):
            assert "--hash=sha256:" in block, block.splitlines()[0]
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    for spec in pyproject["project"]["dependencies"] + pyproject["project"]["optional-dependencies"]["dev"]:
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==(.+)$", spec)
        assert m, spec
        assert lock.get(re.sub(r"[-_.]+", "-", m.group(1)).lower()) == m.group(2), spec


def test_ci_installs_hash_locked_and_pinned_tools():
    """供應鏈：CI 與發布只用含雜湊的鎖定檔安裝套件、固定 choco 套件版本、不在 .git/config 留下 token。"""
    for name in ("windows-ci.yml", "release.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        installs = re.findall(r"pip install [^\n]*", text)
        assert installs and all("--require-hashes -r requirements-lock.txt" in line for line in installs), name
        assert all("--version " in line for line in re.findall(r"choco install [^\n]*", text)), name
        assert "./scripts/install_innosetup.ps1" in text and "choco install innosetup" not in text, name
    for path in (ROOT / ".github" / "workflows").glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert text.count("actions/checkout@") == text.count("persist-credentials: false"), path.name
    setup = (ROOT / "scripts" / "setup_windows.bat").read_text(encoding="utf-8")
    assert "--require-hashes -r requirements-lock.txt" in setup and "-r requirements-dev.txt" not in setup


def test_ffmpeg_manifest_has_matching_mirror():
    """原始的每日建置約兩週後會被刪除：manifest 必須有同檔名的副本網址，且 fetch_ffmpeg.ps1 會改用副本並核對 SHA256。"""
    import json

    manifest = json.loads((ROOT / "packaging" / "ffmpeg_manifest.json").read_text(encoding="utf-8"))
    name = manifest["url"].rsplit("/", 1)[1]
    assert manifest["mirror_url"] == f"https://raw.githubusercontent.com/makodo123/YT_Media_Tool/ffmpeg-mirror/{name}"
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["sha256"])
    assert manifest["checksum_url"].rsplit("/", 1)[0] == manifest["url"].rsplit("/", 1)[0]  # 同一個 release
    script = (ROOT / "scripts" / "fetch_ffmpeg.ps1").read_text(encoding="utf-8-sig")
    fallback = script.index("$Manifest.mirror_url")
    assert fallback < script.index("$Hash = Get-Sha256 $ZipPath")  # 副本下載後一樣核對 SHA256
    workflow = (ROOT / ".github" / "workflows" / "ffmpeg-mirror.yml").read_text(encoding="utf-8")
    assert "sha256sum -c" in workflow and "packaging/ffmpeg_manifest.json" in workflow


def test_installer_names_match_code():
    assert re.search(r"^AppMutex=(.+)$", ISS, re.M).group(1).strip() == APP_MUTEX_NAME
    assert re.search(r"^SetupMutex=(.+)$", ISS, re.M).group(1).strip() == SETUP_MUTEX_NAME
    assert re.search(r'#define AppDataFolder "([^"]+)"', ISS).group(1) == APP_ID
    assert re.search(r'#define AppExeName "([^"]+)"', ISS).group(1) == "YT_Media_Tool.exe"
    assert "OutputBaseFilename=YT_Media_Tool-{#AppVersion}-win64-setup" in ISS


def test_installer_files_are_utf8_with_bom():
    for name in ("installer.iss", "installer_notice.txt", "ChineseTraditional.isl"):
        data = (ROOT / "packaging" / name).read_bytes()
        assert data.startswith(b"\xef\xbb\xbf"), name
        assert b"\r\n" in data, name


def render_version_info() -> str:
    template = (ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")
    numbers = [int(p) for p in re.findall(r"\d+", __version__)[:3]]
    return template.replace("$VERSION_TUPLE$", repr(tuple(numbers + [0] * (4 - len(numbers))))) \
                   .replace("$VERSION$", __version__)


def test_version_info_template_has_no_hardcoded_version():
    rendered = render_version_info()
    assert "$" not in rendered.split("\n", 2)[2]
    assert f"'{__version__}'" in rendered


def test_version_info_template_renders_valid_resource(tmp_path):
    pytest.importorskip("pefile")  # PyInstaller 只在 Windows 安裝 pefile
    from PyInstaller.utils.win32 import versioninfo

    path = tmp_path / "version_info.txt"
    path.write_text(render_version_info(), encoding="utf-8")
    assert __version__ in str(versioninfo.load_version_info_from_text_file(str(path)))


def test_build_installer_command(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_installer", ROOT / "scripts" / "build_installer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.read_version() == __version__
    cmd = module.iscc_command(Path("C:/Inno/ISCC.exe"), "9.9.9")
    assert cmd[1] == "/DAppVersion=9.9.9" and cmd[-1].endswith("installer.iss")
    setup = tmp_path / "x-setup.exe"
    setup.write_bytes(b"abc")
    digest = module.write_sha256(setup)
    assert (tmp_path / "x-setup.exe.sha256").read_text(encoding="ascii") == f"{digest}  x-setup.exe\n"


def test_docs_state_bundled_ffmpeg_version():
    """發行說明（也附在安裝包中）與第三方授權說明的 FFmpeg 版本，必須是實際隨附的版本。"""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    version = json.loads((root / "packaging" / "ffmpeg_manifest.json").read_text(encoding="utf-8-sig"))["version"]
    assert f"FFmpeg / FFprobe {version}（" in (root / "docs" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert f"| FFmpeg / FFprobe | {version}（" in (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")


def test_readme_links_work_outside_the_repository():
    """README 會附在安裝包中，那裡沒有 docs 資料夾，授權檔也叫 LICENSE.txt：連結要用完整網址或頁內錨點。"""
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    assert links and [link for link in links if not link.startswith(("https://", "#"))] == []


def test_workflow_actions_are_pinned_to_commits():
    """標籤（@v5）可以被改指向別的程式碼；發布流程有寫入權限，必須固定到 commit。"""
    import re
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    used = [line for f in folder.glob("*.yml") for line in re.findall(r"uses:\s*(\S+)", f.read_text(encoding="utf-8"))]
    assert used and [u for u in used if not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u)] == []


def test_theme_images_are_packaged():
    """樣式用到的圖檔必須存在，而且會放進發行檔。"""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    theme = (root / "src" / "yt_media_tool" / "gui" / "theme.py").read_text(encoding="utf-8")
    images = set(re.findall(r'"(\w+\.png)"', theme))
    spec = (root / "packaging" / "yt_media_tool.spec").read_text(encoding="utf-8")
    assert images == {"check.png", "arrow_down.png"}
    assert all((root / "assets" / name).is_file() and f'"{name}"' in spec for name in images)


def test_python_version_has_one_source():
    """Python（含 OpenSSL）會隨附在發行檔：各處的版本必須與 .python-version 相同。"""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    pinned = (root / ".python-version").read_text(encoding="utf-8").strip()
    series = pinned.rsplit(".", 1)[0]
    assert re.fullmatch(r"3\.\d+\.\d+", pinned)
    assert f"| Python | {pinned} |" in (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert f"- Python {pinned}（" in (root / "docs" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert f'requires-python = ">={series},' in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert f"--python-version {series} " in (root / "requirements-lock.txt").read_text(encoding="utf-8")
    assert f"py -{series} " in (root / "scripts" / "setup_windows.bat").read_text(encoding="utf-8")
    for workflow in (root / ".github" / "workflows").glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        assert text.count("actions/setup-python@") == text.count("python-version-file: .python-version"), workflow.name


def test_component_check_detects_discontinued_python():
    """某系列不再提供 Windows 版本時要提醒（3.12 停在 3.12.10，v2.14.0 以前因此隨附過時的 OpenSSL）。"""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "check_components.py"
    spec = importlib.util.spec_from_file_location("check_components", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def release(version, *platforms):
        return {"version": version, "stable": True, "files": [{"platform": p, "arch": "x64"} for p in platforms]}

    old = [release("3.12.16", "linux"), release("3.12.10", "linux", "win32"), release("3.12.9", "win32")]
    assert "停止提供 Windows 版本" in module.python_problems("3.12.10", old)[0]
    assert module.python_problems("3.14.11", [release("3.14.11", "linux", "win32")]) == []
    assert "有新版 3.14.12" in module.python_problems("3.14.11", [release("3.14.12", "linux", "win32")])[0]


def test_qt_network_is_not_used():
    """發行檔已排除 Qt 網路元件（避免帶入版本不受控制的 OpenSSL）：程式不可使用 QtNetwork。"""
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "src"
    assert [p.name for p in source.rglob("*.py") if "QtNetwork" in p.read_text(encoding="utf-8")] == []


def test_innosetup_is_verified_before_running():
    """產生安裝程式的工具：版本固定，執行前先核對雜湊與數位簽章。"""
    data = (ROOT / "scripts" / "install_innosetup.ps1").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")  # Windows PowerShell 5.1 沒有 BOM 時會把中文讀成亂碼
    text = data.decode("utf-8-sig")
    version = re.search(r'\$Version = "(6\.\d+\.\d+)"', text).group(1)
    assert f'$Tag = "is-{version.replace(".", "_")}"' in text
    assert re.search(r'\$Sha256 = "[0-9a-f]{64}"', text)
    run = text.index("Start-Process")
    assert text.index("$actual -ne $Sha256") < run and text.index("Get-AuthenticodeSignature") < run


def test_stability_check_shards_cover_every_run():
    """CI 分成多台主機執行：合起來不可少跑任何一次，且設定的份數要一致。"""
    import importlib.util

    spec = importlib.util.spec_from_file_location("stability_check", ROOT / "scripts" / "stability_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    everything = module.plan(12, 6)
    shards = [module.plan(12, 6, f"{i}/3") for i in (1, 2, 3)]
    assert len(everything) == 18 and sorted(run for shard in shards for run in shard) == sorted(everything)
    assert [sum(name == "GUI" for name, _ in shard) for shard in shards] == [2, 2, 2]
    for bad in ("0/3", "4/3", "3", "a/b"):
        with pytest.raises(ValueError):
            module.plan(12, 6, bad)
    ci = (ROOT / ".github" / "workflows" / "windows-ci.yml").read_text(encoding="utf-8")
    assert "shard: [1, 2, 3]" in ci and "--core 12 --gui 6 --shard ${{ matrix.shard }}/3" in ci
