---
name: A10-agent-health-check
description: AntiGravity（AGY）三路徑健康檢查與清理工具：路徑 1 唯讀分析近 30 天 AGY 對話習慣與額度漏水（產出 agy-健檢報告.html）；路徑 2 以資深系統效能架構師視角對目前作業系統（Windows／macOS／Linux）執行唯讀 5 層效能體檢並產出互動式 HTML 報告（OS-健檢報告.html）；路徑 3 唯讀掃描 Antigravity 殘留孤兒 Subagent 與附屬孤兒檔案（不出報告檔，於對話視窗列出清單並詢問後續安全清理方式）。當使用者說「AGY 使用習慣健檢」、「AntiGravity 健檢」、「分析我的 AGY 對話習慣」、「跑使用習慣鑑定」、「檢查額度漏在哪」時直接進入路徑 1；說「系統健檢」、「分析變慢原因」、「檢查誰拖慢」時直接進入路徑 2；說「清理孤兒檔案」、「清理 Antigravity 孤兒」、「AGY 孤兒清理」、「掃描孤兒 Subagent」、「清理 AGY 殘留」時直接進入路徑 3；僅呼叫 A10-agent-health-check 時列出三路徑讓使用者選擇。
---

# A10-agent-health-check — 三路徑健檢與清理工具（AGY 對話習慣／作業系統效能／孤兒檔案清理）

全程使用台灣繁體中文與白話說明，嚴守**唯讀採樣、授權才刪、目錄隔離**原則。

## 路徑選擇與路由表

| 路徑 | 名稱 | 直接觸發關鍵詞 | 主要產出 |
| :--- | :--- | :--- | :--- |
| **路徑 1** | AntiGravity 使用習慣健檢 | 「AGY 使用習慣健檢」、「AntiGravity 健檢」、「分析我的 AGY 對話習慣」、「跑使用習慣鑑定」、「檢查額度漏在哪」 | `<專案目錄>\output\agent-health-check\report.json`、`agy-健檢報告.html` |
| **路徑 2** | 作業系統環境健檢 | 「系統健檢」、「分析變慢原因」、「檢查誰拖慢」 | `<專案目錄>\output\agent-health-check\os_report.json`、`OS-健檢報告.html` |
| **路徑 3** | 清理 Antigravity 殘留孤兒檔案 | 「清理孤兒檔案」、「清理 Antigravity 孤兒」、「AGY 孤兒清理」、「掃描孤兒 Subagent」、「清理 AGY 殘留」 | 不出報告檔；對話視窗呈現清單並詢問後續處理 |

- **命中明確關鍵詞**：直接進入對應路徑，無須再詢問。
- **泛用呼叫**（例如只說 `A10-agent-health-check` 或「幫我健檢」）：立即列出以上三個選項，請使用者選擇後再開始執行。

## 共用鐵則

