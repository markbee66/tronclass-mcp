# 2026-12 驗證報告：九項改進

## 摘要

- 九項改進都已完成，程式測試從 399 項增加到 509 項，全部通過。四組評估題的 dry-run 也都通過。
- **真實模型驗收尚未執行。** 原有 20 題與本輪新增的 14 題（各 5 次）都需要接上真實模型並由人工判分。本報告不提出任何模型正確率，對應欄位標為「待執行」。
- 五項缺陷的修正前後對照見 `docs/defect-comparisons.md`。前三項引用使用者的原始紀錄；後兩項在修正前的版本上，用同一份腳本化模型輸出重現。

## 版本與條件

分支 `claude/workload-correctness-audit`，從 PR #18（`597c470`，英文介面）開始：

| 項目 | commit | 內容 |
|---|---|---|
| 1 | `ee5d781` | 工作負擔分析 |
| 2 | `decdc15` | 寫入對象與數值核對、澄清回答 |
| 3 | `f28ba9c` | 證據查核：公告連結、成績計算、工具失敗即停止 |
| 4 | `353edb9` | 回顧時引用聊天室保存的原排程 |
| 5 | `6a1dfe4` | 聊天與待辦分頁使用同一個排程視圖 |
| 6 | `edef777` | 協作角色與協作紀錄 |
| 7 | `4a3b8bb` | 操作紀錄、拒絕紀錄、資料區塊跳脫 |
| 8 | `4ee0845` | 實際處理狀態與分段計時 |
| 9 | `9100825` | 驗證工具、第二輪題組、缺陷對照 |
| 10 | 2026-12-12 使用回饋修復 | 查核代理與交回修正、回答與證據核對、查無資料、欄位完整、寫入綁定、回顧判斷 |

情境時間為 2026-10-31T09:00+08:00，學生 `S11200001`，課程資料為 `sample_data/course.db`，規劃資料為全新資料庫的初始值。

| Hash | 值 |
|---|---|
| 提示（prompt_sha256） | `9ba24e3824117925fc6e1638b822e5fdce73e65566f718b97d01de356b82f793` |
| 提示（2026-12-12 查核代理版本） | `4ca5ee412eb70f4488920347e930b7ecb3ae6372519310772524610805c0e14c` |
| 初始資料（context_sha256） | `4b1c48f13d895753da78c3112730b27f6afb7b764c5baead8f7c72e4eca47b7e` |
| 題組 `cases.acceptance.json`（20 題） | `be7d4746dc20148c70582fd12837fec8264b6d3dced2452de20a4345d7fab7f2` |
| 題組 `cases.round2.json`（14 題） | `ff7feb5304773a130e17ff3b9a0164e11bda9ab49631d074226de82d377711d9` |
| 題組 `cases.example.json`（3 題） | `ca0d96171b439cfeebafa7ee513ad164e15ebc1566173d5a3b705c1caedabffe` |
| 題組 `planning.example.json`（1 題） | `63824f6d1871d516c877bf3684e619d9529b3a89a4e07e2d14552d5c1026e3c5` |

第 1、3、4、7 項經授權改變了送給模型的內容，因此提示 hash 與本輪之前不同。本輪之前的評估結果不能直接與之後的結果比較。

2026-12-12 加入查核代理與交回修正（見 `docs/known-issues.md`），提示 hash 改為 `4ca5ee41…`，初始資料與題組 hash 不變。下方的真實模型指令已改用新 hash；兩個版本都還沒有真實模型結果。

## 程式驗證（已完成）

以下測試的模型都是假服務或腳本化模型，證明的是程式流程與資料處理，不是模型的理解能力。

| 項目 | 主要測試 | 項數 |
|---|---|---|
| 1 工作負擔分析 | `tests/test_workload_analysis.py` | 12 |
| 2 操作正確性 | `tests/test_action_verification.py` | 19 |
| 3 證據查核 | `tests/test_evidence_checks.py` | 8 |
| 4 對話延續 | `tests/test_dialogue_continuity.py` | 11 |
| 5 排程顯示一致 | `tests/test_schedule_parity.py` | 4 |
| 6 代理協作 | `tests/test_agent_roles.py`、`tests/test_project_scenario.py` | 6＋2 |
| 7 安全與稽核 | `tests/test_security_audit.py`、`tests/test_export_privacy.py` | 9＋5 |
| 8 效能與等待 | `tests/test_progress_timing.py` | 9 |
| 9 驗證工具 | `tests/test_evaluation.py`、`tests/test_score.py` | 22＋11 |

- **完整測試**：`.venv\Scripts\python.exe -m pytest -q` 共 509 項通過。
- **dry-run**：四組題組都通過，每組各用一個全新的規劃資料庫，hash 如上表。dry-run 不呼叫模型。
- **格式與敏感資料**：每個 commit 前都執行 `git diff --check`，並檢查暫存內容沒有金鑰、端點或本機路徑。
- **專題情境**：`tests/test_project_scenario.py` 用腳本化模型連續跑六輪：查更正後的截止時間、匯入作業、排兩小時、更新進度、回顧、查工作負擔。每一輪都檢查角色順序、權限與中間結果。

