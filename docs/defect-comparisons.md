# 缺陷修正前後對照

本文件列出已修正的缺陷，每項各有重現輸入、修正前輸出、修正後輸出與證據位置。第 1–5 項是 2026-12-11 以前的缺陷；第 6–11 項是 2026-12-12 使用回饋列出的六項，修正前版本都是 `9100825`。

前三項的「修正前」來自使用者實際操作，原始紀錄在 `docs/known-issues.md`。後兩項是本輪檢查時發現的，沒有使用者實例。這兩項用同一份腳本化模型輸出，分別在修正前的版本與目前版本執行：模型輸出固定，所以兩邊的差異只來自程式。

「修正後」目前只有程式測試，模型都是模擬的。真實模型的結果要等驗證報告（`docs/verification-report-2026-12.md`）執行對應題目、人工判分後才會補上。程式測試只能證明流程正確，不能證明真實模型會做出對的選擇。

| # | 缺陷 | 修正前證據 | 修正後程式證據 | 真實模型題目 |
|---|---|---|---|---|
| 1 | 「作業二」追問成績時擴大成整門課 | known-issues 2026-12-04 | `tests/test_chat_memory.py` | acceptance：`homework-two-followup`、`focus-narrowing` |
| 2 | 進度漏存剩餘工時，回答卻否認有更新能力 | known-issues 2026-12-07 | `tests/test_progress_receipts.py`、`tests/test_mcp_write_contract.py`、`tests/test_action_verification.py` | round2：`value-half-hour`、`value-hour-and-half` |
| 3 | 同名待辦追問時更新到舊任務 | known-issues 2026-12-07 | `tests/test_duplicate_task_scope.py`、`tests/test_action_verification.py` | round2：`clarify-pronoun` |
| 4 | 模型寫錯分鐘數仍照樣保存 | 本輪重現（修正前版本 `ee5d781`） | `tests/test_action_verification.py` | round2：`value-hour-and-half`、`value-half-hour` |
| 5 | 回顧先前排程時重新排程，把新結果當成舊的 | 本輪重現（修正前版本 `f28ba9c`） | `tests/test_dialogue_continuity.py` | round2：`recall-saved-plan`、`recall-first-of-two`、`recall-missing` |
| 6 | 沒有獨立查核代理，問題無法交回修正 | 使用回饋（修正前版本 `9100825`） | `tests/test_review_flow.py`、`tests/test_agent_roles.py` | 全部題組（查核結果見 CSV `review_decisions`） |
| 7 | 回答與證據不一致（27.5 分寫成 99、已更正的期限） | 使用回饋，本輪重現 | `tests/test_answer_check.py` | acceptance：作業三期限、成績題 |
| 8 | 查無資料仍先給日期 | 使用回饋，本輪重現 | `tests/test_insufficient_evidence.py`、`tests/test_evidence_checks.py` | round2：查無資料題 |
| 9 | 漏寫要求的欄位仍回報「一致」 | 使用回饋，本輪重現 | `tests/test_write_binding.py` | round2：`value-half-hour`、`value-hour-and-half` |
| 10 | 數值與對象綁錯仍保存（寫成 0、互換、期限與重要性） | 使用回饋，本輪重現 | `tests/test_write_binding.py`、`tests/test_review_flow.py` | round2：數值核對題 |
| 11 | 模型漏填 `recall_plan_ref` 就重新排程 | 使用回饋，本輪重現 | `tests/test_dialogue_continuity.py` | round2：`recall-saved-plan`、`recall-first-of-two` |

## 1. 「作業二」追問成績時擴大成整門課

**重現輸入。**

1. 使用者輸入「作業二」。助理列出資料結構與統計學的作業二，問要查哪一門。
2. 使用者接著輸入「我想要查成績」。

**修正前（2026-12-04 使用者紀錄）。** 回答列出兩門課的全部作業、小考與累計得分，沒有延續上一輪「作業二」的範圍。當時沒有保存對話中的候選作業，只把聊天歷史交給模型。

