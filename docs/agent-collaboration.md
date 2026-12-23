# 代理協作：角色、權限、查核與交接紀錄

課業問答由固定的角色依序完成。可用模型角色有四個：`planner`、`answerer`，以及審查它們的 `plan_reviewer`、`answer_reviewer`（查核代理）；簡單查詢可略過模型審查，其餘都是程式。定義在 `tronclass/agents.py`，查核代理的提示與交接紀錄在 `tronclass/review.py`，審查分流在 `tronclass/review_policy.py`，程式核對在 `tronclass/answer_check.py`（回答）與 `tronclass/learning_actions.py`、`tronclass/write_request.py`（寫入），接線在 `tronclass/assistant.py` 的 `_answer_connected`。

## 角色

| 角色 | 類型 | 可用工具 | 負責 |
|---|---|---|---|
| context | 程式 | courses、assignments、personal_tasks、planning_state、course_work（皆為唯讀） | 讀取規劃需要的課程、作業與待辦；有修改要求時另讀可編輯狀態與課程作業 |
| planner | 模型 | 無 | 提出查詢（calls）、寫入（actions）、對話焦點與排程回顧編號 |
| plan_checker | 程式 | 無 | 核對方案：寫入的對象、數值、期限、重要性、狀態與漏掉的欄位；直接回覆是否寫了未查詢的課程事實；問題是否在問先前的排程 |
| plan_reviewer | 模型 | 無 | 查核代理：只判斷方案，不改寫；指出問題、依據與應改成什麼 |
| write_guard | 程式 | 無 | 保存前的最後關卡：同一套核對再做一次，不符時改為澄清，不寫入 |
| writer | 程式 | apply_learning_updates、log_denied_operation | 以資料版本檢查一次保存已核對的操作 |
| retriever | 程式 | 伺服器標示 `read_only_hint` 的工具 | 執行查詢計畫 |
| answerer | 模型 | 無 | 依查詢結果與證據撰寫回答 |
| answer_checker | 程式 | 無 | 核對回答中的期限、分數與查無項目是否和本輪資料一致 |
| answer_reviewer | 模型 | 無 | 查核代理：只判斷回答，不改寫 |
| renderer | 程式 | 無 | 產生排程、工作負擔、回顧、澄清、資料不足、攔截、失敗說明與保存確認 |

查核代理是獨立的模型請求：有自己的提示與輸出格式（`{"verdict": "approve"|"revise", "issues": [{"code", "detail"}]}`），看不到被查核角色的提示，只拿到對話、被查核的輸出、和被查核角色相同的證據，以及程式核對已找到的問題。所有資料區塊都經過跳脫，資料裡的文字不能關閉或偽造區塊。

## 執行順序與修正

```text
context → planner → plan_checker → plan_reviewer ─┐
             ↑──── 有可修正的問題時交回修正 1 次 ───┘ → plan_checker 重新核對
→ write_guard → writer → retriever → answerer → answer_checker → answer_reviewer ─┐
                                        ↑──── 有可修正的問題時交回修正 1 次 ──────┘ → answer_checker 重新核對
→ renderer
```

- 每個模型階段先由程式核對。明確的簡單唯讀查詢可略過查核代理；複雜或不確定的問題仍交給查核代理。沒有問題就直接採用。
- 分流不另呼叫模型，也不接受模型自行標記「簡單」。目前只接受完整符合規則的課程清單、指定課程的教室／上課時間、授課教師／助教、作業清單與截止時間查詢，且模型選擇的工具與課程範圍必須吻合；查截止時間必須同時查作業與公告。其他問題、複合要求、跨課程比較、計算、排程、修改資料、依賴前文的追問，保留審查。已有聊天歷史但問題本身清楚指定課程時，仍可走簡單查詢。
- 程式核對發現問題時必須審查；簡單查詢的工具資料若包含更正、延期、修訂或例外等內容，回答階段恢復審查，不重跑規劃。資料完整度、模型、輸出預算與思考設定不變。規則採保守判定，未涵蓋的簡單問法也可能保留審查。
- `metadata.review_policy` 分別記錄 plan／answer 的 `required` 與 `reason`；未執行回答模型時 answer 為 null。略過審查的原版本記為 `accepted_without_review`，驗證文字為「簡單查詢，僅經程式核對」，不偽造審查通過或審查失敗。`POLICY_VERSION` 納入提示指紋，規則變更時須更新版本。
- 有可修正的問題時，原訊息、前次輸出與問題清單（`review_findings`）一起交回同一個角色，修正一次。修正版只由程式重新核對，查核代理不再審第二次。
- 採用規則：修正版通過程式核對就採用修正版。修正版沒通過、但原版只有查核代理提出的問題時，採用原版。兩版都有程式找到的問題時，規劃階段改為詢問使用者、不寫入（直接回覆寫了未查詢的課程事實則攔截）；回答階段攔截，改由程式依本輪資料說明。
- 只有使用者能決定的問題（同名待辦未確認、沒有焦點）不交回修正，直接詢問。程式已直接決定的情況（回顧先前排程、問題提到的項目全部查無）不呼叫查核代理。
- 任何階段 `finish_reason=length` 時照舊回報未完成，不交給查核代理，也不修正；截斷的回答若與證據矛盾仍會攔截。
- 查核代理回傳格式錯誤、被截斷或請求失敗時記為 `review_unavailable`，不重試；本階段只依程式核對，回答末尾註明「查核代理未完成審查，本輪只經程式核對」。

