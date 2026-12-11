# 代理協作：角色、權限與協作紀錄

課業問答的每一則回答由固定的角色依序完成。只有 `planner` 與 `answerer` 是模型請求，其餘都是程式；這只是把原本的流程定義成角色並加上檢查，沒有增加模型請求、重試或續寫。定義在 `tronclass/agents.py`，接線在 `tronclass/assistant.py` 的 `_answer_connected`。

## 角色

| 角色 | 類型 | 可用工具 | 負責 |
|---|---|---|---|
| context | 程式 | courses、assignments、personal_tasks、planning_state、course_work（皆為唯讀） | 讀取規劃需要的課程、作業與待辦；有修改要求時另讀可編輯狀態與課程作業 |
| planner | 模型 | 無 | 提出查詢（calls）、寫入（actions）、對話焦點與排程回顧編號 |
| write_guard | 程式 | 無 | 核對修改要求、操作格式、對象與數值；不符時改為澄清，不寫入 |
| writer | 程式 | apply_learning_updates、log_denied_operation | 以資料版本檢查一次保存已核對的操作 |
| retriever | 程式 | 伺服器標示 `read_only_hint` 的工具 | 執行查詢計畫 |
| answerer | 模型 | 無 | 依查詢結果與證據撰寫回答 |
| renderer | 程式 | 無 | 產生排程、工作負擔、回顧、澄清、失敗說明、保存確認與查核說明 |

`retriever` 的權限直接取自 MCP 伺服器的工具標示，寫入工具沒有唯讀標示，因此即使查詢計畫要求，也會被拒絕。模型提出的查詢另外受查詢計畫 schema 與 `parse_plan` 限制。

## 執行順序

context → planner → write_guard → writer → retriever → answerer → renderer

不需要的角色會跳過，例如沒有寫入時不會有 write_guard 與 writer，程式直接產生的回答不會有 answerer。同一角色可以連續執行多次（例如查詢兩個工具），但不能回到較早的角色；`Trace.record` 遇到順序錯誤會中止本輪。

常見的組合：

| 問題 | 角色 |
|---|---|
| 查課程資料（例如更正後的截止時間） | context → planner → retriever → answerer |
| 匯入作業或更新進度 | context → planner → write_guard → writer → renderer |
| 排兩小時的計畫、查工作負擔 | context → planner → retriever → renderer |
| 回顧先前排程 | context → planner → renderer |
| 對象或數值不符 | context → planner → write_guard（denied）→ renderer |
| 查詢工具失敗 | context → planner → retriever（failed）→ renderer |

## 協作紀錄

每一步寫入 `metadata.collaboration`：

| 欄位 | 內容 |
|---|---|
| role、kind | 角色與類型（program／model） |
| action | call、plan、verify、answer，或 renderer 產生的內容種類（task_plan、receipt、recall…） |
| tool | 呼叫的工具；沒有呼叫時為 null |
| decision | allowed 或 denied |
| outcome | succeeded、failed 或 not_run |
| seconds | 這一步的耗時；模型步驟是請求往返時間 |
| summary | 輸入與輸出的摘要：查詢範圍、筆數、結果的 SHA-256、寫入的對象與保存的任務 ID、拒絕原因 |

摘要不包含工作說明全文、連線位址或金鑰。被拒絕的呼叫記為 `denied`／`not_run`，不會送到工具服務。

在網頁上，每則回答的「來源與工具紀錄」有「協作紀錄」表；「下載對話與執行紀錄（JSON）」也包含完整紀錄。

## 驗收

- `tests/test_agent_roles.py`：角色權限、拒絕的呼叫不送到伺服器、失敗與順序檢查、網頁上的協作紀錄表與 JSON 匯出。
- `tests/test_project_scenario.py`：以腳本化的假模型連續跑專題情境——查更正後的截止時間、匯入作業、排兩小時的計畫、更新進度、回顧先前安排、查工作負擔——逐輪檢查角色順序、權限與中間結果，並確認只有第一輪呼叫回答模型。

同一情境用真實模型手動跑一次，記錄在驗證報告；腳本化測試只驗證程式的流程與權限，不代表模型會選到同樣的工具。
