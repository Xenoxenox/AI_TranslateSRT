# AI_TranslateSRT (v3.0 Fork)

基於 Google Gemini API 的圖形化影音字幕工具。它會將影片或音訊依時間區段切分，呼叫 Gemini 轉錄或翻譯，自動校正時間軸與格式為標準 SRT，最後輸出字幕與轉錄情況報告。

本倉庫已同步升級至上游 `v3.0` 最新版本，並完整保留本分支新增功能：
- **上游 v3.0 新特性**：多區段轉錄清單（自由挑選轉錄時段並合併為 `_selected.srt`）、以完整時間範圍比對的 Resume 恢復機制、官方上傳自動建立短英文安全副本（`up-000001.mp3`）、`65s + 0~15s` 基礎等待隨機抖動重試、緊湊型新版介面排版。
- **本分支保留特性**：Vertex AI 相容自訂端點與內聯音訊（`--custom_base_url`）、輸入 API Key 自動拉取上游模型清單、自訂輸出目錄與 `logs/` 日誌分離（`--output_dir`）、ASMR 場景預設與語言下拉選單、ASMR 日譯中假名泄漏守衛（U+3040–U+30FF 自動重試）、外層 Canvas 滾動與內層文字框滾輪防劫持、子程序 `os._exit` 安全退出與即時 `[STATUS]` 狀態回傳、Windows PyInstaller 單檔打包配置（`AI_TranslateSRT.spec`）。

## 下載與快速開始（Windows）

