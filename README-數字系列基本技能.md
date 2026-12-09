# Anti-Gravity 懶人包 #09：服務連接與工作流程設定

> 版本：v1.5（科米擴增版）
> 更新日期：2026-12-09
> 語系偏好：繁體中文（Taiwan）

這份懶人包的目標，是讓 Anti-Gravity 使用者能安全連接 NotebookLM、Firebase、GitHub、Obsidian，並建立「開工 / 收工 / 新專案初始化」工作流程。本版本以上游 `v1.5` 寫法為基礎（規則入口用 `AGENTS.md`、支援全域 `%USERPROFILE%\.gemini\config\skills\` 與專案 `.agents/skills/` 雙模式），並依科米擴增版設定調整：NotebookLM 採用 **Plan A（`notebooklm-mcp-cli`，含 CDP 提取憑證）+ Plan B（官方遠端 MCP）**；Obsidian **保留 `@bitbonsai/mcpvault` MCP 設定為主（另支援直接讀寫 vault）**，並納入駕駛艙與讀寫刪除測試驗證；進度交接與高負載轉移採用 `project_notes.md`。

本文件只放可公開教學的設定流程，不放任何個人 NotebookLM 清單、筆記本 ID、研究報告、生成圖片、帳號 token 或測試專案。

---

## 先備條件

- [ ] 已安裝 AntiGravity 2（`agy`）或可使用 MCP 的 AI 編碼助理
- [ ] 已安裝 Git
- [ ] 已安裝 GitHub CLI（`gh`）
- [ ] 已安裝 Node.js / npm
- [ ] 已安裝 Python 或 `uv`
- [ ] 有 Google 帳號，可登入 NotebookLM / Firebase
- [ ] 有 GitHub 帳號
- [ ] 已有 Obsidian vault，或知道筆記本資料夾位置

Windows 快速檢查：

```powershell
git --version
gh --version
node --version
npm.cmd --version
python --version
```

---

## 一、連接 NotebookLM

### 重點原則

預設採用 **Plan A（本機第三方 `notebooklm-mcp-cli`）**，提供完整 35 項工具（包含筆記本問答查詢 `notebook_query`、跨筆記本查詢、Deep Research、Studio 生成與下載）；當需要純官方 REST / 遠端介面或僅執行基礎筆記本與來源匯入時，改用 **Plan B（Google 官方遠端 MCP）**。

`notebooklm-mcp-cli` 是第三方工具，`nlm login` 會開啟瀏覽器取得 session，不是 AntiGravity 內建的 MCP OAuth 按鈕。不要複製 cookie、token，也不要把 NotebookLM 匯出的 `notebooks.json` 或筆記本 ID 清單放進公開 repo。

### Plan A：安裝與升級 `notebooklm-mcp-cli`

建議優先用 `uv` 安裝（若因 MCP 伺服器運行中導致 `.pyd` 檔案存取被拒，請先停止 `notebooklm-mcp.exe` 與相關 `python.exe` 再重裝）：

```powershell
# 初次安裝
uv tool install notebooklm-mcp-cli

# 升級至最新版
uv tool install --upgrade --reinstall notebooklm-mcp-cli
```

實測若 `%USERPROFILE%\.local\bin\nlm.exe` 未加入 `PATH` 或出現子指令解析異常，請直接指定套件虛擬環境內的執行檔路徑：
`%APPDATA%\uv\tools\notebooklm-mcp-cli\Scripts\nlm.exe`

### 登入認證（二選一）

#### 方式 A：標準瀏覽器登入
```powershell
& "$env:APPDATA\uv\tools\notebooklm-mcp-cli\Scripts\nlm.exe" login
```
（於彈出的瀏覽器視窗完成 Google 帳號登入）

#### 方式 B：從已開啟的 CDP Chrome 視窗直接提取憑證（推薦已有 CDP 連線時使用）
若您已於本機 Chrome CDP（例如 `127.0.0.1:9223`）開啟 `https://notebook.google.com` 並完成登入，可直接透過 `--provider openclaw` 與 `--cdp-url` 提取 Cookie 與 CSRF Token：

```powershell
& "$env:APPDATA\uv\tools\notebooklm-mcp-cli\Scripts\nlm.exe" login --provider openclaw --cdp-url http://127.0.0.1:9223 --force
```

### 驗證與重載憑證

