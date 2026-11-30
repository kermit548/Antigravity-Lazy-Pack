---
name: antigravity-workflow
description: AntiGravity 開工/收工/新專案初始化流程。說「開工」「收工」「初始化專案」時載入。
---

# 開工 / 收工 / 新專案初始化

## 開工
1. 讀取 `AGENTS.md`（若有 `ANTIGRAVITY.md` 一併讀）
2. 讀取專案筆記重點 `project_notes.md`
3. `git status` + 最近 commit
4. 回報狀態與建議下一步
5. 不自動 pull/commit/push

## 收工
1. 檢查敏感資料（API key、token、學生真名等）
2. 更新專案筆記（完成事項、下一步、踩坑）
3. 只在規則改變時更新 AGENTS.md；進度交接寫 project_notes.md
4. 檢查 git status + diff
5. 只 stage 本次相關檔案（不用 `git add .`）
6. 確認後 commit + push
7. 回報同步結果

## 換開新對話交接（Context 高負載時）
當單一對話 Context Token 達高負載（> 140,000）且使用者同意開新對話時：
1. 主動整理「目前進度、核心決策、待辦事項」供新對話作為首則 Prompt 載入。
2. 將目前所有專案進度、結論與待辦事項整理為交接備忘錄寫入 `project_notes.md`。

## 新專案初始化
先問：名稱、用途、資料夾、是否 GitHub repo、公開/私有、是否部署。
建立：`AGENTS.md`、`README.md`、`project_notes.md`、.gitignore、Git repo、GitHub repo、專案筆記；`ANTIGRAVITY.md` 只作為指向 AGENTS.md 的精簡入口（AntiGravity 1 舊寫法是把規則全放 ANTIGRAVITY.md）。
若已存在 → 盤點後只補缺口，不覆蓋。
