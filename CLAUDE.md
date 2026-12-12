# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概述

基於 Google Gemini API 的圖形化工具，將影片/音訊轉錄為帶時間軸的 SRT 字幕並翻譯。整個專案只有兩個核心 Python 檔案，**兩者必須位於同一資料夾**，缺一不可。介面與註解語言為繁體中文。

目前已升級至上游 `v3.0` 基線，並完整保留本 fork 新增功能。

## 執行與開發

```bash
pip install -r requirements.txt        # 唯一依賴：google-genai（FFmpeg 需另外安裝並在 PATH 或同資料夾）
python transcribe_pro_gui_v2_93.py     # 啟動 GUI（正式入口）

# 後端可獨立當 CLI 跑，繞過 GUI（除錯轉錄流程時很有用）：
python transcribe_pro_v5_branch_04_branch_79.py --file 影片.mp4 --ffmpeg_path ffmpeg --api_key KEY \
  --model_name models/gemini-2.5-pro --workers 1 --rpm 3 --report
```

- 沒有測試套件、沒有 lint 設定。Windows 發行版使用 `AI_TranslateSRT.spec` 透過 PyInstaller 打包成單檔 `.exe`（程式內以 `getattr(sys, 'frozen', False)` 判斷是否為打包環境來決定 `APP_PATH`）。
- 需要真實的 Gemini API Key 與媒體檔案才能端到端測試；無法在無金鑰環境下完整驗證雲端轉錄流程。
- `project_old/` 是歷史版本歸檔，**不要修改**；只動根目錄的兩個現役檔案。

## 架構

雙檔分層：**GUI 前端** 與 **後端任務模組**，後端可被 import 也可獨立 CLI 執行。

### 前端 `transcribe_pro_gui_v2_93.py`
- Tkinter GUI。`import transcribe_pro_v5_branch_04_branch_79 as backend_task`。
- **跨程序執行**：GUI 不直接呼叫後端函式，而是把後端任務丟進 `multiprocessing.Process`（透過 `process_wrapper`）執行，日誌經 `multiprocessing.Queue` 回傳並即時顯示（含 `[STATUS]` 狀態列同步）。`multiprocessing.freeze_support()` 是 PyInstaller 打包必需。
- **config 物件**：`_build_config_object()`、`_build_partial_config_object()`、`_build_multi_config_object()` 組出 `SimpleNamespace`，欄位與後端 CLI 的 argparse 參數對應。改後端 CLI 參數時，這裡要同步。
- **區段清單主流程（v3.0）**：選檔後自動讀取時長並加入「整部影片」區段，支援多區段新增/修改/匯入/匯出、重疊檢查與單段補跑；「開始轉錄」與「僅重新合併SRT」預設走 `run_multi_partial_transcription_task`。另保留 `run_transcription_task`、`run_partial_transcription_task`、`run_summarize_only_task`。
- **場景預設、模型自動拉取與語言下拉**：輸入 API Key 或切換自訂端點後背景防抖呼叫 `backend_task.list_available_models()` 填入模型下拉清單（亦支援手動刷新與手填）；內建 `ASMR日译中`（含聽譯專用子模板與假名禁用約束）與 `ASMR日文转写` 場景預設，手動修改規則時自動切回「自訂」。
- GUI worker 會在 queue flush 後用 `os._exit()` 強制退出，避免 genai/grpc 背景執行緒讓父程序 `join()` 永久等待；每次啟動任務皆建立獨立 `multiprocessing.Queue` 並支援「中止任務」按鈕強制終止整個子程序樹（Windows 使用 `taskkill /F /T`）。
- `config.json` 在設定變更時（400ms 防抖原子寫入）及任務啟動/程式關閉時自動寫入 `APP_PATH`，**內含介面上的 API Key**（明碼），已列入 `.gitignore`，啟動時可選擇載入。改動設定欄位時記得呼叫 `_set_settings_changed` 並同步 `_collect_settings_data()`。
- GUI 佈局：主介面內容包進外層 `tk.Canvas` 垂直滾動容器（視窗最小尺寸 `820x600`），`_on_mousewheel` 對內層 `tk.Text` 放行避免劫持滾輪，參數區標籤列固定最小寬度避免截斷。

### 後端 `transcribe_pro_v5_branch_04_branch_79.py`
轉錄管線：區段切分 / `split_audio`（FFmpeg 依區段與 `chunk_duration` 切段）→ `transcribe_audio`（Gemini API）→ `format_srt_from_text_v16` 解析校正 → `merge_absolute_srts` / `merge_srts` 合併 → 選擇性 `create_transcription_report`（AI 摘要）。

- **SRT 校正是核心複雜度**：`parse_time_v10`（時間碼修復）+ `format_srt_from_text_v16`（逐行容錯解析）。「嚴重修正」次數超過 `correction_threshold`（預設 6）會觸發整段重跑。詳見 `detailed_instruction_manual/SRT_correction_rules.md`。
- **日譯中假名守衛**：當 prompt 含 `Unicode U+3040-U+30FF` 禁令且校正後 SRT 仍含平假名/片假名時，拋出 `ValueError` 觸發該區塊重試。
- **自訂端點與上傳副本**：`--custom_base_url` 使用 Vertex AI 相容中轉端點（`vertexai=True` + `api_version='v1'`）並以 `Part.from_bytes` 內聯音訊發送；未設定自訂端點時走官方 `files.upload`，並自動建立短英文安全副本 `up-000001.mp3` 上傳、結束後即刪，避免非 ASCII 或過長檔名導致 SDK 編碼失敗。
- **輸出分類**：`--output_dir` 控制最終 SRT（含 `_selected.srt`、`_partial_*.srt`）與 SRT 轉錄情況報告位置；留空時輸出到來源檔同目錄。日誌固定寫入 `APP_PATH/logs/`，`temp/` 仍保存分段音訊、local/absolute SRT 與 raw response。
- **併發、限速與重試**：`ThreadPoolExecutor`（`--workers`）+ `MinuteRateLimiter` 滑動視窗 RPM 限速（`--rpm`）。重試採用 `sleep_with_base_jitter`（基礎等待預設 65 秒 + 0~15 秒隨機抖動）。
- **恢復機制**：區段清單模式以 `_multi_{start}_to_{end}_local/.srt` 與 `_absolute.srt` 的完整時間範圍比對 Resume，不受段落順序或備註變動影響。

## Prompt 模板系統（改動需謹慎）

`_build_full_prompt()` 用 `str.format` 把使用者在「主要規則」文字框輸入的內容與多個模板組合。佔位符 `{language}`、`{max_chars}`、`{fifth_priority}`、`{sixth_priority}`、`{seventh_priority}`、`{final_instruction}`、`{terms_list}` 缺一不可——少了任何一個或多打一對大括號，`.format()` 會直接拋例外導致無法啟動轉錄。術語對照表（`原文 = 譯名 = 性別`）由 `_build_full_prompt` 注入 `{terms_list}`。

## 慣例

- 沿用上游 v3.0 檔名（`transcribe_pro_gui_v2_93.py`、`transcribe_pro_v5_branch_04_branch_79.py`）以便後續比對上游 diff，檔頭有逐版修改說明的中文 changelog 註解。
- 路徑一律 `os.path.normpath`，並用 `get_safe_path` 避免覆蓋既有檔案。
- 全程強制 UTF-8（`force_utf8_encoding`、日誌 FileHandler 用 utf-8）。