```powershell
$env:PYTHONIOENCODING = "utf-8"
$nlm = "$env:APPDATA\uv\tools\notebooklm-mcp-cli\Scripts\nlm.exe"
& $nlm login --check
& $nlm doctor
& $nlm notebook list
```

- 若 AntiGravity MCP 伺服器已啟動，重新登入後呼叫 MCP 工具 `refresh_auth` 即可載入新憑證，再用 `notebook_list` 驗證。
- 建議可執行 `nlm auth storage set protected` 將憑證改由 Windows 系統憑證管理員保護。

### 註冊至 AntiGravity MCP 設定檔

編輯 `%USERPROFILE%\.gemini\config\mcp_config.json`（或 workspace `.agents/mcp_config.json`），確認 `notebooklm` 項目指向 `notebooklm-mcp.exe`（`command` 必須為單一字串，舊版 `"command": ["nlm", "mcp"]` 已失效）：

```json
{
  "mcpServers": {
    "notebooklm": {
      "type": "local",
      "command": "C:\\Users\\<USERNAME>\\AppData\\Roaming\\uv\\tools\\notebooklm-mcp-cli\\Scripts\\notebooklm-mcp.exe",
      "args": [],
      "enabled": true
    }
  }
}
```

完成後重啟 AntiGravity（或用 `/mcp` 重新載入），請它列出 NotebookLM 筆記本。只回報是否成功與數量，不要把完整清單 commit 到 repo。

### Plan A 常見故障排除

1. **升級出現 `存取被拒 (os error 5)`（鎖定 `_pydantic_core.*.pyd`）**：停止背景中的 `notebooklm-mcp.exe` 與子程序 `python.exe` 後，再執行 `uv tool install --upgrade --reinstall notebooklm-mcp-cli`。
2. **`Authentication expired` 且 `refresh_auth` 自動續期失敗**：執行 `nlm.exe login`，或於已登入的 CDP 瀏覽器上執行 `nlm.exe login --provider openclaw --cdp-url http://127.0.0.1:9223 --force`，完成後呼叫 MCP `refresh_auth`。
3. **IDE 顯示 `No such command 'mcp'` 或 `Failed to load MCP servers`**：新版已拆分為獨立執行檔 `notebooklm-mcp.exe`，將 `command` 直接指向 `notebooklm-mcp.exe`，`args` 設為 `[]`。
4. **Windows + Python 3.14 出現 `FileExistsError: [WinError 183]`**：若舊版環境發生此問題，可將套件目錄 `notebooklm_tools\utils\config.py` 中 `safe_mkdir` 的 `except FileExistsError:` 改為 `return`。

### Plan B（備用）：Google 官方 Gemini Notebook 遠端 MCP

官方文件參考：<https://developers.google.com/notebook/docs> 與 <https://developers.google.com/notebook/docs/mcp>

> **適用與限制（Public Preview）**：官方遠端 MCP 僅提供 **7 項**筆記本與來源 CRUD 工具（不含問答 `notebook_query`、Studio 生成與本機檔案直接上傳）；僅支援個人 Google 帳號（不支援 Workspace），且須至少在網頁登入過一次 `https://notebook.google.com`；Access Token 有效期限為 **1 小時**。

- 端點 URL：`https://notebook.googleapis.com/mcp`（Streamable HTTP，JSON-RPC 2.0）
- 必要 Headers：`Authorization: Bearer <ACCESS_TOKEN>`、`x-goog-user-project: <PROJECT_ID>`
- 若需與 Plan A 並存，可在 `mcp_config.json` 的 `mcpServers` 內另行新增 `"gemini-notebook-api"`（詳細 `gcloud` 指令與錯誤排除請見 `skills/01-notebooklm/SKILL.md`）。

---

## 二、連接 GitHub

### 登入 GitHub CLI

```powershell
gh auth status
gh auth login --web --git-protocol https
gh auth status
```

若登入流程卡住，請在可互動的 PowerShell 視窗完成瀏覽器授權，再回來驗證。

### 設定 Git 使用者

```powershell
git config --global user.name "你的名字"
git config --global user.email "your-email@example.com"
```

若不想公開個人信箱，可使用 GitHub no-reply email。

### Git 與 GitHub 工作流驗證規則（背景 `git push` 防干擾）