**修正（2026-12-06）。** 規劃階段產生對話焦點，例如作業二的兩個候選 `C01-HW2`、`C02-HW2`。焦點經過目前學生可見目錄的驗證後，同時交給規劃與回答兩個階段，並隨聊天室保存。

**修正後。** `test_follow_up_receives_validated_candidates_in_both_model_stages_and_can_change_topic` 檢查兩件事：追問時兩個模型階段都收到這兩個候選；使用者換話題時焦點會清除。`test_focus_can_narrow_to_one_candidate_and_retain_cannot_change_saved_scope` 檢查焦點可以縮小到單一候選，而沿用（retain）不能擴大已保存的範圍。

**仍待確認。** 真實模型是否依焦點只回答作業二：預期是資料結構作業二尚未公布、統計學作業二 85 分。

## 2. 進度漏存剩餘工時，回答卻否認有更新能力

**重現輸入。** 新增一筆 120 分鐘的待辦，接著回報「已做 30 分鐘、剩 90 分鐘」。

**修正前（2026-12-07 使用者紀錄）。** 已投入 30 分鐘與工作說明都有保存，但剩餘工時仍是 120，沒有存成 90。該輪送出兩次模型請求，最後的回答還否認系統有更新能力。

**修正。**

- `update_task_progress` 必須提供四個參數，沒有要修改的填 null。
- 寫入成功後，由工具實際回傳的資料產生確認表，不再請第二個模型重述。
- 本輪（2026-12-11）新增 `verify_saved`：逐欄比對要求值與實際保存值，確認表標示「保存值與要求一致」，或列出不一致的欄位。

**修正後。**

- `test_progress_tool_result_is_confirmed_without_a_second_model_response`：確認表來自工具回傳，沒有第二次模型請求。
- `test_saved_values_are_compared_with_the_request`：保存 50、要求 45 時，確認表會寫出「要求 預估剩餘分鐘=45，實際保存 50」。
- `tests/test_mcp_write_contract.py`：缺少參數時整批不保存。

**仍待確認。** 真實模型是否會把三個欄位都提出來。程式只核對模型提出的操作，不替模型補寫，這是 12-07 撤回文字補全時做的決定。

## 3. 同名待辦追問時更新到舊任務

**重現輸入。** 新增一筆與既有待辦同名的任務，接著說「這件已做 30 分鐘」。

**修正前（2026-12-07 使用者紀錄）。** 新增與更新的結果是不同的任務 ID，表示更新寫到了先前那筆同名任務。

**修正。**

- 2026-12-07：焦點改用寫入工具實際回傳的 ID；同名任務必須是已確認的焦點，或本輪明確給出的完整 ID。
- 2026-12-11：擴大成一般的對象核對。「這件」「它」只能對應已確認的焦點。無法確認時不再報錯，而是回覆一般的澄清回答（`route=clarification`），列出候選，不寫入任何資料。

**修正後。**

- `tests/test_duplicate_task_scope.py`（5 項）：新增後的焦點是新 ID、模型誤選舊 ID 會被擋下、明確給出完整 ID 可以選取舊任務、重新開啟後仍然有效。
- `test_this_task_needs_a_confirmed_focus`：沒有已確認的焦點時，「這件」會要求使用者確認。
- `test_wrong_target_becomes_a_saved_clarification_without_writes_or_queries`：資料不變，澄清回答保存在聊天室。

**仍待確認。** 真實模型在沒有焦點時，是否把代名詞交給程式處理而不自行挑選。

## 4. 模型寫錯分鐘數仍照樣保存

**重現輸入。** 「完成資料結構練習我已經做了一個半小時，還剩30分鐘。」腳本化的模型把「一個半小時」誤讀成 1 分鐘，提出 `update_task_progress(P03, completed_minutes=1, remaining_minutes=30)`。

**修正前（版本 `ee5d781`）。** 寫入前只檢查格式與同名任務，1 分鐘照樣保存，確認表也照實列出 1：