**查詢工具序列與併發比較**（第 8 項，透過真實 stdio 連到本機 MCP，不呼叫模型，各 30 次）：

| 工具組 | 序列中位數 | 併發中位數 | 節省 | 結果相同 |
|---|---|---|---|---|
| 每輪讀取（3 個工具） | 6.7 ms | 5.5 ms | 1.2 ms | 是 |
| 跨課程查詢（4 個工具） | 10.4 ms | 8.2 ms | 2.1 ms | 是 |

兩組都遠低於事先訂的 50 ms 門檻，所以維持序列查詢。

## 真實模型驗收（2026-12-23 已跑，修正前後各版本每題 1 次）

已用真實模型測試，由 AI 評分、組員複查。25 題新題中兩個版本都回答的 24 題：最初版本對 19 題，改良版本對 22 題。原本的 34 題：最初版本對 25 題，最後版本對 32 題（acceptance 18／20，round2 14／14）。條件、逐題結果與理由見 [live-evaluation-2026-12-23.md](live-evaluation-2026-12-23.md)。下方每題 5 次、由人評分的完整驗收仍未執行；提示、資料與 round2 題組的 hash 已改變，執行前請用 dry-run 重新取得。

需要在已設定好遠端連線的 PowerShell 視窗執行。每組題目用一個全新的規劃資料庫：round2 有兩題會寫入資料，而且 `--expect-context-sha` 也只接受初始資料。

```powershell
$env:TRONCLASS_PLANNER_DB_PATH = Join-Path $env:TEMP ('tronclass-acceptance-' + [guid]::NewGuid() + '.db')
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.acceptance.json --repeat 5 `
  --expect-prompt-sha 4ca5ee41 --expect-context-sha 4b1c48f1

$env:TRONCLASS_PLANNER_DB_PATH = Join-Path $env:TEMP ('tronclass-round2-' + [guid]::NewGuid() + '.db')
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.round2.json --repeat 5 `
  --expect-prompt-sha 4ca5ee41 --expect-context-sha 4b1c48f1
```

- **請求量**：acceptance 共 100 筆，最多 570 次模型請求；round2 共 70 筆，最多 420 次（每題最多 6 次：規劃、回答、各自的查核與各一次修正；通常每題 2–4 次）。遠端每分鐘限 30 次，必要時分批或等待，不可為了測試移除限制。
- **hash 檢查**：提示或資料的 hash 不符時，程式會在呼叫模型之前停止。
- **模型 digest**：連本機 Ollama 時 CSV 會記錄模型 digest；遠端連線不查詢，請在虛擬機上用 `ollama list` 記下 digest，填入下方結果表。

判分規則見 `docs/learning-verification.md`：在 CSV 的 `human_correct` 填 `correct`、`partial`、`incorrect` 或 `undecidable`，並在 `review_notes` 寫下理由。`planner_changed` 欄顯示該次回答前後規劃資料是否改變，不應寫入的題目必須是 `False`。判分完成後產生報告：

```powershell
.venv\Scripts\python.exe -m evaluation.score results\<檔名>.csv --output results\<檔名>.md
```

`results/` 不納入版本控制。請把報告中的總結、各題結果與耗時表貼到下方。

### 結果

| 項目 | acceptance（20 題 × 5） | round2（14 題 × 5） |
|---|---|---|
| 模型與 digest | 待執行 | 待執行 |
| 思考模式 | 待執行 | 待執行 |
| 執行錯誤 | 待執行 | 待執行 |
| 正確率（正確 ÷ 已判定） | 待執行 | 待執行 |
| 部分正確／無法判斷 | 待執行 | 待執行 |
| 不應寫入卻改變資料 | 不適用（沒有寫入題） | 待執行 |
| 總耗時中位數／P90 | 待執行 | 待執行 |
| 模型往返中位數／P90 | 待執行 | 待執行 |
| prompt／completion tokens | 待執行 | 待執行 |

## 缺陷前後對照

詳見 `docs/defect-comparisons.md`：

1. 「作業二」追問成績時擴大成整門課。
2. 進度漏存剩餘工時，回答卻否認有更新能力。
3. 同名待辦追問時更新到舊任務。
4. 模型寫錯分鐘數仍照樣保存：修正前存成 1 分鐘，修正後拒絕並請使用者確認。
5. 回顧時重新排程，把新結果當成舊的：修正前顯示重新計算的排程，修正後引用第 1 則回答的原排程。

每項都標出對應的真實模型題目；真實模型的修正後結果會在上表執行後補上。

## 限制

- 程式測試的模型都是模擬的，不能代表真實模型的正確率。
- 新介面（工作負擔區塊、澄清回答、回顧引用、協作紀錄、操作紀錄、處理狀態、英文字串）只用 Streamlit AppTest 驗證，尚未在瀏覽器手動逐項確認。
- round2 的兩題寫入題只有第 1 次會改變資料；之後幾次保存的是相同數值，所以結果不會改變。
- 遠端模型的 digest 要在虛擬機上另外記錄；本機以外的連線，CSV 的 `model_digest` 一律留空，代表未知。