- **專案初始化綁定憑證助手**：建議先執行以下指令將 GitHub CLI 指定為 Git 憑證助手，確保能跨 Session 安全讀取本機已授權的 GitHub 憑證：
  ```powershell
  gh auth setup-git
  ```
- **背景執行 `git push` 前清空 `GITHUB_TOKEN`**：為防範背景沙箱自動注入無效 `GITHUB_TOKEN` 環境變數導致驗證失敗（`Authentication failed`），在執行 `git push` 前先將該變數清空：
  ```powershell
  $env:GITHUB_TOKEN=$null; git push
  ```

### 安全規則

- GitHub 與 GitHub Copilot 是不同服務；本流程只需要 GitHub 帳號、Git、GitHub CLI。
- 不把 GitHub token 寫進 Markdown、AGENTS、ANTIGRAVITY、Obsidian 對外筆記或 repo。
- commit 前先檢查 diff，不要無差別提交。

---

## 三、連接 Firebase

### 安裝與登入

Windows 建議使用 `npx.cmd`，避免 PowerShell 執行原則擋到 `.ps1`：

```powershell
npx.cmd -y firebase-tools@latest --version
npx.cmd -y firebase-tools@latest login
npx.cmd -y firebase-tools@latest projects:list
```

`firebase login` 需要互動式瀏覽器登入。如果在 AI 對話裡卡住，請手動開 PowerShell 執行登入，再回來讓 AI 驗證。

### 註冊 Firebase MCP

寫進 AntiGravity 2 的 MCP 設定檔（workspace `.agents/mcp_config.json` 或全域 `~/.gemini/config/mcp_config.json`），修改前先取得確認：

```json
{
  "mcpServers": {
    "firebase": {
      "command": "npx.cmd",
      "args": ["-y", "firebase-tools@latest", "mcp"]
    }
  }
}
```

完成後重啟 AntiGravity（或用 `/mcp` 重新載入），測試列出 Firebase 專案與 Firestore 集合。

### 安全規則

- Firebase 前端 config 可公開，但 Admin SDK 憑證不可公開。
- `.firebaserc` 若含私人專案 ID，公開前請確認是否適合。
- 學生資料只存班級代號與座號，不存真名。

---

## 四、連接 Obsidian

### 找到 vault

請先確認 Obsidian vault 的實體路徑。常見位置：

```text
C:\Users\<你>\OneDrive\文件\Secondbrain
C:\Users\<你>\Documents\<vault 名稱>
<你的 vault 路徑>（雲端硬碟同步資料夾等）
```

確認條件：

- 資料夾存在
- 裡面有 `.obsidian`
- 是你平常真正使用的那個 vault

### 方案一：本機現行 MCPVault 設定（預設保留）

本擴增版保留 `@bitbonsai/mcpvault` MCP 設定，與 `%USERPROFILE%\.gemini\config\mcp_config.json` 既有項目保持一致：

```powershell
npm.cmd install -g @bitbonsai/mcpvault
where.exe mcpvault
```

常見路徑：`C:\Users\<USERNAME>\AppData\Roaming\npm\mcpvault.cmd`。

在 `mcp_config.json` 的 `mcpServers` 加入（修改前先確認）：

```json
{
  "mcpServers": {
    "obsidian": {
      "command": "C:\\Users\\<USERNAME>\\AppData\\Roaming\\npm\\mcpvault.cmd",
      "args": [
        "<YOUR_OBSIDIAN_VAULT_PATH>"
      ],
      "enabled": true
    }
  }
}
```

設定完成後即可使用 `obsidian` MCP 工具（`read_note`、`write_note`、`patch_note`、`search_notes`、`list_directory`、`update_frontmatter` 等）讀寫筆記。

### 方案二：替代方案（上游 v1.5 直接讀寫 vault 模式）

若未來決定停用 MCPVault，可在 `mcp_config.json` 移除 `"obsidian"` 項目，改由 AntiGravity 2 直接讀寫 `<YOUR_OBSIDIAN_VAULT_PATH>` 內的 Markdown 檔案（於專案 `AGENTS.md` 的「Obsidian 對應筆記」欄位註記路徑，且不廣泛掃描無關私人內容）。

### 建立專案駕駛艙與讀寫刪除測試驗證