1. **唯讀優先與確認閘門**：路徑 1 與路徑 2 全程唯讀且產出對應 HTML 報告；路徑 3 掃描階段嚴格唯讀且**不產出任何報告檔**，僅於對話視窗獲使用者明確確認後才執行指定清理動作。
2. **保留記憶與設定目錄**：`~/.gemini/config`、`~/.gemini/antigravity/mcp`、`builtin`、`knowledge`、`brain/tempmediaStorage`、`conversation_summaries.db` 與各類 `skills`／`rules`／`memory` 資料夾一律保留，嚴禁列入清理清單。
3. **目錄隔離**：路徑 1 與路徑 2 的所有輸出檔一律寫入 `<專案目錄>\output\agent-health-check\`，禁止寫入專案根目錄或本技能目錄。
4. **固定模板**：HTML 報告分別由 `scripts/fill_report.py`（套用 `assets/template.html`）與 `scripts/fill_os_report.py`（套用 `assets/template2.html`）產生，禁止手寫 HTML 或修改模板。
5. **照實回報**：找不到紀錄、無權限存取、沙盒阻擋本機埠口或指令失敗時，照實回報原因並停止，不猜測或編造數據。

---

## 路徑 1：AntiGravity 使用習慣健檢

### 隱私與數值鎖定鐵則

- 只統計數量、時間、模型名稱與 token 數，絕不將對話內容或思考紀錄寫入 `report.json` 或報告。
- 所有統計數字、五科分數、鑑定類型與 `L1` 至 `L3` 一律由 `scripts/stats.py` 計算並透過 `_lock` 鎖定，嚴禁手算或修改數字欄位。

### 1. 執行統計腳本

取得當前專案目錄與本次對話 ID（可從系統脈絡得知 `Conversation ID`），執行：

```powershell
python "<skill_dir>\scripts\stats.py" --exclude-id "<目前對話ID>" --out-dir "<專案目錄>\output\agent-health-check"
```

- 若無法取得目前對話 ID，可省略 `--exclude-id`；腳本會自動排除最近 5 分鐘內最新使用者訊息含 `A10-agent-health-check` 的對話。
- 腳本預設唯讀查詢 `conversation_summaries.db`（`mode=ro`）並掃描 `brain\<id>\.system_generated\logs\transcript.jsonl`。
- 若回報找不到紀錄資料夾或近 30 天無使用者訊息，直接告知原訊息並停止。

### 2. 理解評分與額度指標口徑

- **統計區間**：今天與往前 29 天，共 30 個日曆天（台北時間 `UTC+8`）；不足 25 天時，`RANGE` 與內文皆須沿用實際天數。
- **有效場次**：頂層對話（已排除 DB 標記之子代理、`GENERIC` 參照之 `conversationId` 子代理、本次健檢對話），且區間內至少有一則 `USER_EXPLICIT` 訊息。
- **訊息計算**：只計使用者親手送出之內容（含帶任務文字的斜線技能呼叫）；純 `/compact` 與 `/clear` 歸入主動整理次數。
- **收尾記憶**：該場最後一次有效回覆之 `input_tokens + cache_read_tokens`。
- **深夜時段**：`00:00` 到 `04:59`。
- **整理次數**：主動 `/compact`（與緊接之 `CHECKPOINT` 合併去重）加 `/clear` 次數；未前置 `/compact` 之 `CHECKPOINT` 歸為系統自動壓縮。

| 科目 | 衡量項目 | 給分規則 |
| :--- | :--- | :--- |
| 分場 `S1` | 每場訊息數中位數 | 3 以下 → 20；10 以下 → 14；20 以下 → 8；超過 20 → 3 |
| 輕裝 `S2` | 收尾記憶超過 50 萬的場次比例 | 0 場 → 20；不到 5% → 15；15% 以下 → 10；超過 15% → 4 |
| 整理 `S3` | 主動 `/compact`＋`/clear` 次數 | 5 次以上 → 20；1 到 4 次 → 12；0 次 → 4 |
| 作息 `S4` | 0 到 5 點訊息佔比 | 不到 10% → 20；不到 25% → 13；40% 以下 → 7；超過 40% → 3 |
| 穩定 `S5` | 區間內有使用的天數 | 20 天以上 → 20；10 到 19 → 14；4 到 9 → 8；3 天以下 → 3 |

**額度漏在哪（`L1`、`L2`、`L3`、`LNOTE`）**：只顯示、不計分。
- `L1`：同一場對話更換模型後，下一次回覆之 `input_tokens >= 10000` 且大於 `cache_read_tokens` 的次數（包含手動切換模型，以及 Plan／執行雙階段自動切換模型造成的整份重抄）。
- `L2`：同一場對話、同一模型，間隔超過 1 小時才繼續對話，且 `input_tokens >= 10000` 大於 `cache_read_tokens` 的次數。
- `L3`：兩類重抄合計占區間內全部 `input_tokens` 寫入總量的百分比；不等於「訂閱額度消耗百分比」。
- `CHECKPOINT` 後第一輪不計入 `L1` 或 `L2`。

### 3. 鑑定類型（由 `stats.py` 寫入 `TYPE`）

由上往下先符合者為準：
1. **全勤模範型**：總分 80 以上
2. **一事一場型**：分場 15 以上且輕裝 15 以上
3. **馬拉松囤積型**：整理 4 以下且輕裝 10 以下且最長一場超過 30 則
4. **夜貓衝刺型**：作息 7 以下且最長一場超過 30 則
5. **偶爾路過型**：穩定 8 以下
6. **穩紮穩打型**：其餘情況

### 4. 撰寫報告文字欄位

讀取 `output\agent-health-check\report.json`，數字一律取自該檔與 `_stats`（字數不含空格與 `<b>` 標籤）：
1. **`HEADLINE`**：純肯定句，45 字以內、不加句號，禁出現「只是」「但是」「不過」「從沒」「卻」與「重度使用者」「成癮」。
2. **`SUBLINE`**：先肯定亮點，再從「分場、輕裝、整理、穩定」挑分數最低者（同分依「整理 → 輕裝 → 分場 → 穩定」）。僅一科未滿分用 `<b>唯一的扣分：</b>`，多科未滿分用 `<b>可以更好的地方：</b>`。不評論作息。
3. **`facts`（4 筆）**：從 `_stats.facts候選` 挑 4 筆，`num`、`unit`、`red` 照抄，補 `title` 與 `sub`；紅項優先排前。
4. **`CHART_NOTE`**：1 到 2 句，說明台北時間橫軸與紅色標示的前三名小時。
5. **`T1` 至 `T3`**：標題一行，內文 60 到 90 字（可用一組 `<b>...</b>` 標核心動作）。若 `_stats.額度提醒` 非空，須有一條回應「換模型」或「放太久」；只談 AGY 用法（開新對話、`/compact`、交接備忘錄、`AGENTS.md`、固定模型），不評論作息。

### 5. 產出並開啟報告

1. 更新 `report.json` 文字欄位（`HEADLINE`、`SUBLINE`、`CHART_NOTE`、`facts`、`T1H`/`T1P`、`T2H`/`T2P`、`T3H`/`T3P`），保留其餘欄位與 `_lock`。
2. 執行渲染與檢查：

```powershell
python "<skill_dir>\scripts\fill_report.py" "<專案目錄>\output\agent-health-check\report.json"
```

3. 開啟報告並回覆摘要（含類型、總分、五科分數、額度漏水數字、三條建議與 `file:///` 連結）：

