# YT Media Tool 交接文件

> 更新時間：2027-01-02（正式版 v2.16.0，使用者確認安裝無誤；目前沒有進行中的開發）｜儲存庫：https://github.com/makodo123/YT_Media_Tool （分支 `main`，最新 commit 見 `git log`）
> 使用者以**繁體中文**溝通，請全程使用繁體中文回覆，說明技術選項時用淺白比喻（使用者偏好見附錄 A）。

本文件分五大項：**1. 任務目標**、**2. 已完成的內容與修改的檔案**、**3. 關鍵決定與原因**、
**4. 還沒做的下一步**、**5. 不要碰的地方與已知的雷**；附錄為使用者偏好與常用指令。

---

## 1. 這個任務的目標

從零建立並持續維護 Windows 桌面程式 **YT Media Tool**（繁體中文介面、深色主題），並以 GitHub Releases 發布。

- YouTube 單一 / 多網址批次下載；MP4（720p / 1080p / 最高可用解析度）與 MP3（128 / 192 / 320 kbps）
- 下載佇列：即時進度、速度、剩餘時間、單筆 / 全部取消、失敗重試、清除已完成、重開程式恢復未完成任務、並行 1–3 筆
- FFmpeg 合併與轉檔，SQLite 保存佇列 / 歷史 / 設定，PyInstaller one-folder EXE ＋ Inno Setup 安裝程式
- 技術：Python 3.14（版本見 `.python-version`）、PySide6、yt-dlp（Python API）、FFmpeg / FFprobe、SQLite、PyInstaller、Inno Setup、pytest
- **限制（原始規格，不可違反）**：只下載有權利或獲授權的內容；**不得實作 DRM 或存取限制規避**；
  不得把使用者輸入拼成 shell 指令；資料寫在 `%LOCALAPPDATA%\YT_Media_Tool`，不可寫入程式目錄；同名檔案不可覆蓋。
- 原始需求規格的完整內容在第一次對話中；README.md 的「功能」（四張表：下載、歌名與檔案整理、下載佇列與紀錄、更新與設定）涵蓋全部功能（含後續新增）。

使用者詢問「還能做什麼實用小工具」後，選了「本機檔案轉 MP3」與「產生播放清單檔」（v2.5.0），之後又選了「歌名自動整理」與「自動下載並安裝更新」（v2.6.0），再選了「整理舊檔案的歌名」（v2.7.0）。
v2.7.1 是修正版：第一次實機自動更新（v2.6.0 → v2.7.0）失敗，找出原因並修正。
之後第三次「實用小工具」建議中，使用者選了「播放清單同步」「已下載過提醒」「只下載片段」「選歌時先看整理後歌名」（v2.8.0）。
v2.8.1 改善自動更新的使用體驗：GitHub 查詢額度用完時改用網頁判斷新版；「檢查新版本」改為更新視窗，檢查、下載進度、安裝與成功 / 失敗都看得到，失敗原因白話顯示（使用者要求「不要讓使用者去看 log」）。

最近幾輪的工作方式：使用者要求「**以使用者角度檢查文字與功能（及是否可新增功能）**」→ 修正並發測試版 →
使用者實機測試回報 → 修正 → 使用者確認後發正式版。

---

## 2. 目前已經完成什麼、改了哪些檔

### 2.1 目前狀態