1. **建立專案駕駛艙**：在 vault 內建立 `<專案名稱>/專案工作流程.md`（或使用者指定的檔名），記錄目前進度、下一步、決策與踩坑。建立前先確認路徑與欄位。
2. **讀寫刪除測試驗證**：重啟 AntiGravity 或載入設定後，先讀取 vault 根目錄，再建立一篇測試筆記並讀回確認，最後刪除測試筆記。

---

## 五、生圖

本技能對應 `skills/04-draw/SKILL.md`（採用上游 `v1.5` 簡潔雙路線指引）：

| 路線 | 說明 |
|---|---|
| A：內建生圖 | 直接用自然語言產圖，不需 API Key |
| B：API 路線 | 需 `OPENAI_API_KEY`，參考 <https://github.com/mathruffian-dot/opencode-draw-free> |

建議提示格式：

```text
生成一張圖片：
用途：
尺寸比例：
主題：
畫面內容：
風格：
色彩：
文字：
限制：
輸出位置：
```

注意：

- 重要中文文字建議後製，生圖模型可能出字錯誤。
- 專案圖片請放在專案 `assets/` 或 Obsidian 附件資料夾。
- 不要把 API Key 或臨時生成圖全部 commit 到懶人包 repo。

---

## 六、開工 / 收工 / 新專案初始化

AntiGravity 2 使用專案根目錄的 `AGENTS.md` 作為 AI 工作規則入口（`ANTIGRAVITY.md` 只作為指向 `AGENTS.md` 的精簡入口；AntiGravity 1 舊寫法是把規則全放 `ANTIGRAVITY.md`）。`AGENTS.md` 應記錄固定規則、路徑、專案邊界與 Do / Don't；進度、踩坑、每日紀錄應放 Obsidian 專案駕駛艙與 `project_notes.md`。

### 開工

使用者說「開工」時，AI 應：

1. 讀取專案根目錄的 `AGENTS.md`（若有 `ANTIGRAVITY.md` 一併讀）。
2. 讀取 Obsidian 專案駕駛艙與專案筆記重點 `project_notes.md`。
3. 執行 `git status` 與最近 commit 檢查。
4. 回報目前狀態與建議下一步。
5. 不自動 pull、commit 或 push。

### 收工

使用者說「收工」時，AI 應：

1. 檢查是否有敏感資料：API key、token、憑證、NotebookLM 匯出清單、學生真名。
2. 更新 Obsidian 專案駕駛艙與專案筆記：完成事項、下一步、踩坑。
3. 只有固定規則或路徑改變時才更新 `AGENTS.md`；進度交接寫 `project_notes.md`。
4. 執行 `git status` 與 diff 檢查。
5. 只 stage 本次相關檔案，不使用無差別 `git add .`。
6. 產生 commit message，確認後 commit / push。
7. 回報 Obsidian、規則檔與 GitHub 同步結果。

### 換開新對話交接（Context 高負載時）

當單一對話 Context Token 達高負載（> 140,000）且使用者同意開新對話時：

1. 主動整理「目前進度、核心決策、待辦事項」供新對話作為首則 Prompt 載入。
2. 將目前所有專案進度、結論與待辦事項整理為交接備忘錄寫入 `project_notes.md`。

### 新專案初始化

使用者說「新專案初始化」時，AI 應先問清楚：

- 專案名稱
- 用途
- 工作資料夾
- 是否建立 GitHub repo
- repo 公開或私有
- 是否需要 GitHub Pages / Firebase / 其他部署
- Obsidian vault 與專案駕駛艙位置

接著建立或補齊：

- `AGENTS.md`
- `ANTIGRAVITY.md`（精簡入口，指向 `AGENTS.md`）
- `README.md`
- `project_notes.md`
- `.gitignore`
- Git repo
- GitHub repo（使用者需要時）
- Obsidian 專案駕駛艙

如果資料夾已經是既有專案，先盤點「已存在 / 缺少」清單，只補缺口，不覆蓋既有設定。

---

## 建議的 AGENTS.md 範本

```markdown
# <專案名稱> - AGENTS.md

## 專案入口

專案名稱：
專案用途：
主要工作目錄：
GitHub repo：
預設 branch：

## Obsidian 對應筆記

Obsidian vault：
專案駕駛艙：

## 工作規則

- 回應使用繁體中文。
- 涉及檔案操作時回報完整產出位置。
- 使用 PowerShell 語法。
- 開工時讀本檔、讀 Obsidian 駕駛艙與 `project_notes.md`、檢查 Git 狀態。
- 收工時更新 Obsidian 與 `project_notes.md`，必要時更新本檔，檢查 diff 後只提交相關檔案。
- 不把每日流水帳寫進本檔。

## 不要做

- 不要 commit API key、token、密碼、Firebase Admin 憑證。
- 不要 commit NotebookLM 個人匯出清單或筆記本 ID 清單。
- 不要自動納入無關 git 變更。
- 不要儲存學生真名；正式資料只用班級代號與座號。
```

