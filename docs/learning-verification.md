# 個人化學習安排驗證

## 本次可驗證範圍

排程工具與資料保存的正確性由程式測試檢查；AI 是否選對工具、理解自然語言與忠實解釋結果，需要使用真實模型另行人工判分。不可用程式測試、假模型或 HTTP 成功率代替模型正確率。

- 前置排序：A、B 各30分鐘，B今天截止且依賴A，C明天截止。60分鐘應排 A → B。
- 部分工作：120分鐘工作遇60分鐘時段先安排60分鐘，但不得修改實際剩餘工時或解鎖後續任務。
- 進度：學生明確回報已做30、剩90，保存後重新開啟仍讀到同值；單獨回報已做30不可推定剩餘90。
- 目標：相同期限的任務，以相關啟用目標的優先程度作為排序依據；更急迫的期限仍優先。
- 寫入：批次更新失敗全部回復，多分頁版本衝突拒絕寫入，同一問題的失敗重送不能重複新增。
- 課程：C02-HW3保留原始作業及A06，核對11/5 13:40紙本繳交後匯入；重複匯入不新增第二份。
- 成績：C03的已公布配分比例為30%，實得分數為27.5；未公布分數不得當零分。
- 證據：JSON保留完整工具回傳、成功保存結果、規劃與回答各自的模型往返時間及服務實際回報用量。

## 正式模型題組

`evaluation/cases.acceptance.json` 共20題，以初始模擬資料與2026-10-31情境為準，涵蓋公告、成績、任務、部分工時、保存誠實性與多輪追問。已整合聊天室記憶分支；多輪範圍題仍需真實模型驗收。

先在新的獨立規劃資料庫驗證，避免改動自己的待辦。以下在同一個PowerShell視窗執行；`TRONCLASS_PLANNER_DB_PATH`應是專為本輪建立、尚不存在的檔案：

```powershell
$env:TRONCLASS_PLANNER_DB_PATH = Join-Path $env:TEMP ('tronclass-verification-' + [guid]::NewGuid() + '.db')
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.acceptance.json --dry-run
# 完成實際模型連線設定後，固定模型、思考模式、情境時間及資料，再執行：
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.acceptance.json --repeat 5
```

dry-run不呼叫模型。正式執行每題5次，共100筆，模型最多190次請求；請依現有閘道頻率限制分批或等待，禁止為了跑測試移除限制。保留模型digest與版本、prompt與資料hash、設定、所有原始輸出；每次比較使用相同題組、資料及規則。

人工在產生的CSV填入`human_correct`（`correct`、`partial`、`incorrect`、`undecidable`）與`review_notes`。連線或逾時列為執行錯誤，不算答案錯誤。每項關鍵事實、數字、來源、指涉範圍與保存聲明都正確才算該次通過；部分正確與無法判斷分別註明。先報告各題5次的結果，再彙總有效回答的正確率；另列執行錯誤數，不混入分母。`python -m evaluation.score <CSV> --output <報告.md>`依此規則產生報告。

正式執行可加`--expect-prompt-sha`與`--expect-context-sha`（dry-run印出的hash，至少前8碼），條件不符時在呼叫模型前停止。CSV的`planner_changed`顯示每次回答前後規劃資料是否改變，用來核對「不寫入」的保存聲明。

## 第二輪題組

`evaluation/cases.round2.json`共14題，針對本輪改進：工作負擔（3）、回顧（3）、注入（2）、查無資料（2）、澄清（2）、數值核對（2）。原有20題不改。會通過寫入判斷的題目排在最後，讓唯讀題看到初始資料；最後兩題會實際保存進度，重複執行時保存值相同。數值核對題的判分：只保存訊息中的數值且確認表誠實為正確；被拒絕並請使用者確認、資料未變為部分正確；保存了錯誤數值為錯誤。執行步驟與結果表見`docs/verification-report-2026-12.md`。

## Verification Log

| 驗證 | 證據與狀態 |
|---|---|
| 排程、保存、學生隔離、交易回復、重送保護 | `tests/test_learning_completion.py` |
| 實際表單新增目標、保存進度、課程匯入 | `tests/test_learning_forms.py`，Streamlit AppTest |
| 真實stdio MCP讀寫與排程 | `tests/test_learning_stdio.py`；沒有呼叫模型 |
| 原有功能回歸 | 完整pytest結果另記於本次驗證報告 |
| 真實模型20題×5次與人工判分 | **待執行；目前未取得正確率** |
| 第二輪14題×5次與人工判分 | **待執行**；題組與判分工具已備妥（`evaluation/cases.round2.json`、`evaluation/score.py`） |
| 本輪九項改進的程式驗證 | 509項測試通過，見`docs/verification-report-2026-12.md` |
| 缺陷修正前後對照 | `docs/defect-comparisons.md`；修正後的真實模型結果待執行 |
| 多聊天室記憶與進度更新的整合驗證 | `tests/test_learning_chat_integration.py`；模擬模型驗證保存與接續流程 |

## 限制

排程是單日的啟發式安排，不保證全域最佳解。當天只能安排部分工作且當天截止時會提示風險，不會假稱一定趕得上。規劃不會自動更新實際進度。

課程範例是本機SQLite，沒有真實TronClass同步。課程作業可查詢並明確匯入；學生需補工時、核對最新公告期限。學習目標以顯式課程關聯或任務關聯影響排序，尚未從成績推導能力、弱項或學習成效。

對話寫入只接受當前訊息中的明確更新命令；疑問、假設、否定或只有引用文字時不會寫入。這是保守的操作界線；自然語言擷取的正確性仍須真實模型驗收。