- **最新正式版 `v2.16.0`**（標示為 Latest）：2027-01-02 發布（23e7238；程式碼同使用者實測無誤的 `v2.16.0-beta.2`，之後只改測試與 handoff；release run 53237409515），4 個附件與 `.sha256` 已核對，zip 已拆開檢查；**使用者安裝正式版後確認無誤**；beta.1、beta.2 已自動隱藏。內容：MP4＋M4A、私人影片不再預設勾選、清除紀錄不再停住。
- 前一版 `v2.15.1`：2027-01-01 發布（774a1dc；程式碼同使用者實測無誤的 `v2.15.1-beta.1`，之後只改 handoff；release run 53073075720），4 個附件與 `.sha256` 已核對，zip 已拆開檢查；**使用者安裝正式版後確認無誤**；v2.15.1-beta.1 已自動隱藏。內容：刪除紀錄時確實抹除、Inno Setup 6.7.4。
- 前一版 `v2.15.0`：2026-12-31 發布（de447f0；程式碼同使用者實測無誤的 `v2.15.0-beta.1`，之後只改 handoff；release run 52881834667），4 個附件與 `.sha256` 已核對，zip 已拆開檢查；**使用者安裝正式版後確認無誤**；v2.15.0-beta.1 已自動隱藏。GitHub 簡介已加上 M4A 原始音質。內容：M4A 原始音質、歷史紀錄多選、資料庫 v4。
- 前一版 `v2.14.1`：2026-12-25 發布（07d547a；程式碼同使用者實測無誤的 `v2.14.1-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對，zip 已拆開檢查；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.14.1-beta.1（已確認公開頁面看不到）。內容：安全性更新（Python 3.14.11、OpenSSL 3.5.10、排除建置主機帶入的檔案）。
- 前一版 `v2.14.0`：2026-12-24 發布（c7aae7e；程式碼同使用者實測無誤的 `v2.14.0-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.14.0-beta.1（已確認公開頁面看不到）。內容：介面調整（小視窗、佇列按鈕、空白提示、設定分頁）。
- 前一版 `v2.13.1`：2026-12-24 發布（87e1e63；程式碼同使用者實測無誤的 `v2.13.1-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.13.1-beta.1（已確認公開頁面看不到）。內容：只記住清單、全部略過、清單檔被鎖住時補寫、「全部完成」判斷修正。
- 前一版 `v2.13.0`：2026-12-23 發布（fb47fa6；程式碼同使用者實測無誤的 `v2.13.0-beta.1`，之後只改測試、CI、README 與 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.13.0-beta.1（已確認公開頁面看不到）。內容：檢查播放清單的新歌、MP4＋MP3 同時下載、優先下載。
- 前一版 `v2.12.5`：2026-12-23 發布（4fbaaae；程式碼同使用者實測無誤的 `v2.12.5-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.12.5-beta.1（已確認公開頁面看不到）。內容：安全審查修正、FFmpeg n9.1-55、Deno 2.9.10。
- 前一版 `v2.12.4`：2026-12-22 發布（2dda7b3；程式碼同使用者實測無誤的 `v2.12.4-beta.1`，之後只改 README、發行說明、pyproject 描述、測試與 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.12.4-beta.1（已確認公開頁面看不到）。內容：再一輪全面審查修正。
- 前一版 `v2.12.3`：2026-12-22 發布（0489ad4；程式碼同使用者實測無誤的 `v2.12.3-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.12.3-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：轉檔 / 合併 / 只下載片段時取消立即停止。
- 前一版 `v2.12.2`：2026-12-22 發布（fc005b2；程式碼同使用者實測無誤的 `v2.12.2-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.12.2-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：第二輪全面審查修正（見 v2.12.2 段落）。
- 前一版 `v2.12.1`：2026-12-14 發布（e114db0；程式碼同使用者實測無誤的 `v2.12.1-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.12.1-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：「說明 → 開啟記錄檔資料夾」。
- 前一版 `v2.12.0`：2026-12-14 發布（d13b64d；程式碼同使用者實測無誤的 `v2.12.0-beta.4`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.11.6-beta.1 與 v2.12.0-beta.1～beta.4（公開 Releases 頁面只剩正式版，已確認）。內容：開啟時儲存資料夾被刪除 → 清除清單與紀錄、已刪除檔案的已完成項目自動移除、整體進度只算這一批、下載途中 403 自動重新連線並從中斷處繼續（同一格式被拒 2 次改用其他格式）、v2.11.6 資安更新（yt-dlp 2026.12.12、Deno 2.9.9、PySide6 6.12.1、雜湊鎖定檔、CI 加固）。
- 前一版 `v2.11.5`：2026-12-11 發布（6216f47；程式碼同使用者實測無誤的 `v2.11.5-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.11.4-beta.1 與 v2.11.5-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：yt-dlp 2026.12.6 + ejs 0.9.0（修正下載 HTTP 403）、整體進度條註明不計失敗 / 取消。
- 前一版 `v2.11.3`：2026-12-09 發布（53a6df1；程式碼同使用者實測無誤的 `v2.11.3-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.11.3-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：強制結束留下的暫存檔在下次開啟時清除、MCP 參數型別錯誤回覆清楚說明。
- 前一版 `v2.11.2`：2026-12-04 發布（97d3747；程式碼同使用者實測無誤的 `v2.11.2-beta.1`，之後只改 handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**；發布時自動隱藏了 v2.11.2-beta.1（公開 Releases 頁面只剩正式版，已確認）。內容：直播不下載、執行檔不從目前資料夾尋找、保留檔名、FFmpeg 9.1（含 ffmpeg-mirror 副本）。
  https://github.com/makodo123/YT_Media_Tool/releases/tag/v2.11.2
- 前一個正式版 `v2.11.1`：2026-11-30 發布（e46af07；程式碼同使用者實測無誤的 `v2.11.1-beta.1`，之後只改 release.yml、README、handoff），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**。內容：速度上限依正在下載的任務分配。
  https://github.com/makodo123/YT_Media_Tool/releases/tag/v2.11.1
- **舊的 beta 已全部改成草稿（隱藏）**：發布 v2.11.1 時「隱藏已被正式版取代的預先發行版本」步驟隱藏了 33 個 beta（v2.0.0-beta.1～v2.11.1-beta.1）；公開的 Releases 頁面只剩正式版（已確認）。注意：本環境經代理呼叫 GitHub API 時，列表仍會看到這些草稿，要以網頁或 `releases/tags/<tag>`（草稿回 404）確認。
- 前一個正式版 `v2.11.0`：2026-11-26 發布（0e95b27，程式碼同使用者實測無誤的 `v2.11.0-beta.1`，之後只改 handoff.md；同時下載上限 3 → 5），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**。
  https://github.com/makodo123/YT_Media_Tool/releases/tag/v2.11.0
- 前一個正式版 `v2.10.1`：2026-11-26 發布（0770837，程式碼同使用者實測無誤的 `v2.10.1-beta.1`，之後只改 handoff.md），4 個附件與 `.sha256` 已核對；**使用者安裝正式版後確認無誤**。
  https://github.com/makodo123/YT_Media_Tool/releases/tag/v2.10.1
- 前一個正式版 `v2.10.0`（a143ac2）：AI 助理（MCP）＋自動下載頻道白名單，使用者實測無誤。
- v2.8.1 的程式碼與使用者實測無誤的 `v2.8.1-beta.2`（d81de15）相同，之後只改 handoff.md。內容：GitHub API 額度用完時改用 Releases 網頁（beta.1）、更新視窗與更新結果顯示（beta.2）。
- **自動更新已在實機確認成功（C27）**：使用者從已安裝的 v2.8.0 按「立即安裝並重新開啟」，自動更新到 v2.8.1 並重新開啟，回報沒問題（2026-11-01）。
  v2.6.0 / v2.7.0 的自動更新有錯（Job Object），v2.7.1 修正；這些舊版的使用者需手動安裝一次新版。
- v2.8.1 發布後只改了文件：README 依使用者要求「以使用者角度」重寫（22f06c0，見 2.3）；README 不影響程式，未發新版本，下次發版時會隨發行檔帶入。
- `v2.8.2-beta.1`（2867f8f）使用者實測下載無誤，已以 `v2.8.2` 發布正式版。
- `v2.9.0-beta.1`（9714bb9）使用者實測無誤，已以 `v2.9.0` 發布正式版（新增「說明 → 使用說明」，見 2.3）；目前沒有進行中的開發。內容為第四次「使用者角度檢查」的修正（見 2.3）；實測無誤後以 `v2.8.2` 發布正式版（程式碼不必再改），屆時可順便從 v2.8.1 自動更新驗證 C27b。
- v2.8.0（a213573）的程式碼與 `v2.8.0-beta.1`（b342233）相同；兩者皆實測無誤。
- v2.7.1（自動更新修正）的程式碼與 `v2.7.1-beta.1`（86fa6ac）相同；兩者皆實測無誤。
- **第一次實機自動更新（v2.6.0 → v2.7.0）失敗**：使用者回報「點選立即安裝並重新開啟後沒開啟且版本還是卡在 2.6.0」。
  原因與修正見 2.3 的 v2.7.1；Windows CI 新增的「程式內自動更新」端到端測試通過；`v2.7.1-beta.1` 與 `v2.7.1` 使用者手動安裝實測無誤。
  已安裝 v2.6.0 / v2.7.0 的使用者**必須手動安裝 v2.7.1 一次**（錯誤在舊版自己的程式碼裡，舊版無法自行更新成功）。
- v2.7.0 開發中使用者回報與修正：beta.1 → 安裝說明「%LOCALAPPDATA%」不白話、選「Mix - …」資料夾「沒反應」（實為檔案已整理好、資料夾名稱亂）→ beta.2 修正；beta.2 實測無誤。
- v2.6.0 開發中使用者回報與修正：beta.1 → YouTube「合輯」（`list=RD…`）讀不到「This playlist type is unviewable」（beta.2 修正）；
  beta.2 → MP4 沒有整理歌名、「[ 歌名 ] 5525版 Official Stage Video | 說明」與「周深《歌名》_ 描述」整理不對（beta.3 修正）；beta.3 實測無誤。
- v2.8.1 開發中使用者回報與修正：beta.1 →「按下檢查更新應該跳出視窗、要有進度條，成功或失敗都要顯示，不要讓使用者去看 log」→ beta.2 新增更新視窗；beta.2 實測無誤。
  測試自動更新時曾把 v2.7.1 直接裝在 v2.8.0-beta.1 上 → 「資料庫版本 3 比程式支援的版本 2 新」（預期中的降版保護），以及 GitHub API「rate limit exceeded」（促成 beta.1 的備用查詢）。
- 使用者實測紀錄：v2.1.0（下載、cookies、MP4 / MP3、批次移除、總進度、安裝 / 升級 / 解除安裝）、v2.1.2、
  v2.2.0-beta.2、v2.2.0、v2.3.0-beta.1、v2.3.0、v2.4.0-beta.1、v2.4.0、v2.5.0-beta.2、v2.5.0、v2.6.0-beta.3、v2.6.0、v2.7.0-beta.2、v2.7.1-beta.1、v2.7.1、v2.8.0-beta.1、v2.8.1-beta.2、v2.8.1、v2.8.2-beta.1、v2.8.2、v2.9.0-beta.1、v2.9.0、v2.9.1-beta.1、v2.9.2-beta.1、v2.9.2、v2.9.3-beta.1、v2.10.0-beta.3（含 AI 助理與自動下載頻道）、v2.10.0 皆回報無誤。
- 測試：506 個通過＋1 個僅 Windows 執行（單元、GUI、以本機 HTTP 伺服器搭配真實 yt-dlp / FFmpeg 的整合測試；不連線 YouTube）。

### 2.2 發行紀錄（新 → 舊）

| 版本 | commit | 狀態 |
|---|---|---|
| v2.12.4-beta.1 | 7cf1cc9 | 預先發行；再一輪全面審查修正；setup.exe 109.4 MB（`211c1dc3…b046c826`）、zip 148.9 MB（`cc34e878…2b9e7680`），sha256 已核對；使用者確認安裝沒問題 |
| v2.12.5-beta.1 | 476240e | 預先發行；安全審查修正、FFmpeg n9.1-55、Deno 2.9.10；setup.exe 109.5 MB（`79149ec8…fd91553c`）、zip 148.9 MB（`6bb37c4a…f9fb4916`），sha256 已核對；使用者確認安裝沒問題 |
| v2.13.0-beta.1 | 3da2b94 | 預先發行；檢查播放清單的新歌、MP4＋MP3、優先下載；setup.exe 109.5 MB（`715b9370…7f929bf2`）、zip 148.9 MB（`1e94fa91…a2154b47`），sha256 已核對；使用者確認安裝沒問題 |
| v2.13.1-beta.1 | e742a92 | 預先發行；只記住清單、清單檔被鎖住時補寫；setup.exe 109.5 MB（`895e81fc…5bfdb4e9`）、zip 148.9 MB（`bbdd2a39…20f51b9f`），sha256 已核對；使用者確認安裝沒問題 |
| v2.14.0-beta.1 | 2cbdd43 | 預先發行；介面調整；setup.exe 109.5 MB（`1fa222d7…878194d7`）、zip 148.9 MB（`8831d607…408a28ed`），sha256 已核對；使用者確認安裝沒問題 |
| **v2.16.0** | 23e7238 | **正式版（Latest）**；程式碼同 v2.16.0-beta.2；setup.exe 108.6 MB（`168aaaa4…b187eaf0`）、zip 149.7 MB（`a54bb139…e1076ed7`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| v2.16.0-beta.2 | c170687 | 預先發行；MP4＋M4A 改為獨立選項、下載字幕移到第二列；CI 53234960625、release run 53235598413；setup.exe 108.6 MB（`c6540191…89710e89`）、zip 149.7 MB（`746bf97f…3a97a31e`），sha256 已核對、zip 已拆開檢查；使用者確認安裝沒問題 |
| v2.16.0-beta.1 | 342c36b | 預先發行；MP4＋M4A、私人影片不再預設勾選、清除紀錄不再停住；CI 53153970850、release run 53155180348；setup.exe 108.6 MB（`c367ef87…bb3ca745`）、zip 149.7 MB（`40f29cb4…379e4765`），sha256 已核對、zip 已拆開檢查；使用者要求把 MP4＋M4A 改成獨立選項，改發 beta.2 |
| **v2.15.1** | 774a1dc | 正式版；程式碼同 v2.15.1-beta.1；setup.exe 108.6 MB（`1a00cc08…06fb92c2`）、zip 149.7 MB（`8c76e458…9f50a45b`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| v2.15.1-beta.1 | 6be3b26 | 預先發行；刪除紀錄確實抹除、Inno Setup 6.7.4；CI 52975787495、release run 52977722621；setup.exe 108.6 MB（`d265ae41…32fbe576`）、zip 149.7 MB（`664bf001…ed3c6da0`），sha256 已核對、zip 已拆開檢查；使用者確認安裝沒問題 |
| **v2.15.0** | de447f0 | 正式版；程式碼同 v2.15.0-beta.1；setup.exe 108.6 MB（`5f88b255…475a0473`）、zip 149.7 MB（`4261e3c6…4dd867e4`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| v2.15.0-beta.1 | c6aa571 | 預先發行；M4A 原始音質、歷史紀錄多選、資料庫 v4；CI 52878244201、release run 52879605442；setup.exe 108.6 MB（`85865f97…d9ab8d6d`）、zip 149.7 MB（`b83aa9e1…abb4a93b`），sha256 已核對、zip 已拆開檢查；使用者確認沒問題 |
| v2.14.1-beta.1 | ae0001c | 預先發行；Python 3.14.11、OpenSSL 3.5.10、排除建置主機帶入的檔案；setup.exe 108.6 MB（`ed66127e…478a3e62`）、zip 149.7 MB（`1f9dcbeb…0518eea0`），sha256 已核對、zip 已拆開檢查；使用者確認安裝沒問題 |
| **v2.14.1** | 07d547a | 正式版；程式碼同 v2.14.1-beta.1；setup.exe 108.6 MB（`36173c10…038c26f0`）、zip 149.7 MB（`97be2a10…4bb0a0ec`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.14.0** | c7aae7e | 正式版；程式碼同 v2.14.0-beta.1；setup.exe 109.5 MB（`647c6949…e747a254`）、zip 148.9 MB（`3c68803b…1881828b`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.13.1** | 87e1e63 | 正式版；程式碼同 v2.13.1-beta.1；setup.exe 109.5 MB（`9c89f237…4ce9ced7`）、zip 148.9 MB（`cc80264c…533596af`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.13.0** | fb47fa6 | 正式版；程式碼同 v2.13.0-beta.1；第三次才發布成功（前兩次被不穩定的測試擋下，沒有發布任何檔案）；setup.exe 109.5 MB（`5de70c0d…489e3877`）、zip 148.9 MB（`12db8b79…cf1381dc`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.12.5** | 4fbaaae | 正式版；程式碼同 v2.12.5-beta.1；setup.exe 109.5 MB（`fabd3b30…c2731551`）、zip 148.9 MB（`c8a7f1b5…dff9c41e`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.12.4** | 2dda7b3 | 正式版；程式碼同 v2.12.4-beta.1；setup.exe 109.4 MB（`ec34c48d…3b5d6eb7`）、zip 148.9 MB（`4a4648cb…7ebcd2e6`），sha256 已核對；**使用者安裝正式版後確認無誤** |
| **v2.12.3** | 0489ad4 | 正式版；程式碼同 v2.12.3-beta.1（之後只改 handoff）；轉檔 / 合併 / 片段下載時取消立即停止；setup.exe 109.4 MB（`6da69f44…0c76b683`）、zip 148.9 MB（`056f2c86…30a3204b`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.12.3-beta.1 | 2a96627 | 預先發行；轉檔 / 合併 / 片段下載時取消立即停止；setup.exe 109.4 MB（`192dab7b…6ed285d1`）、zip 148.9 MB（`a3ae80a4…4179f0e7`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.12.2 | fc005b2 | 正式版；程式碼同 v2.12.2-beta.1（之後只改 handoff）；第二輪全面審查修正；setup.exe 109.4 MB（`894b7050…5e41e843`）、zip 148.9 MB（`6a661447…94bf5b1e`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.12.2-beta.1 | 6ba263c | 預先發行；第二輪全面審查修正；setup.exe 109.4 MB（`89304639…a2709379`）、zip 148.9 MB（`1ddee840…b6e25ee4`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.12.1 | e114db0 | 正式版；程式碼同 v2.12.1-beta.1（之後只改 handoff）；說明 → 開啟記錄檔資料夾；setup.exe 109.4 MB（`4cde92d5…af577b0e`）、zip 148.9 MB（`264acc83…0e819887`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.12.1-beta.1 | fe25104 | 預先發行；說明 → 開啟記錄檔資料夾；setup.exe 109.4 MB（`5b6ad572…754019a5`）、zip 148.9 MB（`884b6cf1…2e8ad03`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.12.0 | d13b64d | 正式版；程式碼同 v2.12.0-beta.4（之後只改 handoff）；儲存資料夾被刪除 / 檔案被刪除時清除紀錄、整體進度只算這一批、403 自動重新連線並從中斷處繼續（同一格式被拒 2 次改用其他格式）、v2.11.6 資安更新；setup.exe 109.4 MB（`358ed5b6…4da8e34a`）、zip 148.9 MB（`46a3ce39…8d6b625`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.12.0-beta.4 | 97eb4a5 | 預先發行；同一格式連續被 403 拒絕時改用其他格式；setup.exe 109.4 MB（`82a3737c…5f774e48`）、zip 148.9 MB（`5344ca63…aaee1303`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.12.0-beta.3 | 1a19095 | 預先發行；下載途中 403 自動重新連線並從中斷處繼續＋修正不穩定測試（第一次發布 49223187817 pytest 失敗未建立，重按後 49224639846 成功）；setup.exe 109.4 MB（`5a200f41…ea361bfb`）、zip 148.9 MB（`c70bbc25…303c52e0`），sha256 已核對；使用者實測仍在音訊開始時 403 → beta.4 |
| v2.12.0-beta.2 | 26d2566 | 預先發行；beta.1 回饋修正：整體進度只算這一批、開啟時移除檔案已被刪除的已完成項目；setup.exe 109.4 MB（`7306f56b…95ec40c5`）、zip 148.9 MB（`42e3873c…64fee42`），sha256 已核對；使用者實測：清單清理正常，回報下載途中 403 → beta.3 |
| v2.12.0-beta.1 | bcd11de | 預先發行；儲存資料夾被刪除時清除下載清單與紀錄＋v2.11.6 資安更新；setup.exe 109.4 MB（`963d26a3…f4587354`）、zip 148.9 MB（`69636271…a4c820`），sha256 已核對；使用者實測回饋兩點，修正後發 beta.2 |
| v2.11.6-beta.1 | d09f1f2 | 預先發行；資安檢查：yt-dlp 2026.12.12、Deno 2.9.9、PySide6 6.12.1 等更新，雜湊鎖定檔、CI 加固、junction 檢查；setup.exe 109.4 MB（`dab3188e…bae2b753`）、zip 148.9 MB（`44830724…5b31c1b8d`），sha256 已核對；未回報實測，內容併入 v2.12.0 |
| v2.11.5 | 6216f47 | 正式版；程式碼同 v2.11.5-beta.1（之後只改 handoff）；含 v2.11.4 的 yt-dlp 2026.12.6 修正 403；setup.exe 108.5 MB（`d6997e60…b10309f3`）、zip 147.5 MB（`dd5f3b4f…3f00a350`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.11.5-beta.1 | 209d4a2 | 預先發行；整體進度註明「不計失敗 N 筆」＋ v2.11.4 的 yt-dlp 更新；setup.exe 108.5 MB（`bf3533a3…a065dbf`）、zip 147.5 MB（`6adbe805…14037b17`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.11.4-beta.1 | ffe73cd | 預先發行；yt-dlp 2026.12.6 + ejs 0.9.0（修正 HTTP 403）；setup.exe 108.5 MB（`77c60c25…e6bf6b95`）、zip 147.5 MB（`bf90d375…6ac1917`），sha256 已核對；**使用者實測 1080p 與重試 720p 皆成功**；不另發正式版（改發 v2.11.5）；已隱藏（草稿） |
| v2.11.3 | 53a6df1 | 正式版；程式碼同 v2.11.3-beta.1（之後只改 handoff）；setup.exe 108.5 MB（`83e20850…efaeeb37`）、zip 147.5 MB（`d7203444…784c52b`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.11.3-beta.1 | aa7bc5f | 預先發行；強制結束留下的暫存檔在下次開啟時清除、MCP 參數型別錯誤；setup.exe 108.5 MB（`8483ca58…beea5a`）、zip 147.5 MB（`6877abcd…a167f`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.11.2 | 97d3747 | 正式版；程式碼同 v2.11.2-beta.1；setup.exe 108.5 MB（`9325215f…24771b`）、zip 147.5 MB（`4abaecbb…ca91aeb`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.11.2-beta.1 | 22d898f | 預先發行；直播不下載、執行檔不從目前資料夾尋找、保留檔名、**FFmpeg 9.1**（原建置被刪除）；setup.exe 108.5 MB（`d50b3d8e…7685e9`）、zip 147.5 MB（`fc3a6572…46b403`），sha256 已核對；**使用者安裝後實測無誤**；已隱藏（草稿） |
| v2.11.1 | e46af07 | 正式版；程式碼同 v2.11.1-beta.1；setup.exe 106.2 MB（`230af661…89de96`）、zip 144.2 MB（`280a2562…d074a7`），sha256 已核對。第一次執行（run 46330340621，commit 1b13f1e）在「建立 GitHub Release」失敗、未發布，原因不明；修改 release.yml 後重跑成功（run 46331232030）；**使用者安裝後確認無誤** |
| v2.11.1-beta.1 | 453c05d | 預先發行；速度上限依正在下載的任務平均分配、設定變更立即生效；setup.exe 106.2 MB（`f1fa2715…7e140f`）、zip 144.2 MB（`a20d95ca…7b6b21`），sha256 已核對；**使用者實測無誤**；已隱藏（草稿） |
| v2.11.0 | 0e95b27 | 正式版；程式碼同 v2.11.0-beta.1；setup.exe 106.2 MB（`57fa440d…e90123`）、zip 144.2 MB（`8cac0fb2…8ccccd`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.11.0-beta.1 | 0c5bc64 | 預先發行；同時下載上限 3 → 5（3 部以上顯示提醒）；setup.exe 106.2 MB（`a1fd60e5…02cf07`）、zip 144.2 MB（`f5cccecf…88b7f0`），sha256 已核對；**使用者安裝後實測無誤** |
| v2.10.1 | 0770837 | 正式版；程式碼同 v2.10.1-beta.1；setup.exe 106.2 MB（`97149afe…c4f774`）、zip 144.2 MB（`dcc2f19d…13b361`），sha256 已核對；**使用者安裝後確認無誤** |
| v2.10.1-beta.1 | 57d179a | 預先發行；AI 助理相關文字修正（停用訊息位置、設定說明、頻道錯誤訊息、FFmpeg 網址）；setup.exe 106.2 MB（`b5408b86…19ab9f`）、zip 144.2 MB（`d8906235…b15647`），sha256 已核對；**使用者實測無誤** |
| v2.10.0 | a143ac2 | 正式版；程式碼同 v2.10.0-beta.3；setup.exe 106.2 MB（`64a7df71…72b081`）、zip 144.2 MB（`8cba6453…d70312`），sha256 已核對；**使用者實測無誤** |
| v2.10.0-beta.3 | f161f6c | 預先發行；AI 助理（MCP）＋一鍵加入設定＋自動下載頻道白名單；setup.exe 106.2 MB（`22728c9c…5e3a70`）、zip 144.2 MB（`300adfb9…162111`），sha256 已核對；**使用者實測無誤** |
| v2.10.0-beta.2 | 6b2665a | 預先發行；AI 助理（MCP）＋一鍵加入 Claude Desktop / Codex 設定；setup.exe 106.2 MB（`40393ab5…e640a6`）、zip 144.2 MB（`ba9cb2d3…02fd56`），sha256 已核對；未實測（由 beta.3 取代） |
| v2.10.0-beta.1 | 04c702d | 預先發行；AI 助理（MCP）；setup.exe 106.2 MB（`6fae51b3…37e01a`）、zip 144.2 MB（`e4f6496a…a215c`），sha256 已核對；未實測（由 beta.2 取代）。使用者按了兩次 Run workflow：第二次（45418101910）在「建立 GitHub Release」因 tag 已存在而失敗，屬預期、不影響已發布的檔案 |
| v2.9.3 | e15eae8 | 正式版；程式碼同 v2.9.3-beta.1；setup.exe 106.1 MB（`dbbcc921…0183fb`）、zip 144.1 MB（`212b11ef…533ebd`），sha256 已核對 |
| v2.9.3-beta.1 | 58a02d7 | 預先發行；重新開啟後已完成任務顯示 100%、FFmpeg 改用 autobuild-2026-11-17-12-40、upload-artifact v6；setup.exe 106.1 MB（`b8af3681…02c458`）、zip 144.1 MB（`72991d7d…aeb532`），sha256 已核對；**使用者實測無誤** |
| v2.9.2 | e2f787d | 正式版；程式碼同 v2.9.2-beta.1；setup.exe 106.2 MB（`2333b0a8…d2c2ec`）、zip 144.2 MB（`24e60a6b…27667d`），sha256 已核對；**使用者實測無誤** |
| v2.9.2-beta.1 | 9e96f32 | 預先發行；安全性強化（cookies 副本位置、安裝前再驗證、純文字顯示）；setup.exe 106.2 MB（`e7516fce…91a236`）、zip 144.2 MB（`5c88b914…98434`），sha256 已核對；**使用者實測無誤** |
| v2.9.1 | a0d706a | 正式版；程式碼同 v2.9.1-beta.1；setup.exe 106.2 MB（`d5b4b38f…4ec815`）、zip 144.2 MB（`38a3d5ee…d939f`），sha256 已核對 |
| v2.9.1-beta.1 | 6330fe2 | 預先發行；第五次使用者角度檢查的修正（貼網址情境）；setup.exe 106.2 MB（`87c4e2da…6187b9a`）、zip 144.2 MB（`7f8974fd…4bc0a7`），sha256 已核對；**使用者實測無誤** |
| v2.9.0 | ffd1a7f | 正式版；程式碼同 v2.9.0-beta.1；setup.exe 106.2 MB（`aa42e611…26c6d5`）、zip 144.2 MB（`26f709a2…abfbb5`），sha256 已核對；**使用者實測無誤** |
| v2.9.0-beta.1 | 9714bb9 | 預先發行；「說明 → 使用說明」（F1）；setup.exe 106.2 MB（`8b202b3d…a23de`）、zip 144.2 MB（`16c61e76…0b4c8`），sha256 已核對；**使用者實測無誤** |
| v2.8.2 | 380395a | 正式版；程式碼同 v2.8.2-beta.1；setup.exe 106.2 MB（`eb9c5836…156bbb`）、zip 144.2 MB（`c410690d…a1b9719`），sha256 已核對；**使用者實測無誤** |
| v2.8.2-beta.1 | 2867f8f | 預先發行；第四次使用者角度檢查的修正；setup.exe 106.2 MB（`2c69df97…c00822`）、zip 144.2 MB（`328236aa…0a7243`），sha256 已核對；**使用者實測無誤** |
| v2.8.1 | b83924b | 正式版；程式碼同 v2.8.1-beta.2；setup.exe 106.2 MB（`b0a4ff23…b0179710`）、zip 144.2 MB（`9c6df7ad…ee70dc4fb`），sha256 已核對；**使用者實測無誤** |
| v2.8.1-beta.2 | d81de15 | 預先發行；更新視窗（檢查 / 下載進度 / 安裝 / 結果）、重新開啟後顯示更新成功或失敗原因；setup.exe 106.2 MB（`a5fb433d…b4af9d21`）、zip 144.2 MB（`318bb9cf…fd4459948`），sha256 已核對；**使用者實測無誤** |
| v2.8.1-beta.1 | 61d1cca | 預先發行；新版本檢查在 API 額度用完時改用 Releases 網頁；setup.exe 106.2 MB（`75558eee…e5926888`）、zip 144.2 MB（`2f31eb7b…09054216`），sha256 已核對；使用者要求更新過程要有視窗與進度 → beta.2 |
| v2.8.0 | a213573 | 正式版；程式碼同 v2.8.0-beta.1；使用者以它實測自動更新到 v2.8.1 成功；setup.exe 106.2 MB（`b6dd5785…be405bcd`）、zip 144.2 MB（`8edc8280…fa84d1b`），sha256 已核對 |
| v2.8.0-beta.1 | b342233 | 預先發行；播放清單同步、已下載過提醒、只下載片段、選歌時的預計檔名；setup.exe 106.2 MB（`5edf5946…f354ffde`）、zip 144.2 MB（`e61115b3…ff818abb`），sha256 已核對；**使用者實測無誤** |
| v2.7.1 | 4f08730 | 正式版；程式碼同 v2.7.1-beta.1；setup.exe 106.2 MB（`375108b7…77e014fb`）、zip 144.2 MB（`47abe6f5…6bdbee75`），sha256 已核對；**使用者實測無誤** |
| v2.7.1-beta.1 | 86fa6ac | 預先發行；自動更新修正（Job Object 延伸旗標、安裝紀錄、失敗提示）；setup.exe 106.2 MB（`cd431120…62c8d0`）、zip 144.2 MB（`17746ef7…f842d8e`），sha256 已核對；Windows CI 程式內自動更新端到端測試通過；**使用者手動安裝實測無誤** |
| v2.7.0 | ce659f2 | 正式版（自動更新有錯，見 v2.7.1）；程式碼同 v2.7.0-beta.2；setup.exe 106.2 MB（`092d10a3…cec8f7e5`）、zip 144.2 MB（`19dd347d…6225140`），sha256 已核對 |
| v2.7.0-beta.2 | d7de925 | 預先發行；合輯資料夾整理、掃描摘要、安裝說明白話；setup.exe 106.2 MB（`1d14c24b…5ea7df0`）、zip 144.2 MB（`8fd0323a…02966ba`），sha256 已核對；**使用者實測無誤** |
| v2.7.0-beta.1 | 88a1fd5 | 預先發行；整理舊檔案的歌名；setup.exe 106.1 MB（`ecc6812c…ade9521`）、zip 144.2 MB（`e9f43a2e…1ac0a1d`），sha256 已核對；使用者回報合輯資料夾與說明文字 → beta.2 |
| v2.6.0 | 28cd087 | 正式版；程式碼同 v2.6.0-beta.3；setup.exe 106.1 MB（`49daabd5…bd6d6c`）、zip 144.2 MB（`d66c0857…66edb2fd`），sha256 已核對；**使用者實測無誤** |
| v2.6.0-beta.3 | 9fa5196 | 預先發行；MP4 也整理歌名（找得到演出者時）、「[ 歌名 ] 5525版」等寫法；setup.exe 106.2 MB（`14259764…df54019`）、zip 144.1 MB（`0c2c8141…eea46c0`），sha256 已核對；**使用者實測無誤** |
| v2.6.0-beta.2 | 5e71822 | 預先發行；合輯網址修正、歌名整理支援「歌手 [ 歌名 ]」與合唱；setup.exe 106.1 MB（`fe645706…5bf46c`）、zip 144.2 MB（`2a31a330…bd9b1d`），sha256 已核對；使用者回報 MP4 未整理 → beta.3 |
| v2.6.0-beta.1 | d67afc0 | 預先發行；歌名自動整理、自動下載並安裝更新；setup.exe 106.1 MB（`3ddc1a30…b63759`）、zip 144.2 MB（`7d9b6966…c925e59`），sha256 已核對；使用者回報合輯網址讀不到 → beta.2 |
| v2.5.0 | dba2aa7 | 正式版；程式碼同 v2.5.0-beta.2；setup.exe 106.1 MB（`cd2314ba…a4edc67`）、zip 144.1 MB（`665fd29c…2ca060`），sha256 已核對；**使用者實測無誤** |
| v2.5.0-beta.2 | e5ddb36 | 預先發行；標題顯示實際版本、檢查新版本的說明；setup.exe 106.1 MB（`c962ac44…4828edb`）、zip 144.2 MB（`c46e0958…01fd121`），sha256 已核對；**使用者實測無誤** |
| v2.5.0-beta.1 | b913ab3 | 預先發行；本機檔案轉 MP3、播放清單檔 .m3u8；setup.exe 106.1 MB（`3094a708…2caac9f`）、zip 144.2 MB（`46b3cc1a…6305d7a`），sha256 已核對；使用者回報標題版本不一致 → beta.2（第一次 Run 的 tag 打成 `v2.5.0beta.1` 被擋下，第二次成功） |
| v2.4.0 | 48ac341 | 正式版；程式碼同 v2.4.0-beta.1；setup.exe 106.1 MB（`d27cbbe2…a876f1`）、zip 144.1 MB（`3608f00b…1181f3`），sha256 已核對；**使用者實測無誤** |
| v2.4.0-beta.1 | 18c3d1d | 預先發行；字幕、速度上限、自動帶入剪貼簿網址、新版本提醒、第三次檢查的修正；setup.exe 106.1 MB（`4fb3537b…7c3498`）、zip 144.1 MB（`f034d07d…c89ad`），sha256 已核對；**使用者實測無誤** |
| v2.3.0 | 3450eb4 | 正式版；程式碼同 v2.3.0-beta.1；setup.exe 106.1 MB（`6e2446e3…4595c6d`）、zip 144.1 MB（`49f6f0cd…167a5f`），sha256 已核對；**使用者實測無誤** |
| v2.3.0-beta.1 | d4c4219 | 預先發行；歌名與封面、播放清單子資料夾、拖曳、雙擊播放、完成通知、歷史紀錄改善；setup `399c68c5…b12cf4`、zip `1108f731…aad377b`；**使用者實測無誤** |
| v2.2.0 | 8325ae0 | 正式版；程式碼同 v2.2.0-beta.2；setup `aaf7346d…14adc9`、zip `e6eb4a32…3bc794`；**使用者實測無誤** |
| v2.2.0-beta.2 | 95b1fcb | 預先發行；MP3 品質欄「192 kbps → 124 kbps ⚠」；setup `95ee448c…9deeef`、zip `d762703b…914035`；**使用者實測無誤** |
| v2.2.0-beta.1 | 8893df6 | 預先發行；播放清單選擇對話框；setup `4ebe23db…2753e6`、zip `0dbaca59…41c711`；使用者回報 MP3 降級顯示 → beta.2 |
| v2.1.3-beta.1 | e133883 | 預先發行；使用者角度的文字與操作修正；使用者回報播放清單問題 → 由 v2.2.0 取代（未發 v2.1.3 正式版） |
| v2.1.2 | 230496f | 正式版；品質欄標示最高解析度、移除 Chrome / Edge；setup `a6d6e99e…9bd21f`、zip `53c8481c…dadc14`；**使用者實測無誤** |
| v2.1.1 | 1e6b4b0 | 正式版；品質欄修正；setup `dd66c142…ff5f72`、zip `f3f529b5…9687a`；變更已由 v2.1.2 實測涵蓋 |
| v2.1.0 | f77af01 | 正式版；新增安裝程式；setup `462e36e0…31fe97`、zip `d7e4c9a5…58454c`；**使用者實測無誤** |
| v2.1.0-beta.1 | 68afd24 | 預先發行；新增安裝程式；使用者實測無誤 |
| v2.0.0 | ab7e980 | 正式版；程式碼同 eb5d61d（僅更新文件）；zip 144.1 MB |
| v2.0.0-beta.1～5 | 3a381b7 / 66f0cf5 / 99fcf7d / 90af50e / eb5d61d | 預先發行；beta.2 新增 cookies、beta.4 縮小發行檔與 FFmpeg 改 LGPL、beta.5 批次移除與總進度修正 |

所有 Release 都有 4 個附件：`YT_Media_Tool-<版本>-win64-setup.exe`、`…-win64.zip` 與兩者的 `.sha256`。
**使用者決定保留所有 beta 版本，不刪除**；2026-11-30 起改為**正式版發布後自動改成草稿（隱藏）**：`release.yml` 的「隱藏已被正式版取代的預先發行版本」步驟，把版本號不超過正式版的 beta 以 `PATCH draft=true` 改成草稿（檔案保留、只有維護者看得到；比正式版新的 beta 不動；失敗不影響發布）。對已發布的正式版標籤再按一次 Run workflow（例如 `v2.11.1`）會略過打包、只執行隱藏，可用來補隱藏舊的 beta。

### 2.3 各版改了什麼、改了哪些檔（新 → 舊）

**v2.16.0**（使用者：「再次以使用者角度檢查文字和功能以及漏洞」；另從兩項建議中選了「MP4＋M4A」，**沒有選**「重新下載到原本的資料夾」）

| 項目 | 內容 |
|---|---|
| 修正：清除紀錄時視窗停住 | v2.15.1 的 `_erase_deleted()` 在主執行緒執行 VACUUM，資料庫正被其他程式讀取時最多等 10 秒。改為最多等 0.3 秒，失敗時 `_erase_all_pending`，`close()` 再做一次 |
| 修正：私人 / 已刪除的影片 | 選歌視窗原本預設勾選，加入後一定失敗；現在 `PlaylistGroup.unavailable()` 標示「無法觀看」、不能勾選（勾選整個清單時 Qt 會連停用的項目一起勾，`_on_item_changed` 取消它）；`all_downloaded()` 不計這些影片 |
| 文字 | 清除全部紀錄的確認說明、「保留下載歷史紀錄」的提示；設定的頻道「移除」未選取時停用 |
| MP4＋M4A | `BOTH_WITH_M4A = "mp4+m4a"`；beta.1 放在 MP4＋MP3 的第二個選單；使用者反映「放子選單容易忘記」，beta.2 改成獨立的選項 `both_m4a_radio`，並從選單移除。多一個選項後本機量到 859 寬，較接近小筆電的 911：「下載字幕」移到第二列、選單寬度依實際字型計算（`COMBO_PADDING`）；CI 新增「以 Windows 字型檢查版面」（`QT_QPA_PLATFORM=windows`），**版面寬度以這個結果為準**（Windows 的 offscreen 沒有字型，量到的 958 / 895 沒有意義） |
| 安全檢查 | 惡意影音檔 0 次連網、MCP 500 次亂數 0 個內部錯誤、竄改的資料庫與紀錄都正常處理；套件無已知漏洞 |

**v2.15.1**（使用者：「再跑一次安全審核」；同時處理「下次改版再更新」的開發工具）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| Medium（隱私） | 「清除全部紀錄」後，v2.15.0 自動建立的 `….v3-backup` 仍有完整舊紀錄 | `Database._erase_deleted()`：刪除 / 清除時同步刪除備份中的紀錄（其他資料保留，仍可還原） |
| Low（隱私） | SQLite 刪除後內容仍留在檔案空白頁與 WAL | `PRAGMA secure_delete = ON`；清除全部時 `VACUUM`，並 `wal_checkpoint(TRUNCATE)`。舊版已清除過的殘留，要再按一次「清除全部紀錄」 |
| Low | 紀錄欄位型別損壞時歷史紀錄視窗打不開；重新下載接受非 YouTube 網址 | `list_history` 轉成文字；`HistoryDialog.redownload` 以 `parse_urls` 檢查 |
| 沒有問題 | 惡意影音檔走 M4A 流程（16 種，0 次連網）；MCP 500 次亂數（內部錯誤 0）；竄改的 v3 資料庫升級失敗時完整退回；PyPI 套件最新且無已知漏洞 | — |
| 開發工具 | Inno Setup 6.7.4（`scripts/install_innosetup.ps1`：核對 SHA256 與數位簽章，設定 `ISCC`）、checkout v7.0.1、setup-python v7.1.0、upload-artifact v7.0.2 | FFmpeg 不更新：release/9.1 之後的修正看過，沒有安全性項目，也沒有 9.1.1 |

**v2.15.0**（使用者：「再看看還能新增甚麼實用功能」，從四項中選了 M4A 原始音質、歷史紀錄更好用；**沒有選**：啟動時自動檢查新歌、用歌名搜尋下載）

| 項目 | 內容 |
|---|---|
| M4A 原始音質 | `MediaFormat.M4A`、品質只有 `original`。`converter.format_selector` 優先取 AAC；yt-dlp 的 ExtractAudio 遇到 AAC 只換容器（整合測試比對音訊封包雜湊，確認沒有重新壓縮）；來源不是 AAC 時以 192 kbps 轉換並標示「已轉換 ⚠」（`describe_m4a`，以 FFprobe 判斷編碼）。「MP4＋MP3」維持不變，沒有 MP4＋M4A |
| 資料庫 v4 | `download_tasks` 的 CHECK 只允許 mp4 / mp3，重建資料表並移除 CHECK（格式改由 `MediaFormat` 驗證，之後加格式不必再改）；保留流水號。升級前自動備份成 `yt_media_tool.sqlite3.v3-backup`，還原步驟在 README 常見問題；已用 v2.14.1 的程式碼實際驗證升級與還原 |
| 歷史紀錄 | `gui/history_dialog.py`：播放、多選重新下載（`RedownloadItem`；多筆時檔案還在的先詢問）、刪除所選。**搜尋後 Ctrl+A 會選到隱藏的列**，動作一律用 `selected_rows()`（排除隱藏列） |
| MCP | `format` 可用 m4a、`quality` 為 original |
| 測試環境 | 鎖定檔是 Windows 用的，在 Linux 安裝後要 `uv pip uninstall pefile`，否則 test_release_config 有一項會失敗；另需 apt 安裝 libegl1 等 Qt 系統元件 |

**v2.14.1**（使用者：「再做一次安全審核」）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| Medium | 隨附的 Python 是 3.12.10、OpenSSL 3.0.16（2025-02）：Python 3.12 之後只出原始碼，沒有 Windows 版本，修正已到 3.12.16；OpenSSL 之後有 42 個漏洞（High 3 個都在 DTLS / CMS / PKCS7，本程式沒用到）。**之前的審查只比對 PyPI 套件，漏了 Python 本身** | 改用 Python 3.14.11；版本集中在 `.python-version`（CI、發布都讀它），`verify_dist.py` 檢查並在 CI 註記印出隨附的 Python / OpenSSL 版本 |
| Medium（供應鏈） | PyInstaller 為 Qt 的 TLS 外掛從 **GitHub 建置主機的 PATH** 帶入另一份 OpenSSL（libcrypto-3-x64.dll），版本與來源都不受控制；程式沒有使用 QtNetwork | spec 排除 QtNetwork、tls / networkinformation 外掛與這兩個 DLL；另有 43 個 UCRT 檔案（`api-ms-win-*`、`ucrtbase.dll`）是從主機上的 **Java** 複製來的，Windows 10 起系統內建，一併排除；打包時任何執行檔不是來自 Python、虛擬環境或本專案就中止（`_TRUSTED_ROOTS`）；`verify_dist.py` 也檢查 |
| 流程 | 每次手動比對容易漏 | 新增 `scripts/check_components.py`：Python（含「該系列已沒有 Windows 版本」）、PyPI、OSV |
| Low（預防） | 資料庫中的播放清單 ID 未驗證就組成網址 | `saved_playlists._parse` 只接受清單 ID 字元 |
| 沒有問題 | 新功能：18 種惡意清單名稱都存不到下載資料夾以外、文字不會被當成 HTML、竄改的設定不會當掉；實際發布的 zip 沒有機密、資料庫、測試檔；FFmpeg 之後只有零星修正 | |

**v2.14.0**（使用者：「你看看軟體介面或排版有需要優化或調整的地方」；先做試作版給前後對照圖，使用者四項都選）

| 項目 | 做法 |
|---|---|
| 小視窗 | 原本縮到最小時網址框與按鈕重疊（統計文字換行變成直的，把高度撐開）；改用 `ElidedLabel`（單行、省略）。`QueueTableView._fit_columns()` 變窄時依序隱藏剩餘時間、編號、速度，再縮小 `NARROW_WIDTHS`；變寬時恢復使用者的欄寬。`minimumSizeHint()` 依字型計算，保證看得到 2 筆與「操作」欄。高度低於 `COMPACT_HEIGHT` 時縮小網址框與詳細資訊 |
| 注意 | **詳細資訊欄只能依「佇列是否為空」顯示 / 隱藏，不可依「有沒有選取」切換**：按下滑鼠選取的瞬間表格會變矮，放開時按不到按鈕（有測試守著） |
| 佇列 | 已完成：播放＋開啟位置；失敗 / 取消：重試；其他：取消（`actions_for`）。未開始、失敗、取消不畫進度條。失敗原因在詳細資訊第一行 |
| 設定 | `QTabWidget` 四頁：下載、一般（含更新、FFmpeg）、YouTube 登入資訊、AI 助理（MCP）；說明文字中的路徑已跟著改 |
| 樣式 | `assets/arrow_down.png`（Fusion 下拉箭頭在深色主題下右側有黑邊）；spec 與 verify_dist 已加入 |
| 檢查介面的方法 | 要**實際截圖看畫面**，包含最小視窗與 910×512（1366×768 的 150% 縮放）；v2.13.0 只看最小尺寸的數字，沒發現重疊 |

**v2.13.1**（使用者：「先處理那兩個小問題」）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| Medium（操作） | 播放清單的歌全部下載過時，選歌視窗的「加入」按鈕停用，清單無法被記住 | 沒有勾選時按鈕改為「只記住清單」（合輯除外）；`_remember_without_download()` 先建立資料夾，否則下次開啟會被 `forget_deleted_playlists` 當成已刪除。一次貼多個清單時，沒勾選又沒全部下載過的不記 |
| Low | 檢查新歌時一首都不要也按不了「加入」，下次又列出 | 按鈕改為「全部略過」；`add_new_songs` 改回傳加入的筆數（取消為 None） |
| Low | 寫 .m3u8 時檔案被鎖住 → 該首的紀錄沒有保存，清單檔少一首 | `on_task_completed` 一律保存；批次標記 `unwritten`，主視窗每 5 秒重寫（最多約 2 分鐘），下一首完成與開啟程式時也會補寫；第一次就失敗時不佔用檔名 |
| Low | 「全部完成」的判斷分兩次查詢，剛好在兩首之間會誤判（提早通知 / 開啟資料夾） | `QueueManager.is_idle()` 一次判斷；由 `stability_check.py` 發現的不穩定測試追查出來 |

**v2.13.0**（使用者從功能建議中選「播放清單檢查新歌」「同時下載 MP3 和 MP4」「佇列優先下載」）

| 功能 | 做法 |
|---|---|
| 檢查新歌 | `core/saved_playlists.py`（`SavedPlaylist`、`SavedPlaylistStore`，存在 application_settings 的 `playlists.saved`，**不改 schema**，裝回舊版仍可開啟）；`gui/saved_playlists_dialog.py` 逐一以 `BackgroundJob` 讀取。新歌＝不在 `seen` 且所選格式沒有全部下載過；清單中的私人 / 已刪除影片不算也不記。鍵值＝清單 ID＋格式（同清單的 MP3 與 MP4 分開記錄）。RD 合輯不記（RDCLAK 官方歌單除外）；只下載貼上的那一首不記。取消選歌不標記為看過；加入後（含沒勾選的）才標記 |
| 檢查視窗關閉 | 讀取中的 `BackgroundJob` 不能被回收：視窗保留在 `MainWindow._playlist_checkers`，讀完發出 `idle` 才 `deleteLater` |
| 存放資料夾 | 記錄實際資料夾（含子資料夾）；`on_files_renamed` 改名時同步；開啟程式時資料夾已刪除就不再檢查（`ctx.forget_deleted_playlists()`，還有未完成任務要存入的資料夾除外） |
| MP4＋MP3 | 主視窗 `both_radio`＋`mp3_quality_combo`；`selected_targets()` 回傳 `[(格式, 品質), …]`，`_finish_add` / `_make_specs` / `_commit_specs` 都改用 targets。設定 `default_format` 可為 `BOTH_FORMATS`（"mp4+mp3"；舊版讀到會改回 MP4）。選歌視窗 `PlaylistGroup.partial` 標示「已有 MP3」，只補缺的格式（`have`）。兩種格式的 .m3u8 檔名加「（MP4）」「（MP3）」，已有的清單檔沿用原名 |
| 優先下載 | `QueueManager.move_to(ids, front)`：只重新分配等待中任務佔用的位置，其他任務不動；`db.set_sort_orders` 一次寫入 |
| 版面 | 「下載格式與儲存位置」分成兩列（同一列時最小寬度會到 950）；網址框高度 56～90 |

**v2.12.5**（使用者：「開始安全審查」）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| Medium | `extract_playlist` / `_extract_without_download` 的 cookies.txt 副本放在系統 %TEMP%；讀取途中關閉程式時 `app.py` 以 `os._exit` 結束，副本一直留著（與 README 承諾不符） | 改放 `private_temp_dir()`；`paths.use_private_temp()` 啟動時清除（含舊版留在 %TEMP% 的 `ytmt_playlist_*` / `ytmt_info_*`）並把 `tempfile.tempdir` 指到私有暫存（yt-dlp 的 Firefox cookies 資料庫副本也適用）；`os._exit` 前先清除 |
| Medium | 隨附 FFmpeg 落後 9.1 分支 48 個修正（cafdec、alac、vvc 等邊界檢查） | n9.1-55-g7b14643730（autobuild-2026-12-22-12-44）；checksums.sha256 與實際下載檔相符，GitHub digest 由 ffmpeg-verify 核對 |
| Low | 長文字（沒有空白）讓 `_URL_IN_TEXT` 以平方時間比對，95 KB 卡住 6 秒 | 通訊協定名稱限 31 字 |
| Low | MCP：不完整的 surrogate 讓伺服器結束；用戶端名稱可偽造記錄檔內容 | `_encode()`、`_one_line()` |
| Low | 影片 / 清單 ID 可夾帶 `%0A`（`$` 接受結尾換行） | `\Z` 與 `_param()` |
| Low | GitHub Actions 只用標籤（發布流程有寫入權限） | 固定到 commit SHA（有測試守著；升級時一起改註解的版本） |
| 沒有問題 | 命令注入、SQL 注入、路徑穿越、網址偽裝、惡意影音檔（m3u8 / concat / sdp / asx 都沒有連網）、更新檔竄改、git 歷史機密、OSV | |
| 接受的風險 | yt-dlp 會載入使用者 `%APPDATA%\yt-dlp-plugins` 等位置的外掛（能寫入那裡的程式本來就能以同一使用者執行程式碼；關閉會影響自行安裝外掛的人） | 不變更 |

**v2.12.4**（使用者再次要求全面審查；這輪針對上一輪沒深入測的部分：整理歌名與復原、播放清單檔、AI 助理設定檔、更新下載、MCP 真程序、各對話框、路徑長度、v2.12.3 的取消機制）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| Medium | Windows 路徑上限：清單名稱約 115 字以上＋標題 100 字時超過 259 字元，整部下載完搬移時才失敗並刪除 | `paths.max_stem_length(directory)`（預留 ` (9999)` 與字幕副檔名）；`_download` 依此截短標題並保留片段後綴；剩不到 `MIN_STEM_LENGTH`（20）時一開始就拋 ENAMETOOLONG。非 Windows 維持 150 |
| Medium | .m3u8 中「#」開頭的檔名是註解，播放器會漏掉 | `playlist_files.entry_line()` 加「./」；`batch_rename._update_playlists` 兩種寫法都認得 |
| Medium | 整理歌名資料夾留白 → `Path("")` 等於目前資料夾，會掃到不相干的檔案；本機轉檔可填相對路徑 | 兩個視窗都要求完整路徑（共用 `RELATIVE_FOLDER_MESSAGE`） |
| Low | Claude 設定檔 `mcpServers: null`、無法儲存的字元、過深結構 → 未處理例外（按「加入」沒反應，原檔未受損） | `ai_clients` 處理 null，其餘轉 `ConfigError` |
| Low | 更新下載途中斷線（`http.client.IncompleteRead` 不是 OSError）顯示英文 | `updates` 一併捕捉 `HTTPException` |
| Low | 復原改名後，同名 MP3 / MP4 在 .m3u8 的顯示名稱配錯 | 顯示名稱跟著下一行的檔名改 |
| Low | 對話框欄位沒有無障礙名稱、勾選方塊只有顏色、數字鍵盤 Ctrl+Enter 無效、用語（日誌 / 保存） | 設定 accessibleName；`assets/check.png`（spec 與 verify_dist 已加入）；`QShortcut("Ctrl+Enter")` |
| 沒有問題 | 取消機制：真 FFmpeg 隨機取消 166 次，最久 0.38 秒，無誤判 / 壞檔 / 殘留；改名→復原 150 組隨機資料夾一致；Codex 設定檔 2,653 種組合沒有改到其他設定；更新檔竄改 / 截斷都被擋下；MCP 讀取與程式同時寫入 300 次無失敗；閒置 CPU 0.13% | |
| 待更新 | Deno 2.9.10 於 2026-12-22 發布，PyPI 還沒有 | 更新內容是伺服器與 Node 相容功能，非安全公告；PyPI 上架後再更新 |

**v2.12.3**（使用者：「改善長音訊轉 MP3 的取消速度」）

| 項目 | 處理 |
|---|---|
| 轉檔 / 合併 / 只下載片段時按取消要等 FFmpeg 做完（實測 40 分鐘音訊轉 MP3 要 30 秒、片段下載 5.5 秒） | yt-dlp 以 `Popen.run` 一直等 FFmpeg，期間不呼叫 hook。`downloader._CancellablePopen` 繼承 `yt_dlp.utils.Popen`，只多了啟動時向目前執行緒的 `CancelToken` 登記（`_running` thread-local，`_cancellable(token)` 設定）；`CancelToken.cancel()` 立即 kill 已登記的程序，取消後才啟動的也會馬上終止。`_use_cancellable_popen()` 把 `yt_dlp.postprocessor.ffmpeg` 與 `yt_dlp.downloader.external` 的 `Popen` 換成它；**yt-dlp 改版找不到時不更動、下載照常**，由 `test_ytdlp_uses_cancellable_popen` 發現 |
| FFmpeg 被終止後 yt-dlp 拋出各種錯誤 | `download()` 外層：`token.cancelled` 時任何例外都轉成 `DownloadCancelledError`，顯示「已取消」而不是「失敗」 |
| Chocolatey / Scoop 的 ffmpeg.exe 是轉接程式（CI 測試環境就是，第一次推送 CI 50967401035 因此失敗：12.5 秒） | 只終止轉接程式時真正的 FFmpeg 仍在執行。`win_job.kill_process()`：Windows 上先以 Toolhelp 快照（`_process_list`）一層層找出它啟動的**同名**程序（`descendants`；轉接程式可能不只一層，虛擬環境的 python.exe 也是轉接程式，發布 run 50969203683 因此在 pytest 失敗，Release 沒有建立），一起終止；「本機檔案轉 MP3」的取消也改用它。隨附的 FFmpeg 是真正的執行檔，不受影響 |
| CI 通過但發布失敗 | windows-ci 的測試用系統 Python、release 用 `.venv`，環境不同。windows-ci 的測試工作改為同樣建立 `.venv` |
| 結果 | 都在 0.1 秒內停止，沒有殘留檔案或 FFmpeg；關閉程式（reason=shutdown）同樣受惠；同時進行的其他任務不受影響（`test_cancel_kills_only_processes_of_that_task`、`test_cancel_during_long_mp3_conversion_is_immediate`）。README 已知限制移除該項 |

**v2.12.2**（使用者要求以終端使用者 / QA / UIUX / 資深工程師角度做第二輪全面審查；實際執行：真 yt-dlp＋支援 Range 與 403 的本機伺服器、模糊測試、隨機並行 / 隨機點擊、SIGKILL 復原、tmpfs 磁碟滿 / 唯讀、長時間執行）

| 嚴重度 | 問題 | 處理 |
|---|---|---|
| High | 403 換格式時混到兩種音源（v2.12.0 引入） | 單一檔案下載（MP3）的暫存檔 `media.<ext>.part` 不含格式編號，換格式後 yt-dlp 用 Range 接著舊檔。`_drop_single_file_parts()` 在重新選格式或格式改變時刪除；分開下載的 `media.f<id>.*` 保留。`test_mp3_switching_format_does_not_mix_two_sources` |
| High | 刪除最近用的資料夾會清掉其他資料夾的紀錄與等待中任務（v2.12.0 引入） | `clear_tasks_and_history` → `clear_records_of_folder(folder, is_gone)`；播放清單批次也只刪該資料夾的 |
| High | urllib3 2.8.0：CVE-2026-141412 / 141413 / 141414（OSV 當時尚未收錄，要看各套件的更新紀錄） | 2.8.1，鎖定檔重新產生 |
| High | 資料庫損毀時啟動即未處理例外，永遠打不開 | `DatabaseCorruptError`（含 `PRAGMA quick_check`）、`set_aside()` 改名保留，`app.main` 詢問後重建 |
| Medium | 每列進度條由下往上填 | Qt 6 的 `QStyleOptionProgressBar` 靠 `State_Horizontal` 判斷方向，delegate 要自己加；文字置中 |
| Medium | 續傳後進度從 0% 重來 | 已下載好的分段只送 `finished`：hook 收到時也更新 aggregator；換格式時沿用 `expected_sizes` |
| Medium | 格式錯誤網址讓 `urlsplit` 拋 ValueError | `_split_url()` 統一轉 `UrlParseError` |
| Medium | 主視窗最小寬度 1159 | 統計文字可換行、進度條 235–300；影片名稱欄最小 180（窄時改水平捲動） |
| Medium | 相對路徑資料夾、設定滾輪誤改、重設表格後失去選取、詳細資訊捲回頂端、關閉後程序殘留（QThreadPool）、對話框未釋放 | 見 `main_window.py`、`settings_dialog.py`、`queue_table.py`、`app.py` |
| Low | 錯誤訊息被影片 ID 誤導、唯讀 / 斷線英文訊息、設定型別錯誤、MCP 深層 JSON、整理歌名全選 1000 筆 4.7 秒、對比與焦點樣式、無障礙名稱、用語（日誌 → 記錄檔） | 同上；測試共新增 23 個（536 → 559），並確認針對問題的測試在舊程式碼上會失敗 |
| 未處理（v2.12.3 已解決） | 長音訊轉 MP3 時按取消要等轉完（實測 90 分鐘音訊 51 秒） | yt-dlp 的 `Popen.run` 沒有取消介面，要改寫第三方內部函式才做得到；README 已知限制已更新 |

**v2.12.1**（使用者問「log 放哪」→ 我先前誤說「說明」選單可開記錄檔（其實沒有）→ 使用者選擇加上）

| 項目 | 處理 |
|---|---|
| 說明 → 開啟記錄檔資料夾 | `MainWindow.log_folder_action`（在「檢查新版本…」之後）→ `open_log_folder()`：`paths.log_dir()`（會建立）後用既有的 `_open_folder()` 開啟；狀態列提示可把 yt_media_tool.log 提供給開發者。測試 `test_help_menu_opens_log_folder`；README 資料存放位置表、WINDOWS_INTEGRATION_TESTS F5 |

**v2.12.0**（使用者：「開啟後要檢查儲存資料夾，若沒有就自動清除清單和資料庫」；v2.11.6-beta.1 使用者尚未回報實測，內容併入本版）

| 項目 | 處理 |
|---|---|
| 儲存資料夾被刪除時清除紀錄 | `AppContext.reset_if_download_dir_missing()`：設定的 `download_dir` 不存在時 `Database.clear_tasks_and_history()`（同一交易刪 download_tasks 與 download_history）並清空播放清單批次（`playlist_files.SETTING_KEY`）；**設定保留**（含儲存資料夾位置、白名單等）。`MainWindow.restore_queue()` 在 `queue.restore()` 之前呼叫，所以不會跳出「恢復未完成的佇列」；清除時狀態列顯示 20 秒說明。安全措施：路徑不是絕對路徑、或 `Path(folder.anchor)` 不存在（隨身碟拔掉、網路磁碟沒連線）時不清除；不刪任何檔案，只刪資料庫紀錄。MCP 模式不呼叫。測試：`test_context_clears_records_when_download_folder_deleted`、`test_restore_queue_clears_records_when_download_folder_deleted`（另修正 `test_restore_queue_on_restart` 設定存在的資料夾）。Windows 手動測試 E4a、E4b |
| beta.1 使用者回饋 1：「總進度條應該是目前下載數量的百分比，怎麼會把完成下載也算進去」（之前完成 7 部、下載中 2 部顯示 78%） | `QueueManager` 新增 `_batch`（這一批的任務 id）：`add_tasks` / `retry` 時若佇列閒置（沒有其他等待或進行中的任務）先清空再加入（`_join_batch`）；`restore()` 時為恢復的等待中任務；`remove` / `clear_completed` 移除。`progress()` 的 `percent` 只算 batch 中非失敗 / 取消的任務，新增 `batch_size`、`batch_failed`、`batch_cancelled`。GUI：batch 為空時顯示「目前沒有下載」，「不計失敗 N 筆」改用 batch 內的數量。測試 `test_overall_progress_counts_only_current_batch` |
| beta.1 使用者回饋 2：「資料夾只有兩個但播放清單卻沒刪除」（使用者刪了檔案但資料夾還在，清單仍列出已完成的影片） | `Database.forget_completed_files(is_gone)`：刪除 download_tasks 與 download_history 中 status=completed 且檔案確定已被刪除的列；`app_context._file_is_gone()`：絕對路徑、`Path(anchor)` 存在（磁碟在）、檔案不存在。`AppContext.forget_deleted_files()` 在 `restore_queue()` 中、資料夾不存在的檢查之後呼叫（資料夾被刪除時已全部清除，不重複）；狀態列說明移除筆數。失敗 / 取消 / 等待中的任務保留。只在開啟時檢查 |
| beta.2 使用者回報：兩部 1080p（549 MB / 294 MB）同時下載，都在約 91% 時 `unable to download video data: HTTP Error 403: Forbidden` 失敗 | 下載途中的 403（下載連結失效或 YouTube 暫時拒絕）yt-dlp 不會重試，而原本失敗就刪暫存資料夾，按重試要從頭下載。`Downloader.download()` 在 `_run_download` 外加迴圈：`DownloadError` 含「HTTP Error 403」且未取消時，最多 `FORBIDDEN_REFRESHES=2` 次：等 `FORBIDDEN_RETRY_DELAY×n` 秒（`CancelToken.wait()` 可被取消打斷）、用 `info_opts` 重新 `extract_info` 取得新連結（保留整理後的 track / artist），再以**同一個暫存資料夾**呼叫 `_run_download`，yt-dlp 依 `continuedl` 從 `media.f<id>.<ext>.part` 接著下載（已完成的單一格式檔會被略過）。其他錯誤（404 等）、取得資訊階段的 403 不自動重試。狀態欄顯示「連線被 YouTube 中斷，重新連線後從中斷處繼續（第 n 次）」。`errors.py` 的 403 說明改為「已自動重新連線…請過幾分鐘再按重試，或把同時下載數量調低」。測試 `test_forbidden_*`（3 個）。無法在雲端重現 YouTube 403，需使用者實測 C10b |
| beta.3 使用者回報：同兩部影片 1080p 在 91.1% / 90.8%、720p 在 88.1% / 83.8% 仍 403 失敗（自動重新連線後還是失敗） | 進度換算（下載佔 95%）：1080p ≈ 95.8% 位元組、720p ≈ 88–93%，正好是「影片分段下載完、音訊分段開始」（720p 的音訊佔比較大所以失敗點較早）→ **被拒的是音訊格式**，重新取得連結後仍選同一個音訊再被拒。同兩部影片在 beta.1（同為 yt-dlp 2026.12.12）13:3x 曾下載成功，13:41 之後才開始失敗，判斷是 YouTube 對這台電腦重複下載同一音訊的暫時限制，而非 yt-dlp 版本問題。修正：`_run_download` 新增 `finished_formats`（progress hook `status=finished` 記錄 format_id）；`_first_unfinished_format(info, finished)` 依 requested_formats 順序找出被拒的格式；`failures` 計數，同一格式 ≥2 次時在 fresh info 的 `formats` 中拿掉它並 pop `requested_formats`，`process_ie_result` 會依格式條件重新挑選（已用真的 yt-dlp 驗證：137+140 → 拿掉 140 後 137+139），已完成的影片分段檔仍在暫存資料夾、yt-dlp 會略過。`FORBIDDEN_REFRESHES` 2 → 3。日誌記錄被拒的格式與已完成的格式，方便下次診斷。測試 `test_forbidden_same_format_twice_switches_to_another_format` |
| 版本 | 新功能升 minor：2.11.6 → 2.12.0；RELEASE_NOTES 的 v2.12.0 段落含 v2.11.6 的安全性更新（v2.11.6 不發正式版） |

**v2.11.6**（使用者：「再次以資安角度檢查文字與功能及漏洞包含套件也是檢查」）

| 問題 | 處理 |
|---|---|
| 套件版本落後 | PyPI 比對後更新：yt-dlp 2026.12.6 → **2026.12.12**（YouTube 多項修正；ejs 仍為 0.9.0，`vendor.VERSION` 已核對）、Deno 2.9.8 → **2.9.9**（含權限檢查修正：source map 需 read 權限、fd 型 fstat/futimes 檢查路徑權限、不再暴露被移除的內部 op）、PySide6 / shiboken6 6.12.1、certifi 2026.11.20、pycryptodomex 3.24.2、websockets 17.4、charset-normalizer 3.5.3、idna 3.22、ruff 0.17.7。OSV（api.osv.dev）比對全部 29 個套件與 Deno 2.9.8 / 2.9.9：**沒有已知漏洞**。FFmpeg 9.1 為最新版（ffmpeg.org/security.html 無 9.1 之後的修正）。yt-dlp 的 Deno 沙箱參數不變（`--no-remote`、`--no-npm`、`--cached-only`、無 `--allow-*`）；`slow_down` / `self.params = params` 前提仍成立 |
| 間接相依套件沒有固定、沒有核對雜湊 | 原本 CI / 發布 `pip install -r requirements-dev.txt`：間接相依（pyinstaller-hooks-contrib、pefile、altgraph、setuptools、packaging 等，其中 hooks-contrib 會在打包時執行）會自動抓最新版，套件來源被竄改也不會發現。新增 **`requirements-lock.txt`**（uv 產生，29 套件、602 個 SHA256，Windows / Python 3.12），windows-ci.yml、release.yml、`scripts/setup_windows.bat` 改用 `pip install --require-hashes -r requirements-lock.txt`。`tests/test_release_config.py::test_lock_file_matches_requirements` 檢查鎖定檔與 requirements*.txt、pyproject.toml 一致且每個套件都有雜湊 |
| 有寫入權限的 token 留在 .git/config | `actions/checkout` 預設 persist-credentials，release.yml（contents: write）在 pip install、pytest、PyInstaller 執行第三方程式碼時 token 都在 `.git/config`。所有 workflow 的 checkout 加 `persist-credentials: false`（release 用 `GH_TOKEN` 環境變數呼叫 gh、mirror 用自己的 x-access-token URL，都不需要）。`test_ci_installs_hash_locked_and_pinned_tools` 守著 |
| choco 套件未固定版本 | Inno Setup（產生安裝程式）與測試用 FFmpeg 改為 `choco install innosetup --version 6.7.1`、`ffmpeg --version 9.1.0`（皆為 CI 先前實際使用的最新版） |
| `.ytmt_tmp` 本身是 junction 時清除會進入目標資料夾 | `clean_stale_temp_dirs` 原本只檢查 `root.is_symlink()`；Windows junction 不算 symlink，會在 junction 指向的資料夾刪除超過 12 小時的 `task_*`。新增 `_is_junction()`，root 與 task 資料夾都檢查（`test_clean_stale_temp_dirs_skips_linked_temp_root`） |
| 文字：使用者不知道如何核對下載檔 | README「SmartScreen」常見問題補上 `Get-FileHash` 與 Releases 上 `.sha256` 比對的方法；README 開發環境說明改為鎖定檔與重新產生指令，專案架構加上 `requirements-lock.txt` |
| 檢查過、沒有問題 | 無 `shell=True` / `eval` / `pickle` / 停用 TLS 驗證；其他下載（FFmpeg）都有 SHA256；GitHub Actions 只用官方 `actions/*`；ffmpeg-candidates / verify 為唯讀權限 |

**v2.11.5**（使用者：「右下進度條怪怪的」→ 選「數字看不懂」）

| 問題 | 處理 |
|---|---|
| 共 5 筆、失敗 2 筆卻顯示「整體 87%」看不懂 | `QueueManager.progress()` 刻意不計失敗 / 取消（不會再下載，算 100% 會虛高），但畫面沒說。`gui/main_window.py` 新增 `overall_exclusion_note()`，進度條文字改為「整體 87%（不計失敗 2 筆）」/「（不計失敗 2、取消 1 筆）」，寬度 260 → 300；tooltip 改白話。計算方式不變 |

**v2.11.4**（使用者回報：不公開影片 `jSoe5kmTyPk` 720p 下載失敗「HTTP Error 403: Forbidden」，嘗試 1 次）

| 問題 | 處理 |
|---|---|
| 影片資訊取得成功、下載影片資料時 403 | 原因不是「不公開」（不公開影片有網址即可下載），而是 yt-dlp 2026.10.26 過舊：YouTube 改了播放方式，yt-dlp 2026.11.23（暫時移除 `web` 預設 client、STS 暫時修正、`tv` player JS）與 2026.12.6（調整預設 client、重寫 player JS 處理、ejs 0.9.0）已修正。`requirements.txt`、`pyproject.toml`、`THIRD_PARTY_NOTICES.md` 改為 `yt-dlp[default]==2026.12.6`、`yt-dlp-ejs==0.9.0`（已確認 yt-dlp 內建期望的 ejs 版本 `vendor.VERSION` = 0.9.0；Deno 2.9.8 ≥ 最低 2.3.0；`slow_down` 仍每段讀 `params['ratelimit']`，共用速度上限照常）。雲端環境連 YouTube 會被要求「確認不是機器人」（資料中心 IP），**無法在此重現或驗證，需使用者實測該網址** |

**v2.11.3**（使用者：「再次以使用者角度檢查文字與功能及漏洞」第十次）

| 項目 | 修改的檔案與重點 |
|---|---|
| 強制結束留下的暫存檔永遠不會被刪除 | 下載暫存資料夾 `<下載資料夾>\.ytmt_tmp\task_<id>_<8hex>` 只在 `download()` 的 finally 刪除；停電、當機或工作管理員強制結束時會留下（隱藏資料夾，使用者看不到，可能數 GB）。新增 `downloader.clean_stale_temp_dirs(folders, max_age=12h)`：只處理 `.ytmt_tmp` 中名稱符合 `task_\d+_[0-9a-f]{8}` 的資料夾，其中**所有檔案**都超過 12 小時沒有變動才刪（正在下載的任務會持續寫入 .part；也防止同一資料夾有另一位 Windows 使用者正在下載），不跟隨 symlink / junction，`.ytmt_tmp` 空了才 rmdir。`AppContext.download_folders()` 收集：設定的下載資料夾、佇列任務的 output_dir、最近 500 筆紀錄檔案所在資料夾。`app.main()` 在建立主視窗前以**背景執行緒**執行（網路磁碟沒連線時可能卡住） |
| MCP 參數型別錯誤回 Internal error | `mcp_server.valid_quality()` 收到清單等非字串時 `in dict` 拋 TypeError → 改為型別不對一律視為無效，回覆「quality 不符合格式」 |
| 檢查過、沒有問題的部分 | cookies.txt 副本（AppData 私有暫存、任務結束刪除）、剪貼簿（只取 YouTube 網址、不寫入日誌）、MCP 其他參數型別（urls 非清單、format 為物件、網址為物件都回覆清楚的錯誤） |
| 測試與文件 | test_downloader（舊的刪、仍在寫入的不刪、名稱不符與使用者檔案不刪、空了移除 .ytmt_tmp）、test_database（download_folders）、test_mcp_server；README 資料存放位置、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS C11c |

**v2.11.2**（使用者：「以使用者角度檢查文字與功能及漏洞」第九次）

| 項目 | 修改的檔案與重點 |
|---|---|
| 進行中的直播會無止盡下載 | 原本貼上正在直播的網址（例如 24 小時音樂直播）會一直下載到直播結束，進度無法估計、檔案可能塞滿磁碟。`core/downloader.py` 取得影片資訊後：`is_live` 或 `live_status == "is_live"` → `UserFacingError(LIVE_NOW_MESSAGE)`；`post_live`（剛結束、存檔處理中）→ `LIVE_PROCESSING_MESSAGE`（請稍後重試）。`core/errors.py` 新增 `UserFacingError`（`explain_error` 直接顯示訊息，不加「下載失敗：」） |
| 執行檔搜尋會先找目前資料夾（Binary planting） | Python 3.12 的 `shutil.which` 在 Windows 預設先找目前資料夾；免安裝版從「下載」資料夾執行、且隨附的 FFmpeg / Deno 不存在時，可能用到同資料夾中不明來源的 ffmpeg.exe / deno.exe。`paths.harden_executable_search()` 設定 `NoDefaultCurrentDirectoryInExePath=1`，在 `app.main()` 最前面呼叫（視窗與 `--mcp` 都適用） |
| Windows 保留裝置名稱 | `sanitize_filename` 補上 `CONIN$`、`CONOUT$`、`COM¹²³`、`LPT¹²³`，並忽略點號前的空白（「CON .mp3」也是 CON） |
| 說明文字 | 速度上限提示與 README 註明「只下載片段」由 FFmpeg 下載、不受速度上限限制；README 已知限制加上直播；`mcp_server` 模組說明的設定位置與白名單例外改正 |
| 檢查過、沒有問題的部分 | 網址檢查（`user@evil.com`、`youtube.com.evil.com`、`javascript:`、`file:` 都拒絕，下載一律用正規化網址）；SQL 全部參數化（動態欄位 / 表名來自程式內常數）；MCP（唯讀資料庫、參數白名單、單行 1 MB 上限、收件檔 256 KB 上限）；自動更新（只連 GitHub、雙重檢查碼、安裝前再核對）；外部程式一律參數清單不經 shell；yt-dlp 以無權限的 Deno 沙箱執行 YouTube 的 JS（`--no-remote`、無 `--allow-*`），且未啟用 remote_components；m3u8 內容與檔名已過濾換行與控制字元 |
| FFmpeg 建置又被刪除（CI 失敗） | 第一次推送 v2.11.2 時 Windows CI 在 fetch_ffmpeg 失敗（Not Found）：`autobuild-2026-11-17-12-40` 已被建置者刪除（第二次發生，每日建置約兩週就刪）。以 `ffmpeg-candidates.yml`（改查 `FFmpeg-Builds/FFmpeg-Builds`）找新建置：**n9.1-7-gb19b76de55 win64-lgpl-shared（`autobuild-2026-12-03-12-48`，zip 79 MB）**，GitHub digest、`checksums.sha256`、實際下載檔三方一致 `17ded442…bda31a9b`。最新穩定分支已是 9.1，候選 workflow 只列最新分支 |
| **FFmpeg 副本（避免再被刪除）** | 新增 `.github/workflows/ffmpeg-mirror.yml`：manifest 變更時下載 manifest 的 url、SHA256 相符才以獨立 commit 強制推送到 **`ffmpeg-mirror` 分支**（只放目前的 zip 與 README；GITHUB_TOKEN `contents: write`）。manifest 新增 `mirror_url`（`https://raw.githubusercontent.com/makodo123/YT_Media_Tool/ffmpeg-mirror/<同檔名>`）；`fetch_ffmpeg.ps1` 原始網址失敗時改下載 mirror_url，之後一樣核對 manifest 的 sha256（副本被竄改也不會用）。選這個方式的原因：草稿 Release 需要 contents: write 才讀得到、而且本機建置無法下載；Git LFS 有流量限制；分支方式公開、免登入，Releases 頁面也不會多出項目。test_release_config 檢查 mirror_url 與 url 同檔名、fallback 在雜湊核對之前 |
| 測試與文件 | test_downloader（直播 / 直播剛結束：不下載、不留暫存、訊息不加前綴）、test_paths（保留名稱、執行檔搜尋）；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS C11b |

**v2.11.1**（使用者：「以使用者角度檢查文字與功能」第八次）

| 項目 | 修改的檔案與重點 |
|---|---|
| 速度上限分配錯誤 | 原本 `AppSettings.download_preferences()` 以「合計上限 ÷ 同時下載數量設定」算出固定的每任務上限：上限 5 MB/s、同時 5 部時，只剩一部在下載也只有 1 MB/s（v2.11.0 把上限提高到 5 後更明顯）。新增 `downloader.SharedRateLimit`：依**正在下載**的任務數平均分配，任務開始 / 結束時重新分配。原理：yt-dlp 的 `slow_down()` 每段都重新讀 `params["ratelimit"]`，且 `YoutubeDL.params` 就是傳入的 dict（`YoutubeDL.__init__` 直接 `self.params = params`），所以改 dict 即可調整進行中的任務。`DownloadPreferences.rate_limit` 改為合計值 |
| 設定變更立即生效 | `AppContext.apply_settings()` 呼叫 `downloader.rate_limit.set_total()`，正在下載的任務也套用新上限；設定提示文字同步更新 |
| 演出者說明 | 「寫入歌名、演出者與封面」的提示原本寫「演出者（頻道名稱）」，實際優先用 YouTube 歌曲資訊 / 整理後的演出者 → 改正 |
| 測試與文件 | test_downloader（分配、任務結束後加速、設定變更、不限制）；README 速度上限列、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS C19 / C19b |

- 注意：「只下載片段」由 FFmpeg 下載，yt-dlp 的 ratelimit 對它本來就無效（未變更）。

**v2.11.0**（使用者從功能建議中選「更多同時下載」，再選「A：上限改成 5」；不做分段同時下載）

| 項目 | 修改的檔案與重點 |
|---|---|
| 同時下載上限 3 → 5 | `storage/settings.py`：`MAX_CONCURRENT = 5`、新增 `WARN_CONCURRENT = 3`；預設仍是 1。`QueueManager._clamp` 與 `SettingsStore.load` 都用 `MAX_CONCURRENT`，舊設定不受影響 |
| 3 部以上的提醒 | `gui/settings_dialog.py`：數量框旁新增 `concurrent_warning`（`CONCURRENT_WARNING`「3 部以上較容易被 YouTube 要求驗證，遇到時請調回 1–2。」），`_update_concurrent_warning()` 依數值顯示 / 隱藏 |
| 速度上限 | 不變：`download_preferences()` 仍把合計上限平均分給同時下載的任務 |
| 測試與文件 | test_queue_manager（7 筆中同時 5 筆、2 筆等待）、test_database（99 → 5）、test_gui（提醒顯示 / 隱藏）；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS C9 |

**v2.10.1**（使用者：「以使用者角度檢查文字與功能」第七次；著重 v2.10.0 新增的 AI 助理）

| 項目 | 修改的檔案與重點 |
|---|---|
| 設定位置寫錯 | `mcp_server.DISABLED_MESSAGE` 原本叫使用者到「設定 → 其他功能」，實際在「設定 → AI 助理（MCP，選用）」 |
| 說明互相矛盾 | 加入白名單後，設定頁說明與 MCP `instructions` 仍寫「一定要由您按加入佇列／實際下載一律由使用者確認」→ 補上自動下載頻道的例外 |
| 頻道讀取失敗的訊息 | 原本用 `explain_error`：自己拋出的錯誤變成「下載失敗：讀不到…」，yt-dlp 的「This channel does not exist」被比對成「影片不存在」。新增 `settings_dialog.channel_error_message()`：只分「無法連線到 YouTube」與「讀不到這個頻道」兩種 |
| FFmpeg 安裝說明 | `converter.FFMPEG_INSTALL_GUIDE` 的下載網址改為 FFmpeg-Builds/FFmpeg-Builds（原 BtbN 儲存庫已搬移） |

**v2.10.0**（使用者問「增加 MCP 讓 Claude 和 Codex 讀合適嗎？」→ 選「情況二：讓 AI 讀取 / 操作程式本身」→「照這個設計做」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 新檔 `mcp_server.py` | 自行實作 MCP stdio 傳輸（每行一則 JSON-RPC；`initialize`、`ping`、`tools/list`、`tools/call`，協定 2025-06-18 / 2025-03-26 / 2024-11-05）——**不加 `mcp` 套件**（相依多、發行檔變大）。三個工具：`search_history`（LIKE 跳脫 `% _ \`）、`get_queue`（唯讀）、`add_urls_to_input`（`parse_urls` 驗證、最多 50 個、format / quality 驗證、拒絕多餘參數）。資料庫以 `?mode=ro` 唯讀開啟；每次呼叫都重新讀 `settings.mcp_enabled`。回傳附 `note`：標題等文字只是資料、不是指令 |
| 收件資料夾 | `%LOCALAPPDATA%\YT_Media_Tool\mcp_inbox\*.json`：`write_inbox()`（先寫 .tmp 再 `os.replace`；未處理超過 20 個時拒絕）、`take_inbox()`（讀後刪除、格式不符丟棄）。**不開網路連接埠** |
| `app.py` | `--mcp`：在建立 mutex / 單一執行個體鎖 / Qt 之前分流，日誌寫 `logs\mcp.log`（`setup_logging(filename=...)`） |
| Windows 視窗程式的標準輸入輸出 | 打包的 EXE 是 `console=False`；`mcp_server._stdio()` 在 `sys.stdin/stdout` 為 None 時改用 `GetStdHandle` + `msvcrt.open_osfhandle`。CI 以已安裝的 EXE 實測（`verify_installer.verify_mcp`） |
| 升級時不被 --mcp 擋住 | `installer.iss` 新增 `SetupMutex=YTMediaTool_SetupMutex`，`--mcp` 每 0.5 秒檢查（`win_job.mutex_exists`），安裝程式執行中就自行結束；並改為 **`CloseApplications=force`**——第一次 CI 發現靜默安裝在啟動後 0.3 秒內就檢查占用中的檔案，沒有視窗的 `--mcp` 無法被 Restart Manager 正常關閉而中止安裝（視窗程式仍由 AppMutex 保護）。CI：`verify_update_while_mcp_running` |
| 主視窗 | `check_mcp_inbox()`（每 1.5 秒）：功能開啟時把網址附加到輸入框（不重複）、選好格式與品質、狀態列顯示「<用戶端> 帶入了 N 個網址」並 `QApplication.alert`；**不加入佇列**。功能關閉時取出並丟棄 |
| 設定 | `AppSettings.mcp_enabled`（預設 False，只接受明確的 True）；設定對話框新增「AI 助理（MCP，選用）」群組：勾選框、唯讀的啟動指令（`mcp_server.launch_command()`）與「複製」按鈕 |
| beta.3：自動下載頻道（白名單） | 使用者問「只要是 YouTube 就允許自動下載？」→ 說明風險後使用者提議白名單 → 選「頻道白名單」。`AppSettings.mcp_auto_channels`（`[{id: UC…, name}]`，`valid_channels()` 驗證、最多 50）；`Downloader.video_channel()` / `resolve_channel()`（yt-dlp 只讀資訊，`ChannelInfo`、`CHANNEL_ID`）；`url_parser.parse_channel_url()`。主視窗 `check_mcp_inbox()`：白名單非空時，單支影片（VIDEO / SHORTS，每批最多 `MAX_AUTO_DOWNLOADS`=10）以 `BackgroundJob` 查頻道（`self._mcp_jobs`，**不可放進 `self._jobs`**——播放清單完成時會 `clear()`），`_on_mcp_channels_checked()`：在白名單 → `queue.add_tasks(TaskSpec(..., settings.download_dir))`（已在佇列或 `DownloadedIndex` 找得到就略過）；其他、查不到頻道、播放清單、沒有 FFmpeg → 輸入框。設定頁「自動下載頻道」清單＋「加入頻道…」（背景解析，加入前確認）/「移除」；`SettingsDialog(channel_resolver=...)`。MCP 工具說明與回覆訊息依是否有白名單調整（`McpServer.has_auto_channels()`，**AI 不能讀取或修改清單**）。測試：`tests/test_gui.py`、`tests/test_url_parser.py`、`tests/test_mcp_server.py`、`tests/test_downloader.py` |
| beta.2：自動寫入 AI 助理設定 | 使用者問「偵測到有安裝 Claude 就自動寫入設定檔？」→ 同意改為「偵測到就顯示按鈕、按下才寫入」，Codex 一起做。新檔 `core/ai_clients.py`（無 Qt）：偵測 `%APPDATA%\\Claude`（一般版優先）與 `%LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude`（Store 版）、`CODEX_HOME` 或 `~/.codex`；`add_to_claude_desktop()`（JSON 合併，保留其他 key 與同一項的 env）、`add_to_codex()`（**文字層級修改 TOML**：只替換 `[mcp_servers.yt-media-tool]` 段的 command / args，保留註解、其他鍵與 CRLF；寫入前以 `tomllib` 驗證結果；以 inline table 等其他寫法定義時拒絕）。格式錯誤一律不修改（`ConfigState.INVALID`）；寫入前備份為 `<檔名>.ytmt-backup-<時間>`，以暫存檔 + `os.replace` 寫入。Claude Code（`~/.claude.json`）**不自動修改**，只提供 `claude mcp add --scope user …` 指令。設定頁：每個 AI 助理一列狀態＋「加入 / 更新」按鈕；按下後自動勾選允許，提示按「儲存」並完全結束 AI 助理。測試：`tests/test_ai_clients.py`、`tests/test_gui.py` |
| 測試與文件 | 新檔 `tests/test_mcp_server.py`（含以獨立程序啟動 `main.py --mcp` 的端對端測試）、`tests/test_gui.py`、`tests/test_release_config.py`（SetupMutex 一致）；README 新章節「AI 助理（MCP）」（Claude Desktop / Claude Code / Codex 設定範例）、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（第 J 段） |

**v2.9.3**（使用者截圖回報：「重開軟體後已完成但進度卻寫 0%」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 打包：FFmpeg 換建置、CI 升級 | 原 FFmpeg 建置被刪除（見第 5 節「打包」）；`actions/upload-artifact` v5 → v6（GitHub Actions 淘汰 Node.js 20） |
| 修正：重新開啟後「已完成」的任務進度顯示 0% | 進度是執行期欄位，不寫入資料庫（`DownloadTask.progress` 預設 0）；`storage/database.py` `_row_to_task()` 載入狀態為已完成的任務時設為 100%。未完成、失敗、取消的任務維持 0%。測試：`tests/test_queue_manager.py`（恢復佇列時檢查進度） |

**v2.9.2**（使用者：「以使用者角度檢查文字與功能及漏洞」第六次；這次做安全性檢查，三項強化）

| 項目 | 修改的檔案與重點 |
|---|---|
| cookies.txt 副本不再放進下載資料夾 | 原本副本在 `<下載資料夾>\.ytmt_tmp\task_*\cookies.txt`：下載到隨身碟 / 網路磁碟 / 雲端同步資料夾時，程式被強制結束會把登入資訊留在那裡。`utils/paths.py` 新增 `private_temp_dir()`（`%LOCALAPPDATA%\YT_Media_Tool\tmp`）與 `clear_private_temp()`；`core/downloader.py` `download()` 只在來源為 file 時建立 `tmp\cookies_<id>_<亂數>`，`finally` 刪除；`app.py` 取得單一執行個體鎖後清除上次殘留 |
| 安裝更新前再核對一次檢查碼 | `core/updates.py`：`_verified`（路徑 → SHA256，由 `download_update` 記錄）、`ensure_unchanged(setup)`——沒有記錄或檢查碼不同時刪除檔案並拋出 `UpdateError`；`gui/main_window.py` `install_update()` 在 `launch_installer` 前呼叫，檔案被刪時清掉 `_update_path` 讓使用者可重新下載。原因：背景下載後可能隔很久才按安裝，期間檔案可能被其他程式更換 |
| 外部文字一律以純文字顯示 | Qt 的訊息視窗與 tooltip 會自動判斷 HTML（第一行有 `<b>`、`<a href>`、`<img>` 等標籤就整段當 HTML）。新檔 `gui/safe_text.py` `plain()`（會被判定為 HTML 時把 `<` 換成全形 `＜`；`mightBeRichText` 在 **`PySide6.QtGui.Qt`**，不是 QtCore）。套用在：佇列 / 選歌視窗 / 歷史紀錄 / 本機轉檔的 tooltip，以及「無法加入」「加入佇列」「播放清單」三個訊息視窗 |
| 已檢查、沒有問題的部分 | 外部程式都以參數清單呼叫（無 shell）；檔名（影片標題、使用者修改的名稱、播放清單資料夾、.m3u8）都經 `sanitize_filename`，`..`、路徑分隔字元、保留名稱無法跳出資料夾；SQL 皆參數化；更新只連 GitHub 的 https 固定網址且版本號以正則驗證；`open_media` 只開 .mp3 / .mp4；workflow 的輸入值經環境變數傳入、權限最小化 |
| 測試與文件 | `tests/test_cookies.py`、`tests/test_updates.py`、`tests/test_gui.py`；README（cookies 副本位置）、WINDOWS_INTEGRATION_TESTS（H6 改寫、C37） |

**v2.9.1**（使用者：「以使用者角度檢查文字與功能」第五次；這次著重實際貼網址的情境）

| 項目 | 修改的檔案與重點 |
|---|---|
| 修正：`…&list=WL`（稍後觀看）、`LL`（喜歡的影片）、`RDMM`（我的合輯）整個網址被拒絕 | `core/url_parser.py`：`_PLAYLIST_ID` 長度由 10–64 放寬為 2–64；影片網址帶著無法辨識的 `list` 參數時視為單支影片（不再報「播放清單 ID 格式不正確」）。讀不到私人清單時沿用既有行為：只加入該影片並附說明 |
| 修正：連同文字貼上的網址被拒絕、一般文字被列為「不支援的網址」 | `core/url_parser.py`：`split_input()` 從文字中取出網址（網址前後緊接文字、括號、句號皆可；兩個網址黏在一起會分開）；新增 `looks_like_url()` 與 `ParseResult.ignored`——不是網址的文字（歌名、留言、編號）放進 `ignored`，不算 `invalid` |
| 「無法加入」訊息 | `gui/main_window.py`：只有文字沒有網址時顯示「找不到 YouTube 網址…」；無法加入的網址最多列 `MAX_INVALID_SHOWN`（8）個，其餘以「…等共 N 個」表示；標題文字「以下網址不支援」→「以下網址無法加入」 |
| 錯誤訊息 | `core/errors.py`：新增私人 / 不存在的播放清單說明（需排在「does not exist → 影片不存在」之前）；修正「Firefox或」少一個空白。`core/converter.py`：FFmpeg / Deno 缺失說明第一項改為「重新安裝本程式的最新版」 |
| 裝回舊版時的訊息 | `storage/database.py` 新增 `DatabaseTooNewError`；`app.py` `TOO_NEW_DATA_MESSAGE`：「設定與紀錄是由較新版本建立的…請安裝最新版」＋下載頁網址（原本顯示「資料庫版本 3 比程式支援的版本 2 新」，使用者實際遇過） |
| 測試與文件 | `tests/test_url_parser.py`、`tests/test_gui.py`、`tests/test_converter_and_errors.py`、`tests/test_database.py`；README「貼上網址」、WINDOWS_INTEGRATION_TESTS（C35、C36） |

**v2.9.0**（使用者從第四次檢查提出的新功能中選了「說明 → 使用說明」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 新功能：使用說明 | `core/updates.py` 新增 `HELP_PAGE`（固定網址 `https://github.com/makodo123/YT_Media_Tool#readme`）；`gui/main_window.py`：「說明」選單最上方 `help_action`「使用說明（開啟網頁）」，快捷鍵 F1（`QKeySequence.StandardKey.HelpContents`），`open_help()` 以 `QDesktopServices.openUrl` 開啟，失敗時顯示網址 |
| 測試與文件 | `tests/test_gui.py::test_help_menu_opens_user_guide`；README「更新與設定」表、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C34） |

**v2.8.2**（使用者：「以使用者角度檢查文字與功能」第四次；使用者選「A：先發修正」，新功能延後）

| 項目 | 修改的檔案與重點 |
|---|---|
| 修正：設定「同時下載數量」上下箭頭看不見 | `gui/theme.py`：樣式表不再套用到 `QSpinBox`（套用後 Fusion 不畫箭頭，只剩空白方塊），改由 Fusion＋深色調色盤繪製，與 `QDoubleSpinBox`（速度上限）一致 |
| 文字：HTTP 403 / 404 | `core/errors.py`：403 不再叫使用者「更新 yt-dlp」（打包版無法自行更新）→「請按重試；一直發生請到說明 → 檢查新版本更新本程式」；404 改白話 |
| 文字：「檢查相依元件」→「檢查程式元件」 | `gui/main_window.py`（選單、對話框標題、FFmpeg / Deno 缺失橫幅改為「請重新安裝最新版」）、`gui/convert_dialog.py`、README、WINDOWS_INTEGRATION_TESTS（B4） |
| 文字：設定與整理歌名 | `gui/settings_dialog.py`：品質說明改為「影片沒有所選畫質時…在『品質』欄標示 ⚠」、「播放清單產生清單檔」→「下載播放清單時產生播放順序檔（.m3u8）」；`gui/rename_dialog.py`：說明改成三行（做什麼 / 步驟 / 安全說明） |

同次提出、使用者尚未選的新功能：「說明 → 使用說明」（開啟網頁版 README）、記住上次選的格式和品質、依章節分割、MP3 音量統一、完成後睡眠 / 關機。

**README 改版（v2.8.1 之後，未發版）**（使用者：「以使用者角度來看 README 有需要文字修正？」→「都修正」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 結構 | `README.md`：一般使用者在前（開頭一句話說明能做什麼＋使用聲明＋目錄 → 下載與安裝（含系統需求）→ 更新到新版本 → 解除安裝 → 功能 → 常見問題 → 資料存放位置 → 已知限制 → 授權），之後「開發者說明」（技術清單、開發用系統需求與環境變數、原始碼安裝、打包、專案架構、測試；原內容標題各降一級，內容未改） |
| 內容 | 功能表拆成四類並改白話（「安全」→「檔案安全」、「實際品質揭露」→「實際畫質 / 音質提示」、「並行」→「同時下載數量」、網址格式改白話、演出者改為「整理後的演出者，找不到時用頻道名稱」、設定補上自動整理歌名與自動下載更新）；更新段落寫明自動更新與「2.6.0 / 2.7.0 需手動安裝一次」；新增常見問題（SmartScreen、YouTube 登入驗證、資料庫版本較新、沒有新版提醒、找不到 FFmpeg）；已知限制改為使用者能做的事；使用者段落統一用「您」 |

**v2.8.1-beta.2**（使用者：「按下檢查更新應該跳出一個視窗說正在檢查更新，如果有進度條更好，下載和安裝更新也是一樣，成功或失敗都要顯示出來，不要讓使用者去看 log」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 更新視窗 | 新檔 `gui/update_dialog.py`：`UpdateDialog`（非強制回應）＋ `UpdateView(state, message, progress)`；狀態 CHECKING / LATEST / CHECK_FAILED / PORTABLE / AVAILABLE / DOWNLOADING / DOWNLOAD_FAILED / READY / INSTALLING / UPDATED / INSTALL_FAILED，各有標題（成功「✓」綠、失敗「✕」紅）、說明、進度條（檢查與安裝為跑動的不定進度、下載為百分比）與按鈕；按鈕以 `actionRequested` 通知主視窗（retry_check / download / cancel / install / page / copy）。視窗只負責顯示 |
| 主視窗 | `gui/main_window.py`：`check_for_updates(manual=True)` 立即開啟視窗；`update_view()` 依目前狀態產生畫面（`_install_view` 優先，其次檢查中、檢查失敗、已是最新、免安裝版、可安裝、下載中、下載失敗、可下載）；`_refresh_update_dialog()` 在檢查結果、下載進度、下載完成時更新；`_on_update_action()`。手動檢查的結果不再用 QMessageBox。取消下載時工作執行緒送出 `UpdateCancelledError`，回到「可下載」。橫幅「下載並安裝 / 重試」與新的「顯示進度」連結會開啟視窗。`install_update()` 確認後顯示 INSTALLING 再啟動安裝程式；啟動失敗顯示 INSTALL_FAILED。`check_previous_update()` 重新開啟後 300 ms 開啟視窗：成功顯示 UPDATED；失敗顯示 INSTALL_FAILED（原因由 `updates.summarize_install_log()` 整理），橫幅「查看原因」重新開啟視窗；「複製詳細資訊」把原因與記錄最後 30 行複製到剪貼簿（取代舊的「開啟安裝記錄檔位置」） |
| 記錄檔整理 | `core/updates.py` `summarize_install_log()`：去掉時間戳；找不到記錄 → 安裝程式沒有執行（防毒 / 被刪除）；有「Installation process succeeded」但版本沒變 → 可能裝到其他資料夾；「Message box」/「Exception message:」後一行 → 「安裝程式顯示：…」；其他 → 被中斷或舊程式沒在時間內關閉 |
| 測試與文件 | `tests/test_gui.py`（檢查中的視窗與不定進度條、結果、失敗與重試、自動檢查失敗不開視窗、下載進度 42%、取消下載、下載失敗、重新開啟後成功 / 失敗原因與複製、安裝程式啟動失敗）、`tests/test_updates.py`（記錄檔整理）；README、WINDOWS_INTEGRATION_TESTS（C27b） |

**v2.8.1**（使用者測試自動更新時，日誌兩次出現 `HTTP Error 403: rate limit exceeded`，選擇「額度用完就改用網頁」）

| 項目 | 修改的檔案與重點 |
|---|---|
| 備用的版本查詢 | `core/updates.py`：`fetch_latest_release()` 先呼叫 `_fetch_from_api()`；任何 `OSError` / `ValueError`（含 403 / 429 額度用完）→ `_fetch_from_page()`：開啟 `RELEASES_PAGE`（`https://github.com/<repo>/releases/latest`），以轉址後的 `geturl()` 比對 `_TAG_URL`（只接受本儲存庫的 `/releases/tag/vX.Y.Z`，測試版與其他網址回傳 None），`setup_digest=None`；下載時只以 `.sha256` 驗證（`download_update` 原本就支援 digest 為 None）。兩者都失敗時拋出 `UpdateCheckError`（`RATE_LIMIT_MESSAGE` 或 `OFFLINE_MESSAGE`） |
| 白話訊息 | `gui/main_window.py` `_on_update_failed()`：手動檢查失敗時顯示 `UpdateCheckError` 的訊息 |
| 測試與文件 | `tests/test_updates.py`（額度用完改用網頁、網頁方式仍驗證 .sha256、異常轉址、兩者都失敗的訊息）、`tests/test_gui.py`；README、WINDOWS_INTEGRATION_TESTS（C27a）。已在雲端以真實 GitHub 確認網頁方式取得 2.8.0 |

**v2.8.0**（使用者從第三次「實用小工具」建議中選了四項）

| 項目 | 修改的檔案與重點 |
|---|---|
| 資料庫 v3 | `storage/database.py` MIGRATIONS 新增版本 3：`download_tasks` 加 `file_name`、`clip_start`、`clip_end`；`download_history` 加 `is_clip`；新增 `completed_downloads()`（已完成、非片段、新 → 舊）。`core/task_models.py`：`DownloadTask.file_name / clip_start / clip_end`、`is_clip`、`clip_text`；新函式 `parse_clock()`（「90」「1:30」「1:02:30」「1:30.5」、全形冒號）、`format_clock()`、`clip_text()`。`core/queue_manager.py` `TaskSpec` 同步新增三個欄位 |
| 只下載片段 | `core/downloader.py`：`clip_range()`（依影片長度檢查：開始超過長度 → 錯誤；結束超過長度 → 到結尾）、`clip_file_suffix()`（檔名加「（片段 1.20-4.35）」，Windows 檔名不能有「:」）；`_run_download(..., clip)` 設 `download_ranges`（`yt_dlp.utils.download_range_func`）且 `force_keyframes_at_cuts=False`；片段不下載字幕；實際品質附「；片段 …」。`gui/main_window.py`：網址列下方「只下載片段：開始～結束」、`clip_range()`、`_reset_clip()`（加入後自動取消勾選）；只允許一部影片（含 `watch?v=…&list=…` 時只下載該影片、不展開清單）。`gui/queue_table.py` 品質欄附「｜片段 …」；詳細資訊顯示片段 |
| 已下載過提醒 | 新檔 `core/download_index.py`：`video_key()`（同一影片的各種網址視為相同）、`DownloadedIndex`（同影片同格式取最新且檔案仍存在的紀錄）。`gui/main_window.py` `_finish_add(..., check_downloaded, confirmed)` → `_confirm_already_downloaded()` → `ask_already_downloaded()`（「略過已下載的」/「仍要下載」/「取消」；測試以 monkeypatch 取代 `ask_already_downloaded`）。從歷史紀錄重新下載、片段、選歌視窗勾選的影片不詢問 |
| 播放清單同步 | `gui/playlist_dialog.py` 重寫：`PlaylistGroup.names / downloaded`，欄位「影片名稱｜預計檔名｜長度｜已下載」；已下載的預設不勾選（從清單中某支影片加入時仍只勾選該影片）、「只選未下載的」按鈕、搜尋也比對預計檔名。`gui/main_window.py` `_on_playlists_expanded` 填入 names / downloaded；`_add_playlist_batch()` 把同資料夾已下載的歌以 `known_files` 帶入。`core/playlist_files.py` `add_batch(..., known_files)`：同資料夾＋清單名稱＋格式已有批次時沿用（同一個 .m3u8），`_same_folder` 改名為公開的 `same_folder` |
| 選歌時的預計檔名 | `core/downloader.py` `PlaylistEntry.channel`（extract_playlist 讀 channel / uploader）；`MainWindow.planned_name()`（與下載時相同的 `clean_title` 規則：MP3 用頻道補演出者、MP4 不補；設定關閉時原標題）。對話框點兩下只能編輯「預計檔名」欄（`itemDoubleClicked` → `editItem`）；`custom_names()` 只回傳勾選且改過的；`choose_playlist_entries()` 仍回傳 `list[list[str]]`，修改的檔名放在 `self._custom_names`。下載時 `task.file_name` 優先：檔名直接採用，「演出者 - 歌名」拆成歌曲資訊 |
| 測試與文件 | `tests/test_gui.py`（片段、已下載提醒三種回答、格式不同 / 檔案刪除 / 片段不算、重新下載不問、同步、m3u 包含舊歌、預計檔名、對話框）、`tests/test_download_index.py`（新）、`tests/test_database.py`（v2 → v3 migration）、`tests/test_task_models.py`、`tests/test_downloader.py`、`tests/test_playlist_files.py`、`tests/integration/test_local_pipeline.py`（真實 yt-dlp / FFmpeg 片段 MP3 / MP4、指定檔名寫入歌曲資訊）；README（功能表、專案架構補齊）、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C30–C33） |

**v2.7.1**（修正：使用者回報 v2.6.0 → v2.7.0 的「立即安裝並重新開啟」後程式沒有重新開啟、版本仍是 2.6.0）

| 項目 | 修改的檔案與重點 |
|---|---|
| 根本原因 | 程式啟動時把自己放進設有 `KILL_ON_JOB_CLOSE` 的 Windows Job Object（關閉程式時一併結束 ffmpeg）。舊的 `allow_children_to_outlive()` 用 **JobObjectBasicLimitInformation（class 2）** 想取消它，但 `KILL_ON_JOB_CLOSE` / `BREAKAWAY_OK` 是「延伸」旗標，class 2 **不會清除**；安裝程式又繼承了 Job，所以程式一關閉，剛啟動的安裝程式就被系統一起終止。舊的 CI 測試（`verify_self_update`）是由 CI 直接執行安裝程式，沒有經過程式的 Job，所以沒抓到 |
| Job Object 修正 | `utils/win_job.py` 重寫：`_kernel32()` 定義 `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`，`_set_job_flags()` 一律用 class 9；`kill_children_on_exit()` 設 `KILL_ON_JOB_CLOSE`；`allow_children_to_outlive()` 改設 `BREAKAWAY_OK`（不含 KILL）；`CloseHandle` 補 argtypes（64 位元 handle 才不會被截斷，mutex 才真的釋放） |
| 啟動安裝程式 | `core/updates.py` `launch_installer()`：加 `CREATE_BREAKAWAY_FROM_JOB`（失敗時退回不加）、`/LOG=<資料資料夾>\updates\install.log`，回傳紀錄檔路徑；新增 `install_log_path()` |
| 失敗時讓使用者知道 | `storage/settings.py` 新增 `pending_update_version`；`gui/main_window.py` `install_update()` 啟動前記下目標版本，`check_previous_update()`（`__init__` 最後呼叫）在下次開啟時比對：版本仍舊 → 視窗上方顯示「上次自動更新到 X 沒有完成」＋「下載安裝程式」「查看安裝紀錄」；成功 → 狀態列「已更新到 X」 |
| CI 端到端驗證 | `app.py` 新增隱藏參數 `--install-update <setup.exe>`（只供 CI，經過與按鈕相同的 Job / mutex / `launch_installer()` 路徑）；`scripts/verify_installer.py` 新增 `verify_update_from_app()`：由已安裝的程式啟動安裝程式後立即結束，檢查 `install.log` 出現「Installation process succeeded」且程式被重新開啟 |
| 測試與文件 | `tests/test_updates.py`（breakaway 與退回、紀錄檔）、`tests/test_gui.py`（失敗 / 成功的下次開啟提示）；版本號 2.7.1；RELEASE_NOTES「已知限制」、WINDOWS_INTEGRATION_TESTS C27 |

**v2.7.0**（使用者從「實用小工具」建議中選了「整理舊檔案的歌名」；beta.2 依實測修正）

| 項目 | 修改的檔案與重點 |
|---|---|
| beta.2 修正：合輯資料夾與訊息 | `core/title_cleanup.py` 新增 `clean_playlist_title()`：「Mix - <完整標題>」→「合輯 - 演出者 - 歌名」（使用者自己的清單名稱不改）；`gui/main_window.py` `_playlist_folder()` 新下載即用整理後的資料夾名稱。`core/batch_rename.py`：`RenamePlan` / `RenameResult` 新增 `is_dir`，`scan()` 也列出合輯資料夾（含所選資料夾本身）、`media_files()`；`apply()` 先改檔案、再由深到淺改資料夾；`undo()` 反序。`utils/paths.py` 新增 `replace_path_prefix()`；`storage/database.py` `rename_folder()`、`core/queue_manager.py` `rename_folder()`、`core/playlist_files.py` `rename_folder()`；`gui/main_window.py` `_on_folder_renamed()`（也更新「儲存至」與設定的下載資料夾）。`gui/rename_dialog.py`：資料夾列以 📁 標示、摘要顯示「掃描了 N 個 MP3 / MP4：可以整理…；另有 K 個已經整理好」、所選資料夾被改名時欄位跟著更新、復原時依相反順序同步。`packaging/installer_notice.txt`：資料位置改為白話說明 |
| 整理舊檔案的歌名 | 新檔 `core/batch_rename.py`：`proposed_stem()`（以 `clean_title({"title": 檔名, "channel": ""})` 整理，保留「 (1)」重複編號）、`scan()`（只看 .mp3 / .mp4，略過以 `.` 開頭的檔案與資料夾如 `.ytmt_tmp`）、`apply()`（`sanitize_filename` 後以 `move_no_overwrite` 改名，已存在加「 (1)」，只差大小寫時略過；同名字幕 `影片.srt`、`影片.<語言>.srt` 一併改；最後更新同資料夾 `.m3u8` 的檔名行與 `#EXTINF` 標題）、`undo()`（原檔名已被使用時略過並回報）。新檔 `gui/rename_dialog.py`：資料夾、包含子資料夾、掃描、預覽表格（勾選、點兩下修改新檔名）、全選 / 全不選、改名（先確認）、復原上次改名。`storage/database.py` `rename_output_path()`（佇列與歷史，路徑比對不分大小寫）、`core/queue_manager.py` `rename_output_path()`（記憶體中的任務＋發出 TASK_UPDATED）、`core/playlist_files.py` `rename_file()`；`gui/main_window.py`：「工具 → 整理舊檔案的歌名…」、`open_rename_dialog()`、`on_files_renamed()`。`gui/theme.py`：`QTableView::indicator` 也加外框 |
| 測試與文件 | `tests/test_batch_rename.py`（新）、`tests/test_gui.py`（改名後佇列 / 歷史 / 播放仍正確、使用者修改檔名、播放清單紀錄跟著改名）；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C29） |

**v2.6.0**（使用者選了「歌名自動整理」與「自動下載並安裝更新」；beta.2、beta.3 依實測修正）

| 項目 | 修改的檔案與重點 |
|---|---|
| beta.3 修正：MP4 也整理、更多標題寫法 | `core/title_cleanup.py`：`clean_title(info, channel_fallback)`，MP4 傳 `False`——只在 YouTube 歌曲資訊或標題中找得到演出者時整理，否則回傳 None（vlog 等維持原標題）；歌名括號（含中文的 `[ ]`）改由 `_from_title_bracket()` 處理：演出者取括號**前**的文字（括號在最前面時取括號後到第一個分隔符），括號後緊接的「…版」（`_VERSION_MARK`，例如 5525版、5525+2版）接在歌名後，其餘（Official Stage Video、`|` 說明、`_` 描述）丟棄；`_plausible_artist()`：不含句子標點（含 ：＋）、每位中文演出者不超過 8 字；「Official Stage / Performance Video」視為雜訊。`core/downloader.py`：MP4 也套用。使用者截圖的 3 個標題已加入測試 |
| beta.2 修正：YouTube「合輯」讀不到 | `core/url_parser.py` 新增 `ParsedUrl.playlist_source_url`：清單 ID 以 `RD` 開頭（YouTube 自動產生的合輯）時改用播放頁面網址 `watch?v=…&list=RD…`（`playlist?list=RD<影片ID>` 也從 ID 推回影片），yt-dlp 會從播放頁面讀取合輯；一般清單仍用 `playlist?list=`。`gui/main_window.py` `_expand_playlists` 改用它。`core/errors.py`：「unviewable」錯誤改為中文說明 |
| beta.2 修正：相信音樂等的標題寫法 | `core/title_cleanup.py`：`[ ]` 內含中文時視為歌名（「歌手 [ 歌名 ]」）；合唱以 ╳ × ＆ 連接時每位演出者分別去掉英文（`_drop_translations`）；中英文之間沒有空格（「MAYDAY五月天」）也能拆（頻道名稱不拆，避免「SMG音乐」變「音乐」）；「Official Live Video」「纯享」視為雜訊；✦★♪ 等裝飾符號去掉；括號外是一句話（含，。！？或超過 40 字）時不當演出者。使用者合輯的 8 個標題已加入 `tests/test_title_cleanup.py` |
| 歌名自動整理（beta.1 只有 MP3；beta.3 起 MP4 也套用，見上） | 新檔 `core/title_cleanup.py`：`clean_title(info)` 優先用 YouTube 的 `track`＋`artists`；否則移除含雜訊字（Official、MV、Lyrics、動態歌詞、4K…）的括號與前後雜訊字，`【】《》「」『』` 內的文字視為歌名、括號外為演出者，否則以「 - 」「｜」拆成演出者與歌名（頻道名出現在哪邊，哪邊就是演出者），沒有演出者時用 `clean_channel()`（去掉 - Topic、VEVO、官方頻道…）；中文後的英文翻譯（以大寫開頭）去掉，但 Remix / Live / Acoustic 等版本字保留；`( )`、`[ ]` 中非雜訊的內容保留在歌名後。`core/downloader.py`：MP3 且 `DownloadPreferences.clean_titles` 時設定 `info["track"]`、`info["artist"]`、`info["artists"]`（供 FFmpegMetadata），檔名用 `演出者 - 歌名`；`DownloadResult.title` 仍為原標題。設定 `clean_titles`（預設開） |
| 自動下載並安裝更新 | `core/updates.py`：`fetch_latest_release()`（版本＋安裝程式在 API 的 `digest`）、`LatestRelease`（下載網址由固定的 `DOWNLOAD_BASE`＋tag 組成）、`download_update()`（先取 `.sha256`，與 API digest 不一致即停止；下載到 `.part` 邊算 SHA256，相符才改名；已下載且驗證過則沿用；清除舊檔；可取消；大小上限 1 GB）、`is_installed_build()`（frozen 且有 `unins000.exe`）、`launch_installer()`（`win_job.allow_children_to_outlive()`＋`release_app_mutex()` 後以 `/SILENT /SUPPRESSMSGBOXES /NORESTART /WAITPID=<pid> /RESTARTAPP=1` 啟動）；`_request()` 只允許 GitHub 的 https 網址。`gui/main_window.py`：`_on_update_checked` 接 `LatestRelease`、`start_update_download()`（背景執行緒＋`_UpdateSignals`）、`show_update_banner()`（下載中 / 已下載 / 失敗重試 / 安裝版 / 免安裝版五種狀態）、`install_update()`（確認、轉檔中拒絕、`_closing_for_update` 略過關閉時的下載詢問）。`utils/win_job.py`：`allow_children_to_outlive()`、`release_app_mutex()`。`packaging/installer.iss`：`InitializeSetup` 依 `/WAITPID` 用 OpenProcess＋WaitForSingleObject 等待（最多 60 秒）、`[Run]` 依 `/RESTARTAPP=1` 以 `runasoriginaluser` 重新開啟。設定 `auto_download_updates`（預設開）。下載位置 `%LOCALAPPDATA%\YT_Media_Tool\updates` |
| 測試與文件 | `tests/test_title_cleanup.py`（新，26 種標題）、`tests/test_updates.py`（下載驗證、檢查碼不符、不完整、取消、網址限制、安裝版判斷）、`tests/test_gui.py`（橫幅各狀態、安裝流程）、`tests/integration/test_local_pipeline.py`（整理後的檔名與 MP3 標籤）；`scripts/verify_installer.py` 新增 `verify_self_update()`：CI 實測覆蓋安裝會等待執行中的程序、完成後重新開啟程式；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C26–C28） |

**v2.5.0**（使用者從「實用小工具」建議中選了 2 項；beta.2 修正標題版本）

| 項目 | 修改的檔案與重點 |
|---|---|
| beta.2 修正：標題版本不一致 | `__init__.py`：`APP_DISPLAY_NAME = f"{APP_NAME} v{__version__}"`（原本寫死「YT Media Tool V2.0」，視窗與所有對話框標題都顯示 V2.0）；「關於」改顯示 `APP_NAME`＋版本；`packaging/version_info.txt` 檔案描述、README / THIRD_PARTY_NOTICES / main.py / setup_windows.bat 的「V2.0」移除；`--version` 輸出改為「YT Media Tool v2.5.0」 |
| beta.2 修正：檢查新版本的說明 | `gui/main_window.py` `_on_update_checked`：已是最新時說明「目前已是最新的正式版」，測試版不會自動提醒 |
| 本機檔案轉 MP3 | 新檔 `core/local_convert.py`：`convert_to_mp3()` 先 FFprobe 確認有音訊 → FFmpeg（參數清單、`-progress pipe:1` 回報進度、可取消）寫到輸出資料夾的隱藏暫存檔 `.ytmt_convert_<亂數>.mp3` → `verify_output` → `FileNameReserver`＋`move_no_overwrite` 改成 `原檔名.mp3`（已存在加「 (1)」）；失敗 / 取消只刪自己的暫存檔；`ConvertError` 為中文原因。新檔 `gui/convert_dialog.py`：非強制回應視窗、加入 / 拖曳檔案、音質、存到「原資料夾」或指定資料夾、逐檔進度與結果、雙擊在檔案總管中顯示、關閉時詢問取消。`gui/main_window.py`：「工具 → 本機檔案轉 MP3…」、`open_converter()`；把本機影音檔拖到主視窗即開啟轉檔視窗（網址仍放進輸入框）；主視窗關閉時若轉檔中先詢問 |
| 播放清單檔（.m3u8） | 新檔 `core/playlist_files.py`：`PlaylistFileStore` 把每個播放清單批次（資料夾、清單名稱、格式、影片順序、已完成檔名、清單檔名）存在 `application_settings` 的 `playlist_files.batches`（最多 50 筆）；任務完成時重寫清單檔（UTF-8、相對路徑、依清單順序、只列存在的檔案；暫存檔＋`os.replace`）；第一次建立時同名檔存在改用「 (1)」。`gui/main_window.py`：`_on_playlists_expanded` 登記批次（2 部以上）、`_on_task_finished` 更新（例外只記錄）。設定 `playlist_m3u`（預設開） |
| 測試與文件 | `tests/integration/test_local_convert.py`（新，真實 FFmpeg：轉檔、不覆蓋、沒有聲音 / 非影音檔、取消）、`tests/test_playlist_files.py`（新）、`tests/test_gui.py`（轉檔視窗、拖曳本機檔、播放清單下載後產生 .m3u8）；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C22–C25） |

**v2.4.0**（使用者第三次「使用者角度檢查」：修正 4 個問題＋使用者選定的 4 項新功能）

| 項目 | 修改的檔案與重點 |
|---|---|
| 修正：等待中任務「開啟位置」跳錯誤 | `gui/main_window.py` `_reveal()`：播放清單子資料夾在開始下載前還不存在 → 開啟最近的上層資料夾 |
| 修正：播放清單 / 歷史紀錄加入的任務先顯示網址 | `gui/main_window.py` `_finish_add(titles=...)`（`TaskSpec.title`）；`redownload(..., title)`；`gui/history_dialog.py` 回呼多傳影片名稱；`PASTED_VIDEO_TITLE` 佔位名稱不當成標題 |
| 修正：選擇視窗不知道會存到哪 | `gui/playlist_dialog.py` `destination` 參數；`choose_playlist_entries(groups, output_dir)` |
| 整理：設定對話框 | `gui/settings_dialog.py` 分成「下載」「其他功能」「FFmpeg（通常不需更改）」「YouTube 登入資訊」群組；「預設儲存資料夾」改為「下載資料夾」；內容放進 `QScrollArea`，`_fit_to_screen()` 最高為螢幕 90% |
| 修正：品質欄截斷「320 kbps → 128 kbp…」 | `gui/queue_table.py` 品質欄寬 150 → 185 |
| 新功能：下載速度上限 | `storage/settings.py` `rate_limit_mbps`（0＝不限制，上限 100）、`download_preferences()` 把合計上限平均分給 `max_concurrent`；`core/downloader.py` `DownloadPreferences.rate_limit` → yt-dlp `ratelimit`；設定對話框 `QDoubleSpinBox` |
| 新功能：下載字幕（MP4） | `core/downloader.py` `choose_subtitle()`（上傳者字幕依 繁中→中文→簡中→英文，其次任何語言，最後才用自動產生字幕）、`_download_subtitle()`（影片完成後另跑一次 `skip_download` 的 yt-dlp，`FFmpegSubtitlesConvertor` 轉 srt；失敗只加附註）、`_move_subtitle()`（`影片名.srt`，已存在改 `影片名.<語言>.srt`，不覆蓋）；`actual_quality` 結尾附「；字幕：繁體中文」等；主視窗「下載字幕」勾選框（只在 MP4 顯示，存於設定 `download_subtitles`） |
| 新功能：自動帶入剪貼簿網址 | `gui/main_window.py` `auto_paste_clipboard()`（`applicationStateChanged` 變為 Active 時）、`_on_clipboard_changed()`（程式在前景時複製的內容記為已處理）；略過輸入框或佇列中已有的網址；設定 `auto_paste_clipboard`（預設開） |
| 新功能：新版本提醒 | 新檔 `core/updates.py`（`fetch_latest_version()` 讀 GitHub `releases/latest` 的 `tag_name`、`is_newer()`；下載頁用固定網址 `RELEASES_PAGE`）；`gui/main_window.py` `check_for_updates()`（背景 `BackgroundJob`）、`update_banner`（「前往下載頁面 / 略過這個版本」）、選單「說明 → 檢查新版本…」；`app.py` 啟動 3 秒後檢查（不在 smoke test）；設定 `check_updates`、`skipped_update_version`；`gui/theme.py` `QLabel#infoLabel` |
| 重構 | `Downloader(metadata_provider=...)` 改為 `preferences_provider` → `DownloadPreferences(embed_metadata, rate_limit, subtitles)`，每個任務開始時讀取一次；`app_context.py` 對應修改 |
| 測試與文件 | `tests/test_updates.py`（新）、`tests/test_downloader.py`、`tests/test_gui.py`、`tests/integration/test_local_pipeline.py`（字幕成功 / 失敗 / 沒有字幕三種情況，以真實 yt-dlp＋FFmpeg）；README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C18–C21） |

**v2.3.0**（使用者第二次「使用者角度檢查」後選定的 4 項新功能＋歷史紀錄改善）

| 功能 | 修改的檔案與重點 |
|---|---|
| 歌名、演出者與封面 | `core/converter.py`：`postprocessors(..., embed_metadata)` 加入 `FFmpegThumbnailsConvertor`（jpg、before_dl）、`FFmpegMetadata`、`EmbedThumbnail`；`core/downloader.py`：`metadata_provider`（v2.4.0 起併入 `preferences_provider`）、`writethumbnail`、`POSTPROCESSOR_STAGES` 新增「寫入歌曲資訊中」「嵌入封面中」、`SILENT_POSTPROCESSORS`；`app_context.py` 接上設定；`storage/settings.py` 新增 `embed_metadata`（預設開）；`gui/settings_dialog.py` 勾選框 |
| 播放清單子資料夾 | `gui/playlist_dialog.py`：`selected_by_group()`；`gui/main_window.py`：`choose_playlist_entries()` 改回傳 `list[list[str]]`、`_playlist_folder()`、`_finish_add(folders=...)`；`storage/settings.py` 新增 `playlist_subfolder`（預設開） |
| 拖曳網址 | `gui/main_window.py`：`setAcceptDrops`、`dragEnterEvent` / `dropEvent` / `_dropped_text()` / `_append_urls()`；輸入框 `setAcceptDrops(False)` |
| 雙擊播放 | `utils/system_open.py`：`open_media()`（只開 .mp3 / .mp4）、`_open_with_default_app()`；`gui/main_window.py`：`play()`、表格 `doubleClicked`、右鍵「播放（雙擊）」 |
| 全部完成通知 | `gui/main_window.py`：`_batch_counts`、`_idle_timer`（800 ms）→ `_check_queue_idle()` → `notify_queue_finished()` → `_show_notification()`（`QSystemTrayIcon`）＋ `QApplication.alert`；`storage/settings.py` 新增 `notify_on_complete`（預設開） |
| 歷史紀錄改善 | `gui/history_dialog.py` 重寫：只顯示檔名（完整路徑在提示）、搜尋、狀態顏色、雙擊 `reveal()`、右鍵複製網址 / `redownload()`；`gui/main_window.py`：`open_history()`、`redownload()`（`_finish_add(clear_input=False)`） |
| 文字 | `core/queue_manager.py`：取消訊息「使用者已取消」→「已取消下載」 |
| 測試與文件 | `tests/test_gui.py`、`tests/integration/test_local_pipeline.py`（`test_embed_title_artist_and_cover`：真實 yt-dlp＋FFmpeg 驗證 MP3 / MP4 的 title、artist 與 mjpeg 封面）、`tests/test_converter_and_errors.py`、`tests/test_queue_manager.py`；README、`docs/RELEASE_NOTES.md`、`docs/WINDOWS_INTEGRATION_TESTS.md`（C12–C17、E6a） |

**v2.2.0**（beta.1 → beta.2）

- 播放清單選擇對話框：新檔 `gui/playlist_dialog.py`（`PlaylistPickerDialog`、`PlaylistGroup`）：列出名稱與長度、搜尋、
  全選 / 全不選（只影響目前顯示的項目）、勾選清單本身＝整個清單；`playlist?list=` 預設全勾，`watch?v=…&list=…` 只預勾該影片
  （不在清單中時插在最前面）；讀取失敗時退回只加入該影片。
- `gui/main_window.py`：移除「展開播放清單」勾選框，含播放清單的網址一律開啟選擇對話框。
- `core/downloader.py`：`PlaylistEntry` 新增 `video_id`、`duration`。
- `gui/theme.py`：勾選框（`QCheckBox::indicator`、`QTreeView::indicator`）加上明顯外框，勾選時填滿藍色。
- beta.2：`gui/queue_table.py` 的 `quality_text()`：MP3 原始音源低於目標時顯示「192 kbps → 124 kbps ⚠」。
- 測試：`tests/test_gui.py`、`tests/fakes.py`、`tests/test_downloader.py`；文件：README、RELEASE_NOTES、WINDOWS_INTEGRATION_TESTS（C7、C8、C4）。

**v2.1.3**（只發 beta.1，由 v2.2.0 取代）

- `core/task_models.py`：狀態名稱「等待中 / 已完成 / 已取消」。
- `gui/queue_table.py`：狀態欄直接顯示階段（「MP3 轉檔中」，不再是「轉檔中（MP3 轉檔中）」）。
- `gui/main_window.py`：整體狀態加上「等待」筆數；詳細資訊把失敗原因放最前面；儲存設定時只套用有變更的項目
  （`_apply_settings_to_ui(previous)`）；記住上次使用的下載資料夾（`_ensure_output_dir` 寫回 `settings.download_dir`）。
- `core/errors.py`：年齡限制 / 會員專屬訊息改為提示可設定登入資訊；機器人驗證訊息改為「Firefox 或 cookies.txt」。
- `gui/settings_dialog.py`：cookies 說明改寫、統一用「您」；`gui/history_dialog.py`：提示文字修正。

**v2.1.2 以前**（摘要）

- v2.1.2：品質欄「720p（最高 1080p）」（`describe_selection` / `describe_result`）；cookies 來源移除 Chrome / Edge。
- v2.1.1：品質欄只在不同時顯示「目標 → 實際 ⚠」；`release.yml` 自動去除 tag 前後空白。
- v2.1.0：Inno Setup 安裝程式（`packaging/installer.iss`、`scripts/build_installer.*`、`scripts/verify_installer.py`）；
  具名 mutex `YTMediaTool_AppMutex`；EXE 版本資源由 `__init__.py` 自動產生；`tests/test_release_config.py`。
- v2.0.0 系列：Windows CI / Release workflow / FFmpeg 驗證流程；cookies 功能；Qt 繁中翻譯；批次移除；
  總進度不計失敗與取消；發行檔縮小（移除 `opengl32sw.dll` 與非中文翻譯、FFmpeg 改 BtbN LGPL shared）；
  修正 Windows「等待刪除」與「全部取消」競爭。

### 2.4 專案結構（主要檔案）

```
main.py                         啟動檔（開發與 PyInstaller 共用）
requirements.txt / -dev.txt     全部固定版本（已確認皆有 win_amd64 / py3.14 wheel）
pyproject.toml                  套件資訊、版本號、pytest、ruff 設定（Apache-2.0）
src/yt_media_tool/
  __init__.py                   __version__（版本號唯一來源；EXE / 安裝程式自動取用）
  app.py                        進入點：日誌、Job Object、具名 mutex、單一執行個體鎖、Qt 中文翻譯、--smoke-test / --version、
                                --install-update <setup.exe>（隱藏參數，只供 CI 驗證程式內自動更新）
  app_context.py                組合 DB / 設定 / Downloader（cookies_provider、preferences_provider）/ QueueManager
  core/task_models.py           任務模型與狀態機（等待中 / 下載中 / 轉檔中 / 已完成 / 失敗 / 已取消）
  core/url_parser.py            網址分類、正規化、去重、錯誤原因
  core/downloader.py            yt-dlp 下載引擎（暫存隔離、取消、驗證、不覆蓋移動、播放清單讀取、字幕、DownloadPreferences）
  core/converter.py             FFmpeg / FFprobe / Deno 偵測、ffprobe 驗證、格式選擇、後處理（含歌名與封面）
  core/updates.py               新版本檢查（API，額度用完改用 Releases 網頁）、下載與驗證安裝程式、啟動安裝（脫離 Job）、
                                安裝記錄 updates\install.log 與白話原因整理（summarize_install_log）
  core/title_cleanup.py         歌名自動整理（演出者 - 歌名）
  core/batch_rename.py          舊檔案批次改名（字幕、.m3u8 同步；不覆蓋；可復原）
  core/download_index.py        已下載過的影片（依歷史紀錄；已下載過提醒、播放清單同步）
  core/local_convert.py         本機影音檔轉 MP3（暫存檔→驗證→不覆蓋移動、進度、取消）
  core/playlist_files.py        播放清單檔（.m3u8）批次記錄與產生
  core/saved_playlists.py       記住下載過的播放清單、判斷新歌
  core/cookies.py               YouTube cookies 設定 → yt-dlp 參數（cookies.txt 只用副本）
  core/queue_manager.py         佇列排程、取消、重試、保存與恢復（不依賴 Qt）
  core/errors.py                例外 → 中文說明（yt-dlp、FFmpeg、cookies、磁碟、權限）
  storage/database.py           SQLite（參數化 SQL、PRAGMA user_version migration，目前 v3）
  storage/settings.py           AppSettings（cookies、embed_metadata、playlist_subfolder、notify_on_complete、rate_limit_mbps、
                                download_subtitles、auto_paste_clipboard、check_updates、auto_download_updates、skipped_update_version、
                                pending_update_version、playlist_m3u、clean_titles 等）
  gui/main_window.py            主視窗（加入佇列、播放清單、拖曳、剪貼簿帶入、字幕勾選、雙擊播放、批次操作、完成通知、新版本提醒）
  gui/playlist_dialog.py        播放清單選擇對話框（勾選、預計檔名可修改、已下載標示與「只選未下載的」）
  gui/saved_playlists_dialog.py 檢查播放清單的新歌
  gui/history_dialog.py         下載歷史（搜尋、在檔案總管中顯示、重新下載）
  gui/rename_dialog.py          整理舊檔案的歌名（預覽、改名、復原）
  gui/update_dialog.py          更新視窗（檢查中 / 下載進度 / 可安裝 / 安裝中 / 成功或失敗原因）
  gui/convert_dialog.py         本機檔案轉 MP3 視窗
  gui/queue_table.py            表格 model、品質 / 狀態文字、進度條與操作按鈕 delegate
  gui/settings_dialog.py        設定（含「YouTube 登入資訊（選用）」）
  gui/qt_bridge.py / workers.py / theme.py / i18n.py
  utils/paths.py                AppData、隨附檔位置、安全檔名、FileNameReserver
  utils/win_job.py              Job Object（延伸限制資訊 class 9；結束時終止子程序；自動更新前改為允許脫離）、具名 mutex（供安裝程式偵測；自動更新前釋放）
  utils/system_open.py          開啟資料夾、在檔案總管中選取檔案、以預設播放器開啟 MP3 / MP4
  utils/logging_utils.py
tests/                          單元、GUI（pytest-qt）、integration/（本機 HTTP＋真實 yt-dlp / FFmpeg）、fakes.py
scripts/
  setup_windows.bat / run_dev.bat / build_exe.bat   Windows 開發與打包
  build_installer.py / .bat     以 Inno Setup 建立 setup.exe 與 .sha256
  verify_installer.py           CI 中實際靜默安裝、啟動、轉檔、自動更新（/WAITPID、/RESTARTAPP；並經由已安裝程式的
                                --install-update 端到端驗證）、解除安裝並檢查捷徑與登錄
  fetch_ffmpeg.ps1              依 manifest 下載並驗證 FFmpeg 到 vendor/ffmpeg
  verify_dist.py                發行資料夾檢查 + 大小報告 + 用隨附 FFmpeg 實際轉 MP3 / MP4
  make_release_zip.py           壓縮 zip 並產生 .sha256
  ci_run.ps1                    CI 執行包裝：失敗時把最後 80 行輸出轉成 GitHub 註解
  stability_check.py            隨機延遲、反覆執行測試，找出不穩定的測試（CI 使用）
  junit_annotations.py          pytest 失敗 → GitHub 註解（找不到結果檔時略過）
  make_icon.py                  產生 assets/app.ico
packaging/
  yt_media_tool.spec            PyInstaller one-folder（FFmpeg 於 COLLECT 後複製；版本資源由範本產生）
  version_info.txt              EXE 版本資源範本（$VERSION$ / $VERSION_TUPLE$）
  ffmpeg_manifest.json          FFmpeg 版本 / 網址 / SHA256（唯一來源）
  installer.iss                 Inno Setup 6.5+ 安裝程式腳本
  installer_notice.txt          安裝精靈顯示的使用聲明
  ChineseTraditional.isl        繁中語系備援副本（Inno Setup 內建版本優先）
.github/workflows/
  windows-ci.yml                push main：Windows 測試 + 完整打包 + 建立並實測安裝程式（與 Release 同流程）
  release.yml                   Run workflow / 推 tag / 推 release/v* 分支 → 測試、打包、安裝程式 → 建立 Release
  ffmpeg-verify.yml             manifest 變更時交叉驗證 FFmpeg SHA256
  ffmpeg-candidates.yml         比較 FFmpeg 候選建置的大小與 MP3 支援（只在修改此檔時執行）
docs/WINDOWS_INTEGRATION_TESTS.md   Windows 實機測試清單（A–I 段；C12–C17、E6a 為 v2.3.0，C18–C21 為 v2.4.0，C22–C25 為 v2.5.0，C26–C28 為 v2.6.0，C29 為 v2.7.0，C30–C33 為 v2.8.0 新功能；C27 已於 2.8.0 → 2.8.1 實機確認成功）
docs/RELEASE_NOTES.md               Release 頁面說明（release.yml 會讀取）
THIRD_PARTY_NOTICES.md              第三方授權
```

---

## 3. 剛剛做的關鍵決定，以及為什麼這樣決定

### 3.0 AI 助理（MCP，v2.10.0）的決定

| 決定 | 原因 |
|---|---|
| **自動下載只限使用者設定的頻道白名單**（v2.10.0-beta.3），且每批 ≤10 部、播放清單仍需確認、AI 不能改清單 | 使用者想讓 AI 直接下載；「任何 YouTube 網址」無法防止提示詞注入或 AI 選錯影片，白名單把自動下載限制在使用者事先確認有權利的頻道。頻道以 ID（UC…）比對，名稱或 @帳號改了也不受影響 |
| **AI 不能開始下載**，只能把網址放進輸入框，由使用者按「加入佇列」 | 影片標題、說明、播放清單名稱由上傳者決定，可能藏有誘導 AI 的文字（提示詞注入）；也符合「只下載有權利的內容」須由使用者本人確認。使用者同意此設計 |
| 只有三個工具，沒有刪除、改設定、指定資料夾 | 被誘導時的最壞情況只是輸入框多出網址 |
| 預設關閉、每次呼叫都重新檢查設定 | 取消勾選立即生效，不必重新啟動 AI 助理 |
| 用 AppData 的收件資料夾交給視窗程式，不用本機網路連接埠 | 不會被同一台電腦上的其他使用者或網頁連線；程式沒開時下次開啟仍會出現 |
| 自行實作 stdio 協定，不加 `mcp` 套件 | 只需要約 100 行；官方套件會帶入 pydantic、anyio、starlette 等，發行檔變大且要驗證 Windows wheel |

### 3.1 最近幾輪（v2.1.3～v2.8.1）的決定

| 決定 | 原因 |
|---|---|
| README 改為**一般使用者在前、開發者說明在後**，功能表分四類、用白話 | README 也是 GitHub 首頁並隨發行檔放進程式資料夾，讀者多半是一般使用者；原本「YouTube 登入驗證」「資料存放位置」「已知限制」排在打包說明之後，使用者看不到。 |
| 手動檢查、下載、安裝都在**同一個更新視窗**顯示每一步與結果；自動檢查（啟動時）仍只用橫幅，不跳視窗 | 使用者要求看得到進度與成功 / 失敗；啟動時自動檢查若每次跳視窗會打擾。安裝本身由 Inno Setup 的進度視窗顯示（`/SILENT`），程式已關閉無法顯示，所以重新開啟後再告訴使用者結果。 |
| 失敗原因從安裝記錄檔整理成白話，並提供「複製詳細資訊」 | 使用者不該去找 log；需要回報時一鍵複製即可。 |
| API 額度用完時改用 Releases 網頁的轉址判斷最新版（不讀網頁內容），驗證只靠 `.sha256` | 未登入的 GitHub API 每個網路每小時 60 次，家用 / 行動網路常多人共用同一個對外位址；網頁轉址沒有這個限制。少了 API 的第二份檢查碼，但 `.sha256` 與安裝程式都來自同一個 GitHub Release、走 https，仍能擋下下載不完整或被竄改的檔案。 |
| 片段用 yt-dlp 的 `download_ranges`（只抓需要的部分），不重新編碼（`force_keyframes_at_cuts=False`） | 從兩小時的演唱會截一首歌時不必下載整部影片；重新編碼影片很慢。代價是 MP4 開頭可能提早 1～2 秒（從前一個關鍵畫面開始），已寫在提示中；MP3 不受影響。 |
| 片段**一次只用於一部影片**，加入後自動取消勾選 | 多部影片很少需要同一段時間；忘記取消勾選會讓之後的下載都被截短。 |
| 片段檔名加「（片段 開始-結束）」、歷史紀錄標記 `is_clip` | 避免與完整版同名；片段不能算「已下載過整部影片」。 |
| 「已下載過」只看**同格式且檔案還在**的紀錄 | 使用者刪掉檔案或要另一種格式時，再下載是合理的，不該打擾。 |
| 選歌視窗勾選的影片不再跳「已下載過」詢問 | 選歌視窗已標示「✓ 已下載」並預設不勾選；使用者刻意勾選代表要再下載。 |
| 播放清單同步沿用**同一個 .m3u8**（同資料夾＋清單名稱＋格式），並把資料夾中已下載的歌一起列入 | 只下載新歌時若另建清單檔，會出現只有新歌的「清單 (1).m3u8」，音樂播放器裡清單就不完整。 |
| 預計檔名只在**使用者修改過**時才指定檔名；沒改的仍在下載時以完整資訊整理 | 選歌視窗只有標題與頻道，下載時有 YouTube 歌曲資訊（影片中的音樂）更準確。 |
| 資料庫升到 v3（新增欄位，舊資料預設空白） | 片段與指定檔名必須跟著任務保存，重新開啟程式、重試都不會遺失。 |
| 自動更新的安裝程式**脫離 Job Object**（`BREAKAWAY_OK` ＋ `CREATE_BREAKAWAY_FROM_JOB`），而不是乾脆不用 Job | Job 仍需要：關閉程式時一併結束 ffmpeg，避免殘留程式鎖住檔案。只有自動更新那一刻放行安裝程式。 |
| 新增 `--install-update` 隱藏參數讓 CI **經過程式本身**啟動安裝程式 | v2.6.0 的錯誤只在「由程式啟動、程式隨即結束」時出現；CI 直接執行安裝程式測不到。 |
| 寫安裝紀錄檔＋下次開啟比對版本 | 安裝程式是靜默執行，失敗時使用者什麼都看不到；至少要告訴使用者沒更新成功、給手動下載與紀錄檔。 |
| 不嘗試讓 v2.6.0 / v2.7.0「自己」更新成功 | 錯誤在舊版已安裝的程式碼裡，新版無法改變舊版的行為；只能請使用者手動安裝一次。 |
| 整理舊檔案**只改檔名、不改檔案內容**（不重寫 MP3 標籤） | 重寫標籤需要 FFmpeg 重新封裝整個檔案，風險與時間都較高；改名可完整復原。舊檔名本身沒有頻道資訊，所以不用頻道名稱補演出者。 |
| 改名時**同步字幕、.m3u8、佇列、歷史與播放清單紀錄** | 否則字幕不再自動載入、清單找不到歌、「雙擊播放」「在檔案總管中顯示」會說檔案不存在。 |
| 合輯資料夾名稱**下載時就整理**，且整理工具也能改**合輯資料夾**（只限「Mix - …」，使用者自己命名的資料夾不動） | 使用者實測發現最亂的是資料夾名稱（YouTube 合輯標題含第一首的完整標題）；一般資料夾名稱是使用者自己取的，不應自動改。 |
| 改資料夾時**先改檔案、再由深到淺改資料夾**，復原與同步紀錄都**依相反順序** | 檔案的新舊路徑都以改名當下的資料夾為準；順序錯了，佇列與歷史紀錄會對不上路徑。 |
| 掃描結果一定說明**掃描了幾個檔案、幾個已整理好** | 使用者實測時看到「沒有需要整理的檔案」以為沒反應；其實是檔案已在下載時整理好。 |
| 改名一定**先預覽、使用者確認**，並提供**復原** | 規則不可能每次都對；使用者可取消勾選或直接修改新檔名。 |
| YouTube「合輯」（`list=RD…`）改從**播放頁面網址**讀取（v2.6.0-beta.2） | 合輯沒有獨立的清單頁面，用 `playlist?list=` 會得到「unviewable」；yt-dlp 對 `watch?v=…&list=…` 會從播放頁面讀出合輯，一般清單則轉到清單頁面（查 yt-dlp `_extract_from_playlist` 原始碼確認）。只對 `RD` 開頭的清單改，降低影響範圍。 |
| 含中文的 `[ ]` 視為歌名括號；歌名括號後的「…版」**保留為版本**（v2.6.0-beta.2／beta.3） | 使用者常下載的相信音樂（五月天等）寫法是「歌手 [ 歌名 ] 5525版 Official Stage Video」；同一首歌有多個版本（5525版、5525+2版），保留才分得出來。英文標題的 `[Acoustic]`、`[Remastered]` 不含中文，仍接在歌名後。 |
| 演出者需「像名稱」才採用（不含句子標點、每位中文演出者不超過 8 字） | 中國節目頻道的標題常是「周深《歌名》_ 某人盛赞：…」或「光良联手陈卓璇对唱《勇气》，…」，括號外是描述句；寧可只留歌名。 |
| 自動更新**只在安裝版**自動下載與安裝，免安裝版導向下載頁 | 免安裝版沒有安裝程式可執行，也不能保證有權限覆寫資料夾；安裝版由 Inno Setup 處理升級（清除舊 `_internal`、捷徑、登錄）最可靠。 |
| 安裝程式需**同時符合** GitHub API 的 `digest` 與 Release 的 `.sha256` | 兩個來源互相核對，下載不完整或被竄改時不會執行；網址由程式固定組成，不採用 API 回傳的連結。 |
| 安裝**一定先詢問**，不在背景自動安裝 | 安裝要關閉程式，會中斷下載與轉檔；由使用者決定時機（轉檔進行中直接拒絕）。 |
| 安裝程式用 **`/WAITPID` 等舊程式結束**，程式先**取消 Job Object 的子程序終止並釋放 mutex** | 程式的 Job Object 會在結束時終止所有子程序（包括安裝程式）；安裝程式偵測到 mutex 會停止；舊程式未結束時覆蓋會遇到檔案使用中。三者都處理後才能「關閉 → 安裝 → 重開」。 |
| 歌名整理：MP3 一律整理；**MP4 只在標題中找得到演出者時整理**（beta.3 起）；佇列與歷史仍顯示原標題 | 使用者下載的音樂 MP4 也希望整理（beta.2 實測）；但 MP4 常是 vlog、教學，用頻道名稱補演出者會很奇怪，所以 MP4 只做有把握的整理。保留原標題讓使用者能對照。 |
| 歌名整理**優先用 YouTube 提供的歌曲資訊**，規則整理不出合理結果時保留原標題 | YouTube 的「影片中的音樂」資訊最準確；標題寫法五花八門，寧可不整理也不要整理錯。 |
| 標題**不再寫死「V2.0」**，`APP_DISPLAY_NAME` 由 `__version__` 產生 | 使用者發現標題「V2.0」與實際版本 2.4.0 不一致；原始規格的名稱「YT Media Tool V2.0」只是產品名，改為顯示實際版本以免誤會。安裝程式與捷徑使用 `APP_NAME`（不含版本），升級不受影響。 |
| 新版本提醒**不提醒測試版**（維持） | 測試版給使用者自己試用；一般使用者只該收到正式版提醒。訊息已說明此事。 |
| 播放清單檔用 **`.m3u8`（UTF-8）**，不用 `.m3u` | 使用者要求的是 .m3u 清單檔；.m3u 在許多播放器以系統編碼讀取，中文歌名會變亂碼，.m3u8 是同一種格式的 UTF-8 版本。 |
| 清單檔**每完成一首就重寫**，批次資訊存在資料庫 | 下載完成順序不固定、可能失敗後重試、程式可能中途關閉；每次依原清單順序重寫，只列出存在的檔案，最後一定完整。 |
| 只有從播放清單加入 **2 部以上**才產生清單檔 | 只下載一首時清單檔沒有意義。 |
| 本機轉檔先寫**隱藏暫存檔、驗證後才改名**，與下載相同的不覆蓋規則 | 沿用檔案安全設計：原檔絕不修改，轉一半失敗或取消不會留下殘缺的 .mp3，也不會蓋掉同名檔。 |
| 本機轉檔放在**獨立的非強制回應視窗**，不進下載佇列 | 轉檔與下載是不同的工作（沒有網址、速度、重試）；獨立視窗可邊轉檔邊操作主視窗。 |
| 本機轉檔的檔案類型以 FFprobe 判斷「有沒有聲音」，副檔名清單只用於篩選 | 副檔名不可靠；沒有聲音的影片會給清楚的原因，而不是 FFmpeg 錯誤訊息。 |
| **字幕另外跑一次 yt-dlp（`skip_download`），不與影片一起下載** | yt-dlp 下載字幕失敗時，除非開 `ignoreerrors` 否則會讓整個下載失敗；開 `ignoreerrors` 又會吞掉真正的下載錯誤。分開處理後字幕只是附加項目，失敗只在詳細資訊加附註。 |
| 字幕**只下載一種語言**，自己依偏好選，不用 yt-dlp 的 `subtitleslangs` 清單 | `subtitleslangs` 會下載清單中所有符合的語言；YouTube 自動翻譯字幕幾乎涵蓋所有語言，會產生一堆檔案。上傳者提供的字幕優先於自動產生字幕（品質較好）。 |
| 字幕存成 `影片名.srt`（不嵌入 MP4） | 依使用者選項的說明；同名 .srt 播放器會自動載入，也方便另外編輯。 |
| 「下載字幕」是**全域設定**（主視窗勾選框），不是每個任務各自記錄 | 每個任務記錄需要資料庫 migration；全域設定在任務開始時讀取，對尚未開始的任務也生效，提示文字已說明。 |
| 速度上限是**全部任務合計**，平均分給同時下載數 | yt-dlp 的 `ratelimit` 以單一下載計算；使用者在意的是整體網路佔用。變更後對下一個開始的任務生效。 |
| 自動帶入剪貼簿**只放進輸入框，不自動加入佇列** | 避免誤下載；使用者仍要按「加入佇列」。程式自己複製的網址（右鍵「複製網址」）不帶入，同一份剪貼簿只帶入一次。 |
| 新版本提醒用**固定的下載頁網址**、只讀 `tag_name`，自動檢查失敗不顯示錯誤 | 不信任 API 回傳的連結；只取得版本號、不傳送個人資料；離線時不打擾使用者。只比較正式版（`releases/latest` 不含預先發行）。 |
| 設定對話框加**捲動區域**並限制高度 | 群組化後內容變高，在小螢幕或 125% 縮放時「儲存」按鈕可能超出螢幕。 |
| **移除「展開播放清單」勾選框**，含播放清單的網址一律開啟「選擇要下載的影片」對話框（v2.2.0） | 使用者回報「不勾選就無法加入」（最可能是貼了 `watch?v=…&list=…`，未勾選只加入單支），並要求能選歌。用一個選擇視窗同時解決兩件事，介面上不再有容易誤會的勾選框。 |
| `watch?v=…&list=…` **只預勾貼上的那一支**；`playlist?list=` 預設全勾 | 從網址列複製時多半只想要正在播的那首；想要整個清單按「全選」即可。 |
| MP3 降級顯示「**192 kbps → 124 kbps ⚠**」（v2.2.0-beta.2） | 使用者要求與 MP4 的「1080p → 720p ⚠」一致；原本只有「192 kbps ⚠」看不出實際音質。 |
| 狀態「**已取消 / 已完成 / 等待中**」（v2.1.3） | 「取消」狀態就在「取消」按鈕旁邊，看起來像按鈕。 |
| **記住上次使用的下載資料夾**、儲存設定時只套用有變更的項目 | 原本重開程式或存設定後，主視窗的資料夾 / 格式 / 品質會被重設回預設值。 |
| 年齡限制 / 會員專屬錯誤訊息改為「可設定登入資訊後重試」 | 原本寫「無法下載」，與 README「帳號有權觀看即可下載」矛盾；以使用者自己帳號登入屬正當驗證，非規避。 |
| v2.1.3 **不發正式版**，直接由 v2.2.0 取代 | beta.1 實測就回報播放清單問題，修正屬新功能，依規則升 minor 版本。 |
| **歌名與封面用 yt-dlp 內建後處理**（Metadata / EmbedThumbnail＋縮圖轉 JPEG），不另加 mutagen 等套件 | 與 yt-dlp 官方 `--embed-metadata --embed-thumbnail --convert-thumbnails jpg` 一致，只需隨附的 FFmpeg（FFmpeg 內建 mjpeg 編碼器與 WebP 解碼器，LGPL 版本也有；使用者以 v2.3.0-beta.1 實機確認封面正常）；縮圖在任務暫存資料夾處理，不影響檔案安全設計。JPEG 播放器相容性最好、檔案較小。 |
| 縮圖轉檔 `when: before_dl`，且列在 `SILENT_POSTPROCESSORS` | 與 yt-dlp CLI 相同時機；它在下載前執行，若觸發狀態變更會讓任務先變「轉檔中」再回「下載中」、進度跳動。 |
| 播放清單子資料夾：**只下載貼上的那一支時不建資料夾** | 使用者只是從清單裡抓一首歌，不該多出一個只有一首歌的資料夾。 |
| 完成通知用 **800 ms 單次計時器延後判斷**是否全部結束 | 佇列事件以非同步送到主執行緒；測試中發現連續完成的任務會讓「佇列已空」被判斷兩次，拆成兩則「1 部完成」。延後判斷可合併成一則。 |
| 通知**只在視窗不在前景時**跳出（工作列閃爍＋系統匣通知，15 秒後收起圖示） | 使用者正看著程式時不打擾，只更新狀態列；系統匣圖示不常駐。 |
| 雙擊播放用 `open_media()` **只開 .mp3 / .mp4** | 交給系統預設程式開啟的只限本程式產生的媒體檔，避免意外執行其他類型的檔案。 |
| 輸入框 `setAcceptDrops(False)`，拖放交給主視窗**另起一行附加** | QPlainTextEdit 預設會把拖入的文字插在滑鼠位置，可能插進既有網址中間。 |
| 歷史紀錄「重新下載」**不清除輸入框** | 使用者可能正在輸入其他網址。 |
| 三個新功能都**預設開啟並可在設定關閉**（`embed_metadata`、`playlist_subfolder`、`notify_on_complete`） | 大多數使用者想要；若某環境出問題（例如封面嵌入失敗），可自行關閉而不必等新版。 |
| 使用者**未選**的項目不做（詳見第 4 節） | 2026-10-31 兩次提出選項，使用者都只勾選了部分項目；未經同意不實作。 |

### 3.2 架構、檔案安全與發布的決定（長期有效）

| 決定 | 原因 |
|---|---|
| **yt-dlp 的 `paths.home` 設為任務專屬暫存資料夾**，成品經 ffprobe 驗證後才用 `move_no_overwrite` 移到下載資料夾 | 早期實測發現：yt-dlp 把下載資料夾中**使用者既有的同名中繼檔**當成「已下載」，轉 MP3 後**刪除了使用者的檔案**。現在 yt-dlp 完全不接觸下載資料夾。 |
| 暫存在 `<下載資料夾>\.ytmt_tmp\task_<id>_<亂數>\`，取消 / 失敗只刪自己的資料夾 | 同磁碟區移動為原子操作；不會誤刪其他任務或使用者檔案。 |
| 執行緒（非多程序）＋ `CancelToken`；Windows Job Object（`utils/win_job.py`） | yt-dlp hook 可即時中斷下載；程式結束時 Job Object 一併終止 ffmpeg / deno 子程序。代價：FFmpeg 轉檔中取消要等該步驟結束。 |
| 隨附 **Deno**（pip 套件 `deno==2.9.8`）＋ `yt-dlp-ejs` | yt-dlp 2025.11 起 YouTube 需要 JS 執行環境，缺少時格式不完整。Deno 93.5 MB 無法省。 |
| **cookies 功能**（設定 → YouTube 登入資訊，預設不使用） | 使用者實測遇到「Sign in to confirm you're not a bot」，yt-dlp 官方解法即提供使用者自己帳號的 cookies，屬正當驗證、非規避；經使用者同意後加入。cookies.txt 只用暫存副本（yt-dlp 會寫回檔案、並行會互相覆寫）。 |
| cookies 來源**移除 Chrome / Edge**（只剩不使用 / Firefox / cookies.txt） | Chrome 127+ 的 app-bound encryption 讓 yt-dlp 在 Windows 上讀不到 cookies，使用者回報「選了也沒用」。舊設定的 chrome / edge 載入時自動改回「不使用」。cookies.txt 方式使用者實測成功。 |
| **FFmpeg 用 BtbN win64-lgpl-shared 9.0.2**（使用者選擇） | CI 實測比較：gyan essentials 200.9 MB → lgpl-shared 約 144–167 MB，且為 LGPL、不含 GPL 元件；MP3（libmp3lame）與 stream copy 皆具備。代價：每日建置約兩週就被刪除 → 2026-12 起由 `ffmpeg-mirror.yml` 保存副本到 `ffmpeg-mirror` 分支，fetch 失敗時自動改用（見 v2.11.2）。換版本時：跑 `ffmpeg-candidates.yml`（推送該檔即觸發，結果在執行頁面的註記）→ 更新 manifest 的 url / checksum_url / sha256 / mirror_url → 推送後 ffmpeg-verify 與 ffmpeg-mirror 自動執行。目前為 9.1。 |
| FFmpeg **不交給 PyInstaller**，在 spec 的 COLLECT 之後原樣複製到 `_internal/ffmpeg` | 以 datas 加入時 PyInstaller 分析 DLL 相依，在 `_internal` 最上層多放一份（+142 MB）。 |
| FFmpeg SHA256 一律**交叉驗證**後才寫入 manifest | 下載檔、GitHub release asset digest、建置者公布的 checksums 三者一致才採用。 |
| **安裝程式用 Inno Setup**，預設「只為目前使用者」安裝（可改所有使用者） | 不需系統管理員權限即可安裝與升級；資料本來就在 `%LOCALAPPDATA%`，與安裝位置無關。 |
| 安裝程式以 **AppMutex** 偵測執行中的程式；升級前清除舊 `_internal` | 避免覆蓋執行中的檔案；避免舊版已移除的 DLL 殘留。 |
| 解除安裝時**詢問**是否刪除 `%LOCALAPPDATA%\YT_Media_Tool`，靜默模式預設保留；下載資料夾永不碰 | 使用者資料由使用者決定；影片檔絕不能因解除安裝而遺失。 |
| 版本號以 `__init__.py` 為唯一來源，EXE 版本資源與安裝程式自動取用 | 原本 `version_info.txt` 寫死 2.0.0，升版時會不一致；改為範本並加測試檢查。 |
| Release 用 **workflow_dispatch（使用者按 Run workflow）** | 本雲端環境推送 git tag 被代理 403 擋下；建立公開 Release 需由使用者觸發。 |
| 新功能先發**預先發行版本**（tag 含 `-beta.N`），使用者實測後再發正式版；新功能升 minor、修正升 patch | 自動化測試無法連 YouTube；需使用者實機確認下載與安裝流程。 |
| Windows CI 的打包工作與 Release 完全相同（只差不發布） | 讓每次 push 都驗證完整發行路徑（含安裝程式），不必請使用者反覆按 Run workflow 試錯。 |
| one-folder（`_internal`）而非 one-file | 原始規格要求；啟動快、防毒誤判少。 |
| Apache-2.0 授權 | 使用者建立 repo 時選擇。 |
| **繼續使用 Python＋PySide6（Qt），不改寫成 R 或 Rust / GPUI Component**（2026-11，使用者決定） | 使用者先後問過改用 R、GPUI Component（看到 Discord 以 GPUI 取代 Electron 的貼文）。本程式本來就是原生 Qt 介面、不經瀏覽器，該貼文的理由（擺脫 Chromium 的記憶體用量）不適用；yt-dlp 是 Python，改寫會失去程序內的進度 / 取消掛鉤；發行檔大部分是 FFmpeg（約 140 MB）與 Deno（約 90 MB），換框架省不了；GPUI 尚未 1.0。若使用者在意外觀或效能，在現有架構內改善。 |

---

## 4. 還沒做的下一步

- `v2.9.1-beta.1`（6330fe2）使用者實測下載無誤，已以 `v2.9.1` 發布正式版。
- `v2.9.2-beta.1`（9e96f32）使用者實測下載無誤，已以 `v2.9.2` 發布正式版（第六次檢查：安全性強化，見 2.3）。
- `v2.9.3-beta.1`（58a02d7）使用者實測無誤（含新 FFmpeg），已以 `v2.9.3` 發布正式版（進度顯示修正＋新的 FFmpeg 建置＋upload-artifact v6）。
- `v2.10.0-beta.3`（f161f6c）使用者實測無誤（實際接上 AI 助理，含自動下載頻道），已以 `v2.10.0` 發布正式版（AI 助理＋一鍵加入 Claude Desktop / Codex＋自動下載頻道白名單；beta.1、beta.2 未實測，由 beta.3 取代）。
- `v2.10.1` 已於 2026-11-26 發布為正式版（Latest），sha256 已核對，使用者安裝後確認無誤。
- `v2.11.0-beta.1`（0c5bc64）使用者安裝後實測無誤，已以 `v2.11.0` 發布正式版（Latest，sha256 已核對）。
- `v2.11.1-beta.1` 使用者實測無誤，已以 `v2.11.1` 發布正式版（Latest，sha256 已核對）。第一次發布失敗在「建立 GitHub Release」（原因看不到：日誌需登入，註記只有 exit code 1；tag 也沒有建立）；已修改 release.yml（正式版留下的未完成草稿先刪除再發布、`gh release create` 失敗時把錯誤寫成註記），重跑成功。
- `v2.11.2-beta.1`（22d898f）使用者安裝後實測無誤，已以 `v2.11.2` 發布正式版（Latest，sha256 已核對，beta 已自動隱藏）。
- `v2.11.3-beta.1`（aa7bc5f）使用者安裝後實測無誤，已以 `v2.11.3` 發布正式版（53a6df1，Latest，sha256 已核對，beta 已自動隱藏，公開 Releases 頁面已確認只剩正式版）。
- 2026-12-11：使用者回報不公開影片下載 HTTP 403 → v2.11.4 更新 yt-dlp；使用者確認 1080p 與重試 720p 都成功（720p 失敗是升級前的舊紀錄）；加上整體進度註明後以 `v2.11.5` 發布正式版（Latest，sha256 已核對，兩個 beta 已自動隱藏），**使用者安裝正式版後確認無誤**。
- v2.11.6（資安檢查：套件更新、雜湊鎖定檔、CI 加固、junction 檢查）已發布 `v2.11.6-beta.1`（d09f1f2；Windows CI 49209906259、FFmpeg 驗證 / 副本皆 success；release run 49210901522），4 個附件與 sha256 已核對；使用者尚未回報實測就提出新功能，**改為併入 v2.12.0，不發 v2.11.6 正式版**。
- 2026-12-14：v2.12.0 開發與發布：資安檢查（v2.11.6-beta.1 併入）、儲存資料夾 / 檔案被刪除時清除紀錄、整體進度只算這一批、403 自動重新連線與改用其他格式；beta.1～beta.4 依使用者回饋修正，beta.4 實測無誤後以 `v2.12.0` 發布正式版（Latest，sha256 已核對，所有 beta 已自動隱藏），**使用者安裝正式版後確認無誤**。
- 2026-12-14：v2.12.1（說明 → 開啟記錄檔資料夾）beta.1 實測無誤後以 `v2.12.1` 發布正式版（Latest，sha256 已核對，beta 已自動隱藏），**使用者安裝正式版後確認無誤**。
- 2026-12-22：v2.12.2（第二輪全面審查）beta.1 實測無誤後以 `v2.12.2` 發布正式版（release run 50958635389，Latest，sha256 已核對，beta 已自動隱藏），**使用者安裝正式版後確認無誤**。目前沒有進行中的開發。
- 2026-12-22：使用者要求清理沒用到的小函式。移除 `_escape_outtmpl`、`get_logger`、`unique_output_path`、設定欄位 `playlist_confirm_threshold`（完全沒人用；資料庫中的舊值載入時會略過），以及只有測試在用的包裝 `fetch_latest_version`、`_copy_mcp_command`、`has_playlists`（測試改測實際使用的路徑）。`add_task`、`get_task`、`running_count`、`is_reserved`、`normalized`、`visible_rows` 是測試檢查狀態用的，刻意保留。沒有改版本號、不需要發布。（隨 v2.12.3 一起發布。）
- 2026-12-22：v2.12.3（轉檔中取消立即停止）beta.1 實測無誤後以 `v2.12.3` 發布正式版（release run 50974719951，Latest，sha256 已核對，beta 已自動隱藏），**使用者安裝正式版後確認無誤**。
- v2.12.4 正式版已發布（CI 51069665005、release run 51071240840），附件、sha256、Latest 與 beta 隱藏都已核對；README、發行說明已更新，GitHub 簡介、網站與主題標籤由使用者設定完成（已確認）。使用者確認安裝無誤。
- v2.12.5 正式版已發布（CI 51284678302、release run 51298760075），附件、sha256、Latest 與 beta 隱藏都已核對。使用者確認安裝無誤。
- v2.13.0 正式版已發布（CI 51359764572、release run 51362802089），附件、sha256、Latest 與 beta 隱藏都已核對。使用者確認安裝無誤。目前沒有進行中的開發。
- 前兩次發布（run 51353530781、51356861103）在 pytest 失敗、沒有建立 Release，都是測試時序問題，與程式無關：①任務完成後立刻讀 .m3u8（清單檔是主視窗收到完成事件後才寫入）；②模擬異常結束時舊佇列仍在寫入同一個資料庫。**教訓：發布失敗時不要只修出錯的那一個就請使用者重按，先用 `scripts/stability_check.py` 找齊；寫測試時，由主視窗事件觸發的結果要等內容完整。** windows-ci 的「測試穩定性」工作也要通過才請使用者發布。
- v2.13.1 正式版已發布（CI 51588495703、release run 51596727412），附件、sha256、Latest 與 beta 隱藏都已核對。使用者確認安裝無誤。
- v2.14.0 正式版已發布（CI 51604006710、release run 51687613772），附件、sha256、Latest 與 beta 隱藏都已核對。使用者確認安裝無誤。
- v2.14.1 正式版已發布（CI 51692975233、release run 51705171275），附件、sha256、Latest 與 beta 隱藏都已核對。使用者確認安裝無誤。目前沒有進行中的開發，也沒有待辦的已知問題。
- `scripts/check_components.py` 只能確認 Python 是最新的 Windows 版本，不檢查 Python 本身的漏洞（3.14.11 發布時在 OSV 的 Bitnami 資料中有 11 筆，要等官方新版）；有新版時工具會提醒。
- v2.9.0 正式版已發布，使用者實測下載無誤（beta.1 與正式版皆是）。
- v2.8.2 正式版已發布，使用者實測下載無誤（beta.1 與正式版皆是）。
- v2.8.1 正式版已發布，使用者從 v2.8.0 **自動更新**到 v2.8.1 成功，實測無誤。
- **之後可確認（不急）**：從 v2.9.2 或更舊版本自動更新到 v2.9.3（或下一個正式版）；v2.9.2 起安裝前會再核對一次檢查碼，確認新的更新視窗流程（C27b：下載進度條 → 立即安裝並重新開啟 → 重新開啟後「✓ 更新成功」）。
  若失敗，v2.8.1 起重新開啟後會直接顯示原因，請使用者按「複製詳細資訊」貼過來。
- **不要建議使用者在正常資料下改裝回舊版**：資料庫已是 v4，v2.14.1 以前的版本打不開（v3-backup 可還原，見 README）；v3 時 v2.7.1 以前的版本打不開（使用者曾遇過「資料庫版本 3 比程式支援的版本 2 新」）。

**開發工具**：2026-12-31 已更新（見 v2.15.1）。暫不換：Python 3.15（3.14 維護到 2030-10，主要套件都已有 3.15 的 Windows 版本，要換時再評估）、Inno Setup 7（改了多項預設行為，6.x 仍在更新）。每次發布前檢查 FFmpeg release/9.1 分支與是否有 9.1.1。

之後可能的方向（**皆需使用者決定，未經同意不要做**）：

- 提出過但使用者未選的項目（2026-10-31～11-01）：
  - 多次未選：記住上次在主視窗選的格式與品質。
  - 第三次檢查（v2.4.0）未選：自訂檔名格式（例如「演出者 - 標題」）。
  - **2026-12-23 再次詢問，使用者選「維持不加」**：MP3 音量一致、完成後自動睡眠、依章節分割；同次也沒有選「MP3 歌詞檔（.lrc）」。不要再主動提。
  - 2026-12-31 未選：啟動時自動檢查新歌、用歌名搜尋下載。
  - 2027-01-01 未選：歷史紀錄「重新下載」存回原本的資料夾（維持存到目前的下載資料夾，README 已寫明）。
  - 「實用小工具」建議中仍未選：依章節分割成多首、音量平衡、全部下載完成後自動睡眠 / 關機、另存影片縮圖。
- **多線程下載**：v2.11.0 已把同時下載上限提高到 5（使用者選擇，原始規格為 3）。
  - 使用者**沒有選**「單一影片分段同時下載」（yt-dlp `concurrent_fragment_downloads`）：一般 YouTube 影片走 https 直接下載（yt-dlp 的 HttpFD），
    分段下載只對 HLS / DASH 分段格式（直播錄影等）有效，加速效果很小。
  - 不建議外接 aria2c 多連線（需多附程式，且易被 YouTube 限速或要求驗證）。
- **使用者決定不做（2026-11-29）**：blob 下載器與抖音下載。blob 網址只存在於瀏覽器分頁，需另做瀏覽器擴充功能；常用於刻意不提供下載的網站（DRM、簽名網址），與「不規避存取限制」衝突。抖音：yt-dlp 擷取器常失效且需 cookies、條款不允許第三方抓取、雲端環境無法測試；建議改用抖音 App 官方下載，再以「本機檔案轉 MP3」轉檔。不要再主動提議支援其他網站。
- **使用者決定不裝（2026-11-30）**：fast-anything（把熱點函式改寫成 Rust 的開發工具）。本程式的瓶頸是網路下載與 FFmpeg，Python 計算佔比很小，改 Rust 只會讓打包與 CI 更複雜。
- **使用者決定維持不加數位簽章（2026-12-14）**：簽章不會讓 SmartScreen 警告立即消失（需累積信譽，EV 也不再直接略過），目前使用者少、完整性已有 sha256 與自動更新核對；商業憑證貴且私鑰須放硬體 / 雲端 HSM。日後若要加：優先申請 SignPath Foundation（開源免費、可接 GitHub Actions，但發行者顯示為 SignPath Foundation，且是否接受 YouTube 下載工具未知），其次 Certum 開源憑證（發行者為本人，但難以全自動）。不要主動再提。
- 依 `docs/WINDOWS_INTEGRATION_TESTS.md` 完整跑一次實機清單。
- （已完成）`actions/upload-artifact` 升到 v6（Node.js 24），消除 Node.js 20 淘汰警告；checkout@v5、setup-python@v6 已是 Node.js 24。

### 發布新版本的流程

0. **先執行 `python scripts/check_components.py`**：一次檢查 Python（與隨附的 OpenSSL）、所有 PyPI 套件與 OSV 漏洞。FFmpeg 另外看 release/9.1 分支。
   **檢查 yt-dlp 是否最新**（見第 5 節「流程習慣」的指令）：PyPI 上 `yt-dlp` / `yt-dlp-ejs` 比 `requirements.txt` 新，就一併更新（兩者版本要相符：`yt_dlp.extractor.youtube.jsc._builtin.vendor.VERSION` 等於 yt-dlp-ejs 版本），並看 Changelog 的 **youtube** 段落有沒有修正。
1. 修改程式並補測試；本機跑完整測試數次與 ruff（見第 5 節「流程習慣」）。
2. 同步更新版本號：`src/yt_media_tool/__init__.py`、`scripts/build_exe.bat` 的 `VERSION`、`pyproject.toml`
   （`tests/test_release_config.py` 會檢查三者一致；EXE 與安裝程式版本自動取 `__init__.py`）。修正升 patch、新功能升 minor。
3. 在 `docs/RELEASE_NOTES.md`（Release 頁面內容來源）的「## 最近更新」**最上面加上 `### vX.Y.Z` 與這一版的白話說明**（`tests/test_release_config.py::test_release_notes_describe_current_version` 會檢查；只保留最近幾版）；同時更新 README 與 `docs/WINDOWS_INTEGRATION_TESTS.md`。
   **README 與 GitHub 簡介每次有新功能都要更新（使用者 2026-12-24 交代「記得要更新」）**：README 要通讀（開頭介紹、功能表、AI 助理、常見問題、已知限制），不能只加功能表；README 會附在安裝包中，要在發布前改好。GitHub 簡介（About）本環境沒有權限修改，要主動給使用者 `gh repo edit` 指令。
   （2026-11-18 使用者發現 v2.9.1～v2.9.3 的 Release 頁面都沒寫改了什麼，才加上這一段；這三個舊 Release 的頁面需使用者自行在 GitHub 編輯補上。）
4. 推送到 `main`，等該 commit 的 Windows CI 全部工作（測試；測試穩定性 1/3～3/3；打包 EXE 與安裝程式）都 success，約 4 分鐘。
5. 請使用者開 https://github.com/makodo123/YT_Media_Tool/actions/workflows/release.yml → Run workflow，
   tag 填 `vX.Y.Z-beta.1`；使用者實測無誤後再以 `vX.Y.Z` 發布正式版（程式碼不必再改）。
6. 用 API 確認 Release 的 4 個附件與 `.sha256` 內容（附錄 B），並更新本文件。

---

## 5. 有哪些地方不要碰、有什麼雷

### 檔案安全（最重要）
- **cookies.txt 副本只能放在 `paths.private_temp_dir()`**（AppData），不可放回下載資料夾的 `.ytmt_tmp`（v2.9.2 修正的問題；`tests/test_cookies.py` 守著）。
- **顯示影片標題、播放清單名稱、yt-dlp 錯誤訊息的 tooltip 與訊息視窗要包 `safe_text.plain()`**；第一行是固定文字的訊息不必（Qt 只看第一行判斷是否為 HTML）。
- 安裝更新一定要先 `updates.ensure_unchanged()` 再 `launch_installer()`；GUI 測試若自行指定 `_update_path`，要 monkeypatch `ensure_unchanged`。
- **不要**把 yt-dlp 的 `paths.home` 或 `outtmpl` 改回下載資料夾，也不要開 `overwrites`——會重現「刪除使用者檔案」的嚴重問題（`tests/test_downloader.py::test_same_name_files_are_not_overwritten` 守著）。
- 取消 / 失敗只能刪 `temp_dir`（任務自己的暫存資料夾），不可刪 `.ytmt_tmp` 底下其他東西或下載資料夾內任何檔案。
- 縮圖（`writethumbnail`）也必須留在暫存資料夾；`_run_download` 只挑副檔名為 .mp3 / .mp4 的成品，縮圖會隨暫存資料夾刪除。
- `system_open.open_media()` 的副檔名白名單（.mp3 / .mp4）不要放寬。

### 近期新增功能的雷
- **`--mcp` 模式的標準輸出只能有 JSON-RPC 訊息**：不可 `print`、不可把日誌送到 stdout（日誌寫 `logs\mcp.log`）。
- **不要新增會下載、刪除或改設定的 MCP 工具**（見 3.0；自動下載只由視窗程式依使用者的頻道白名單決定）；新增唯讀工具時回傳內容要附 `UNTRUSTED_NOTE`。
- `mcp_server.SETTING_KEY` 必須等於 `SettingsStore.PREFIX + "mcp_enabled"`（測試守著）；`--mcp` 不可建立程式 mutex 或取得單一執行個體鎖。
- `installer.iss` 的 `SetupMutex` 與 `win_job.SETUP_MUTEX_NAME` 必須一致（測試守著），否則 AI 助理開著時升級會失敗。
- **README 的結構**：前半給一般使用者（白話、用「您」、不放程式碼或網址格式），開發內容一律放在「開發者說明」之後。新增功能時要更新「功能」中對應的表；使用者會遇到的問題加到「常見問題」。README 會由 `build_exe.bat` 複製進發行資料夾。
- 安裝精靈的說明（`installer_notice.txt`）給一般使用者看：不要出現 `%LOCALAPPDATA%` 等環境變數，改用白話路徑。
- **任何改檔名的功能都要呼叫 `MainWindow.on_files_renamed()`**（或同等的 `queue.rename_output_path` 與 `PlaylistFileStore.rename_file`），否則佇列、歷史與播放清單紀錄會指向不存在的檔案。
- 有勾選框的表格 / 清單一定要有 `::indicator` 樣式（`gui/theme.py` 已涵蓋 QCheckBox、QTreeView、QTableView），否則深色主題下未勾選的框看不到。
- **YouTube「合輯」（`list=RD…`）不能用 `playlist?list=` 讀取**；讀取清單一律用 `ParsedUrl.playlist_source_url`。
- **資料庫 schema 已是 v4（v2.15.0）**：新增欄位只能在 `MIGRATIONS` 附加新版本，不可修改既有版本；舊版程式（v2.7.1 以前）開啟 v3 資料庫會顯示「資料庫版本比程式支援的版本新」（降版時會遇到）。
- `_TASK_COLUMNS` 與 `_task_values()`、`TaskSpec`、`QueueManager.add_tasks()` 要一起改，否則新欄位不會被保存。
- **CI 加速（2027-01-02，使用者反映太久）**：7 分 37 秒 → 4 分 6 秒，檢查內容與次數不變。穩定性測試以 `--shard` 分 3 台主機、打包不再等測試完成、測試的 `TEMP` 改用 `runner.temp`（D 槽，pytest 92 → 45 秒）。現在最久的是打包（約 4 分鐘，主要是壓縮與安裝測試）。發布流程只套用 `TEMP`，仍是單一工作依序執行（測試沒過就不會發布）。
- **GUI 測試的等待時間取決於資料庫寫入次數，不是 CPU**（2027-01-01）：Windows CI 的磁碟較慢，28 次寫入擠在 5 秒內會超時（本機怎麼加 CPU 負載都重現不了，要在 `Database.transaction` 後加延遲才重現）。`finish_queue()` 的上限已放寬到 20 秒；新測試盡量少放任務。
- **片段的整合測試需要「索引在開頭」的 MP4**（`clip.mp4` 以 `-movflags +faststart` 產生）：測試用的本機 HTTP 伺服器不支援 Range，FFmpeg 跳到中間讀取會失敗（YouTube 支援 Range，實際使用沒問題）。不要改回用 `sample.mp4` 測片段。
- 片段的檔名後綴與 `actual_quality` 附註以 `clip_range()` 的實際範圍為準（結束超過影片長度時為「結尾」）。
- `MainWindow.ask_already_downloaded()` 是自訂按鈕的 QMessageBox（`exec()`），測試的 `Dialogs` 攔截不到；**測試一律 monkeypatch `ask_already_downloaded`**，否則會卡住。
- `PlaylistPickerDialog` 欄位順序改為「影片名稱｜預計檔名｜長度｜已下載」（`COL_*` 常數），長度在第 2 欄；預計檔名欄只能用 `itemDoubleClicked` 編輯（`NoEditTriggers`）。
- **Job Object 的 `KILL_ON_JOB_CLOSE`、`BREAKAWAY_OK` 是延伸旗標，一律用 `JobObjectExtendedLimitInformation`（class 9）設定**；
  用 Basic（class 2）不會報錯但旗標不會改，v2.6.0 的自動更新就是這樣失敗的。`win_job._set_job_flags()` 不要改回 Basic。
- 自動更新的驗證**必須經過程式本身**（`--install-update` → `verify_update_from_app()`）；只直接執行安裝程式的測試抓不到 Job 問題。
- **自動更新**：不要讓 `launch_installer()` 之外的地方啟動安裝程式；啟動前一定要 `allow_children_to_outlive()` 與 `release_app_mutex()`，
  否則安裝程式會被 Job Object 終止或停在「程式執行中」。`installer.iss` 的 `/WAITPID`、`/RESTARTAPP` 參數名稱與 `updates.launch_installer()` 必須一致，
  只能靠 Windows CI 的 `verify_self_update()`（直接執行安裝程式）與 `verify_update_from_app()`（經由程式本身）驗證。`[Run]` 重新開啟程式那一行不可加 `skipifsilent`（自動更新是靜默安裝）。
- 更新視窗的按鈕與狀態集中在 `gui/update_dialog.py` 的 `_BUTTONS` / `_TITLES`；新增狀態時兩個表都要加，`MainWindow.update_view()` 也要能產生該狀態。測試以 `dialog.state`、`dialog.button_widgets` 檢查。
- 新版本檢查的備用方式依賴 GitHub 的轉址網址格式（`/releases/latest` → `/releases/tag/vX.Y.Z`）；若 GitHub 改版導致比對失敗，`_fetch_from_page()` 會回傳 None（視為沒有新版），不會出錯。
- `updates._request()` 只允許 `https://api.github.com/` 與 `https://github.com/`；不要改成使用 API 回傳的 `browser_download_url`。
- 歌名整理的規則改動後務必跑 `tests/test_title_cleanup.py`；新增案例優先加在那裡。`DownloadResult.title` 必須保持原標題（佇列、歷史、播放清單比對都用它）。
- **不要再在任何地方寫死版本號或「V2.0」**；顯示用名稱一律用 `APP_DISPLAY_NAME`（含版本）或 `APP_NAME`（不含版本）。`installer.iss` 的 `AppName` 不可加版本號（會影響升級辨識與捷徑名稱）。
- 本機轉檔 `convert_to_mp3()`：**不可**讓 FFmpeg 直接寫到正式檔名或使用 `-y`；一律暫存檔 → 驗證 → `move_no_overwrite`。
  取消時由監看執行緒 `kill` FFmpeg，`finally` 刪除暫存檔。
- `PlaylistFileStore` 的 `os.replace` 只能用在本程式記錄的清單檔名（batch 的 `m3u`）；第一次建立一定先找未使用的檔名。
- 測試的 `db` fixture 把資料庫放在 `tmp_path`，檢查資料夾內容的測試要另建子資料夾。
- **測試中的主視窗已關閉自動帶入剪貼簿**（`window` fixture 設 `auto_paste_clipboard = False`）；否則剪貼簿內容會跨測試影響輸入框。
- **新版本檢查只能在 `app.py` 觸發**，不要放進 `MainWindow.__init__`（測試與 smoke test 會連網）。
- 字幕步驟 `_download_subtitle()` 必須維持「任何例外都只回傳附註」；`actual_quality` 結尾的「；字幕：…」附註不可放在開頭（`quality_text()` 從開頭比對「Np」）。
- `Downloader` 的偏好設定一律透過 `DownloadPreferences`，在 `download()` 開頭讀一次；不要在下載途中重新讀取。
- `MainWindow.choose_playlist_entries(groups, output_dir)` 回傳 **`list[list[str]]`（依清單分組）或 `None`（取消）**；測試以 monkeypatch 取代它（`lambda groups, *_:`），改簽名或回傳格式要一起改測試。
- 完成通知依賴 `_idle_timer` 延後判斷；**不要改成在 `_on_task_finished` 當下判斷**（會拆成多則通知，`test_notify_once_when_whole_queue_finishes` 守著）。
- 深色主題下 Fusion 的勾選框未勾選時與背景同色，**看不到**；`gui/theme.py` 的 `::indicator` 樣式不要刪。新增有勾選框的元件（例如 QListView）也要套用。
- `converter.probe_media()` 判斷影像串流時會略過 `attached_pic`（封面）；改這段會讓有封面的 MP3 被誤判為有影像、或 MP4 驗證錯誤。
- 狀態欄文字直接顯示 `task.stage`（例如「準備中」「取得影片資訊中」），測試中的 FakeDownloader 只會停在「準備中」。
- `PlaylistEntry` 的 `video_id` 用來判斷預先勾選；`extract_playlist()` 要持續填入。
- **新增一個設定要改四個地方**：`AppSettings` 欄位（含預設值）、`AppSettings.validated()`（型別與範圍）、
  `SettingsDialog` 的元件與 `result_settings()`；主視窗上的快速開關（例如「下載字幕」）以 `apply_settings` 存回。漏改 `validated()` 時壞掉的設定值會讓程式出錯。

### Windows 專屬的雷（CI 上踩過）
- **從 pwsh 呼叫 Windows PowerShell 5.1**：繼承的 `PSModulePath` 會讓 `Get-FileHash`、`Expand-Archive`、`Compress-Archive` 失效。腳本中一律用 .NET（`fetch_ffmpeg.ps1`）或 Python（`make_release_zip.py`）；`ci_run.ps1` 會清除 `PSModulePath`。
- **PowerShell 5.1 `Set-Content -Encoding UTF8` 會加 BOM**：讀 JSON 用 `utf-8-sig`；寫 JSON 用 `[IO.File]::WriteAllText(..., UTF8Encoding($false))`。
- `.ps1` 要 **UTF-8 with BOM + CRLF**；`.bat` 要 **CRLF**（中文訊息前有 `chcp 65001`）。用 Python 編輯這些檔時記得保留格式（改版本號時用 bytes 取代）。
- PowerShell 的 `$args` 是自動變數，不可自訂使用。
- **測試不可執行假的 .exe**：有桌面的 Windows 會跳「不支援的 16 位元應用程式」對話框卡住 pytest（`test_converter_and_errors.py` 用 `fake_version` fixture 替換 `_version_of`）。
- 路徑比對不要寫死 `/`：`str(Path("/d"))` 在 Windows 是 `\d`。
- Windows 剛刪除的資料夾可能處於「等待刪除」，在其中建立子資料夾會暫時 PermissionError（`_make_task_dir` 已重試）。

### 安裝程式
- `installer.iss` 的 `AppId` GUID **不可更改**（改了會變成另一個程式，無法升級舊安裝）。
- `AppMutex` 與 `win_job.APP_MUTEX_NAME`、`AppDataFolder` 與 `APP_ID` 必須一致（測試會檢查）。
- `.iss`、`installer_notice.txt`、`.isl` 必須是 UTF-8 with BOM + CRLF（測試會檢查），否則中文會亂碼。
- 解除安裝程式會先複製自己到暫存資料夾再執行，原程序立即結束；`verify_installer.py` 以輪詢等待完成。
- 解除安裝的資料刪除提示只刪 `%LOCALAPPDATA%\YT_Media_Tool`，**絕不可**擴大到下載資料夾。
- 本環境（Linux）無法執行 Inno Setup；`.iss` 的修改只能靠 Windows CI 驗證。

### 打包
- FFmpeg 檔案在 spec 的 **COLLECT 之後**手動複製，不要改回 `datas`（會重複打包約 140 MB）。`verify_dist.py` 會檢查。
- `packaging/ffmpeg_manifest.json` 的 `sha256` 只能填**交叉驗證過**的值；`fetch_ffmpeg.ps1` 在 sha256 為空時預設拒絕建置。
- **2026-11-18 已發生一次**：v2.9.3 打包時 `autobuild-2026-10-29-19-17` 已 404；以 `ffmpeg-candidates.yml`（已加上列出 checksums.sha256 與下載檔 SHA256）找到 `autobuild-2026-11-17-12-40` 的 n9.0.2-57-gd838f9f9ae，三方雜湊一致（`8388f846…1b0279`）後更新 manifest。GitHub 回傳的下載網址已變成 **`FFmpeg-Builds/FFmpeg-Builds`**（原 BtbN 儲存庫移到組織），manifest 改用新網址。本雲端環境的代理不允許直接讀取該儲存庫的 API（`add_repo` 也被拒），只能靠 workflow 查詢。
- **BtbN 的 autobuild release 可能被刪除**：若 fetch 404，用 `ffmpeg-candidates.yml`（修改該檔觸發）比較新版本，更新 manifest（url、checksum_url、sha256）後由 `ffmpeg-verify.yml` 驗證。
- **CI 的整合測試用 choco 安裝的 FFmpeg，不是隨附的 BtbN 版本**；隨附版本只由 `verify_dist.py` 驗證 MP3 / MP4 轉檔。換 FFmpeg 版本後，歌名與封面嵌入需請使用者實機確認（或擴充 `verify_dist.py`）。
- spec 的 `_keep()` 會刪除非 `qtbase_zh_TW.qm` / `qt_zh_TW.qm` 的 Qt 翻譯與 `opengl32sw.dll`；若改用 Qt OpenGL / 其他語系需調整。
- 版本號在三處：`__init__.py`、`build_exe.bat` 的 `VERSION`、`pyproject.toml`（測試檢查一致）；
  `release.yml` 另檢查 tag 與版本一致（tag 可為 `vX.Y.Z` 或 `vX.Y.Z-後綴`）。
- `version_info.txt` 是範本，不要填入實際版本號。

### 本雲端環境的限制
- tag 格式常出錯：曾打成 `v2.0.0beta.5`、`v2.5.0beta.1`（少 `-`，發測試版時最常見）、「 v2.1.1」（前面有空白，`release.yml` 現已 `Trim()`）。請提醒格式 `vX.Y.Z` 或 `vX.Y.Z-beta.N`，
  （2026-11-24 起）同一個標籤已發布過時，`release.yml` 的「檢查是否已發布」會略過之後所有步驟並以成功結束（註解「已發布，略過」）；同時按兩次會因 `concurrency` 排隊，第二次略過。
  且要從 workflow 頁面重新 Run，**不要 Re-run 失敗的那次**（會沿用錯誤的輸入與舊 commit）。使用者回報時常貼上舊的 run 連結：先用 API 確認是否真的有新 run。
- 背景監看 Release 時，**不要只看「監看開始後才建立」的 run**：使用者常在 CI 通過的同時就按下 Run workflow（v2.4.0-beta.1 的監看因此漏掉）。
  改用「run id 大於上一次 Release run 的 id」判斷，成功或失敗都回報（v2.4.0 正式版即以此方式監看，附錄 B 有範例）。
- 用 `pkill -f <腳本名>` 停止監看時，會連同執行 pkill 的那個 shell 一起結束（指令列含同樣字串）；改用 `TaskStop` 或記下 PID。
- 使用者回覆「沒問題」有時只是「好的」，有時是「實測無誤」：**先用 API 查是否真的有新的 Release run**，再依情況回覆。
- **不能推送 git tag**（代理 403）；**不能建立 / 刪除 GitHub Release**（屬公開動作，需使用者觸發；推 `release/v*` 分支也被拒）。發布一律請使用者按 Run workflow。
- 連不到 YouTube（代理擋）；`gh` CLI 的 token 無效。GitHub 公開 API（未驗證）可讀 runs / jobs / annotations / releases；job 日誌（`/actions/jobs/<job_id>/logs`）2026-11-01 測試可下載，但不保證一直可用——失敗原因仍以 `ci_run.ps1` / `junit_annotations.py` 轉成註解為主。
- `windows-ci.yml` 設有 `cancel-in-progress`：CI 跑到一半時再 push 會取消正在跑的那一輪；只改 `.md` / `docs/**` 不會觸發 CI。
- 直接推送到 `main`（會觸發 CI）。舊的工作分支 `ccr-8a1768df-b3zofa` 內容都已在 `main`，使用者已於 2026-12-25 刪除；`ffmpeg-mirror` 分支保存打包用的 FFmpeg，不可刪除。
- `main` 有保護規則 `protect-main`（2026-12-25 使用者設定）：禁止刪除與強制推送（force push）；一般推送、CI 與發布不受影響。需要修正已推送的提交時，請新增提交，不要改寫歷史。`ffmpeg-mirror` 由 workflow 強制推送更新，不可套用同樣的規則。
- 新環境需重建 `.venv` 並安裝 GUI 測試用系統套件（附錄 B），否則 pytest 會因 `libEGL.so.1` 缺失而無法啟動。

### 流程習慣
- push 前跑完整測試數次再 commit（曾因指令串接錯誤在測試失敗時推送）：
  ```bash
  QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
  .venv/bin/ruff check src tests main.py scripts
  ```
- 介面改動後用 offscreen 截圖自行檢查（例如建立 `MainWindow` / 對話框後 `widget.grab().save(...)`）。
- 不要叫使用者發布，直到該 commit 的 Windows CI 兩個工作都 success。
- **更新任何套件後要重新產生 `requirements-lock.txt`**（README「開發環境」有指令；測試會檢查一致）。CI 與發布一律 `--require-hashes`，不要改回 `-r requirements-dev.txt`。
- **每次發布前、每次「使用者角度檢查」時都要比對 yt-dlp 是否最新**（2026-12-11 教訓：v2.11.2、v2.11.3 發布時 yt-dlp 2026.11.23 已有 YouTube 修正卻沒更新，使用者下載出現 HTTP 403 才發現；使用者選擇不加自動檢查，改由這個步驟負責）：
  ```bash
  grep -E '^yt-dlp' requirements.txt
  for p in yt-dlp yt-dlp-ejs; do curl -s https://pypi.org/pypi/$p/json | python3 -c "import sys,json;print('$p', json.load(sys.stdin)['info']['version'])"; done
  curl -s https://raw.githubusercontent.com/yt-dlp/yt-dlp/master/Changelog.md | head -120   # 看 youtube 段落
  ```

---

## 附錄 A：使用者偏好與背景

- 全程使用繁體中文回覆；說明技術選項時用淺白比喻（使用者曾問「A 是什麼意思？」）。
- **每一則回覆都必須是繁體中文，包括簡短的進度回報與發布結果**：曾多次突然變成英文，使用者已明確要求「回答用中文，不要突然變英文」（2026-11-30）。
- 等待 CI 或發布時，使用者通常回覆「等 CI 通過再通知我」「發布完成再通知我」：請在背景監看（Bash 背景輪詢 API），完成後主動回報。
- 使用者實測後會回覆「下載測試後再回報」/「下載測試後沒問題」/「沒問題」；回報問題時會附截圖。
- 新功能由使用者挑選：提出選項（說明好處與代價）後請使用者複選，只做使用者選的項目。
- 公開發布（Run workflow）由使用者親自按；本環境無法推 tag 或建立 Release。
- 使用者為 **Claude Pro 方案**，已確認「Usage credits（額外用量）」為**關閉**，不會產生額外費用；儲存庫為公開，GitHub Actions 不收費。
- 所有 beta 版本保留，不刪除；使用者希望 Releases 頁面只顯示正式版，所以正式版發布後自動改成草稿（隱藏），不要刪除。
- 每次發布後要更新 handoff.md，且須包含本文件的五大項；使用者也會直接要求「更新 handoff.md」，此時要通讀全文修正過時描述。
- 使用者下載的多為**華語音樂**（五月天、周深等，常見頻道「相信音樂BinMusic」），MP3 與 MP4 都會下載；
  歌名整理的新規則請以使用者回報的實際標題為測試案例（`tests/test_title_cleanup.py`）。
- 回報問題時**常只貼截圖、不附文字**：先從截圖判斷問題（例如檔名沒整理、錯誤訊息），再說明原因與修正。
- 回報問題時常是**一句話描述現象**（例如「點選立即安裝並重新開啟後沒開啟且版本還是卡在 2.6.0」）：先找根本原因，並說明舊版是否需要手動處理。
- 很在意「看得到發生什麼事」：進度、成功與失敗都要在畫面上顯示，**不要讓使用者去看 log**；需要記錄時提供「複製詳細資訊」之類的一鍵方式。
- 會自己做進階測試（例如裝回舊版測自動更新），並貼出日誌內容；回覆時先判斷是預期行為還是錯誤，再給一步一步的白話操作。
- 回覆「下載後沒問題」時不一定說明是手動安裝還是自動更新；與自動更新相關時要問清楚再記錄。
- 會問版本相關的問題（例如「從幾版開始可以自動更新」）：回答時說明版本界線與條件（安裝版 / 免安裝版、正式版 / 測試版）。

## 附錄 B：常用指令（Linux 雲端環境）

```bash
# 開發環境（新環境需重建）
python3.14 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
# GUI 測試需要：
apt-get install -y libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 fonts-noto-cjk

# 最新 CI 狀態；某個 run 的工作與步驟
curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/actions/runs?per_page=5"
curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/actions/runs/<run_id>/jobs"
# 某個 job 的註解（失敗原因、大小報告）；job 完整日誌（例如確認 verify_installer 的 [OK] 項目）
curl -sSL "https://api.github.com/repos/makodo123/YT_Media_Tool/actions/jobs/<job_id>/logs" -o /tmp/joblog.txt
curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/check-runs/<job_id>/annotations"
# Release 與附件 digest；最新正式版；.sha256 內容
curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/releases"
curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/releases/latest"
curl -sSL "https://github.com/makodo123/YT_Media_Tool/releases/download/<tag>/YT_Media_Tool-<版本>-win64.zip.sha256"

# 背景監看：等待比上一次 Release run（AFTER_ID）更新的那一次完成（用 Bash run_in_background 執行）
AFTER_ID=<上一次 Release run 的 id>
until curl -sS "https://api.github.com/repos/makodo123/YT_Media_Tool/actions/workflows/release.yml/runs?per_page=3" \
  | python3 -c "import sys,json; r=[x for x in json.load(sys.stdin)['workflow_runs'] if x['id']>$AFTER_ID]; \
print(r[0]['id'], r[0]['conclusion']) if r and r[0]['status']=='completed' else sys.exit(1)"; do sleep 60; done
```