```text
route: updates | answer_source: saved_updates
已保存以下資料（依據本輪實際保存結果）：
| 已投入分鐘 | 1 |
| 預估剩餘分鐘 | 30 |
| 狀態 | 進行中 |
P03 之後：status=in_progress, completed_minutes=1, remaining_minutes=30
```

確認表內容屬實，但保存的是錯的數值。使用者要逐列核對才可能發現。

**修正（2026-12-11，`decdc15`）。** `verify_values` 要求每個分鐘數都能從本則訊息讀出。支援阿拉伯數字、中文數字、小時換算與「一個半小時」，而且出現在某欄位關鍵字之後的數字只能用在該欄位。不符就整批拒絕，改回澄清回答。之後的稽核修正（`4a3b8bb`）讓被拒絕的操作也記入操作紀錄（`log_denied_operation`），所以下方輸出的工具清單有這一項。

**修正後（目前版本，同一份模型輸出）：**

```text
route: clarification | answer_source: clarification
模型準備寫入的數值與你的訊息不一致，本輪未保存任何變更。「完成資料結構練習」的已投入分鐘：模型準備寫入 1，你的訊息提到 90。 請確認數值後重新送出。
P03 之後：status=pending, completed_minutes=0, remaining_minutes=75（未變）
```

程式證據：`test_spoken_quantities_are_read_as_minutes`（8 種說法）、`test_values_must_come_from_the_message_and_stay_in_their_field`（含欄位對調）、`test_missing_numbers_are_asked_for_not_invented`、`test_clarification_is_kept_in_the_room_instead_of_an_error`（AppTest）。

**限制。** 數字只核對是否出現在訊息中，以及是否在該欄位的關鍵字之後。訊息裡沒有關鍵字時，任何出現過的數字都會被接受。

## 5. 回顧先前排程時重新排程，把新結果當成舊的

**重現輸入。**

1. 第 1 則回答排出兩小時計畫：18:00–18:45 整理小組報告資料、18:45–20:00 完成資料結構練習。
2. 使用者接著保存進度：整理小組報告資料已做 45 分鐘、剩 0 分鐘。
3. 使用者問：「你剛剛排了什麼？」

腳本化的規劃模型兩邊都呼叫 `task_plan`（同一日期與預算）。目前版本另外填 `recall_plan_ref=1`，修正前的版本沒有這個欄位。

**修正前（版本 `f28ba9c`）。** 系統沒有引用先前排程的方法，於是用目前的資料重新排程，並當成本輪的「預計安排」呈現：

```text
route: tools | answer_source: task_plan
**2026-10-31 預計安排**
| 完成資料結構練習 | 18:00–19:15 | 75 分鐘 | …
| 複習統計學筆記 | 19:15–19:45 | 30 分鐘 | …
```

這和第 1 則回答實際顯示的安排不同：整理小組報告資料不見了，時段也變了。回答裡沒有任何地方說明這不是原本的安排。

**修正（2026-12-11，`353edb9`）。** app 從目前聊天室已保存的紀錄中取出每份 `task_plan` 結果，傳給規劃器一份精簡索引。規劃器用 `recall_plan_ref` 指定要引用哪一份，程式直接顯示那份原始紀錄。同一輪的查詢呼叫不執行，只記錄下來；同一輪有寫入時整批拒絕。

**修正後（目前版本，同一份模型輸出）：**

```text
route: recall | answer_source: recalled_plan
executed tools: courses, assignments, personal_tasks（沒有 task_plan）
**2026-10-31 預計安排**
引用第 1 則回答的原排程，未重新排程、未修改資料。表中工時與進度是當時保存的值，之後可能已更新。
| 整理小組報告資料 | 18:00–18:45 | 45 分鐘 | …
| 完成資料結構練習 | 18:45–20:00 | 75 分鐘 | …
**當時保存的實際進度**
| 整理小組報告資料 | 0 分鐘 | 45 分鐘 | 待辦 | …
```