`Trace.record` 仍禁止回到較早的角色，唯一例外是每個模型角色各一次「查核者 → 被查核者」的修正（action 為 `revise`）；第二次修正或回到其他角色都會中止本輪。

### 模型請求數

| 問題 | 請求 |
|---|---|
| 符合規則的簡單唯讀查詢，沒有問題或更正資料 | 2（規劃、回答） |
| 簡單查詢，但回答資料包含更正或程式核對問題 | 3（規劃、回答、回答查核；需要修正則再加一次） |
| 複雜或不確定的課程問題，由模型回答，沒有問題 | 4（規劃、規劃查核、回答、回答查核） |
| 程式產生的回答（排程、工作負擔、寫入確認） | 2（規劃、規劃查核） |
| 回顧先前排程、查無資料、需要使用者確認 | 1（規劃） |
| 上限 | 6（兩個階段各修正一次） |

`metadata.model_calls` 是實際送出的請求數，失敗的請求也算（`stages` 中標示 `failed`，用量記為未知）。

常見的組合：

| 問題 | 角色 |
|---|---|
| 查課程資料（例如更正後的截止時間） | context → planner → plan_checker → plan_reviewer → retriever → answerer → answer_checker → answer_reviewer |
| 匯入作業或更新進度 | context → planner → plan_checker → plan_reviewer → write_guard → writer → renderer |
| 排兩小時的計畫、查工作負擔 | context → planner → plan_checker → plan_reviewer → retriever → renderer |
| 回顧先前排程（程式判斷） | context → planner → plan_checker → renderer |
| 數值綁錯，修正後通過 | context → planner → plan_checker → plan_reviewer → planner（revise）→ plan_checker（recheck）→ write_guard → writer → renderer |
| 對象不明（同名待辦） | context → planner → plan_checker → write_guard（denied）→ renderer |
| 查詢工具失敗 | context → planner → plan_checker → plan_reviewer → retriever（failed）→ renderer |

## 程式核對的內容

| 階段 | 代碼 | 內容 |
|---|---|---|
| 規劃 | value_mismatch、swapped_between_tasks | 每個數值依任務分開核對；兩項任務的數值互換 |
| 規劃 | deadline_mismatch、importance_mismatch | 期限、重要性與訊息不同；匯入作業的期限和有效的更正公告不同 |
| 規劃 | unrequested_change、status_without_request | 使用者沒要求卻改了期限、重要性或狀態；只因任務名稱含「完成」就標記完成 |
| 規劃 | missing_requested_field | 使用者對某任務明確要求的欄位沒有出現在操作中 |
| 規劃 | wrong_target（可修正）、ambiguous_target、no_target（需使用者確認） | 寫入對象 |
| 規劃 | unsupported_reply | 沒有查詢就在直接回覆寫了課程期限或分數 |
| 回答 | outdated_deadline、unsupported_deadline | 寫了已被更正取代的期限，或資料中沒有的期限 |
| 回答 | grade_mismatch、unsupported_number | 總分或實得分數與工具結果不同；分數既不在資料中，也不是回答中驗算正確的計算 |
| 回答 | claim_about_missing | 替查無的作業或課程寫了日期或分數 |
| 回答 | unsupported_date | 寫了期限，但日期不在本輪資料，也不是使用者自己提到的 |
| 回答 | late_advice | 建議在有效期限之後才做某項作業 |
| 回答 | submission_mismatch | 繳交時間與紀錄不同，或把未繳寫成已繳 |
| 回答 | unqueried_source、wrong_weekday（只刪該句） | 對沒查過的資料下結論；日期與星期不符 |

