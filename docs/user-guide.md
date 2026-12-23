# 完整使用手冊 · Full user guide (Chinese)

> 這份手冊保留所有功能細節、模型設定與維運步驟。第一次認識專案請先看 [README](../README.md)。
>
> Detailed reference for the team. Start with the [README](../README.md). Paths and commands below are relative to the project root.

**Chrome 側邊欄 / Chrome side panel**　[安裝與展示步驟 / Setup & demo](chrome-side-panel.md)

執行 `Start-Panel.bat`，在 `chrome://extensions` 載入 `chrome-extension/`，點選擴充功能即可在原分頁旁使用模擬課程。

Start the local assistant with `Start-Panel.bat`, load `chrome-extension/` as an unpacked extension and click its toolbar icon. The extension uses sample data and cannot read the active tab.

側邊欄的 **Language / 語言** 會自動保存最後選擇；關閉網頁或重新啟動程式後，會沿用所選語言。設定存於執行程式的電腦上，目前使用者的 `%LOCALAPPDATA%\TronClassAssistant\ui-language.json`，不會跨電腦同步。尚未選擇或儲存檔無效時，使用 `TRONCLASS_UI_LANGUAGE` 指定的預設語言（`en`／`zh`），未指定則為英文。保存失敗會顯示提示，當次選擇仍有效。

課業助理的聊天頁與批次測試共用 `answer()`。模型先根據問題及對話歷史選擇資料類別與課程範圍，Python 從 SQLite 讀出相應的學生可見紀錄，再交給同一個模型回答。公告改期、作業欄位未更新、討論區非官方資訊等情境原樣保留。

直接在聊天欄提問即可。資料目錄包含課程、教師、大綱、作業、公告、教材與附件、繳交紀錄、測驗、點名、配分、成績、討論區、學期與停課日。一般說明或需要澄清的問題可直接回覆，使用課程資料的問題會先查詢再回答。

送出訊息或重新送出上一題時，聊天室會自動捲到底部，顯示等待模型回答的狀態；AI 回答完成後也會再捲到底部，方便查看最新回答及輸入下一題。一般設定操作或資料查詢不會觸發這項捲動，仍可自行往上閱讀先前對話。

等待回答時，狀態列顯示目前實際進行的步驟與已耗時，例如「讀取課程與待辦資料」「模型規劃查詢」「核對並保存修改」「執行查詢工具：assignments、grade_overview」「模型撰寫回答」；完成的步驟會留下累計秒數，回答出來後狀態收合為「完成（N 秒）」。某一步失敗時，狀態改為紅色，標明哪一步失敗及原因。規劃與回答之後各有一步「查核代理審查」；查核發現問題時會多一步「依查核意見修正」。由模型回答的查詢通常送出 4 次模型請求（規劃、查核、回答、查核），最多 6 次，所以比過去多等一段時間，複雜問題可能超過 1 分鐘。每則回答下方各自列出耗時與實際的查核結果（例如「回答：已依查核意見修正並通過程式核對」），並可展開該則的「來源與工具紀錄」：先列資料來源與工具呼叫表，本輪保存結果與完整 JSON 預設收合。

### 介面語言

側邊欄最上方的「Language / 語言」可切換 English 與中文，預設為 English，可用環境變數 `TRONCLASS_UI_LANGUAGE=zh` 改為中文。翻譯範圍是介面文字與常見錯誤訊息；課程資料、任務名稱、模型回答，以及聊天中的排程回答（會作為對話歷史再送給模型）維持原本語言。無法完整翻譯的後端訊息會保留完整中文並標示 “message in Chinese”，不顯示半中半英的句子。

### 工作負擔總覽

頁面標題下方顯示剩餘工時、未來 7 天已登錄的可用時間、7 天內截止的工時、高風險任務數與時間缺口，並列出已逾期或截止前時間不足的任務。「待辦與時段」的待辦表也有「風險」欄。判斷方式：對每項未完成任務，把截止時間不晚於它的未完成工作，連同這些工作尚未完成的前置任務加總，與情境時間到該截止時間之間已登錄的可用時段比較，重疊時段只計一次；已逾期的工作仍需完成，會先占用時間。這是容量檢查，不是排程；缺剩餘工時的任務標為「缺剩餘工時」，不計入總量。

「待辦與時段」的「工作負擔分析」可選擇分析截止日（含當天），顯示範圍內剩餘工時、連同前置任務共需的工時、已登錄可用時間與時間缺口，並逐項列出無法如期完成或安排的原因：已逾期、等待中、缺剩餘工時、剩餘工時為零、前置任務受阻（列出是哪一項）、截止前沒有已登錄時段，或截止前時間不足（列出缺幾分鐘），以及最早出現缺口的截止時間。等待中、缺工時、無截止時間及範圍之後才截止的待辦另外列出。聊天中問「這週工作量排得完嗎？」會使用同一個分析工具，由程式直接產生同樣內容的回答，不另外呼叫回答模型。原因措辭與任務排序的「未安排原因」一致；分析不會修改任何資料。

### 聊天室與對話記憶

側邊欄的「新增聊天室」可開始另一串對話，透過「選擇聊天室」切換；每串的訊息、執行紀錄與追問焦點各自獨立。「管理聊天室」可修改名稱、清除對話或刪除整串；清除只重設目前這串的訊息與記憶，保留名稱。刪除需再次確認，不影響其他聊天室。紀錄不會自動到期。

對話會在每次回答完成後自動保存。重新整理、重開網頁或重啟應用程式後，會恢復最後使用的聊天室。修改待辦、時段、模型服務、思考模式或其他設定，以及清除連線／金鑰，都不會刪除聊天紀錄；每輪仍重新讀取最新課程與任務資料。

「作業二 → 我想查成績」會帶入該聊天室已保存的作業候選；「統計學那個」可縮小範圍，明確改問其他作業則更新焦點。候選的識別碼與課程歸屬會經程式檢查；查證需要的公告、配分等資料仍完整查詢。這些狀態與規劃結果在既有模型請求中產生，不另加摘要或分類請求。模型是否正確理解各種追問仍需實際多輪驗證。

詢問「你剛剛排了什麼？」「前面那份計畫再說一次」時，程式會從目前聊天室已保存的回答中找出先前的排程，直接顯示原本的那一份，標頭寫明「引用第 N 則回答的原排程，未重新排程、未修改資料」；表中的工時與進度是當時保存的值。即使中間問過其他問題或之後更新過進度，也不會重新排程。只會引用目前聊天室自己的排程；聊天室裡沒有排程時，回答「此聊天室沒有先前的排程紀錄」。回顧的同一則訊息不能同時修改資料，更新請另外送出；需要對照新資料時，請直接要求重新排序。「沿用焦點」直接使用已保存的狀態，不再要求模型重新抄寫候選；多個有效候選會保留為尚未確認單一對象。更新程式後請重新啟動網站，回到原聊天室重新送出問題，無須清除歷史。

一般回答、排程與保存確認表以任務名稱顯示，完整任務／目標／時段編號留在「來源與工具紀錄」及 JSON 匯出；明確要求完整編號時仍可列出。同名待辦會依剩餘工時、已投入、工作說明及期限區分。若內容仍完全相同，選單以「同名第幾筆」區分；這只是當次清單的顯示順序，不作為永久任務編號。

同名任務或指涉不明時，可在聊天輸入框上方展開「選擇目前任務」，挑選後按「選定任務」，再說「請把這件任務的剩餘工時改為50分鐘」。選定只保存這個聊天室的對象，不會執行先前未成功的更新，也不會修改待辦；選擇會保留到重新整理或重啟後，其他聊天室各自獨立。「取消目前任務」可清除這項選擇。無須抄寫 UUID。

透過聊天修改待辦前，程式會再核對兩件事，不符時整批不保存，改以一般回答請你確認（會保存在聊天室，不是錯誤訊息）：

- 對象：要改的必須是這則訊息提到名稱的待辦（完整名稱，或別的待辦沒有的 3 字以上片段）、你寫出的完整編號，或聊天室已確認的目前任務。說「這件任務」時只會用已確認的目前任務。同名待辦仍需先選定。
- 數值：已投入、預估剩餘與原估分鐘必須能從這則訊息讀出，例如「30分鐘」「兩小時」「一個半小時」「1.5小時」「九十分鐘」；寫在「已做」後面的數字只核對已投入，寫在「剩餘」後面的只核對剩餘工時。訊息沒有提供的數值不會由程式補上，也不接受模型自行推算；說「做完了」時可把剩餘設為 0。

保存成功後，確認表每筆多一列「核對」，逐欄比對要求值與實際保存值；依規則自動變更的欄位（例如更新剩餘工時後狀態改為進行中）也會註明。

紀錄存於執行本應用程式的電腦上的 `app_data/conversations.db`，可透過 `TRONCLASS_CONVERSATIONS_DB_PATH` 指定位置；與唯讀課程資料庫及待辦資料庫分開，且已由 Git 忽略。聊天室依穩定的課程資料庫位置與模擬學生分開，模型設定或資料內容變更不會讓舊聊天室消失。這沿用目前本機原型的使用方式，學號設定不是登入驗證，也不會跨電腦同步。連線金鑰仍由既有 Windows 加密儲存處理，不寫入聊天資料庫。

同一聊天室在其他分頁更新時，舊請求不能覆寫新紀錄或使已刪聊天室復活。若回答已產生但保存失敗，頁面會顯示原因並提供重試保存、下載留存與放棄選項，不會自動重問模型。未保存的回答暫存在該分頁，請在關閉前保存或下載。長期保存仍受模型單次上下文容量限制；超出容量時保留紀錄並顯示服務錯誤，不任意截短歷史。

### MCP 與個人任務規劃

Windows 的 MCP 原生依賴固定使用 `cryptography 50.0.2`。本機驗證發現 `51.0.1` 的 `_rust.pyd` 會被 Windows 應用程式控制原則封鎖，造成 MCP 匯入失敗；`50.0.2` 已通過相同原則下的載入檢查。若先前已安裝 `51.0.1`，關閉舊啟動視窗後重新執行 `Start-App.bat`，啟動器會依更新的 `requirements.txt` 安裝相容版本。

網站透過官方 MCP Python SDK 連接本機 stdio MCP Server，實際取得工具清單，再呼叫課程、個人待辦、可用時段與任務排序工具。每個網頁工作階段首次使用時啟動 MCP，後續問答、表單操作與頁面重跑會重用同一條連線；工作階段釋放或程式結束時關閉。學生、情境時間或資料庫位置改變時會重新連線，不同網頁工作階段各自獨立。MCP 與網站執行於同一台電腦；ZeroTier 用於連接學校虛擬機上的 Ollama 模型 API。本機 MCP 的資料查詢與排序可在模型尚未連線時使用。