程式證據：

- `test_recall_shows_the_original_plan_without_planning_again`：沒有新的 task_plan 呼叫、資料不變、之後保存的進度不會混入。
- `test_recall_without_saved_plans_says_so`。
- `test_recall_rejects_writes_in_the_same_turn`。
- `test_rooms_only_recall_their_own_plans_and_survive_reopen`（AppTest）。

**限制。** 模型若沒有填 `recall_plan_ref`，仍會走舊的路徑：從歷史複述或重新排程。真實模型是否穩定使用這個欄位，要看 round2 回顧題的結果。（2026-12-12 已改由程式依問題判斷，見第 11 項。）

## 重現方式

缺陷 4、5 的修正前版本，用 `git archive <commit>` 解壓到暫存資料夾，再讓 `PYTHONPATH` 指向該資料夾、執行同一支腳本。腳本使用全新的暫存規劃資料庫，模型輸出寫死在腳本裡，不呼叫真實模型。修正後的行為由上面列出的回歸測試持續檢查。

## 2026-12-12 使用回饋六項

以下六項都用同一支腳本重現：模型輸出寫死，分別在 `9100825`（修正前）與目前版本執行，每個情境使用全新的暫存規劃資料庫。腳本中的查核代理一律回 approve，所以「修正後」的差異都來自程式核對；修正版的模型輸出若和原本相同，就代表模型沒改好。請求欄列出實際送出的模型請求種類。

### 6. 獨立查核代理與交回修正

**修正前。** 規劃與回答各一次模型請求，輸出不經任何查核就採用，`verification` 固定是「尚未獨立查證」，也沒有記錄各階段的輸入、輸出與採用理由。

**修正。** 新增 `plan_checker`、`answer_checker`（程式）與 `plan_reviewer`、`answer_reviewer`（查核代理，獨立模型請求、沒有工具）。有可修正的問題時交回同一個角色修正一次，修正版由程式重新核對後決定採用哪一版；每次嘗試寫入 `metadata.handoffs`（輸入雜湊、輸出、問題、決定、理由），`verification` 寫實際結果。說明見 `docs/agent-collaboration.md`。下面第 7–11 項的「修正後」都經過這個流程。

**程式證據。** `tests/test_review_flow.py`（15 項）：沒有問題時 4 次請求、交接紀錄欄位完整、查核代理只收到本階段輸出與跳脫後的證據、查核意見交回後採用修正版、修正版破壞證據時保留原版、需要使用者確認時不修正、查核代理失敗或格式錯誤時不重試並加註、截斷不修正。

### 7. 回答與證據不一致

**重現輸入。** 「網頁程式設計目前成績多少？」工具算出已公布分項實得 27.5 分（100 × 20% + 75 × 10%），模型回答「網頁程式設計目前成績 99 分。」另一題「資料結構作業三什麼時候截止？」模型回答 A02 的 11/13 23:59，但 A04 已更正為 11/13 中午 12:00。兩題的修正版都和原本相同。

**修正前。**

```text
請求：plan, answer | route: tools | verification: 尚未獨立查證
網頁程式設計目前成績 99 分。
資料結構作業三截止時間為 11/13 23:59。
```

**修正後。**

```text
請求：plan, review, answer, review, answer | route: evidence_blocked
answerer：第 1 次 revise（grade_mismatch）→ 第 2 次 blocked（grade_mismatch）
模型回答與本輪查詢資料不一致，已攔截，未顯示該回答。
- 回答寫「目前成績 99 分」，但網頁程式設計依已公布分項實得 27.5 分（已公布配分 30%）。
- 網頁程式設計：已公布分項實得 27.5 分，已公布配分 30%，總成績尚未公布。
  - 點名成績：75 × 10% = 7.5
  - Lab 5：表單與驗證：100 × 20% = 20
  - 未公布：Lab 6：Fetch API、測驗：JavaScript DOM（不當作零分）

請求：plan, review, answer, review, answer | route: evidence_blocked
answerer：第 1 次 revise（outdated_deadline）→ 第 2 次 blocked
- 「作業三：二元搜尋樹」寫成 11/13 23:59，這是A02「作業三延期」的期限，已被更正；有效期限為 11/13 12:00（依A04）。
- 已被取代：原始作業欄位 2026/11/6 23:59；A02 11/13 23:59。
```