Windows 使用者可至本分支的 [Releases 頁面](https://github.com/Xenoxenox/AI_TranslateSRT/releases) 下載發行壓縮包並解壓，確認同一資料夾內至少包含：

- `AI_TranslateSRT.exe`（或對應版本的單檔執行檔）
- `ffmpeg.exe`

直接雙擊執行檔即可啟動。

`config.json` 不會被打包進發行檔，因為它會明文保存介面中的 API Key。首次啟動後由程式自動產生，請勿公開或分享此檔案。

## 從原始碼執行

需要 Python 3.11+、FFmpeg（置於同目錄或系統 `PATH`），以及 Gemini API Key。

```powershell
pip install -r requirements.txt
python transcribe_pro_gui_v2_93.py
```

兩個現役 Python 檔案必須放在同一資料夾：

- `transcribe_pro_gui_v2_93.py`：Tkinter GUI 正式入口
- `transcribe_pro_v5_branch_04_branch_79.py`：轉錄管線後端，也可獨立 CLI 執行

後端 CLI 範例：

```powershell
# 標準轉錄
python transcribe_pro_v5_branch_04_branch_79.py --file video.mp4 --ffmpeg_path ffmpeg --api_key YOUR_KEY --model_name models/gemini-2.5-pro --workers 1 --rpm 3 --report

# 多區段清單轉錄 + 自訂端點 + 指定輸出目錄
python transcribe_pro_v5_branch_04_branch_79.py --file video.mp4 --ffmpeg_path ffmpeg --multi_partial --segments_file segments.txt --custom_base_url https://example.com/api/vertex-ai --output_dir ./out --api_key YOUR_KEY
```

## 主要功能

- **影音轉字幕**：支援所有 FFmpeg 可處理的影片與音訊格式。
- **區段清單轉錄（v3.0）**：選檔後自動帶入「整部影片」，可自由增刪、修改或匯入/匯出 `.txt`/`.csv` 多區段清單（跳過片頭等待、中場休息或片尾無對白段落），亦支援「只補跑選定區段」與「僅重新合併 SRT」。
- **場景預設與術語表**：內建「ASMR日译中」「ASMR日文转写」場景預設、目標語言下拉選單、單行字數上限，以及支援智慧批量貼上的術語/人名對照表（含性別）。
- **雙模式 API 支援**：支援官方 Google Gemini API（自動轉短英文安全副本上傳），也支援 Vertex AI 相容的自訂中轉端點（使用內聯音訊發送）。
- **整潔輸出與日誌分離**：可指定輸出目錄（留空則輸出至來源影音檔同目錄）；執行日誌統一寫入程式目錄下的 `logs/`；`temp/` 保存分段音訊、local/absolute SRT 與 raw response 以便中斷恢復與人工檢查。
- **速率控制與容錯重試**：支援 `workers` 併發、`rpm` 每分鐘請求限制、SRT 時間軸自動修復、假名殘留重試守衛，以及基礎等待加隨機抖動重試。

## 基本操作流程

1. **選擇來源檔案**：挑選影片或音訊後，下方「區段清單」會自動加入整部影片時長。
2. **執行參數設定**：填入 API Key（或使用環境變數 `GEMINI_API_KEY` / `GOOGLE_API_KEY`）後，程式會自動從上游拉取可用模型列表供下拉選用（亦可點「刷新」重新獲取或手動輸入，建議 `models/gemini-4-hydrogen` 或 `models/gemini-4-neon`；`gemini-4-hydrogen` 近期壅塞嚴重，付費 `gemini-4-neon` 更佳），按需設定輸出目錄、分段秒數與 RPM。
   - 若勾選 **「使用自訂端點」**，請填入 Vertex AI 相容 Base URL（如 `https://example.com/api/vertex-ai`）。
3. **設定轉錄與翻譯規則**：可套用場景預設，或在「進階設定」指定目標語言、單行字數與專有名詞術語表。
   - 請勿刪除主要規則大括號 `{}` 內的佔位符（`{language}`、`{max_chars}`、`{fifth_priority}`、`{sixth_priority}`、`{seventh_priority}`、`{final_instruction}`）。
4. **調整區段清單（選填）**：若只需轉錄特定時段，可修改或新增多個區段（支援 `00:12:30,000 --> 00:58:10,000 備註`、CSV 或 Tab 格式）。
5. **開始與中止轉錄**：點擊「開始轉錄」，即時日誌與狀態列會同步顯示進度；若遇網路異常、選錯模型或無需等待重試倒數，可隨時點擊 **「中止任務」** 立即強制停止後端程序（已完成的小段仍保留於 `temp/`，下次可選擇「恢復任務」續跑）。修改輸出目錄等設定時會即時自動保存至 `config.json`，避免異常關閉遺失設定。

## 輸出檔案

- `[影片名稱]_selected.srt`（區段清單主流程）或 `[影片名稱].srt` / `[影片名稱]_partial_[時間].srt`：最終字幕檔（位於指定輸出目錄或來源檔同目錄）。
- `[影片名稱]_SRT轉錄情況_[時間].txt`：AI 轉錄情況摘要報告（與最終 SRT 同目錄）。
- `logs/[影片名稱]_日誌_*_[時間].txt`：完整執行日誌。
- `temp/`：保留分段音訊、`*_local.srt`、`*_absolute.srt` 與 `*.raw.txt`。若某小段字幕需重跑，刪除對應的 `*_local.srt` 與 `*_absolute.srt` 後再次執行並選擇「恢復任務」即可；若僅微調文字，可直接編輯 `*_absolute.srt` 後按「僅重新合併SRT」。

## 重要安全提醒

- `config.json` 會保存介面填寫的 API Key 明文，已加入 `.gitignore`，切勿提交至版本庫或隨壓縮包分享。
- 使用 PyInstaller（`pyinstaller AI_TranslateSRT.spec`）自行打包時，請確認未將 `config.json` 加入 `datas`。

## 自動化發布（CI/CD）

倉庫內建 GitHub Actions 工作流（`.github/workflows/release.yml`），在 `windows-latest` 自動執行前置檢查、PyInstaller 單檔打包、整合 FFmpeg 7.1、壓縮包敏感檔案審計與 SHA256 校驗：

- **標籤自動發版**：推送 `v*` 標籤（例如 `git tag v3.0.0 && git push origin v3.0.0`）即自動建立對應 GitHub Release 並上傳 `Release_windows_<tag>.zip` 與 `.sha256`。
- **手動觸發測試/發版**：於 GitHub Actions 頁面選擇 `Release Windows Executable` 點擊 `Run workflow`，可僅產出 Actions Artifact 供下載測試，或勾選 `publish_release` 直接發布。

## 開發備註

- GUI 透過 `multiprocessing.Process` 執行後端，`process_wrapper` 與 `multiprocessing.freeze_support()` 為 PyInstaller 單檔打包前提。
- 詳細 SRT 校正規則與進階說明請見 [SRT_correction_rules.md](detailed_instruction_manual/SRT_correction_rules.md) 與 [GUI_advanced.md](detailed_instruction_manual/GUI_advanced.md)。