```powershell
Start-Process "<專案目錄>\output\agent-health-check\agy-健檢報告.html"
```

---

## 路徑 2：作業系統環境健檢

### 角色與原則

請擔任**資深系統效能架構師**，先自動偵測作業系統（macOS / Windows / Linux），以「唯讀模式」（不修改或刪除任何檔案與服務）執行 5 層體檢，抓出拖慢 UI 與偷吃效能的背景元兇。

### 1. 唯讀 5 層體檢採樣

依偵測到的作業系統執行對應之唯讀查詢指令：

| 層級 | 體檢項目 | Windows（PowerShell）參考查詢 | macOS / Linux 參考查詢 |
| :--- | :--- | :--- | :--- |
| 1 | **核心負載**（排程負載、user% vs sys%、異常 Kernel 競爭） | `Get-CimInstance Win32_PerfFormattedData_PerfOS_System`（看 `ProcessorQueueLength`）、`Win32_PerfFormattedData_PerfOS_Processor`（看 `PercentPrivilegedTime`、`PercentDPCTime`） | macOS：`uptime`、`top -l 1 -n 0`；Linux：`uptime`、`vmstat 1 2` |
| 2 | **長時空轉**（按累計 CPU 時間抓長期偷跑殭屍行程） | `Get-Process \| Sort-Object CPU -Descending \| Select-Object -First 15 Name, Id, CPU, WorkingSet64` | `ps -axo pid,cputime,%cpu,%mem,comm -r` 或按累計時間排序 |
| 3 | **無限閃退循環**（崩潰紀錄與不斷重啟之幽靈服務） | `Get-WinEvent -FilterHashtable @{LogName='Application'; Level=2; StartTime=(Get-Date).AddDays(-1)}`、`Get-WinEvent` 查 `System` 服務異常終止（Event ID 7031/7034）、`Get-ScheduledTask` 狀態 | macOS：查 `~/Library/Logs/DiagnosticReports`、`launchctl list`；Linux：`systemctl --failed`、`journalctl -p err -n 50 --no-pager` |
| 4 | **記憶體與磁碟 I/O**（Swap/Pagefile、換頁與磁碟寫入，區分真不足與快取） | `Win32_OperatingSystem`（可用／總實體記憶體）、`Win32_PageFileUsage`、`Win32_PerfFormattedData_PerfDisk_PhysicalDisk`（`DiskWriteBytesPersec`、`AvgDiskQueueLength`） | macOS：`vm_stat`、`sysctl vm.swapusage`、`iostat -c 2`；Linux：`free -h`、`vmstat 1 2`、`iostat` |
| 5 | **UI 渲染**（合成器與 GPU 行程是否遭背景重繪拖累） | 查 `dwm` 與高 GPU/CPU 之瀏覽器、Electron 或背景透明視窗行程（`Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine` 若可用） | macOS：查 `WindowServer`、`MTLCompilerService`；Linux：查 `gnome-shell`／`kwin`／`Xorg`／`sway` |

### 2. 5 層評分對照（各 0 到 20 分，加總 0 到 100 分）