修正版改成「網頁程式設計目前實得 27.5 分」時，採用修正版，`verification` 為「回答：已依查核意見修正並通過程式核對」。

**程式證據。** `tests/test_answer_check.py`（21 項）：99 分在句子、表格列都會被找到；27.5、寫出的計算式與假設語句（「若期末要及格…」）通過；11/13 23:59、原欄位 11/06、表格列被找到；11/13 12:00 與「原本…已改為…」的說明通過。

**限制。** 字面比對：日期或分數要和作業名稱、課程名稱在同一句，或同一段前面提過，才會綁定；綁不到的不猜。只檢查期限與分數，其他數字（例如筆數、時數）交給查核代理。

### 8. 查無資料仍先給日期

**重現輸入。** 「資料結構作業五什麼時候截止？」（資料結構只有作業一到四。）規劃模型查 assignments，回答模型寫「資料結構作業五在 11/20 截止。」

**修正前。**

```text
請求：plan, answer | route: tools
資料結構作業五在 11/20 截止。
**查核**：可見資料中找不到「資料結構 作業五」，回答不應據此推定其日期或內容。
```

先給了沒有依據的日期，又在後面說找不到。

**修正後。**

```text
請求：plan | route: insufficient_evidence
可見資料中找不到「資料結構 作業五」，因此不推定它的日期、成績或內容。
資料結構目前可見的作業：作業一：陣列與鏈結串列、作業二：堆疊與佇列、作業三：二元搜尋樹、作業四：雜湊表。
請確認名稱或範圍後再問一次。本輪未呼叫回答模型，也未修改資料。
```

問題提到的項目全部查無時不查詢、不呼叫回答模型；同時問到存在與不存在的項目時，回答替查無項目寫日期或分數會被交回修正，仍寫就攔截。規劃模型沒有查詢就在直接回覆寫課程期限或分數，也會被交回修正，仍寫就攔截。所有查詢都是 0 筆時，由程式說明查了什麼。

**程式證據。** `tests/test_insufficient_evidence.py`（7 項）、`tests/test_evidence_checks.py`。

**限制。** 「查無」只認得「作業N、Lab N」這類編號（沿用 `unmatched_mentions`）；其他說法的查無項目仍交給回答模型與查核代理。

### 9. 漏寫要求的欄位仍回報「一致」

**重現輸入。** 「請把完成資料結構練習更新為已做30、剩90」，模型只提出 `completed_minutes=30`。

**修正前。**

```text
請求：plan | route: updates
P03 之後：completed_minutes=30, remaining_minutes=75
| 預估剩餘分鐘 | 75 |
| 核對 | 保存值與要求一致。 |
```

**修正後（修正版仍漏）。**

```text
請求：plan, review, plan | route: clarification
planner：第 1 次 revise（missing_requested_field）→ 第 2 次 clarification
模型準備寫入的內容與你的訊息不一致，本輪未保存任何變更。你的訊息要求「完成資料結構練習」的預估剩餘分鐘為 90，但模型沒有提出這項變更。 請確認內容後重新送出。
P03 之後：completed_minutes=0, remaining_minutes=75（未變）
```

保存後的回條改為三方比對（使用者要求、模型操作、實際保存）；即使有漏掉的欄位被保存，回條也會寫「要求 預估剩餘分鐘=90：本輪未處理」，不再寫「一致」。

**程式證據。** `test_a_requested_field_the_model_left_out_is_not_reported_as_consistent`、`test_the_second_named_task_cannot_be_dropped`。

### 10. 數值與對象綁錯仍保存

**重現輸入與修正前（三種情況，模型輸出固定）。**

