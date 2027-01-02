---
name: antigravity-workflow
description: AntiGravity 開工/收工/新專案初始化與高負載換對話交接流程。說「開工」「收工」「初始化專案」「產出交接備忘錄」時載入。
---

# 開工 / 收工 / 新專案初始化 / 換對話交接

> **交接筆記雙檔分工原則**：
> - `docs/project_notes.md`：僅記錄**尚待完成事項（TODO）、進行中狀態、未寫入技能的跨對話踩坑與現行有效索引**，維持精簡以節省開工 Token。
> - `docs/project_finished.md`：集中歸檔**已完成／已結案事項**（含日期、成果摘要與備份位置），平時開工不預設讀取，僅需回溯歷史時按需查閱。

## 開工
1. 讀取 `AGENTS.md`（若專案仍留存舊版 `ANTIGRAVITY.md`，一併檢視並提醒合併至 `AGENTS.md` 後移除）
2. 讀取交接筆記 `docs/project_notes.md`（僅檢視待辦、進行中狀態與踩坑；若專案仍留存舊版根目錄 `project_notes.md`，提醒使用者遷移至 `docs/project_notes.md` 並拆分已完成項至 `docs/project_finished.md`）
3. `git status` + 最近 commit
4. 回報狀態與建議下一步
5. 不自動 pull/commit/push

## 收工
1. 檢查敏感資料（API key、token、學生真名等）
2. 雙軌更新交接筆記（防膨脹規則）：
   - 將本次**已完成／已結案**項目整理後移入（追加至）`docs/project_finished.md`，不得持續累積在 `docs/project_notes.md`。
   - 更新 `docs/project_notes.md`，清除已結案條目，僅保留未完成 TODO、進行中脈絡與有效踩坑紀錄。
3. 只在規則改變時更新 `AGENTS.md`；進度交接與歷史歸檔一律寫入 `docs/project_notes.md` 與 `docs/project_finished.md`
4. 檢查 git status + diff
5. 只 stage 本次相關檔案（不用 `git add .`）
6. 確認後 commit + push
7. 回報同步結果

## 換開新對話交接（Context 高負載時）
當單一對話 Context Token 達高負載（> 140,000）且使用者同意開新對話時：
1. 主動整理「目前進度、核心決策、待辦事項」供新對話作為首則 Prompt 載入。
2. 依雙檔分工原則同步收整：將已結案項目移入 `docs/project_finished.md`，僅將未完成待辦、進行中脈絡與有效踩坑寫入 `docs/project_notes.md`。

## 新專案初始化
先問：名稱、用途、資料夾、是否 GitHub repo、公開/私有、是否部署。
建立：`AGENTS.md`、`README.md`、`.gitignore`、Git repo、GitHub repo、`docs/project_notes.md`、`docs/project_finished.md`。
若已存在 → 盤點後只補缺口，不覆蓋。
