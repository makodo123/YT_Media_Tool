"""應用程式進入點：初始化日誌、單一執行個體鎖、資料庫與主視窗。"""

from __future__ import annotations

import logging
import os
import sys

from yt_media_tool import APP_DISPLAY_NAME, APP_ID, __version__
from yt_media_tool.utils import paths
from yt_media_tool.utils.logging_utils import setup_logging
from yt_media_tool.utils.win_job import create_app_mutex, kill_children_on_exit

log = logging.getLogger(__name__)

# 裝回舊版時，較新版本建立的資料無法開啟；直接告訴使用者該怎麼做（網址與 updates.RELEASES_PAGE 相同）
TOO_NEW_DATA_MESSAGE = (
    "這台電腦上的設定與紀錄是由較新版本的 YT Media Tool 建立的，這個版本比較舊，無法開啟。\n\n"
    "請安裝最新版（設定、佇列與歷史紀錄都會保留）：\n"
    "https://github.com/makodo123/YT_Media_Tool/releases/latest"
)

CORRUPT_DATA_MESSAGE = (
    "儲存設定、下載清單與歷史紀錄的資料庫檔案已損毀（例如停電或磁碟錯誤），無法讀取。\n\n"
    "要重新建立嗎？設定會恢復預設值，下載清單與歷史紀錄會清空；\n"
    "已下載的影片與音樂不受影響，損毀的檔案會改名保留。"
)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    paths.harden_executable_search()
    if "--version" in argv:
        print(APP_DISPLAY_NAME)
        return 0
    if "--mcp" in argv:
        # AI 助理（Claude、Codex 等）啟動的 MCP 伺服器：不開視窗、不取得單一執行個體鎖與程式 mutex
        # （否則安裝程式會以為程式正在執行），日誌另寫一個檔案，避免與視窗程式同時輪替同一個檔案
        setup_logging(filename="mcp.log")
        from yt_media_tool import mcp_server

        return mcp_server.run()
    # --smoke-test：建立主視窗、檢查相依元件後自動結束（供打包後驗證用，不會開始任何下載）
    smoke_test = "--smoke-test" in argv
    argv = [a for a in argv if a != "--smoke-test"]
    log_path = setup_logging()
    kill_children_on_exit()
    create_app_mutex()
    log.info("%s 啟動（frozen=%s，Python %s），資料目錄：%s", APP_DISPLAY_NAME, paths.is_frozen(),
             sys.version.split()[0], paths.app_data_dir())
    if "--install-update" in argv:
        # 供 CI 驗證自動更新：與「立即安裝並重新開啟」相同，在已建立 Job Object 與 mutex 的程序中
        # 啟動安裝程式後立即結束，確認安裝程式不會被一併終止、安裝後會重新開啟程式
        from pathlib import Path

        from yt_media_tool.core import updates

        index = argv.index("--install-update")
        print(updates.launch_installer(Path(argv[index + 1])))
        return 0

    from PySide6.QtCore import QLockFile, QThreadPool, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from yt_media_tool.app_context import create_context
    from yt_media_tool.gui.i18n import install_qt_translations
    from yt_media_tool.gui.main_window import MainWindow
    from yt_media_tool.gui.theme import apply_dark_theme
    from yt_media_tool.storage.database import (
        DatabaseCorruptError, DatabaseError, DatabaseTooNewError, set_aside,
    )

    app = QApplication(argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    icon_path = paths.bundle_dir() / "assets" / "app.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    apply_dark_theme(app)
    install_qt_translations(app)

    # 避免兩個執行個體同時操作同一個佇列資料庫
    lock = QLockFile(str(paths.app_data_dir() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.warning(None, APP_DISPLAY_NAME, "YT Media Tool 已在執行中。")
        return 1

    paths.use_private_temp()  # 清除上次異常結束留下的 cookies.txt 副本等
    try:
        try:
            ctx = create_context(start_paused=True)
        except DatabaseCorruptError:
            log.exception("資料庫已損毀")
            answer = QMessageBox.question(None, APP_DISPLAY_NAME, CORRUPT_DATA_MESSAGE)
            if answer != QMessageBox.StandardButton.Yes:
                return 2
            try:
                log.warning("損毀的資料庫已改名保留：%s", set_aside(paths.database_path()))
            except OSError as exc:
                raise DatabaseError(f"無法改名損毀的資料庫：{exc}") from exc
            ctx = create_context(start_paused=True)
    except DatabaseTooNewError:
        log.exception("資料庫是由較新版本建立的")
        QMessageBox.critical(None, APP_DISPLAY_NAME, TOO_NEW_DATA_MESSAGE)
        return 2
    except DatabaseError as exc:
        log.exception("資料庫初始化失敗")
        QMessageBox.critical(None, APP_DISPLAY_NAME, f"無法開啟資料庫：\n{exc}\n\n記錄檔：{log_path}")
        return 2

    # 上次被強制結束時留在下載資料夾的暫存檔（在背景處理：網路磁碟沒連線時可能要等一下）
    import threading

    from yt_media_tool.core.downloader import clean_stale_temp_dirs

    threading.Thread(target=clean_stale_temp_dirs, args=(ctx.download_folders(),),
                     name="clean-stale-temp", daemon=True).start()

    window = MainWindow(ctx)
    window.show()
    if smoke_test:
        report = window.dependency_report()
        log.info("smoke test 相依元件：\n%s", report)
        print(report)
        QTimer.singleShot(1500, window.close)
    else:
        window.restore_queue(ask=True)
        if ctx.settings.check_updates:
            # 啟動後稍候再檢查，不影響開啟速度；只在實際啟動程式時執行（不在測試或 smoke test 中連網）
            QTimer.singleShot(3000, window.check_for_updates)
    code = app.exec()
    own_temp = list(paths.private_temp_dir().iterdir())  # 解除鎖定前先記下：之後可能已有重新開啟的程式在使用
    lock.unlock()
    log.info("程式結束，代碼 %s", code)
    if not QThreadPool.globalInstance().waitForDone(1500):
        # 例如正在讀取播放清單、檢查新版本時關閉：Qt 會等背景工作做完（網路逾時可能好幾分鐘）才讓程序結束，
        # 期間工作管理員仍看得到程式、安裝程式也會以為還在執行。資料已在關閉視窗時存好，直接結束
        log.info("背景工作尚未完成，直接結束程序")
        paths.clear_private_temp(own_temp)  # os._exit 不會執行背景工作的清理：登入資訊的副本在這裡刪除
        logging.shutdown()
        os._exit(code)
    return code