| 訊息 | 模型提出 | 修正前保存 | 回條 |
|---|---|---|---|
| 請把完成資料結構練習改成剩30分鐘 | P03 剩餘 0 | P03 剩餘 0 | 保存值與要求一致 |
| 請更新：整理小組報告資料剩30分鐘，完成資料結構練習剩45分鐘 | P01 剩餘 45、P03 剩餘 30 | P01 45、P03 30 | 保存值與要求一致 |
| 請把複習統計學筆記的截止改成11/10，重要性3 | P06 截止 11/20 23:59、重要性 1 | 11/20、重要性 1 | 保存值與要求一致 |

第一種的原因是任務名稱「完成資料結構練習」裡的「完成」被當成完成指令，所以 0 被放行。第二種是數值核對不分任務。第三種是期限與重要性完全沒有核對。

**修正後（修正版與原本相同）。** 三種都是 `請求：plan, review, plan | route: clarification`，資料不變：

```text
「完成資料結構練習」的預估剩餘分鐘：模型準備寫入 0，你的訊息提到 30。
「整理小組報告資料」的預估剩餘分鐘：模型準備寫入 45，你的訊息提到 30；但這個數值在你的訊息中屬於「完成資料結構練習」。
「複習統計學筆記」的截止時間：模型準備寫入 2026/11/20 23:59，你的訊息提到 11/10。「複習統計學筆記」的重要性：模型準備寫入 1，你的訊息提到 3。
```

修正版改對時採用修正版並保存（`test_feedback_swapped_values_go_back_to_the_planner_and_the_fix_is_saved`）。

**修正。** 新增 `tronclass/write_request.py`：先把訊息中的任務名稱與編號換成佔位符，再解析數值、期限、重要性與狀態，並把每個值綁到它前面最近的任務。名稱裡的「完成」不再算完成指令，只因名稱含「完成」就標記完成會被擋下；使用者沒要求的期限或重要性變更也會被擋下。

**程式證據。** `tests/test_write_binding.py`（10 項）。

**限制。** 規則依字面：一句話提到兩項任務、數值卻寫在兩個名稱之外時，綁到前一個名稱；期限只認得 M/D、M月D日、YYYY-MM-DD 與常見的時間寫法。

### 11. 模型漏填 recall_plan_ref 就重新排程

**重現輸入。** 聊天室第 2 則回答有一份兩小時排程，之後保存了新進度。使用者問「你剛剛排了什麼？」，規劃模型沒填 `recall_plan_ref`，改呼叫 `task_plan`。

**修正前。**

```text
請求：plan | route: tools
**2026-10-31 預計安排**
以下是依已保存待辦產生的計畫。…
| 整理小組報告資料 | 18:00–18:15 | 15 分鐘 | …
```

依目前資料重新排出的新計畫被當成「剛剛排的」，時段與工時都和原排程不同（原本是 18:00–18:45、45 分鐘）。

**修正後。**

```text
請求：plan | route: recall
引用第 2 則回答的原排程，未重新排程、未修改資料。表中工時與進度是當時保存的值，之後可能已更新。
| 整理小組報告資料 | 18:00–18:45 | 45 分鐘 | …
```

程式從問題本身判斷是否在問先前的排程（剛剛、之前、上次、那份、第N份…），不再只靠模型的欄位。有多份排程而問題沒指明時，列出各份請使用者選；問題明確指定（「第一份」、日期、預算）時，以問題為準；同時要求重排時，兩份分開標示，新的一份標為「依目前資料重新計算的新排程（不是先前的安排）」；聊天室沒有排程時不會把新計畫當成舊的。

**程式證據。** `tests/test_dialogue_continuity.py` 新增的回顧題（recall 意圖判讀、漏填 ref、多份排程澄清、依問題選擇、回顧加重排、沒有排程）。

**限制。** 回顧意圖是字面規則；不含這些詞的說法（例如「上面那個表再給我」）仍交給規劃模型決定。