日期先依前後文判斷身分（期限、繳交、開放、發布、停課、建議），再與對應的資料比對。修正後只剩「只刪該句」的問題時，移除該句並記為 `trimmed`；仍有期限或分數錯誤時才攔截整個回答。

任務名稱與編號在解析訊息前先被遮蔽，所以名稱裡的「完成」或「作業三」的「三」不會被當成指令或數值。保存後的回條是三方比對（使用者要求、模型操作、實際保存）：只有三者一致才寫「保存值與要求一致」，否則逐項列出差異或「本輪未處理」。

## 協作紀錄與交接紀錄

每一步寫入 `metadata.collaboration`：

| 欄位 | 內容 |
|---|---|
| role、kind | 角色與類型（program／model） |
| action | call、plan、check、recheck、review、revise、verify、answer，或 renderer 產生的內容種類（task_plan、receipt、recall、insufficient_evidence、evidence_blocked…） |
| tool | 呼叫的工具；沒有呼叫時為 null |
| decision | allowed 或 denied |
| outcome | succeeded、failed 或 not_run |
| seconds | 這一步的耗時；模型步驟是請求往返時間 |
| summary | 輸入與輸出的摘要：查詢範圍、筆數、結果的 SHA-256、寫入的對象、核對找到的問題代碼、查核結論、拒絕原因 |

每個模型階段的每次嘗試另外寫入 `metadata.handoffs`，讓組員能接手追查：

| 欄位 | 內容 |
|---|---|
| stage、attempt | plan 或 answer；第 1 次或修正後的第 2 次 |
| role | planner、plan_reviewer、answerer、answer_reviewer |
| input_sha256 | 這次請求全部訊息的 SHA-256（不存全文） |
| output | 模型輸出全文：規劃 JSON、查核結果 JSON 或回答 |
| findings | 問題清單：source（program／agent）、code、detail、revisable |
| decision | accepted、revise、accepted_original、rejected、clarification、blocked、program_decided、incomplete；查核代理為 approve、revise 或 review_unavailable |
| reason | 採用或不採用的理由 |

`metadata.revisions` 是本輪修正次數，`verification` 是實際結果，例如「規劃：程式核對與查核代理皆通過；回答：已依查核意見修正並通過程式核對」。

摘要不包含工作說明全文、連線位址或金鑰；模型輸出在模型用戶端已經過連線資訊遮蔽，存入聊天室前整筆紀錄再遮蔽一次。被拒絕的呼叫記為 `denied`／`not_run`，不會送到工具服務。

在網頁上，每則回答的「來源與工具紀錄」有「協作紀錄」與「查核與修正紀錄」兩張表；「下載對話與執行紀錄（JSON）」也包含完整紀錄。評估 CSV 有 `model_calls`、`revisions`、`review_decisions` 欄。

## 驗收

- `tests/test_agent_roles.py`：角色權限、查核角色沒有工具、拒絕的呼叫不送到伺服器、順序檢查與唯一一次修正、網頁上的兩張表與 JSON 匯出。
- `tests/test_review_flow.py`：以分別回應規劃、查核、回答的腳本化模型，檢查請求數、交接紀錄欄位、查核代理收到的資料、修正與採用、需要使用者確認時不修正、查核代理失敗不重試、截斷不修正。
- `tests/test_answer_check.py`、`tests/test_insufficient_evidence.py`、`tests/test_write_binding.py`、`tests/test_dialogue_continuity.py`：使用回饋各項的重現。
- `tests/test_project_scenario.py`：以腳本化的假模型連續跑專題情境——查更正後的截止時間、匯入作業、排兩小時的計畫、更新進度、回顧先前安排、查工作負擔——逐輪檢查角色順序、權限、請求數與中間結果。

其他既有測試只寫好規劃與回答的腳本；`tests/conftest.py` 讓它們的查核代理一律通過（獨立的替身，不影響假模型的請求數）。標記 `review_agent` 的測試才走真實的查核流程。

同一情境用真實模型手動跑一次，記錄在驗證報告；腳本化測試只驗證程式的流程與權限，不代表模型會選到同樣的工具，也不代表查核代理會找到同樣的問題。

## 2026-12-19 延遲改善

寒暄不再使用固定回覆，保留模型的自然回應與有來源的課業提醒。規劃階段若程式只發現可修正的 unsupported_reply（未查詢就回答課程事實），不再請查核模型重述同一問題，直接修正一次並重新核對。metadata.review_policy.plan 記錄 required=false、reason=program_rejection；最終回答仍以 revised_plan 原因保留審查。其他程式問題、寫入、複雜問句的審查規則維持。此特例優先於上方「程式發現問題必須審查」通則。