工具名稱與完整描述仍送給模型，查詢參數統一由查詢計畫的 JSON Schema 定義，避免重複傳送每個工具的完整輸入規格。實際查詢與修改仍經過 MCP 協定和伺服器參數驗證，每次重新讀取資料，不快取任務或排序結果。首次開啟或重新整理新網頁仍有 MCP 啟動成本；模型的設定、完整對話歷史、課程資料及輸出上限不因這項調整而改變。Python 呼叫端重用同一個 `create_backend(settings)` 實例時，也會重用它所擁有的本機 MCP 連線。

在「待辦與時段」分頁新增任務、更新完成狀態，以及新增或移除可用時段。任務可以指定來源、截止時間、預估分鐘、重要性及前置任務。分頁最上方是「任務排序」：選日期與本次可用分鐘後按「產生任務排序」，會透過 MCP 產生具體時段與排序理由，並與聊天中的排程回答使用同一套欄位，分開列出「預計安排」「未安排的任務」與「目前已保存的實際進度」。之後若修改待辦、時段、日期或可用分鐘，舊排序不再顯示，改為提示已過期、需重新產生。課業問答也可詢問「我今天只有兩小時，應該先做什麼？」。聊天使用同一個模型選擇 MCP 查詢工具。單純查排程時，直接依工具結果呈現時段、排序理由、未安排原因與已保存進度，不另呼叫模型改寫；包含其他查詢或同輪更新時，仍由模型綜合說明。

初始資料來自 `sample_data/planner.example.json`，模擬日期為 **2026-10-31**，對應預設情境時間。該日可用時段為 18:00–20:00，兩小時預算會安排小組資料整理 P01 共 45 分鐘，以及資料結構練習 P03 共 75 分鐘。等待中、已完成及前置任務未滿足的項目會分別處理，重疊時段會合併計算，跨休息時間的任務會分段列出。

排序依截止時間、前置鏈的急迫性、關聯學習目標與重要性安排。急迫工作的前置任務會承接後續工作的期限。長任務可先排一部分，列出照計畫執行後仍需的工時；部分工作不會解鎖後續任務，也不會更新實際進度。當天截止卻只排入部分工作時會提示風險。

排程的「風險」欄合併兩種檢查：預計結束是否晚於截止，以及截止前已登錄的時間是否足夠（與「工作負擔分析」同一規則，連同較早截止與前置任務的工作一起計算，不足時列出缺幾分鐘）。未安排的任務也有「風險」欄，有風險的項目另列在「風險提醒」。表格下方的「欄位說明」標明哪些欄位是本次排程的預測、哪些是已保存資料、哪些是分析結果。聊天回答與「任務排序」顯示同樣的表格、風險提醒、欄位說明與依據，只是排版不同。

排序理由限定於本次可執行的任務；等待中的任務可能截止更早。`pending` 表示登記為待辦、尚未標記完成，不能證明從未開始。回顧不會重新排程或寫入進度，但仍有為準備上下文而讀取課程與待辦的工具呼叫。

排程回答分開列出預計投入與已保存的實際進度。這一輪沒有更新，不代表之前沒有投入；已記錄投入為零，也不能單憑此欄位判定從未開始或沒有完成。對當天未排入、之後才截止的任務，另核對本次日期之後至截止前已登錄的可用分鐘，重疊時段只計一次，從截止時間才開始的時段不計入。這只是容量上限，尚未替其他任務分配共用時段或驗證前置工作，因此不保證隔天一定能準時完成。

待辦查詢的 `remaining_minutes` 是已保存的目前剩餘工時估計，`completed_minutes` 是已保存的實際投入。只有排程項目的 `remaining_after_plan` 才是假設執行後的預測；排程結果最外層的 `remaining_minutes` 是未分配預算。MCP 工具回傳 `field_semantics` 標明這些欄位的範圍，避免將已保存估計誤認為尚未保存的預測。

「編輯待辦、進度與狀態」可修改名稱、原估與剩餘工時、已投入分鐘、剩餘工作說明、期限、重要性、前置工作及關聯目標，同一處下方也能另外儲存任務狀態。「已確認剩餘工時」「保留截止時間」與新增待辦的「設定截止時間」未勾選時，相應的輸入欄位會隱藏。剩餘工時由學生另行估計，不用原估減已做來冒充實際進度；排定工作不代表做完，剩餘估計為零也不會自行標記完成。

「學習目標」可新增、修改或停用目標，設定優先程度與關聯課程。相同期限下，相關目標的優先程度會影響排序；更急迫的截止時間仍優先。不限定課程的目標需在任務上選擇關聯，才能影響該任務。

### 知識與技能自評

更新程式後請重新啟動應用程式，讓本機MCP載入新增工具。

在學習安排頁的「知識與技能自評」新增主題，例如「假設檢定」知識或「Python 除錯」技能，選擇關聯課程、目前自評、目標程度及說明。程度採學生自評：尚未評估、0 尚未接觸、1 初步接觸、2 練習中、3 可獨立運用、4 可解釋與應用；目標可選1至4級。沒有資料或尚未評估不代表不會，這些數字也不是測驗成績或客觀能力診斷。

儲存後可選取既有項目修改或停用，「自評變化紀錄」保留每次實際變更的程度、目標、說明與UTC時間。相同內容重送不產生重複歷史；更名及停用也保留原歷史。資料依目前學生隔離。

新增或編輯待辦時，用「關聯知識與技能」選取相關自評項目。排程先比較期限及前置鏈急迫性、學習目標優先程度與任務重要性，這些條件相同才優先安排較大的「目標級別減自評級別」差距。僅明確關聯且啟用的自評生效；未評估項目不當作0級。系統不會自動增加練習任務或工時，也不會因排定時間、完成待辦或成績變化，自動提高自評。

聊天可使用名稱操作，例如：

```text
請記錄統計學的假設檢定，知識自評1級、目標3級，說明是尚需練習選擇檢定方法。
請新增知識自評：統計學的假設檢定，目前程度「練習中」，目標程度「可獨立運用」，備註「還需要練習選擇檢定方法」。
請新增自評：title=假設檢定；kind=knowledge；course_id=C02；level=2；target_level=3；note=還需要練習選擇檢定方法。
統計學目前有哪些知識與技能自評？
請更新統計學的假設檢定知識自評為2級，目標維持3級，其他內容不變。
請更新現有的知識自評「資料庫正規化」，不要新增項目：目前自評設為3，目標程度設為4，備註改為「更新測試」。
請把複習統計學筆記關聯到假設檢定。
```

程度可用介面名稱、中文數字級別或`level=2`／`target_level=3`提供，不必使用內部欄位名稱。同一主題及課程的類別可沿用先前使用者明確說過的知識／技能類別；程度數值仍須由本則訊息提供，不能沿用先前要求當成這次的新自評。缺少明確程度、同名項目無法確定課程、只有引文或假設時先澄清，不推測保存值。更新既有項目的未修改欄位保留原值；聊天更名請改用表單。`learning_profile`查詢與`save_learning_profile`保存走實際MCP工具；排程使用已保存資料，沒有增加模型請求階段。

「更新既有自評、不要新增項目」會更新同一筆紀錄並追加歷史。模型必須從目前資料選出已存在的自評識別碼，不會把更新改成新增替代項目；找不到唯一對象時先確認。聊天批次操作省略可選的課程與啟用欄位時，保存層保留該筆原值；明確提供null或false仍依原有欄位規則檢查。

新功能的真實模型題組是`evaluation/cases.learning-profile.json`，含6題，最後兩題會保存自評，應依順序在新的獨立規劃資料庫測試。程式測試不代表真實模型理解已驗收；不要拿自己的規劃資料庫重置來符合題組。

在「將課程作業加入待辦」展開作業與官方公告，核對最新期限及繳交方式、填入個人工時，再明確登錄。系統保留課程／作業ID與來源依據，重複匯入同一作業不建立第二份。此功能不會自動同步真實TronClass。

也可在對話中明確要求更新，例如：

```text
請把「完成資料結構練習」更新為已做30分鐘、剩餘45分鐘，再安排今晚60分鐘。
請新增一項學習目標：統計學期末及格，優先程度高，關聯統計學。
請新增明天18:00到19:00的可用時段。
複習統計學筆記做了20分鐘，還剩10分鐘。
整理小組報告資料做完了。
```

最後兩句是直接回報自己的待辦，不必加「請」或「幫我」。「做完了嗎」或「組員說做完了」不會更動資料。

對話更新會先取得目前個人資料，驗證學生範圍、欄位與資料版本後一次保存，再使用新資料安排。任務不明確或缺少必要資訊時應先詢問；疑問、假設、否定或只有引用文字的內容不會直接寫入。成功保存但後續模型回答失敗時會明確提示；重送同一題不重複新增。保存結果及完整工具回傳可在「來源與工具紀錄」及JSON匯出核對。

單純新增或更新成功時，確認表由實際保存結果產生，不再交給第二個模型重述。可在同一句要求更新進度與修改時段；模型提出的操作清單會完整驗證後一次保存，任何操作失敗都不部分保存。缺少工具必填參數時會明確回報未保存，不由程式從句子抽值補寫。工作說明不要求加引號；若有兩件同名任務，可先使用聊天室的「選擇目前任務」選定對象。

新增或編輯成功後，聊天室會保存工具實際回傳的任務ID作為焦點。遇到同名待辦時，更新目標須符合使用者已選定或先前已確認的任務；使用者主動提供完整任務ID也可指定另一筆。模型自行改選另一筆同名任務會被擋下，整批不保存，並用名稱與進度列出候選，提示先在聊天室選定。既有資料不會自動合併、刪除，也不會偷偷把模型的操作改到另一筆。

個人資料儲存在本機 `app_data/planner.db`，已加入 Git 忽略規則，與唯讀的範例課程資料庫分開儲存。初始模擬資料只建立一次，重新開啟網站會保留後續修改。CLI 可用 `TRONCLASS_PLANNER_DB_PATH` 指定其他儲存位置。MCP 程序的學生身分與資料位置由 Host 設定，模型取得的工具不接受任意 SQL、檔案路徑或其他學生的識別碼。新增和修改待辦的工具由網站表單使用。

「待辦與時段」最下方的「操作紀錄」列出聊天與表單的每次寫入，以及寫入檢查拒絕、沒有執行的聊天操作：時間（UTC）、來源（聊天／表單）、工具、對象、變更的欄位名稱、允許或拒絕、成功／失敗／未執行，以及錯誤原因。可依結果篩選。紀錄只保存欄位名稱，不保存工作說明等內容，也不保存連線位址、金鑰或本機路徑；成功的寫入與它的紀錄在同一次交易中保存。每位學生只看得到自己的紀錄、待辦與聊天室。