搭配的精簡 `ANTIGRAVITY.md`：

```markdown
# ANTIGRAVITY.md

開工先讀 `AGENTS.md`、`project_notes.md` 與 README，透過 `/skills` 選擇最小需要的技能。

所有外部服務先做唯讀或 dry-run；登入、安裝、寫入、公開與刪除前先取得使用者確認。
```

---

## 完成回報格式

```markdown
## Anti-Gravity 懶人包設定完成

- NotebookLM：已登入 / 待 OAuth / 失敗
- GitHub：已登入 / 待登入 / 失敗
- Firebase：已登入 / 待登入 / 未使用
- Obsidian：已連接 / 待設定 / 失敗
- 規則檔：AGENTS.md 已建立 / 已更新 / 未建立
- Git 狀態：乾淨 / 有未提交變更
- 下一步：
```

---

## 常見問題

| 問題 | 解法 |
|---|---|
| NotebookLM 登入到錯帳號 | `nlm.exe logout` 後重新 `nlm.exe login`，或在 CDP Chrome 執行 `--provider openclaw --cdp-url` 提取憑證 |
| `Authentication expired` 或 `refresh_auth` 失敗 | 重跑 `nlm.exe login` 或 CDP 提取憑證，再呼叫 MCP `refresh_auth` |
| `No such command 'mcp'` | `mcp_config.json` 的 `command` 須改為單一字串指向 `notebooklm-mcp.exe`，`args` 設為 `[]` |
| Windows 顯示編碼錯誤 | 設定 `$env:PYTHONIOENCODING = "utf-8"` 後重試 |
| GitHub CLI 未登入 | `gh auth login --web --git-protocol https` |
| 背景 `git push` 驗證失敗 | 先執行 `gh auth setup-git`，推送前加上 `$env:GITHUB_TOKEN=$null; git push` |
| Firebase login 卡住 | 在互動式 PowerShell 手動跑 `npx.cmd -y firebase-tools@latest login` |
| PowerShell 擋 `npm.ps1` / `npx.ps1` | 改用 `npm.cmd` / `npx.cmd` |
| Obsidian 找不到 vault | 搜尋含 `.obsidian` 的資料夾，請使用者確認真正使用的 vault |
| Obsidian 無法讀寫筆記 | 檢查 `mcp_config.json` 的 `mcpvault.cmd` 與 vault 路徑，或改用直接讀寫 vault 替代方案 |
| 收工會納入太多檔案 | 先看 `git status` 與 diff，只 stage 本次相關檔案 |

---

## 更新紀錄

| 日期 | 版本 | 更新內容 |
|---|---|---|
| 2026-12-09 | v1.5（科米擴增版） | 合併上游 v1.5 `AGENTS.md` 架構與 `04-draw` 雙路線生圖指引；依本地擴增版決策保留 NotebookLM Plan A/B 與 CDP 登入、GitHub 防干擾推送規則、Obsidian `MCPVault` 為主設定（併入駕駛艙與讀寫刪除測試驗證）以及 `project_notes.md` 交接與高負載轉移流程 |
| 2026-09-04 | v1.5 | 上游對齊 AntiGravity 2：規則入口改 `AGENTS.md`、技能路徑支援 `.agents/skills/`、Firebase MCP 改 `mcp_config.json` 格式 |
| 2026-05-31 | v1.4 | 重新加回 Obsidian MCPVault 設定與開工/收工自動化流程，並加入獨立 Skill 目錄 |
| 2026-05-24 | v1.2 | 移除 Obsidian MCPVault 安裝與 MCP 註冊，保留 Obsidian 作為人工專案筆記工作流 |
| 2026-05-23 | v1.1 | 移除 NotebookLM 個人資料與成果檔定位，改正 NotebookLM OAuth、Obsidian MCP、Git 收工安全流程 |
| 2026-05-22 | v1.0 | 初版 |