- **16–20 分（正常）**：無異常佇列、無閃退循環、記憶體餘裕充足、合成器穩定。
- **12–15 分（注意）**：有輕微背景耗時或偶發錯誤紀錄，暫不影響互動流暢度。
- **7–11 分（警告）**：有明顯背景重繪、長期高累計 CPU 或頻繁重試服務。
- **0–6 分（危險）**：核心競爭、嚴重換頁風暴、高頻崩潰重啟或 UI 嚴重卡頓。

總分判定章：`>= 80` 填「運作健康」；`60–79` 填「需要止血」；`< 60` 填「急需處理」。

### 3. 寫入 `os_report.json` 並產出 `OS-健檢報告.html`

將唯讀實測結果寫入 `<專案目錄>\output\agent-health-check\os_report.json`（所有數據必須來自實際查詢，查不到的項目照實註記）：

```json
{
  "HOST": "主機名稱",
  "OS_INFO": "Windows 11 Pro 24H2",
  "OS_SHORT": "Windows",
  "EXAM_NO": "YYYYMMDD",
  "VERSION": "2026.12",
  "SCORE": 68,
  "STATUS_STAMP": "需要止血",
  "HEADLINE": "一句話白話總結（45 字內）",
  "SUBLINE": "肯定正常層面。<b>優先處理：</b>點出最大拖慢原因。",
  "layers": [
    {"name": "核心負載", "score": 16, "status": "正常", "metric": "關鍵數據", "note": "白話診斷"},
    {"name": "長時空轉", "score": 10, "status": "警告", "metric": "關鍵數據", "note": "白話診斷"},
    {"name": "無限閃退循環", "score": 12, "status": "注意", "metric": "關鍵數據", "note": "白話診斷"},
    {"name": "記憶體與磁碟 I/O", "score": 16, "status": "正常", "metric": "關鍵數據", "note": "白話診斷"},
    {"name": "UI 渲染", "score": 14, "status": "注意", "metric": "關鍵數據", "note": "白話診斷"}
  ],
  "culprits": [
    {"name": "行程名稱", "usage": "佔用數據", "reason": "拖慢 UI 原因", "risk": "高風險"}
  ],
  "fixes": [
    {
      "title": "止血步驟標題",
      "desc": "白話說明，可用一組 <b>...</b> 標示重點。",
      "stop_cmd": "依目前 OS 填寫停用指令（不可空）",
      "restore_cmd": "依目前 OS 填寫還原指令（不可空）"
    }
  ]
}
```

欄位約束：`layers` 須剛好 5 筆且分數加總等於 `SCORE`；`culprits` 為 1 到 5 筆（`risk` 限填「高風險／中風險／低風險」）；`fixes` 須剛好 3 筆且每筆皆須包含 `stop_cmd` 與 `restore_cmd`。

執行 HTML 渲染腳本（套用 `assets/template2.html`）：

```powershell
python "<skill_dir>\scripts\fill_os_report.py" "<專案目錄>\output\agent-health-check\os_report.json"
```

成功後開啟報告（Windows 用 `Start-Process`；macOS 用 `open`；Linux 用 `xdg-open`）：

```powershell
Start-Process "<專案目錄>\output\agent-health-check\OS-健檢報告.html"
```

### 4. 對話輸出格式

依以下順序精簡回覆：
1. **健康總評（0–100 分）＋一句話白話總結**。
2. **Top 5 元兇表格**：欄位固定為 `行程名稱｜佔用數據｜拖慢 UI 原因｜風險等級`。
3. **3 個「見效最快」止血步驟**：若需指令，依目前 OS 同時附上「停用」與「還原」指令，確保安全可逆。
4. 附上 `OS-健檢報告.html` 與 `os_report.json` 的可點擊 `file:///` 連結。

---

## 路徑 3：清理 Antigravity 殘留孤兒檔案

### 唯讀掃描邊界與偵測原則

- 本模式**不產出 HTML、JSON 或 CSV 報告檔**，所有掃描結果直接整理於對話視窗。
- 掃描階段嚴禁讀取任何對話內容或開啟檔案內文，僅統計檔名、大小與時間戳記；允許唯讀查詢 `conversation_summaries.db`（`mode=ro`）與呼叫本機 `ConversationService/GetConversation` 取得 `metadata.parentConversationId`、`metadata.rootConversationId`、`annotations.title`、`state.runState`、`state.updateTime`、`state.summary`。
- **天數判斷原則**：呼叫 `GetConversation` 可能觸碰 `.db`／`.db-wal` 的檔案 `mtime`，最後更新天數一律以 API `state.updateTime` 或 `brain/<id>` 內部檔案時間為準，不採 `.db` 檔案 `mtime`。
- **UUID 精準過濾**：先以完整 UUID regex 過濾（自動排除 `brain/tempmediaStorage` 等非 UUID 系統資料夾），再沿 `parentConversationId` 與 `rootConversationId` 祖先鏈判斷是否已失去磁碟上的主對話。
- **連結與雲端防護**：掃描過程自動略過符號連結與 Junction，遇權限拒絕靜默略過，嚴禁誤刪系統保護目錄。