送給模型的資料區塊（待辦、課程資料、查詢結果等）會把 `<`、`>`、`&` 改寫成 `&lt;`、`&gt;`、`&amp;`，公告、討論區或任務名稱中的文字無法結束區塊或冒充指令；讀取問題仍不會寫入，寫入也不能改到訊息沒有提到的任務。

模型設定、課程資料或個人待辦與時段改變時，聊天室歷史會保留。回答與排序結果的 MCP 執行紀錄包含協定版本、探索到的工具及實際執行名稱。
JSON另存完整工具回傳、各模型階段的往返時間及本輪成功保存結果。

針對兩小時模擬情境的測試題位於 `evaluation/planning.example.json`。可使用 `python -m evaluation.run --cases evaluation/planning.example.json --dry-run` 驗證資料及本機 MCP，或在模型連線設定完成後以 `--repeat 1` 進行實際問答。修改個人資料後，需一併核對預期答案。

模型輸入量及追問範圍的歷史問題與驗證狀態，記錄於 [已知問題與驗證紀錄](known-issues.md)。本次加入持久化與結構化追問焦點，尚不能以程式測試代替真實模型的理解效果驗證；輸入量問題也尚未完成量測。

## 本次交付與 Ollama 接手

已完成 Streamlit 聊天／資料查詢、SQLite 唯讀資料層、可替換的模型 adapter、批次測試入口，以及程式整合測試。2026-10-30 已在學校虛擬機驗證 Ollama 模型 API 的 GPU 推論、HTTPS 連線與金鑰保護；這不代表完整課業問答正確率已驗證。目前 Cloudflare Claude 的實測則因帳戶餘額不足回傳 HTTP 402，不代表已完成模型回答驗證。

Ollama 負責人可先指定已安裝模型，再啟動同一個介面。遠端共用模型請依下方介面步驟輸入網址與金鑰；CLI／批次評估仍可使用 `OLLAMA_BASE_URL` 與 `OLLAMA_API_KEY`。以下為本機啟動範例：

```powershell
$env:LLM_PROVIDER = "ollama"
$env:OLLAMA_BASE_URL = "http://localhost:11434/v1"
$env:OLLAMA_MODEL = "填入 ollama list 顯示的完整名稱"
.venv\Scripts\python.exe -m streamlit run app.py
```

模型HTTP串接集中在`tronclass/llm.py`，問答流程在`tronclass/assistant.py`，基本回答指示在`prompts/system1.txt`。前端透過`tronclass/factory.py`呼叫共用契約。正式AI題組已整理為`evaluation/cases.acceptance.json`共20題，第二輪新增`evaluation/cases.round2.json`共14題；人工判分與Verification Log見`docs/learning-verification.md`，本輪驗證報告與缺陷前後對照見`docs/verification-report-2026-12.md`、`docs/defect-comparisons.md`。真實模型重複測試與正確率尚待執行。原有3題示例仍保留。

## 共用學校虛擬機的 Ollama API

組員在自己的電腦執行本專案，SQLite、Streamlit 與 Python 流程仍在組員電腦；模型推論經 **ZeroTier 私人網路 → portproxy → API 閘道 → Ollama** 交給學校虛擬機的 GPU。虛擬機負責人維持 ZeroTier、閘道與 Ollama 運作；組員需安裝 ZeroTier，不用安裝 Ollama、下載模型或登入 Cloudflare。

### 組員設定

#### 從 Streamlit 介面連線（建議）

