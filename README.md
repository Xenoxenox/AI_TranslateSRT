# AI_TranslateSRT（v3.3.1）

以 Google Gemini API 將影片或音訊轉錄、翻譯為帶時間軸的 SRT 字幕，並可輸出 LRC/VTT。

## v3.3.1 版本說明

- **單頁轉錄主流程**：固定上下分欄，來源、API Key、模型、目標語言及開始／中止任務集中於首屏；狀態與即時日誌留在下方輸出區。
- **來源選取**：從「選擇來源」選單加入檔案或資料夾；程式按來源清單選擇單檔或佇列執行，支援遞迴掃描。
- **分層設定**：提示語、區段、術語、輸出格式及請求參數位於可折疊的「進階設定」；端點、目錄、閾值、設定檔匯出入與重新合併位於獨立「設定」視窗。
- **獨立工具箱**：反查工具與離線 SRT 轉 LRC/VTT 由主選單開啟；離線轉換不需 API Key 或 FFmpeg。
- **啟動與轉錄前檢查**：自動載入本機設定。轉錄前檢查 API Key、可用模型及自訂端點設定，並在欄位旁顯示錯誤與修正提示。
- **預設模型**：`models/gemini-4-hydrogen`。設定檔中已有的模型選擇會保留。
- **ASMR 場景預設退役**：原翻譯子模板不再自動套用。需要舊行為時，請將對應提示語貼回「用戶自訂系統提示語」，並保留 `Unicode U+3040-U+30FF` 字樣以啟用假名檢查。
- **API Key 格式與 Windows 穩定性**：接受包含點號的 Google API Key 格式（例如 `AQ.…`）；轉錄工作結束時關閉日誌檔案，避免 Windows 鎖定暫存目錄。API Key 仍明文保存在本機 `config.json`，請勿分享此檔案。

推送 `v3.3.1` 標籤後，GitHub Actions 會建置 Windows 發行包。工作流程成功完成後，請在本頁下載 `Release_windows_v3.3.1.zip` 與 `.sha256` 校驗檔。


前版功能亦保留：多區段轉錄及時間範圍 Resume、短檔名安全上傳、自訂 Vertex AI 相容端點、輸出目錄與日誌分離、RPM 限速及重試。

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
- **提示語與術語表**：可編輯用戶自訂系統提示語、恢復內置預設、設定目標語言與單行字數，並維護含性別欄位的術語表。
- **雙模式 API 支援**：支援官方 Google Gemini API（自動轉短英文安全副本上傳），也支援 Vertex AI 相容的自訂中轉端點（使用內聯音訊發送）。
- **整潔輸出與日誌分離**：可指定輸出目錄（留空則輸出至來源影音檔同目錄）；執行日誌統一寫入程式目錄下的 `logs/`；`temp/` 保存分段音訊、local/absolute SRT 與 raw response 以便中斷恢復與人工檢查。
- **速率控制與容錯重試**：支援 `workers` 併發、`rpm` 每分鐘請求限制、SRT 時間軸自動修復、假名殘留重試守衛，以及基礎等待加隨機抖動重試。

## 基本操作流程

1. **選擇來源**：從「選擇來源」選單加入檔案或資料夾；多個來源會自動排入佇列。
2. **準備轉錄**：輸入 API Key（也可使用 `GEMINI_API_KEY` 或 `GOOGLE_API_KEY`），按「刷新」載入目前服務來源的可用模型。
3. **選擇目標語言**：在首屏選擇字幕輸出語言。模型預設為 `models/gemini-4-hydrogen`，設定檔已保存的選擇會保留。
4. **開始轉錄**：需要時展開「進階設定」調整提示語或區段；執行期間可查看下方日誌並中止任務。

輸出格式可從主選單「字幕輸出格式」選擇。更改輸出位置的按鈕常駐於結果列。

## 輸出檔案

- `[影片名稱]_selected.srt`（區段清單主流程）或 `[影片名稱].srt` / `[影片名稱]_partial_[時間].srt`：最終字幕檔（位於指定輸出目錄或來源檔同目錄）。
- `[影片名稱]_SRT轉錄情況_[時間].txt`：AI 轉錄情況摘要報告（與最終 SRT 同目錄）。
- `logs/[影片名稱]_日誌_*_[時間].txt`：完整執行日誌。
- `temp/`：保留分段音訊、`*_local.srt`、`*_absolute.srt` 與 `*.raw.txt`。若某小段字幕需重跑，刪除對應的 `*_local.srt` 與 `*_absolute.srt` 後再次執行並選擇「恢復任務」即可；若僅微調文字，可直接編輯 `*_absolute.srt` 後按「僅重新合併SRT」。

## 重要安全提醒

- `config.json` 會保存介面填寫的 API Key 明文，已加入 `.gitignore`，切勿提交至版本庫或隨壓縮包分享。
- 使用 PyInstaller（`pyinstaller AI_TranslateSRT.spec`）自行打包時，請確認未將 `config.json` 加入 `datas`。

## 自動化發布（CI/CD）

倉庫內建 `.github/workflows/release.yml`：推送 `v*` 標籤會執行無顯示環境測試、語法與設定檢查、PyInstaller 單檔打包、FFmpeg 整合、壓縮包敏感檔案稽核及 SHA256 校驗，成功後自動建立 GitHub Release。

- **標籤發版**：推送標籤（例如 `git tag v3.3.1 && git push origin main v3.3.1`）。
- **手動觸發**：在 Actions 執行 `Release Windows Executable`；可只產生測試 Artifact，或選擇發布 Release。

## 開發備註

- GUI 透過 `multiprocessing.Process` 執行後端，`process_wrapper` 與 `multiprocessing.freeze_support()` 為 PyInstaller 單檔打包前提。
- 詳細 SRT 校正規則與進階說明請見 [SRT_correction_rules.md](detailed_instruction_manual/SRT_correction_rules.md) 與 [GUI_advanced.md](detailed_instruction_manual/GUI_advanced.md)。
