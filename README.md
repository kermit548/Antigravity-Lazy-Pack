# Antigravity 懶人包-科米擴增版

方格子介紹文：[【AI應用】幫 Antigravity 裝上「初始技能包」：15 個 Windows 11 實用技能（開源分享）](https://vocus.cc/article/6b12f7f5fd89780001fb86cb)

這個 repo 只放 Antigravity 使用者可公開套用的懶人包文件，不放個人 NotebookLM 清單、研究產物、生成圖片、測試專案或任何帳號資料。
如果還沒有使用過 Antigravity 的網友，可以參考我寫的 [Antigravity App 輕鬆入門](https://vocus.cc/article/6b11324ffd8978000180a8aa)

## 目前檔案

- `README-數字系列基本技能.md`：上游專案是三師爸的 [Antigravity 懶人包 mathruffian-dot/antigravity-lazy-pack](https://github.com/mathruffian-dot/antigravity-lazy-pack) ，整理了 NotebookLM、Firebase、GitHub 與開工 / 收工 / 新專案初始化流程；Obsidian 保留本地 MCPVault 與直接讀寫模式。
- `README-A系列改編技能.md`：A 系列改編技能（`A01`–`A09`）功能總覽、觸發詞與共用設計規範。
- `.gitignore`：排除本機設定、NotebookLM 匯出、生成圖片、測試 app、API key 與暫存資料。

## 使用方式

### 方式一：直接叫 AI 幫你裝（最簡單）

把這行貼給你的 AI agent：

```
這是 AntiGravity 懶人包 https://github.com/kermit548/Antigravity-Lazy-Pack
請讀取 repo 內容，列出所有可用的懶人包，問我要裝哪些。
```

AI 會自動讀取 `SKILL.md`（安裝入口），列出 15 個技能（`01`–`06` 與 `A01`–`A09`），問你要裝哪些，然後自動安裝。

### 方式二：手動開啟 MD 檔

1. 開啟 `README-數字系列基本技能.md`（或 `README-A系列改編技能.md`）
2. 把文件內容交給 Antigravity 或 AI 編碼助理
3. 依序完成環境檢查、OAuth 登入、NotebookLM / Firebase MCP 設定與工作流程設定

## 安全原則

- NotebookLM 登入走瀏覽器 OAuth；不要複製 cookie、token 或私有匯出檔。
- 不把 `notebooks.json`、NotebookLM 筆記本 ID 清單、研究報告、生成圖片放進公開 repo。
- 不把 API key、GitHub token、Firebase Admin 憑證寫進 Markdown 或 GitHub。
- 收工時先檢查 diff，只提交本次相關檔案，不使用無差別 `git add .`。

## 三師爸的其他 Agent 技能懶人包系列

- Codex 懶人包：https://github.com/mathruffian-dot/codex-lazy-packs
- Claude Code 懶人包：https://github.com/mathruffian-dot/claude-code-lazy-packs
- OpenCode 懶人包：https://github.com/mathruffian-dot/opencode-lazy-packs