1. 從 [ZeroTier 官方網站](https://www.zerotier.com/download/)安裝 ZeroTier One。若原本使用 WireGuard，先中斷舊通道，再改用新的 ZeroTier API 位址。
2. 加入負責人私下提供的 Network ID，等待負責人在 ZeroTier Central 授權自己的裝置。網路必須是 **Private**，每台裝置分別授權；Network ID 不是 API key，也不是管理 API token。一般組員不需自己建立網路。
3. 確認裝置網路狀態為 `OK`，且取得 `10.152.227.0/24` 內的個人位址。保持允許 Managed Addresses；不要啟用 Default Route、Global Routes 或 DNS 接管。`10.152.227.98` 是 VM 目前的 Managed IP，每台裝置位址不可重複。
4. 在自己的專案資料夾**雙擊 `Start-App.bat`**。第一次會自動建立 `.venv` 並安裝套件，需要網路與 Python 3.11 以上；找不到 Python 時依啟動視窗提示安裝。介面只在自己的電腦提供，優先開啟 `http://localhost:8501`，連接埠被占用時會改用後續連接埠，以啟動視窗自動開啟的網址為準。使用時保持啟動視窗開啟。啟動器不讀取或設定金鑰；XAMPP 不負責啟動它。
5. 頁面預設「模型服務」**Ollama**、「Ollama 連線方式」**遠端 Ollama API**，底層仍為 `provider=ollama`。Streamlit 預設不受 `LLM_PROVIDER` 或 `[app] provider` 影響；這些設定仍供 CLI／批次評估使用。
6. 在 **API base URL** 填入 `http://10.152.227.98:8080/v1`，必須包含 `/v1`。此開發者指定的固定 ZeroTier VPN 位址可使用 HTTP 加金鑰；其他含金鑰的遠端連線仍須使用 HTTPS，localhost／loopback 可用 HTTP。網址不可包含帳密、金鑰、query string 或 fragment。
7. 在遮蔽的 **API key** 欄位填入負責人私下提供的金鑰（公開示例：`fake-team-key-do-not-use`）。網址與金鑰變更後會自動記住，Windows 會使用目前帳戶加密保存，重新開啟頁面或程式時自動帶入。介面仍以 session 的輸入值建立 client，不讀取或修改 `OLLAMA_API_KEY`。
8. **模型名稱** 唯讀顯示 `tronclass-system1:latest`，沒有遠端模型輸入框或選擇器。透過 `Start-App.bat` 啟動或重新開啟網頁時，若已保存 API base URL 與 API key，程式會自動查詢一次 `/models` 並確認該模型存在；缺少就報錯，不會 fallback。首次填寫或修改設定後，請按 **檢查連線**。一般畫面 rerun 不重複查模型清單，失敗也不自動重試。成功後再送出課程問題驗證推論；模型清單成功不代表已驗證問答。
9. 請求仍由 Python 後端發送，保持 `stream=false`。更改網址、金鑰或連線方式會清除連線確認、模型清單與原對話，須重新檢查。按 **清除連線／金鑰** 會同時刪除已保存的連線設定。下次開啟會帶入記住的值並自動檢查一次；檢查失敗時，修正網路或服務後可按 **檢查連線** 重試。本機 Ollama 的模型輸入／選擇器及 **Cloudflare → Claude** 功能保留。

Windows 的保存位置是 `%LOCALAPPDATA%\TronClassAssistant\remote-connection.dpapi`，網址與金鑰一起透過 DPAPI 加密，檔案位於專案外。同一 Windows 帳戶下執行的程式仍可能解密取用。保存或還原失敗會顯示提示，當次手動連線與資料查詢仍可使用。此自動記憶功能使用 Windows 帳戶加密，其他作業系統保留手動輸入方式。

遠端模型的唯一執行設定來源是 `tronclass/config.py` 的 `REMOTE_OLLAMA_MODEL`，不受環境變數或舊 session 模型欄位覆寫。一般組員只需設定網址與金鑰；開發者變更常數後重新啟動 Streamlit。CLI／本機 Ollama 仍可使用 `OLLAMA_MODEL`，API 閘道不新增模型限制。

HTTP 例外的唯一設定來源是同檔的 `ZEROTIER_GATEWAY_URL`，不可由環境變數或 UI 覆寫。只有 scheme、host、port 全部相同才符合例外；其他私有 IP、主機、不同 port 仍不接受 HTTP 加金鑰，既有 `/v1` 與 URL 安全檢查保留。對此固定入口，程式會明確略過所有系統／環境變數代理，依作業系統路由走 ZeroTier；其他網址維持原本的代理行為。

逾時或無法連線時，先確認 ZeroTier 已連線、裝置已授權且位址正確，再檢查閘道。401 請確認 API key，404 請確認模型與 `/v1`，429 請依 `Retry-After` 等待，頻率限制由伺服器控制。程式不跟隨重新導向，也不透過重新導向轉送金鑰。

#### CLI／環境變數方式（保留相容性）

先取得包含 ZeroTier 安全修正的專案版本、連上私人網路，再在專案根目錄的同一個 PowerShell 設定：

```powershell
$env:LLM_PROVIDER = "ollama"
$env:OLLAMA_BASE_URL = "http://10.152.227.98:8080/v1"
$env:OLLAMA_MODEL = "tronclass-system1:latest"
$apiCredential = Get-Credential -UserName "api" -Message "請在密碼欄貼上組員 API key"
$env:OLLAMA_API_KEY = $apiCredential.GetNetworkCredential().Password
```

後續批次命令請參考下方「批次 AI 測試」。CLI 會為模型清單與問答加入 Bearer header；憑證不進入 `Settings`、模型 metadata 或匯出紀錄。Streamlit 使用密碼欄與 Windows 加密本機記憶，將值還原到目前 session，不會讀取 CLI 的金鑰。本機無驗證的 Ollama 不需要金鑰。

ZeroTier 提供私人網路，模型仍在 VM 上執行；下方 **Cloudflare → Claude** 是獨立的雲端模型服務，憑證與計費都不同。

### 虛擬機負責人的啟動、停用與換金鑰

閘道只做金鑰驗證、路徑保護與每分鐘頻率限制，不限制已安裝模型、輸出 token、上下文、訊息長度或工具參數。OpenAI 相容的 `tools`、`tool_calls`、工具訊息與生成參數原樣轉送；MCP 工具仍由組員 client 執行，API 不提供 VM 的 shell 或檔案操作。

VM 需要 PowerShell 7、Python 3.11 以上與 ZeroTier One。Ollama 維持 loopback 11434，閘道維持 `127.0.0.1:11435`，TCP 8080 由 portproxy 接收 VPN 流量。不要讓 Ollama／閘道監聽 `0.0.0.0`、公開 IP 或 VPN IP，也不要對公網開放 TCP 8080、11434、11435。

#### ZeroTier 私人網路與 VM 位址

1. 在 [ZeroTier Central](https://central.zerotier.com/)建立私人網路，只授權已核對的 VM 與組員裝置。Network ID 私下交付，不把真實 Network ID、管理 API token 或裝置身分檔放進 repo。
2. 使用私人網路既有的 IPv4 Assignment 與預設 Managed Route，不需新增付費 Custom Routes。本次 VM 的 Managed IP 為 `10.152.227.98/24`，組員使用同一網路自動配發的個人位址。保留此網路與 VM 的裝置身分；若日後 VM 位址改變，須由開發者同步修改 `ZEROTIER_GATEWAY_URL`、portproxy 與防火牆，不能靠 UI 增加 HTTP 例外。
3. VM 安裝 ZeroTier One，以管理員權限執行官方 CLI 加入私人網路，再在 Central 授權 VM。服務狀態應為 `ONLINE` 或可用的 `TUNNELED`，網路狀態必須是 `OK`；只看到加入請求成功不代表已授權或可傳資料。Windows 遠端桌面安裝可使用 [官方 MSI 指令方式](https://docs.zerotier.com/faq/win-installrdp/)。
4. 遷移時停止舊的 WireGuard 通道並取消其自動啟動，移除本服務舊 VPN 位址的 portproxy，再將入口綁定至 ZeroTier Managed IP。組員也須中斷舊 WireGuard 通道，改用新的 API base URL。舊設定與私鑰保存在 repo 外供必要時復原，不要重新發送或提交。
5. 只接受 Managed Addresses，關閉 `allowDefault`、`allowGlobal`、`allowDNS`。ZeroTier 身分檔、`identity.secret`、`authtoken.secret` 與所有本機狀態都保留在 repo 外，不可貼到公開 README、issue、PR、截圖或聊天。

ZeroTier 優先建立加密 P2P 連線，也可能透過 relay；實際是否可用須從兩台裝置驗證，不能把「已安裝」或 `ONLINE` 視為端到端成功。限制較嚴的網路可能使用較慢的 [TCP fallback relay](https://docs.zerotier.com/relay/)。服務仍須符合學校網路政策，不要關閉防火牆或安全軟體來強行連線。

#### portproxy 與 Windows 防火牆

先確認 `10.152.227.98` 只在 ZeroTier 介面上、Ollama／閘道只監聽 loopback。以管理員 PowerShell 檢查既有轉送；正確的規則可沿用，沒有規則時才新增：

```powershell
netsh interface portproxy show v4tov4
netsh interface portproxy add v4tov4 listenaddress=10.152.227.98 listenport=8080 connectaddress=127.0.0.1 connectport=11435 protocol=tcp
```

API 的防火牆規則須同時限制 VPN 位址、VPN 網段與 ZeroTier 介面。以下供尚未建立規則時使用；已有同名規則先檢查並更新，勿重複新增：

```powershell
$ztInterface = [WildcardPattern]::Escape((Get-NetIPAddress -AddressFamily IPv4 -IPAddress 10.152.227.98).InterfaceAlias)
New-NetFirewallRule -Name "TronClass-API-VPN-8080" -DisplayName "TronClass API from ZeroTier" -Direction Inbound -Action Allow -Protocol TCP -LocalAddress 10.152.227.98 -LocalPort 8080 -RemoteAddress 10.152.227.0/24 -InterfaceAlias $ztInterface -Profile Any
```

保留 ZeroTier 正常運作需要的傳輸規則；不再以開放 WireGuard UDP 51820 為前提，完成遷移後移除本服務舊的 51820 允許規則。不要更動無關的 SSH、遠端桌面、SMB、學校政策或 Codex 沙箱規則。啟動腳本本身不會修改 VPN、portproxy 或防火牆。公開 IP 若需出現在管理說明，一律使用 `<伺服器公開 IP>` 佔位字。

#### 啟動、驗證、停用與換金鑰

在專案根目錄執行：

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-gateway.txt
.\tools\Start-SharedOllamaApi.ps1 -RequestsPerMinute 30
```

啟動腳本檢查 Ollama 與閘道只監聽 loopback、帶金鑰的模型清單成功、匿名請求回 401；只啟動及檢查閘道，不建立外部入口或 `endpoint.txt`。失敗會停止此次建立的程序。舊參數 `-LocalOnly`、`-CloudflaredPath` 保留接受但沒有作用；Cloudflare → Claude 模型服務保留。

- API 私有狀態目錄是 `$env:LOCALAPPDATA\TronClassOllamaAPI`，ACL 只授權目前 Windows 使用者與 SYSTEM。在其中的 `api-key.txt` 取得組員金鑰，私下交付；管理員或同使用者權限的程式仍可能取得本機秘密。
- 從已加入且獲授權的外部電腦執行 `Test-NetConnection 10.152.227.98 -Port 8080`，應為 True。VPN 內匿名 `/v1/models` 應回 401，正確金鑰才回清單；最後再以介面的一題問題驗證模型推論。
- 預設共用 **30 次／滑動 60 秒**，清單與問答都計入，超量回 429 與 `Retry-After`。沒有每小時配額或同時執行數限制。
- 使用者逾時或關閉連線時，閘道會中斷該題的模型工作，避免後面的題目一直等待。2026-12-23 前啟動的閘道沒有這個功能，須更新程式後停止再啟動。
- 調整頻率須先停止再用 `-RequestsPerMinute` 啟動，不帶 `-RotateKey` 保留金鑰；重啟會重置記憶體計數，client 不能提高限制。
- 停止 API：`.\tools\Stop-SharedOllamaApi.ps1`，本機 Ollama 與 ZeroTier 保留。腳本只停止記錄且啟動時間匹配的程序，不設定 API 開機自動啟動。
- API key 外洩：先停止，再以 `Start-SharedOllamaApi.ps1 -RotateKey -RequestsPerMinute 30` 啟動，私下發送新金鑰。裝置遺失或 ZeroTier 身分外洩，另在 Central 撤銷該成員；只換 API key 不會撤銷 VPN 裝置。
- 僅提供帶金鑰的 `GET /v1/models`、`POST /v1/chat/completions`。管理 API、docs、其他路徑、query 憑證與帶 Origin 的跨站請求仍拒絕；不跟隨上游 redirect、不把組員金鑰轉給 Ollama、不回傳上游錯誤細節。
- 問答下載與批次 JSONL／CSV 僅記 `connection=remote_zerotier`，不記錄真實 `base_url`；DB／prompt 路徑只輸出檔名。這不會清除舊匯出，也不會遮蔽使用者自己輸入的問題／答案。

| 症狀 | 處理方式 |
|---|---|
| `ACCESS_DENIED` | 負責人在 Central 核對並授權該裝置，保持私人網路，不改成公開網路 |
| `OFFLINE`／無法連線 | 檢查 ZeroTier 服務、網路連通與學校政策；本機固定 VPN 入口會自動略過系統代理 |
| ZeroTier 已加入但 TCP 8080 不通 | 確認 VM Managed IP、網路預設路由、舊 WireGuard 已中斷、portproxy、ZeroTier 介面限制與閘道狀態；`ONLINE` 不代表另一台裝置一定可達 |
| HTTP 401 | 已到達閘道，確認 API key；換金鑰後重新取得，不要貼金鑰到錯誤回報 |
| HTTP 429 | 依 `Retry-After` 等待；清單也計次，頻率由負責人控制，不自動重試 |
| HTTP 404 | 確認 `/v1`、固定模型存在、路徑屬於允許的 API |
| HTTP 502 | 檢查 loopback Ollama／閘道，不開放原生 API 或管理路徑 |
| 逾時或模型繁忙 | 先確認 ZeroTier 已連線與裝置已授權，再檢查 relay 延遲、GPU、Ollama、context 與 client timeout；不自動補送模型請求 |
| 其他 HTTPS／本機入口連線錯誤 | 沿用系統代理、DNS、憑證或防火牆原因提示；回報只附安全錯誤類型，勿附憑證、代理位址或私有設定 |

## Cloudflare Workers AI（免費額度）

不加值的 Cloudflare Workers Free 帳戶可在左側「模型服務」選 **Cloudflare Workers AI（免費額度）**，填入與 Claude 相同的 **Cloudflare Account ID**、**Cloudflare API Token**。兩個 Cloudflare 選項共用本機加密記住的帳戶與 token，重新開啟網頁後自動帶入；不需要填網址或重新申請金鑰。按 **檢查憑證** 後再送出問題；恢復已保存欄位不會自動發送 API 請求，憑證檢查只確認 token active，模型權限與剩餘免費額度仍以實際問答為準。

預設選 `@cf/qwen/qwen3.8-27b`，作為長上下文與推理問答的首選候選；亦可選 `@cf/zai-org/glm-4.7-flash`。這是依模型規格選擇，尚未以本專案題庫證明哪個模型的實際正確率最高。[Qwen 模型規格](https://developers.cloudflare.com/workers-ai/models/qwen3.8-27b/)、[GLM 模型規格](https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/)

Workers Free 每天有 **10,000 Neurons**，於台灣時間 **08:00** 重置。用完免費額度後請求會停止；若帳戶改用 Workers Paid，超額可能計費。Neurons 是模型運算用量，不等同於問題數，長上下文、推理與多次模型請求都會消耗額度。[官方額度與費率](https://developers.cloudflare.com/workers-ai/platform/pricing/)

此入口直接使用 `/accounts/{account_id}/ai/run/{model}`，不附 AI Gateway 設定，不經 Claude Unified Billing，亦不會在錯誤或額度用盡時自動換成付費模型。模型清單僅包含本次查核可在 Free 方案使用的候選；供應商日後可能調整資格。問答維持 `stream=false` 與原有資料／工具流程；未勾選自訂輸出上限時省略輸出 token 上限，由模型決定。思考文字不顯示或匯出。

Qwen3.8 的「思考模式」可手動選模型預設、關閉、low、medium、xhigh。關閉會送出 `chat_template_kwargs.enable_thinking=false` 並省略 `reasoning_effort`。模型預設不送努力值，沿用模型的 xhigh。降低努力值可能影響回答品質，也不保證整題更快。GLM-4.7-Flash 沒有這三檔努力值，但可選模型預設、開啟思考或關閉思考：透過 `chat_template_kwargs.enable_thinking` 真正切換推理，不傳 Qwen 的 `reasoning_effort`。預設不送開關，保留模型原有設定；關閉可能影響複雜問題的回答品質。[Qwen 參數](https://developers.cloudflare.com/workers-ai/models/qwen3.8-27b/)、[Cloudflare GLM 完整規格](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/glm-4.7-flash.json)

Workers AI 的本機單次請求等待上限預設 **600 秒**，可在網頁的「單次請求等待上限（秒）」調整；環境變數 `LLM_TIMEOUT_SECONDS` 可覆寫初始值。這只是避免在舊的 180 秒時過早中止，不會使模型變快，也不能延長 Cloudflare 自己的限制。一次問答可能有查詢規劃與回答兩次模型請求，此設定不是整題總時間。憑證檢查仍固定等待 10 秒。

請求附上 `options.rejectIfBusy=true`，容量不足時直接回報，不進入容量佇列，也不自動重試。HTTP 429 中的 Cloudflare `3040` 會顯示服務容量已滿，`3036` 則顯示每日免費額度已用完；本機逾時會顯示當次等待設定，HTTP 408 另標示為 Cloudflare 服務端逾時。三分鐘中止本身無法證明是模型推理、排隊或網路造成。[拒絕忙碌請求](https://developers.cloudflare.com/workers-ai/features/reject-if-busy/)、[錯誤碼](https://developers.cloudflare.com/workers-ai/platform/errors/)

CLI／批次評估可設定 `LLM_PROVIDER=cloudflare_workers`；預設無需另外填模型。可選的 `CLOUDFLARE_WORKERS_MODEL` 與 Claude 的 `CLOUDFLARE_MODEL` 分開，兩者共用 `CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`。CLI 沿用上述本機設定或環境變數；程式不自動讀取 `.env`。

## Cloudflare → Claude（付費）

介面左側可切換 **Cloudflare → Claude** 與 **Ollama**（本機或遠端），共用相同的資料選擇與問答流程。Cloudflare 使用帳戶 REST API 的 Anthropic Messages 格式，預設模型為 `anthropic/claude-haiku-4.5`。底層 adapter 會把共用 messages 中的 system 訊息移到 Anthropic 的 `system` 欄位，其餘對話順序保持一致。

在網頁左側填入 **Cloudflare Account ID** 與 **Cloudflare API Token**，不需要填網址。每次編輯會使用目前 Windows 使用者的 DPAPI 加密保存，下次開啟任一 Cloudflare 模式時自動帶入；已有網頁中填入的欄位也會在更新後自動保存。Cloudflare 與 Ollama 的已記住設定分開保存；金鑰不以明文寫入檔案，不進入對話或匯出紀錄。

按 **清除 Cloudflare 帳戶／Token** 會清空目前欄位並刪除 Cloudflare 的加密記錄，不影響 Ollama。已開啟的其他網頁保留各自的欄位；清除後的新網頁不再帶入已刪設定。保存或讀取失敗時會顯示提示，目前輸入與資料查詢仍可使用。

已記住的網頁輸入優先於本機設定。沒有已記住的 Account ID 時，會帶入下列本機設定的帳戶 ID；Token 留空時則沿用下列本機設定或環境變數。清除加密記錄不會修改這些本機設定。貼入或恢復 token 後按 **檢查憑證**；程式不會因為恢復 Cloudflare 欄位而自動呼叫 API。

也可將 `.streamlit/secrets.example.toml` 複製為 `.streamlit/secrets.toml`，只在本機填入帳戶 ID 與 token。該檔已被 Git 忽略；金鑰不放在 `Settings`、模型 metadata 或匯出紀錄中。環境變數可覆寫同名檔案設定，程式不會自動讀取上層 `.env`。CLI 沿用本機設定與環境變數。

```toml
[app]
provider = "cloudflare"

[cloudflare]
CLOUDFLARE_ACCOUNT_ID = "填入帳戶 ID"
CLOUDFLARE_API_TOKEN = "只在本機填入 token"
CLOUDFLARE_MODEL = "anthropic/claude-haiku-4.5"
```

端點由帳戶 ID 組成 `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/messages`；未指定 `CLOUDFLARE_GATEWAY_ID` 時使用帳戶的 default Gateway。這條路徑使用 Cloudflare token，第三方模型透過 Unified Billing 計費，需 Workers AI Read 權限與可用 credits。[Cloudflare 官方 REST API 說明](https://developers.cloudflare.com/ai-gateway/usage/rest-api/)

服務網址由 Account ID 自動產生，介面不提供網址輸入。網頁輸入另外以 DPAPI 加密保存，不會改寫 secrets.toml 或環境變數；CLI 仍從原本的本機設定與環境讀取。

「檢查憑證」只確認 token 是否 active，不代表模型權限、計費或額度已通過。實際問答收到 HTTP 402 時，請先確認 Unified Billing 與 credits；401／403 則需檢查權限或帳戶範圍。錯誤不會被偽裝為模型回答。

Cloudflare 模式每次送出 `cf-aig-skip-cache: true`，避免批次重複測試拿到 Gateway 快取回答。Claude 不支援 seed，因此實際結果與 CSV 的 seed 記為空值，JSON metadata 另記 `seed_applied=false`；Settings 中的 seed 僅供切回 Ollama 使用。[快取設定](https://developers.cloudflare.com/ai-gateway/features/caching/)

## 啟動

需要 Python 3.11 以上。共用遠端模型的組員建議依上方步驟雙擊啟動；熟悉指令者也可在自己電腦的一般 PowerShell 手動執行。資料查詢頁不需要模型服務。在專案根目錄執行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost --server.port 8501 --server.headless true
```

手動指令中的 `--server.port 8501` 對應 `http://localhost:8501`；若連接埠被占用，可改成 `--server.port 8502`，並改開 `http://localhost:8502`。雙擊啟動器會自動選擇可用連接埠。使用期間保持 PowerShell 視窗開啟。

使用遠端 Ollama 時，在頁面填入提供的 API 網址與金鑰，再按「檢查連線」。只有選擇「本機 Ollama」時，才需要在這台電腦安裝並啟動 Ollama：先以 `ollama list` 確認模型，必要時執行 `ollama serve`，再於頁面選擇模型。使用 Cloudflare 時依上方設定。連線失敗會顯示錯誤，不會產生假的 AI 回答。要執行開發測試時另安裝 `requirements-dev.txt`。

開啟實際啟動的本機網址後：

- **課業問答**：多輪對話、模型／耗時／未驗證狀態、對話與執行紀錄匯出。
- **資料查詢**：依課程篩選公告、作業、教材與附件文字、個人成績、測驗、點名等。設定、資料或 prompt 改變會重開對話，避免混用舊設定。

### Ollama context window

學生可見資料總量約 4 萬字元，單次回答依模型選擇的範圍提供資料。還需加上 prompt、歷史訊息及輸出空間。請依模型 tokenizer、支援長度與硬體設定足夠的 context，確認服務實際載入的 context。

Ollama 的 OpenAI 相容介面無法在單次請求指定 context size，官方建議建立含 `num_ctx` 的 Modelfile。請把 `Modelfile.example` 的 `FROM` 改為團隊選定的已安裝模型；`32768` 是設定範例，仍需確認對所選模型足夠。[Ollama 官方說明](https://docs.ollama.com/api/openai-compatibility#setting-the-local-context-size)

```powershell
# 先修改 Modelfile.example 的 FROM，再建立固定設定模型。
ollama create tronclass-system1 -f Modelfile.example
$env:OLLAMA_MODEL = "tronclass-system1"
```

長對話也要確認剩餘 context；程式不會自行裁切歷史。輸入、歷史、思考與回答需要共用模型可用的上下文；關閉 client 上限不代表模型有無限容量。

### Ollama 回答長度

Ollama 預設不勾選「自訂輸出長度上限」，請求不會送出 `max_tokens`，避免原本固定 2048 token 在長回答中途截斷。模型依自己的設定及停止條件完成回答；不修改 gateway 的每分鐘頻率限制、模型名稱或 Cloudflare Claude 流程。

需要可重現的有限輸出預算時，勾選「自訂輸出長度上限」並填入正整數。若原先環境有 `LLM_MAX_TOKENS=2048`，介面仍會載入這項明確設定；取消勾選即可不再送出該上限。設定改變時，沿用既有規則重開對話。

CLI／批次測試可用：

```powershell
# Ollama：空白或 0 代表不額外指定輸出上限；仍受模型與連線限制。
$env:LLM_MAX_TOKENS = "0"
# 如需明確預算，可改成正整數，例如：
# $env:LLM_MAX_TOKENS = "8192"
```

Cloudflare Claude 仍需要正整數 `max_tokens`，預設 2048，不接受 0。Ollama 未指定上限時，匯出 `max_tokens` 為 JSON null／CSV 空值，表示 client 沒有送出這個參數。

模型回報 `finish_reason=length` 時，介面會明確標示未完成；沒有可顯示回答時也會說明輸出預算問題，不把它誤報成一般空回答。不會自動重試或無限續寫。請檢查自訂預算、剩餘 context 與呼叫端 timeout，再重新提問；HTTP 逾時或 VPN 連線中斷是不同問題。

### 回應延遲：寒暄快速回覆、思考模式與測量

**自然寒暄與課業提醒。** 「早安」「你好」也會交由模型處理，保留對話與課程資料查詢能力，不用固定招呼取代自然回答。若模型要提到課程期限或分數，仍須先查詢本輪資料。程式若已確定直接回覆包含未查證的課程事實，直接交回模型修正一次，省去重複診斷的規劃審查請求；修正版仍經程式核對，最終回答仍保留模型審查。不是所有問題都會更快，也沒有降低資料完整度。

每輪「來源與工具紀錄」的 stages 保留規劃、審查、修正、回答各次模型請求的 request_seconds 與服務回報的 token 用量；模型往返總時間不能解讀為虛擬機推論時間。

**思考模式（Ollama）。** 左側「思考模式」可選「模型預設／關閉（非思考）／低（low）／中（medium）／最高（xhigh）」；CLI 用 `OLLAMA_THINKING=default|off|low|medium|xhigh`，空白為 `default`。舊版 `on` 仍相容，等同 `medium`；舊網頁工作階段的「開啟」會轉為「中（medium）」。

| 選項 | `/v1/chat/completions` 請求 |
|---|---|
| 模型預設（預設） | 不送任何思考參數，沿用伺服器與模型設定；Qwen3.8-27B 官方預設為 xhigh |
| 關閉（非思考） | `reasoning_effort: "none"` |
| 低（low） | `reasoning_effort: "low"` |
| 中（medium） | `reasoning_effort: "medium"` |
| 最高（xhigh） | `reasoning_effort: "xhigh"` |

[Qwen3.8-27B 官方模型說明](https://huggingface.co/Qwen/Qwen3.8-27B) 支援 low、medium、xhigh 三種思考強度及非思考模式，沒有獨立的 high 或 minimal 選項。這些模式共用同一模型，不需重新下載；選擇較低強度不保證 Agent 任務的整體耗時更短。此選單不額外傳送 `preserve_thinking` 或保存、重送模型思考文字，沿用現有對話資料與後端行為。

依據 [Ollama OpenAI 相容 API](https://docs.ollama.com/api/openai-compatibility) 的 `reasoning_effort`，並已在近期版本的本機 Ollama 實測：`none` 時不再回傳思考內容。原生 `/api/chat` 的 `think` 欄位不適用於 `/v1`（實測會被忽略），也不使用其他服務的 `enable_thinking`。舊版 Ollama 可能不支援 `reasoning_effort`；若回傳 HTTP 400，介面會提示改回「模型預設」，不會自動重試。`ollama show <模型>` 可確認模型是否有 thinking 能力。Cloudflare Claude 沒有此設定。

程式不靠隱藏思考文字來假裝關閉思考。只記錄服務回傳的思考內容長度 `reasoning_characters`；服務沒回傳該欄位時為 null，代表未知。選「關閉」卻仍收到思考內容時，介面會警告。思考內容不顯示、不匯出。關閉思考可能影響跨課程計算等複雜題的品質，請用相同題目比較後再決定。遠端連線時參數由閘道原樣轉送，能否生效取決於虛擬機上的 Ollama 版本，需依下方步驟在虛擬機確認。

**測量欄位。** 每次回答的 metadata 記錄：

- `timing.preparation_seconds`：讀取 SQLite、組 prompt。分階段的模型回應記在 metadata 的 `stages`。
- `timing.model_request_seconds`：模型 HTTP 往返，包含網路／VPN、排隊、模型載入、prompt 處理、思考與生成；client 無法再細分，**不等於思考時間**。
- `timing.total_seconds`，以及服務實際回傳的 `usage`、`finish_reason`、`reasoning_characters`。

資料選擇流程（預設的課業助理）另外拆開程式端的工具耗時。這些都是 `preparation_seconds` 的一部分，與模型往返分開：

- `timing.context_tools_seconds`：每輪開頭讀取課程、待辦與排程狀態的工具。
- `timing.query_tools_seconds`：模型規劃後執行的查詢工具總和；本輪沒有查詢時為 null。
- `timing.write_seconds`：保存修改（含拒絕時寫入操作紀錄）；本輪沒有寫入時為 null。
- `timing.tool_seconds`：每個工具呼叫各自的角色、工具名稱與秒數，取自協作紀錄。

System 1 完整資料基準流程沒有工具呼叫，維持原本三欄。

服務沒有提供的欄位保留 null，不自行估算。介面在回答下方顯示這些值；批次 CSV 新增 `context_tools_seconds`、`query_tools_seconds`、`write_seconds`，以及 `route`、`model_called`、`thinking`、`preparation_seconds`、`model_request_seconds`、`prompt_tokens`、`completion_tokens`、`reasoning_characters`，空白代表未知或不適用。課程資料約 39,572 字元（字元數，不是 token 數）；實際 token 數以服務回傳的 `prompt_tokens` 為準。

**人工效能比較。** 會實際呼叫模型，不屬於自動測試：

```powershell
$env:OLLAMA_MODEL = "tronclass-system1:latest"
.venv\Scripts\python.exe -m evaluation.latency --thinking default off --repeat 2
```

依序比較寒暄、單科查詢、跨課程計算、多輪追問四種情境。每行 JSON 只含耗時、token 與字元數。查詢規劃、回答及各自的查核代理都是模型請求（每題通常 2–4 次，最多 6 次），遠端每次請求都計入每分鐘 30 次限制，請把 `--repeat` 設小。`model_request_seconds` 為各階段的模型往返總和，token 用量只加總服務實際回報的值。

**查詢工具序列與併發比較。** 不呼叫模型，只透過真實 stdio 啟動本機 MCP 伺服器，量測每輪開頭的讀取工具（`preparation`）與跨課程查詢（`cross_course`）各跑 N 次的耗時：

```powershell
$env:TRONCLASS_PLANNER_DB_PATH = "$env:TEMP\latency-planner.db"   # 避免動到自己的待辦資料
.venv\Scripts\python.exe -m evaluation.latency --tools --repeat 30
```

每行 JSON 列出序列與併發的中位數、節省毫秒數、兩種方式的結果是否相同，以及結論。只有中位數節省至少 50 ms 且結果相同，才值得改成併發；2026-12-11 在本機實測兩組分別只省 1.2 ms 與 2.1 ms，因此課業助理維持序列查詢，寫入一律序列。等待時間主要來自模型請求，不在工具。

在執行 Ollama 的機器上連 localhost 時可加 `--native`，此診斷使用保留的 System 1 完整資料基準流程，透過原生 `/api/chat` 讀取 `load_duration`、`prompt_eval_duration`、`eval_duration`（秒）。它量測單次完整資料推論，可用來觀察模型載入、prompt 處理與生成。網站的資料選擇流程請使用預設的 `/v1` 測量。

**虛擬機負責人確認步驟。** 以下設定只在執行 Ollama 的虛擬機上有效；在組員電腦或 Streamlit 設定不代表已生效：

1. 在虛擬機執行 `ollama --version` 與 `ollama show tronclass-system1:latest`，確認版本與 thinking 能力。
2. 在虛擬機專案根目錄執行 `.venv\Scripts\python.exe -m evaluation.latency --thinking default off --native`（`OLLAMA_BASE_URL` 維持 localhost）。若 `off` 的 `thinking_characters` 仍大於 0，代表該版本不支援，請先更新 Ollama 或維持「模型預設」。
3. 模型常駐：Ollama 預設閒置一段時間後卸載模型，下一次請求需重新載入。要延長時，在虛擬機設定 Ollama 服務的環境變數，例如 `[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "30m", "User")`（`-1` 為一直常駐），結束並重新啟動 Ollama，再以 `ollama ps` 確認卸載時間。常駐會持續占用 GPU 記憶體；Ollama 仍只監聽 loopback。
4. 從組員電腦透過遠端入口執行 `evaluation.latency`（不可加 `--native`），比較兩種思考模式的 `model_request_seconds` 與 `completion_tokens`。

## 分工與擴充位置

| 工作 | 檔案／入口 | 約定 |
|---|---|---|
| Streamlit 介面 | `app.py` | 顯示、設定、對話狀態、匯出；推理／驗證流程留在後端 |
| SQLite 資料層 | `tronclass/database.py` | `CourseRepository.snapshot(student_id)`；未來可供 MCP Server 重用 |
| 聊天保存與控制 | `tronclass/conversations.py`、`tronclass/chat_ui.py` | 多聊天室、原子保存、版本衝突與手動刪除 |
| 追問焦點 | `tronclass/dialogue.py` | 每串候選對象、識別碼驗證與保留／替換／清除規則 |
| System 1 | `tronclass/system1.py`、`prompts/system1.txt` | `answer(AnswerRequest)`；基本 prompt 與完整可見資料 |
| 網站問答 | `tronclass/assistant.py` | 依問題及歷史選擇資料類別、查詢後回答 |
| 模型連線 | `tronclass/llm.py` | Ollama OpenAI 相容 API、Cloudflare Anthropic Messages API；共用 `Completion` |
| 後端契約 | `tronclass/contracts.py` | `AnswerRequest` / `AnswerResult` / `AssistantBackend` |
| 後端組裝 | `tronclass/factory.py` | UI 與測試都從這裡取得 backend |
| 批次 AI 測試 | `evaluation/run.py` | 共用 `answer()`，不依賴 UI 或 System 1 內部方法 |
| 延遲比較 | `evaluation/latency.py` | 人工執行；四種情境 × 思考模式，只輸出耗時與 token |
| 題目與標準答案 | `evaluation/cases.example.json` | 目前 3 題示例；留給題目負責人擴充為正式 15–20 題 |
| 程式回歸測試 | `tests/` | 不等於 AI 正確率測試 |

```python
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend

settings = Settings.from_env()
result = create_backend(settings).answer(AnswerRequest(
    question="資料結構作業三何時截止？",
    student_id=settings.student_id,
    reference_time=settings.reference_time,
    history=[],
))
print(result.answer)
```

### 在網頁提問與追問

在聊天欄問「資料結構作業三什麼時候截止？」，接著在同一段對話問「那可以晚交嗎？」。範例資料中的 `A04` 更正公告記載截止日為 2026 年 11 月 13 日中午 12:00，逾時系統會自動關閉。也可查詢各科成績、教材內容或缺交紀錄，由模型選擇所需資料。

每則回答的「來源與工具紀錄」有「協作紀錄」表，依序列出這一輪由哪個角色做了什麼：讀取資料（context）、模型規劃（planner）、程式核對（plan_checker）、查核代理（plan_reviewer）、寫入核對（write_guard）、保存（writer）、查詢（retriever）、模型回答（answerer）、程式核對（answer_checker）、查核代理（answer_reviewer），或由程式產生回答（renderer），以及每一步用的工具、是否允許、結果、耗時與摘要。各角色只能用規定的工具，查詢只能用唯讀工具，核對與查核角色沒有工具。

另有「查核與修正紀錄」表，列出規劃與回答每次嘗試的輸入雜湊、找到的問題、決定與採用理由；完整輸出在 JSON 匯出中。查核代理是另一個模型請求，只判斷、不改寫；程式或查核代理找到可修正的問題時，交回原角色修正一次，修正版通過程式核對才採用，仍不符就改為詢問（寫入）或攔截（回答）。查核代理未完成審查時不重試，回答末尾會註明「本輪只經程式核對」。說明見 `docs/agent-collaboration.md`。

查詢結果附帶幾項由程式產生的查核資料，可在「來源與工具紀錄」及JSON匯出核對：

- 每筆作業列出提到它的同課程公告（依發布時間排序）及最新一則的編號；公告提到截止或繳交變更時另加註記。程式只做連結，哪則公告有效仍由回答依內容與發布時間判斷。
- 成績總覽逐項列出計算式（例如「75 × 10% = 7.5」）與尚未公布分數的項目。
- 問題提到的作業在可見資料中全部找不到（例如「資料結構作業五」），或所有查詢都回傳 0 筆時，不呼叫回答模型，改由程式說明資料不足，並列出該課程可見的作業供確認名稱；不推定日期或內容。同時問到存在與不存在的作業時，回答若替不存在的作業寫日期或分數，會被交回修正，仍寫就攔截。
- 回答中的期限與分數會和本輪資料比對：寫成已被更正公告取代的期限、資料中沒有的期限，或與工具算出的實得分數不同時，交回修正一次；仍不符就攔截，改由程式列出不一致之處、有效期限與依據的公告，或成績計算表。
- 任一查詢工具失敗時不呼叫回答模型，改由程式列出失敗的工具、範圍與原因，避免依不完整的資料下結論；本輪已保存的變更仍會先列出確認表。可稍後重新送出。

`tronclass/assistant.py` 把課程清單、資料目錄和完整對話交給模型。模型用 JSON 選擇資料類別及課程範圍，Python 執行查詢，再由模型根據結果回答。工具會傳回所選範圍的完整紀錄，資料目錄包含全部 19 種學生可見資料類別。「來源與工具紀錄」列出實際查到的紀錄；回答會先經程式核對期限與分數，再依問題與證據決定是否由查核代理審查。程式核對是字面比對，只涵蓋期限、分數與查無項目，其他內容仍以查核代理與人工判分為準。批次 `--dry-run` 會列出可能使用的模型請求次數範圍，實際次數取決於模型是否需要查詢資料。

簡單查詢現在自動略過模型審查，無須切換設定，適用所有 MCP 問答模型服務。例如「資料結構的教室在哪裡？」「資料結構的授課老師是誰？」「請列出資料結構作業清單」。符合規則且工具範圍正確時，通常只需規劃與回答兩次模型請求（原為四次）。查截止時間仍須同時讀作業與公告；遇到更正／延期等資料，回答階段恢復審查。計算、比較、排程、資料修改、依賴前文的追問與未識別的問法保留審查；程式核對每題照常執行。省下的時間取決於原本審查請求的耗時，不能把請求數減半解讀為等待時間必定減半。

回答下方會據實標示「簡單查詢，僅經程式核對」。下載 JSON 的 `metadata.review_policy` 記錄各階段是否需要審查與原因，`model_calls` 與 `stages` 仍只計算實際送出的請求。此最佳化不縮減課程資料、不更換模型，也不改思考設定；詳細分流規則見 [代理協作文件](agent-collaboration.md)。

查詢規劃請求會附上 JSON Schema，列出可用資料類別及目前學生可查的課程編號。Ollama 使用 `/v1/chat/completions` 的 `response_format.json_schema.schema`，Cloudflare Claude 使用 Messages API 的 `output_config.format`。服務需支援相應的結構化輸出參數。若服務回傳 HTTP 400，介面會提示確認支援情況與模型設定。程式也可解析 JSON 前後夾帶說明文字的單一完整計畫，解析後再檢查工具與課程範圍。[Ollama 官方說明](https://docs.ollama.com/capabilities/structured-outputs)、[Claude 官方說明](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)

## 設定

`.env.example` 是環境變數參考，程式**不會自動讀取 `.env`**。Cloudflare 也可從上述本機 secrets.toml 讀取設定。聊天頁可切換服務、temperature、情境時間；本機 Ollama 與 Cloudflare 可調整模型，遠端 Ollama 使用上述集中設定的唯讀模型。Ollama 網址可修改，Cloudflare 網址由帳戶設定產生。本機 Ollama 模型名稱不設預設值，程式不會自動下載模型。

| 環境變數 | 預設值 |
|---|---|
| `TRONCLASS_DB_PATH` | `sample_data/course.db`，相對路徑以專案根目錄起算 |
| `TRONCLASS_STUDENT_ID` | `S11200001` |
| `LLM_PROVIDER` | `ollama`、`cloudflare_workers`（Workers AI 免費額度）或 `cloudflare`（Claude）；用於 CLI／批次評估，Streamlit 介面固定以遠端 Ollama 開啟 |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` |
| `OLLAMA_MODEL` | 空白，需填已安裝的完整名稱 |
| `OLLAMA_API_KEY` | CLI／批次使用，遠端閘道有金鑰保護時必填，不匯出；Streamlit 使用密碼欄位與 Windows 加密本機記憶 |
| `CLOUDFLARE_ACCOUNT_ID` | 空白，使用 Cloudflare 時必填 |
| `CLOUDFLARE_API_TOKEN` | 只從本機設定或環境讀取，不匯出 |
| `CLOUDFLARE_MODEL` | `anthropic/claude-haiku-4.5` |
| `CLOUDFLARE_WORKERS_MODEL` | `@cf/qwen/qwen3.8-27b`；僅用於 Workers AI 免費額度模式 |
| `CLOUDFLARE_WORKERS_THINKING` | `default`；Qwen3.8 可選 `off`、`low`、`medium`、`xhigh`，GLM 可選 `on`、`off` |
| `CLOUDFLARE_GATEWAY_ID` | 空白，使用帳戶 default Gateway |
| `LLM_TEMPERATURE` | `0` |
| `LLM_SEED` | `42` |
| `LLM_TIMEOUT_SECONDS` | Workers AI 未設定時為 `600`，其他服務為 `180`；網頁可調 Workers AI 的單次請求等待上限 |
| `LLM_MAX_TOKENS` | Ollama：未指定，空白／0 不送上限；Claude：`2048`，需正整數 |
| `OLLAMA_THINKING` | `default`（不送參數）；`off`／`on` 送出 `reasoning_effort`，僅 Ollama |
| `REFERENCE_TIME` | `2026-10-31T09:00:00+08:00` |

情境時間固定於範例最新公告（10/30 20:45）之後，供重現測試，不代表實際今天。正式比較時請與資料、prompt 一起固定。資料層不另行推算截止日或判定公告優先級。

查工作負擔時，「本週／這週」指情境日期所在週至週日整天結束；「今天／明天」包含該日整天；「未來七天」使用從情境時間開始的七天範圍。以預設 10/31（六）為例，本週截止日為 11/1，與包含 11/3 任務的未來七天不同。未指定期間時仍預設未來七天；明確日期、混合多個期間或較複雜說法由查詢規劃器解讀，回答會顯示實際分析範圍。

查詢單一具名待辦目前狀態時，系統可直接依 `personal_tasks` 保存值回答；引述別人的更新指令不代表工作已完成。詢問單段引文是否為正式公告時，會先查 `announcements` 比對內容；未找到只表示本輪查詢範圍沒有依據，不能據此保證其他來源也不存在。這兩種單純查核可由程式直接呈現，沒有呼叫回答模型。

## 深色模式

在頁面右上角 **⋮** 選單選擇 **Dark**（深色）、**Light**（淺色）或 **System**（跟隨系統）。瀏覽器會記住選擇。深淺色配色會一起套用至側邊欄、聊天、表單與資料表。此功能需要 Streamlit 1.51 以上，啟動器會依更新後的套件設定安裝。

## 批次 AI 測試

只驗證題目、SQLite 與 prompt，不呼叫模型：

```powershell
.venv\Scripts\python.exe -m evaluation.run --dry-run
```

dry-run 印出提示、初始資料與題組的 SHA-256（`prompt_sha256`、`context_sha256`、`cases_sha256`）。正式執行時可加上 `--expect-prompt-sha` 與 `--expect-context-sha`，填完整 hash 或至少前 8 碼；不符時會在呼叫模型之前停止，避免把不同條件的結果混在一起比較。規劃資料庫不是全新的（例如上一輪測試寫入過）時，`context_sha256` 也會不同。

題組：`cases.acceptance.json` 是原有的 20 題正式驗收；`cases.round2.json` 是第二輪的 14 題，涵蓋工作負擔、澄清、數值核對、回顧、注入與查無資料。round2 最後兩題會寫入進度，執行前請改用全新的 `TRONCLASS_PLANNER_DB_PATH`。完整步驟見 `docs/verification-report-2026-12.md`。

使用 Ollama 時，依模型設定執行：

```powershell
$env:OLLAMA_MODEL = "你們固定的模型名稱"
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.example.json --repeat 5
```

使用 Cloudflare 時，可保留本機 secrets.toml 的 `[app] provider="cloudflare"`，或設定 `$env:LLM_PROVIDER="cloudflare"`，再執行同一個 evaluation 命令。此模式會使用帳戶額度；請先確認小型問答成功，再執行大量測試。程式不會在兩種服務間自動 fallback，以免混用不同模型的實驗結果。

每題獨立重複 5 次；多輪測試可在題目增加 `history` 陣列，`role` 限 `user` / `assistant`。回顧排程的題目可再加 `saved_plans`，例如 `[{"answer_number": 1, "date": "2026-10-31", "time_budget_minutes": 120}]`：`answer_number` 是 `history` 中的第幾則回答，執行時用本機排程工具依目前資料產生那份排程，作為該則回答保存的計畫。正式測試可改為 5–10 次，不會把上一題回答帶入下一題。

結果逐次立即寫入 `results/` 的 JSONL 與 UTF-8 CSV，既有檔案不會被覆寫。可用 `--output results/run_name.jsonl` 指定新檔名。保存內容包含：

- 問題、預期答案、題型、人工判分標準、實際回答。
- 時間、耗時、provider、請求／回傳模型名稱、temperature、實際適用的 seed、輸出上限、連線類型（不含真實 API 網址）、情境時間。
- 可見資料、prompt、完整 messages 的 SHA-256，以及服務回傳的 token usage／finish reason。
- 路徑（`greeting`／`direct`／`tools`／`updates`／`recall`／`clarification`／`insufficient_evidence`／`evidence_blocked`／`tool_failure`）、是否呼叫模型、分階段回應及實際請求次數、思考模式、資料準備與模型往返秒數。`updates`代表保存成功後直接產生確認表，不再呼叫回答模型。dry-run 將未知的 `model_calls` 記為 null，並列出 `model_calls_min`、`model_calls_max`（每題最多 6 次：規劃、回答、各自的查核與各一次修正）。
- `model_calls`（實際送出的模型請求數，失敗的也算）、`revisions`（交回修正的次數）、`review_decisions`（每次嘗試的決定，例如 `answer:1:answerer=revise; answer:2:answerer=accepted`）。
- 執行錯誤、人工正誤欄位及備註。連線錯誤記為 error，**不算 AI 回答錯誤**。
- 每列都有本次執行的條件：`run_context_sha256`、`run_prompt_sha256`、`cases_sha256`、`model_digest`。連本機 Ollama 時，`model_digest` 取自 `/api/tags`；遠端連線不查詢，一律留空。
- `planner_changed`：該次回答前後的規劃資料是否改變。不應寫入的題目若出現 `True`，表示有不該發生的寫入，即使回答聲稱沒有修改。空白代表當次無法讀取。

CSV 的 `human_correct`、`review_notes` 供整理 Verification Log；目前不做關鍵字自動判分，也不把 HTTP 成功當正確。請先人工標記有效回答，再以相同題目和標準比較 System 1 / System 2。

`human_correct` 填 `correct`、`partial`、`incorrect`、`undecidable`（也可填 正確、部分正確、錯誤、無法判斷）；尚未判分的留空。判分完成後產生 Markdown 報告：

```powershell
.venv\Scripts\python.exe -m evaluation.score results\run_name.csv --output results\run_name.md
```

報告包含執行條件、各題每次的結果、依類別的正確率、資料變動、耗時（總計、模型往返、準備、讀取工具、查詢工具、寫入的中位數與 P90），以及服務實際回報的 token 用量。正確率＝正確 ÷（正確＋部分正確＋錯誤）；執行錯誤、無法判斷與未判分都不計入分母，未判分的筆數會另外標示。同一個 CSV 混有不同模型、思考模式或 hash 時，報告會提醒不能直接合併比較。沒有 `--output` 時印在畫面上；指定的輸出檔已存在時不會覆寫。

正式測試請額外留存 `ollama list`、`ollama show <模型>` 的輸出與模型 digest；名稱或 tag 本身不能保證權重沒有改變。temperature 0 與固定 seed 也不保證跨版本／硬體完全一致。

## 程式測試

```powershell
.venv\Scripts\python.exe -m pytest -q
```

使用原始 SQLite fixture、Streamlit AppTest、本機模擬 HTTP 模型服務，不需要下載模型。測試隔離本機加密保存檔、設定與環境中的 Ollama／Cloudflare 憑證，僅使用假金鑰與假服務，涵蓋加密保存與跨程序還原、清除設定、session 隔離、設定切換及匯出防洩漏。這些測試驗證程式整合，實際模型推理與錯誤率需另行執行上方 AI 測試。

## 範例資料

`sample_data/` 由最初的 `tronclass-ai-assistant-data-github.zip` 解出，完整資料已直接收錄於此資料夾，包含原始 README、JSON／Markdown、附件與建庫程式。

SQLite 連線使用 `mode=ro`、參數化查詢。課程依 mock schema 的 `student_course_grades` 對應；個人紀錄限目前學生、教材限 `visibility='student'`、未公布的分數與評語不送入 UI 或模型。原始教師資料保留作為 fixture，但不包含在學生匯出中。

這是固定模擬學生的本機原型，環境變數中的學號不是登入驗證。未來若接真實多使用者服務，需由登入身分決定 student_id。

每次查詢建立並關閉唯讀連線，不共用跨執行緒 SQLite 物件。聊天與測試都從資料庫產生 context，不使用可能過期或含未遮蔽欄位的 `all_data_for_prompt.md`。

模型介面依 [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)；介面測試使用 [Streamlit AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest)。

### 待完成作業查詢

「我要完成甚麼作業」「我今天要完成哪些作業」屬於查詢，不會因此載入可編輯狀態或寫入工具指示。明確要求標記完成、新增或更新待辦時仍保留原有寫入檢查。回答模型會收到情境日期對應的今天、昨天與明天作為核對依據；公告提及但作業清單沒有對應項目的要求，應另列為待確認提醒，不推定其繳交狀態。此改善不省略課程資料或關閉複雜問題的審查。

### 等待畫面的秒數與 token

送出問題後，等待秒數由瀏覽器持續更新，不必等模型完成一個階段才刷新；切換到背景分頁後返回也會依實際經過時間更新。狀態列顯示目前階段，完成與失敗後停止等待計時，最終耗時以後端紀錄為準。等待計時不是模型進度百分比或伺服器存活檢查。

目前模型請求為非串流，無法得知單次請求生成中的即時 token。每次模型請求完成後，畫面只累加服務實際回報的輸入／輸出 token，並提示本次請求尚待回報；未提供用量時不估算、不以零代替。

### 本機語意辨識與免用生成式模型的計算

「今天有什麼課」會核對情境日期、學期教學週、選課紀錄、全校停課日及可辨識的公告。結果以例行課表為主，遇到調課或考試提醒時請核對公告原文。「我的待辦有哪些」會列出已保存的未完成個人待辦，沒有期限的項目另外列出。

在同一輪唯讀問答中，正式查詢可以重用準備階段以相同參數讀取的課程、作業或個人待辦。涉及寫入時會重新查詢。協作紀錄以 `reuse` 標示重用，`mcp.executed_tools` 只列實際執行的工具。回答和查核仍各自收到問題與證據，完全相同的公告清單透過 `official_announcements_from` 指向同一份內容。原始工具回傳仍保存在執行紀錄。

指定課名查作業、公告、測驗或教材清單時，系統直接從唯讀 MCP 工具列出標題。問「統計學有哪些作業沒交」則會核對繳交紀錄與公告。若上一句只提到一門課且與已確認的課程相符，「那門課有哪些作業」也可以直接查。缺少已確認的課程時，只有模型選出的單一工具與上一句唯一課程、這輪所問的清單類別都一致，才會直接列出工具結果。要求摘要、比較或變更進度仍走一般流程。

「十一月中之前」以 11 月 15 日為界，列到 11 月 14 日為止，逾期與期限待確認的項目分開顯示。查核代理的 HTTP 網路逾時採原設定與 60 秒中的較短者。此限制只適用於個別查核請求的網路等待，整輪仍可能包含其他請求。

在新聊天室問「早安我需要完成甚麼」時，系統會提示未指定日期，先列出情境日期當天的個人安排及全部未繳作業。若已有上文，這類省略日期和對象的問法會交給一般問答流程，以免忽略先前指定的課程或日期。明確詢問「我今天要完成什麼作業」仍可直接處理。其他例子包括「今天什麼時候有空」「這星期忙得完嗎」「資料結構是誰教的」。

日期以目前設定的情境時間為準。「後天有哪些作業截止」只把期限確定落在後天的未繳作業計入筆數，期限不明的另列。「下週」指下個週一到週日，「這週」從今天算到週日。工作量從目前累計到指定日期或週末。試排限單日，可說「明天我只有一小時，幫我安排讀書計畫」。多個日期、過去日期或要求存檔時，交回一般流程。

網站先比對明確問法，再用本機 BGE-small-zh-v1.5 辨識部分繁中口語。試試「我還欠哪些功課」「我這學期修了幾門課」「今天有什麼要忙的」「今天還有多少空檔」「這禮拜的工作量能消化完嗎」。後三項能直接依登錄資料試排讀書計畫、合併時段計算分鐘、檢查截止前工時缺口。空檔只計已登錄且尚未過去的可用時段，沒有扣除未保存的預測安排。試排不會修改進度或新增行程。

Windows 透過 Start-App.bat 首次啟動時會下載固定版本的[中文語意模型及分詞檔](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781)（合計約 24.5 MB），存放於 app_data/bge-small-zh-v1.5。手動安裝請先安裝 requirements.txt，再執行 python -m tronclass.semantic。檔案在載入前核對 SHA-256。推論使用本機 CPU，辨識時不會上傳問題或下載模型。檔案缺失、無法載入或判斷不明確時，保留明確規則，其餘回到原問答流程，可能需要遠端模型。

畫面標示「本機語意辨識」代表當輪只用本機模型分辨問法，答案由唯讀 MCP 工具和程式產生。相似度不是正確率。模型無權變更資料，指定課程、修改、複合條件等超出支援範圍的請求交回原流程。

### 思考建議與課程直接查詢

「我還有什麼課程」、「我今天要完成什麼作業」和「我什麼作業需要完成的」等明確問句會透過本機 MCP 查詢，不必連上模型。作業依模擬時間、繳交紀錄與公告分組，列出今天到期、逾期、待確認及未來期限。未繳不等於未完成。「我今天要完成什麼作業」會額外使用 task_plan 依已登錄待辦、進度及可用時間試算今日安排，與課程清單分開顯示，不會自動新增待辦。規劃優先順序或要求修改時仍使用原流程。

詢問某份作業何時截止，也由程式直接回答，例如「資料結構作業三什麼時候截止？」。程式比對作業欄位與同課程公告，採用最新的更正，附上公告原文，並列出已失效的舊時間。不同課程有同名作業時會全部列出。如果公告提到延期或更正卻沒有給出單一明確日期、找不到這份作業，或問題還包含其他要求，則改用原流程，不用舊日期回答。課程資料是中文，英文提問一律走原流程。

單純問候仍由模型自然回答，也可以查詢課程資料提供提醒。若模型誤把問候當成回顧舊排程，程式會要求修正一次，仍出錯時會攔截回覆。

自動模式下，Qwen3.8 27B 與 GLM4.7 Flash 一般工作均預設 off。單項推理需求讓 Qwen 提高到 low，GLM 維持 off。程式以規則辨識綜合資料、推論、限制條件與決策需求，不額外呼叫模型。符合至少兩類訊號或明確要求詳細推導、證明時，撰寫與修正答案才提高到 medium 或 on。規劃與查核維持 low 或 off。Qwen 的 xhigh 可手動選擇。這些規則可能誤判，實際速度與正確率仍需驗證。

課業助理的模型請求失敗時，每個聊天室最多保留最近 20 筆失敗診斷，可下載 JSON。紀錄包含各階段耗時、思考設定、輸入字元數與服務回報的用量，不含問題和回答原文。服務未回報的 token 數為 null，字元數不能直接視為 token 數。清空聊天室會一併清除診斷。

網站預設依問題自動套用思考建議，只有該輪需要模型時才套用，結果下方保留建議與實際套用紀錄；需要固定程度時才勾選「手動覆寫思考程度」。遠端固定模型已由開發者設定為 Qwen3.8 27B，依 `tronclass/config.py` 的 `REMOTE_OLLAMA_THINKING_PROFILE` 自動套用，不必再選模型種類；開發者更換遠端底層模型時，須同步更新此設定。本機使用無法辨識的自訂模型名稱時，才須指定實際模型種類，未指定不猜測。此設定不會切換模型，也不驗證伺服器版本是否支援參數。若服務不支援會照常報錯，不自動改模型或重試。

簡單課程資訊預設自動直接查詢，不需要勾選。可直接問「我有哪些課程？」「資料結構的教室在哪裡？」「資料結構的授課老師是誰？」。這些問句使用 MCP 唯讀工具取得學生可見資料，由程式直接回答，不呼叫模型。MCP 無法使用時不會改讀資料庫。教室或教師有異動公告時會退回原流程。模糊追問與複合問題仍走原流程，需要先連線。

網站預設自動；CLI 為保持既有相容性，可用 TRONCLASS_AUTO_THINKING=true、TRONCLASS_THINKING_PROFILE=qwen3.8-27b 或 glm-4.7-flash，以及 TRONCLASS_DIRECT_COURSE_QUERIES=true；預設保持手動設定與既有流程。詳見 docs/ai-mcp-routing-audit.md。

模型參數依據：[Cloudflare Qwen3.8 27B](https://developers.cloudflare.com/workers-ai/models/qwen3.8-27b/)、[Cloudflare GLM4.7 Flash](https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/)。GLM 沿用既有 adapter 的 chat_template_kwargs.enable_thinking；本次只以本機假 HTTP 驗證送出內容，沒有真實服務驗收。

### 作業事實與審查規則

回答與查核模型都會收到 homework_facts：程式依本輪取得的作業及繳交紀錄去重計算總數、已繳、未繳與未知。沒有繳交紀錄不代表未繳，已繳也不代表學習任務完成。只有能確定年份及有效來源時才計算逾期；缺少年份或時間會保留未知，不使用電腦目前年份補猜。

明確的整體未繳總數會再由程式核對，發現不符時沿用原有一次修正機制；修正後仍不符則攔截並顯示程式總數。科目局部數量、假設情境、時間子集與未知狀態不硬套整體筆數比較。這是保守的文字核對，並非所有措辭或完整性都能驗證。

規劃審查另提供 calls／reply／course_id=null／focus_action 的實際契約；回答審查明確區分同一作業更正、日期比較與單純格式偏好。這補足審查資訊，不會直接忽略審查意見，也尚未經真實模型證明誤判率下降。

course_work 回答上下文中的重複公告會改成 announcement_refs，完整內容保留在 announcement_index；同 ID 的不同內容版本不會合併。原始工具紀錄與下載資料仍保留完整內容，沒有截短公告。