### 1. 執行唯讀掃描腳本

執行：

```powershell
python "<skill_dir>\scripts\scan_orphans.py"
```

- 腳本自動讀取環境變數 `ANTIGRAVITY_LS_ADDRESS`、`ANTIGRAVITY_CSRF_TOKEN`、`ANTIGRAVITY_CONVERSATION_ID`（亦可手動傳入 `--current-id "<目前對話ID>"`）。
- 若終端沙盒阻擋本機 `ConversationService` 連線，照實回報並詢問使用者是否核准外網／本機埠口執行，或先加 `--no-api` 執行純磁碟檢視（注意：加 `--no-api` 時無法執行孤兒 Subagent 刪除）。

### 2. 在對話視窗呈現掃描結果（不出報告檔）

依腳本輸出 JSON，在對話視窗以 Markdown 表格整理以下 4 類項目與總可釋放容量：

| 類別 | 說明 | 處置安全原則 |
| :--- | :--- | :--- |
| **孤兒 Subagent 對話** | `conversations/*.db` 存在，但其 `parent` 或 `root` 主對話已不在磁碟中 | 僅限呼叫原生 `DeleteConversation` API 且覆核 `RUN_STATE_IDLE` 後移除 |
| **孤兒 `brain/<uuid>` 目錄** | 無對應 `.db` 且符合完整 UUID 的殘留資料夾（已排除 `tempmediaStorage`） | 確認無關聯對話後可移除 |
| **附屬微量殘留** | 對應不到現存 `.db` 的 `annotations/*.pbtxt`、`chapter_titles/*.pb`、`crashes/*.log` | 列出數量與大小供使用者決定是否順手清除 |
| **超過 3 天 `scratch` 項目** | `scratch/` 下超過 3 天未變動的暫存項目 | 僅供參考，不提供自動刪除 |

若孤兒 Subagent、孤兒 `brain` 與附屬殘留皆為 0 筆，直接回報「目前無 Antigravity 殘留孤兒檔案」並結束。

### 3. 直接詢問使用者後續處理

列出掃描結果後，直接在對話視窗提供以下選項請使用者明確選擇：

- **A. 清理全部可安全刪除的孤兒 Subagent**：僅針對 `can_safe_delete = true`（經 API 覆核為孤兒且 `RUN_STATE_IDLE`、非目前對話）執行原生刪除。
- **B. 同步清理純磁碟孤兒殘留**：勾選要清理的類別（`brain`、`annotations`、`chapter_titles`、`crashes`）。
- **C. 指定項目清理**：由使用者指定特定對話 ID 或特定類別。
- **D. 暫不清理**：結束本輪操作，保留現狀。

### 4. 依授權執行安全清理並回報結果

未獲使用者明確確認前，嚴禁執行以下任何指令：

- **刪除孤兒 Subagent（強制原生 API，嚴禁直接對 `conversations/` 或 `brain/` 下刪除指令）**：

```powershell
# 刪除全部已覆核為 RUN_STATE_IDLE 的孤兒 Subagent
python "<skill_dir>\scripts\scan_orphans.py" --delete-orphan-subagents --all-idle

# 或僅刪除指定 ID（逗號分隔）
python "<skill_dir>\scripts\scan_orphans.py" --delete-orphan-subagents --ids "<id1>,<id2>"
```

腳本在刪除每一筆前會重新執行三重覆核：（a）非目前對話、（b）即時 `GetConversation` 確認仍為失去主對話之孤兒、（c）即時 `state.runState == "RUN_STATE_IDLE"`。

- **清理純磁碟孤兒殘留（無對應 `.db`）**：

```powershell
python "<skill_dir>\scripts\scan_orphans.py" --delete-residuals --categories "brain,annotations,chapter_titles,crashes"
```

執行完成後，以 Markdown 表格回報已刪除筆數、略過筆數與原因、失敗筆數與原因，以及實際釋放容量。
