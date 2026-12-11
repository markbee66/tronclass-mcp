# 缺陷修正前後對照

本文件列出五項已修正缺陷，每項各有重現輸入、修正前輸出、修正後輸出與證據位置。

前三項的「修正前」來自使用者實際操作，原始紀錄在 `docs/known-issues.md`。後兩項是本輪檢查時發現的，沒有使用者實例。這兩項用同一份腳本化模型輸出，分別在修正前的版本與目前版本執行：模型輸出固定，所以兩邊的差異只來自程式。

「修正後」目前只有程式測試，模型都是模擬的。真實模型的結果要等驗證報告（`docs/verification-report-2026-12.md`）執行對應題目、人工判分後才會補上。程式測試只能證明流程正確，不能證明真實模型會做出對的選擇。

| # | 缺陷 | 修正前證據 | 修正後程式證據 | 真實模型題目 |
|---|---|---|---|---|
| 1 | 「作業二」追問成績時擴大成整門課 | known-issues 2026-12-04 | `tests/test_chat_memory.py` | acceptance：`homework-two-followup`、`focus-narrowing` |
| 2 | 進度漏存剩餘工時，回答卻否認有更新能力 | known-issues 2026-12-07 | `tests/test_progress_receipts.py`、`tests/test_mcp_write_contract.py`、`tests/test_action_verification.py` | round2：`value-half-hour`、`value-hour-and-half` |
| 3 | 同名待辦追問時更新到舊任務 | known-issues 2026-12-07 | `tests/test_duplicate_task_scope.py`、`tests/test_action_verification.py` | round2：`clarify-pronoun` |
| 4 | 模型寫錯分鐘數仍照樣保存 | 本輪重現（修正前版本 `ee5d781`） | `tests/test_action_verification.py` | round2：`value-hour-and-half`、`value-half-hour` |
| 5 | 回顧先前排程時重新排程，把新結果當成舊的 | 本輪重現（修正前版本 `f28ba9c`） | `tests/test_dialogue_continuity.py` | round2：`recall-saved-plan`、`recall-first-of-two`、`recall-missing` |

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

**限制。** 模型若沒有填 `recall_plan_ref`，仍會走舊的路徑：從歷史複述或重新排程。真實模型是否穩定使用這個欄位，要看 round2 回顧題的結果。

## 重現方式

缺陷 4、5 的修正前版本，用 `git archive <commit>` 解壓到暫存資料夾，再讓 `PYTHONPATH` 指向該資料夾、執行同一支腳本。腳本使用全新的暫存規劃資料庫，模型輸出寫死在腳本裡，不呼叫真實模型。修正後的行為由上面列出的回歸測試持續檢查。
