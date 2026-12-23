"""Interface language. Chinese source strings are the keys; English is shown by default.

Only the interface is translated. Course data, task names, model answers and the
chat plan answer (sent back to the model as history) keep their own language.
"""
import json
import os
from pathlib import Path
import re
import tempfile

LANGUAGES = {"en": "English", "zh": "中文"}
LANGUAGE_PATH = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    / "TronClassAssistant" / "ui-language.json"
)

EN = {
    "工作量摘要": "Workload summary",
    "可直接查詢模擬課程。需要模型時，請從左上角開啟設定。": "Simple course questions work in Chinese without a model. For English questions, connect a model in the settings at the top left.",
    "手動覆寫思考程度": "Override thinking manually",
    "預設依問題自動選擇思考程度；簡單課程資訊會自動直接查詢，不需要勾選。": "Thinking is selected automatically by default; simple course facts use direct lookup automatically. No opt-in is needed.",
    "尚未確認底層模型種類，暫時沿用原思考設定；請在連線資料確認一次模型種類。": "Model family is unconfirmed; keeping existing thinking settings. Confirm the model family once in connection settings.",

    "本機語意辨識 · MCP 工具 · 免用生成式模型 · 總計 {seconds:.2f} 秒": "Local embeddings · MCP tools · No generative model · Total {seconds:.2f} seconds",
    "本輪免模型，未套用": "No model needed; not applied",
    "已自動套用，初稿關閉思考，查核維持 low": "Applied automatically. Drafting off, review low",
    "自動模式（需要模型時套用）": "Auto mode (applied if a model is needed)",
    "這個問題需要模型，請先完成連線設定。": "This question requires a model, and so does any question in English. Complete the connection settings first, or ask a simple question in Chinese.",
    "程式直接查詢（未呼叫模型或 MCP）": "Direct program lookup (no model or MCP)",
    "程式直接查詢（經 MCP，未呼叫模型）": "Direct MCP lookup (no model)",
    "程式直接查詢，經 MCP，未呼叫模型 · 總計 {seconds:.2f} 秒": "Direct MCP lookup, no model · Total {seconds:.2f} seconds",

    "思考能力對應的模型種類": "Model family for thinking settings",
    "未指定模型種類": "Model family unspecified",
    "自訂模型名稱無法辨識底層種類，請依實際安裝的模型指定；這不會切換遠端模型。": "For a custom model alias, specify its installed model family. This does not switch the remote model.",
    "依問題自動套用思考建議": "Automatically apply thinking advice",
    "不另呼叫 AI 分類；自動模式優先於手動思考設定。這是規則建議，尚未證明能提升正確率或速度。": "No extra AI classifier call. Auto mode overrides manual thinking. These rules have not been shown to improve accuracy or speed.",
    "簡單課程資訊直接查詢（免 AI 與 MCP）": "Direct course lookups (no AI or MCP)",
    "僅適用明確的課程清單、教室或授課教師查詢；模糊問題、作業期限與資料修改仍走原流程。": "For explicit course lists, rooms and instructors. Ambiguous questions, deadlines and edits keep the normal flow.",
    "程式直接查詢，未呼叫模型或 MCP · 總計 {seconds:.2f} 秒": "Direct lookup, no model or MCP · Total {seconds:.2f} seconds",
    "思考建議：{level}；{reason}；{applied}": "Thinking advice: {level}; {reason}; {applied}",
    "明確的單項查詢或寒暄": "Explicit single-item lookup or greeting",
    "單項推理需求": "One reasoning task",
    "一般工作預設低負擔": "Default to minimal effort for routine work",
    "需要多步推理，僅撰寫回答時提高思考程度": "Multi-step reasoning, higher effort only for answer generation",
    "近期失敗診斷": "Recent failure diagnostics",
    "本輪失敗診斷": "Failure diagnostics for this turn",
    "下載失敗診斷": "Download failure diagnostics",
    "一般問答、追問或未明確分類的工作": "General question, follow-up or unclassified task",
    "包含分析、計算、規劃或資料修改": "Analysis, calculation, planning or data edits",
    "已自動套用": "Applied automatically",
    "保留手動設定": "Manual setting retained",

    "已等待 {seconds} 秒": "Waiting {seconds} seconds",
    "{stage}…": "{stage}…",
    "模型尚未回報本次請求的 token 用量。": "Waiting for the model to report token usage for this request.",
    "已完成請求回報：輸入 {prompt} / 輸出 {completion} token。": "Completed requests reported: {prompt} input / {completion} output tokens.",
    "未回報": "Not reported",

    '類別': 'Type',
    '關聯知識與技能': 'Linked knowledge and skills',
    '知識與技能自評': 'Knowledge and skills self-assessment',
    '程度由學生自評，並非測驗診斷；完成待辦不會自動提高程度。關聯待辦後，僅在期限、目標與重要性相同時優先較大差距。':
        'Levels are student self-assessments, not test diagnoses. Completing a task does not raise a level. Linked gaps break ties after deadline, goal priority and importance.',
    '目前自評': 'Current self-assessment',
    '目標程度': 'Target level',
    '自評說明': 'Self-assessment note',
    '尚未登錄知識或技能自評；沒有紀錄不代表不會。': 'No knowledge or skills self-assessment recorded. Missing records do not imply lack of ability.',
    '新增自評項目': 'New self-assessment',
    '選擇自評項目': 'Select self-assessment',
    '知識或技能名稱': 'Knowledge or skill name',
    '啟用自評': 'Active self-assessment',
    '儲存知識與技能自評': 'Save knowledge and skills self-assessment',
    '自評變化紀錄': 'Self-assessment history',
    '尚未評估': 'Not assessed',
    '尚未接觸': 'Not yet introduced',
    '初步接觸': 'Introduced',
    '練習中': 'Practising',
    '可獨立運用': 'Can use independently',
    '可解釋與應用': 'Can explain and apply',
    '知識': 'Knowledge',
    '技能': 'Skill',
    # Page and sidebar
    "TronClass 課業助理": "TronClass Study Assistant",
    "📚 TronClass 課業助理": "📚 TronClass Study Assistant",
    "無法保存語言設定，請確認本機使用者資料夾可寫入；目前選擇仍可使用。":
        "Cannot save the language setting; check that your user folder is writable. Your current selection still applies.",
    "模型設定": "Model settings",
    "模型服務": "Model service",
    "單次請求等待上限（秒）": "Per-request timeout (seconds)",
    "只調整本機等待時間，不會加速模型；Cloudflare 自己的逾時限制仍可能先觸發。":
        "Changes only the local wait time, not model speed. Cloudflare may time out first.",
    "Qwen 模型預設為 xhigh；降低努力值可能影響回答品質，也不保證整題更快。":
        "Qwen defaults to xhigh. Lower effort may affect answer quality and does not guarantee a faster overall answer.",
    "開啟思考": "Enable thinking",
    "GLM 提供思考開／關，沒有 low／medium／xhigh 努力值；關閉思考可能影響複雜問題的回答品質。":
        "GLM supports thinking on/off, not low/medium/xhigh effort. Turning it off may affect answers to complex questions.",
    "Workers AI 思考設定無效：Qwen3.8 使用 default／low／medium／xhigh，GLM 使用 default／on／off。":
        "Invalid Workers AI thinking setting: Qwen3.8 supports default/low/medium/xhigh; GLM supports default/on/off.",
    "正在等待 Workers AI 回應…單次請求逾時設定 {seconds:g} 秒。":
        "Waiting for Workers AI... Per-request timeout: {seconds:g} seconds.",
    "Cloudflare Workers AI（免費額度）": "Cloudflare Workers AI (free allowance)",
    "Workers Free 每日 10,000 Neurons，用完會停止；Workers Paid 超額可能計費。此模式直接使用 Workers AI，不使用 Claude。":
        "Workers Free includes 10,000 Neurons daily and stops at the limit; Workers Paid may charge for excess usage. This mode uses Workers AI directly, without Claude.",
    "Workers AI 免費額度模式僅支援清單中的模型。":
        "Workers AI free-allowance mode supports only the listed models.",
    "請選擇 Workers AI 模型。": "Select a Workers AI model.",
    "Workers AI 請求失敗，請確認模型權限與免費額度。":
        "Workers AI request failed. Check model permissions and free allowance.",
    "Workers AI 未回傳預期的回答格式。": "Workers AI returned an unexpected response format.",
    "Workers AI 沒有回傳文字回答。": "Workers AI returned no text answer.",
    "Workers AI 回傳的模型名稱格式錯誤。": "Workers AI returned an invalid model name.",
    "設定有誤：{error}": "Invalid settings: {error}",
    "LLM_PROVIDER 需為 ollama、cloudflare 或 cloudflare_workers。":
        "LLM_PROVIDER must be ollama, cloudflare, or cloudflare_workers.",
    "Ollama 連線方式": "Ollama connection",
    "本機 Ollama": "Local Ollama",
    "遠端 Ollama API": "Remote Ollama API",
    "清除連線／金鑰": "Clear connection/key",
    "https://<目前入口>/v1": "https://<current entry>/v1",
    "需包含 /v1；金鑰不可放在網址中。": "Must include /v1; never put the key in the URL.",
    "先連線 ZeroTier，再填入 {url}；此固定 VPN 位址可用 HTTP。":
        " Connect ZeroTier first, then enter {url}; this fixed VPN address may use HTTP.",
    "使用目前 Windows 帳戶加密保存，下次開啟自動帶入。遠端請使用 HTTPS，指定 ZeroTier 閘道可在 VPN 內使用 HTTP。":
        "Encrypted with your Windows account and filled in next time. Remote connections need HTTPS; "
        "the designated ZeroTier gateway may use HTTP inside the VPN.",
    "網址與金鑰會自動記住；清除連線可刪除保存設定。": "The URL and key are remembered; Clear connection deletes them.",
    "模型名稱：`{model}`": "Model: `{model}`",
    "模型名稱": "Model name",
    "填入 ollama list 的完整模型名稱與 tag": "Full model name and tag from ollama list",
    "從模型清單選擇": "Choose from model list",
    "手動輸入": "Enter manually",
    "檢查連線": "Check connection",
    "模型服務已連線": "Model service connected",
    "服務尚未提供模型，請聯絡負責人。": "The service offers no models yet; contact the owner.",
    "清單中沒有此模型名稱，請確認名稱與 tag。": "This model is not in the list; check the name and tag.",
    "模型服務網址": "Model service URL",
    "在 Cloudflare 後台複製 32 位 Account ID；程式會自動產生服務網址。":
        "Copy the 32-character Account ID from the Cloudflare dashboard. The service URL is generated automatically.",
    "使用目前 Windows 帳戶加密保存，下次開啟自動帶入。留空時使用本機設定或環境變數。":
        "Encrypted with your Windows account and restored next time. Leave blank to use local settings or environment variables.",
    "清除 Cloudflare 帳戶／Token": "Clear Cloudflare account/token",
    "Cloudflare 帳戶 ID 與 Token 會自動記住；清除按鈕可刪除已保存的設定。":
        "Cloudflare account ID and token are remembered automatically; Clear deletes the saved settings.",
    "檢查憑證": "Check credentials",
    "可直接填入 Cloudflare API Token。問答會使用 Cloudflare 帳戶額度；Claude 模式不使用 seed。":
        "Enter your Cloudflare API Token directly. Questions use Cloudflare account credit; Claude mode uses no seed.",
    "請填入 Cloudflare API Token，或於本機 secrets.toml 或環境變數設定 CLOUDFLARE_API_TOKEN。":
        "Enter a Cloudflare API Token, or set CLOUDFLARE_API_TOKEN in local secrets.toml or environment variables.",
    "Cloudflare API Token 格式無效，請重新貼上金鑰。":
        "Invalid Cloudflare API Token format. Paste the token again.",
    "Cloudflare API Token 不可放在 URL 中，請只填入金鑰欄位。":
        "Do not put the Cloudflare API Token in the URL. Use only the token field.",
    "自訂輸出長度上限": "Custom output limit",
    "最大輸出 token": "Max output tokens",
    "未勾選時由模型決定輸出長度；仍受模型上下文及連線服務限制。":
        "Unchecked: the model decides the length, within its context and the service's limits.",
    "思考模式": "Thinking mode",
    "模型預設": "Model default",
    "關閉（非思考）": "Off (no thinking)",
    "低（low）": "Low",
    "中（medium）": "Medium",
    "最高（xhigh）": "Highest (xhigh)",
    "模型預設沿用伺服器設定；關閉、低、中與最高需模型服務支援。":
        "Model default keeps the server setting; Off, Low, Medium and Highest need service support.",
    "Qwen3.8 的模型預設為 xhigh；降低思考強度不保證整體回答更快。":
        "Qwen3.8 defaults to xhigh; less thinking does not guarantee faster answers.",
    "固定情境時間": "Scenario time",
    "這是模擬資料的參考時間，非電腦目前時間。比較測試時請維持相同設定。":
        "Reference time for the simulated data, not your computer's clock. Keep it fixed when comparing tests.",
    "請填入 API base URL，需包含 /v1。": "Enter the API base URL, including /v1.",
    "請填入遠端 API key。": "Enter the remote API key.",
    "Cloudflare token 有效": "Cloudflare token is valid",
    "此檢查只確認憑證有效；模型權限與額度需透過實際問答確認。":
        "This only confirms the credentials; model access and credit show up when you ask a question.",
    "遠端服務缺少指定模型 {model}，請聯絡負責人安裝或確認入口；不會改用其他模型。":
        "The remote service lacks model {model}; ask the owner to install it or check the entry. No other model is used.",
    "SQLite 已連線": "SQLite connected",
    "本機 MCP 已連線 · {version}": "Local MCP connected · {version}",
    "{student} · 所有資料皆為虛構": "{student} · all data is fictional",

    # Workload overview
    "剩餘工時": "Remaining work",
    "{count} 項未完成；{unknown} 項缺剩餘工時，未計入。": "{count} open tasks; {unknown} without a remaining estimate are not counted.",
    "未來 {days} 天可用時間": "Available, next {days} days",
    "已登錄的可用時段，重疊時段只計一次。": "Registered free time; overlapping slots count once.",
    "{days} 天內截止的工時": "Work due within {days} days",
    "高風險任務": "Tasks at risk",
    "已逾期，或截止前已登錄時段不足以完成截止較早的工作。":
        "Overdue, or the registered time before the deadline cannot cover the work due by then.",
    "已逾期：{tasks}": "Overdue: {tasks}",
    "、": ", ",
    "截止前時間不足：{tasks}": "Not enough time before the deadline: {tasks}",
    "情境時間 {time}。比較已保存的剩餘工時（含未完成的前置任務）與已登錄的可用時段；這是容量檢查，不是排程。":
        "Scenario time {time}. Compares saved remaining work (including unfinished prerequisites) with registered "
        "free time; this is a capacity check, not a schedule.",
    "時間缺口": "Time gap",
    "{days} 天內截止（含已逾期）的工作連同前置任務，超過同期已登錄時間的分鐘；缺工時的任務未計入。":
        "Minutes by which work due within {days} days (including overdue work and prerequisites) exceeds the "
        "registered free time; tasks without an estimate are not counted.",

    # Workload analysis
    "工作負擔分析": "Workload analysis",
    "分析至（含當天）": "Analyze until (inclusive)",
    "範圍內剩餘工時": "Remaining in range",
    "連同前置任務共需": "Needed incl. prerequisites",
    "範圍內可用時間": "Free time in range",
    "工作負擔分析（至 {until}）": "Workload until {until}",
    "依已保存的待辦與已登錄時段做截止前容量檢查，不是排程；本輪未修改任何資料。":
        "A capacity check of saved tasks against registered free time before each deadline, not a schedule; "
        "nothing was changed.",
    "範圍內剩餘工時 {remaining} 分鐘，連同前置任務共需 {required} 分鐘；已登錄可用 {available} 分鐘；時間缺口 {gap} 分鐘。":
        "Remaining work in range: {remaining} min; {required} min including prerequisites. "
        "Registered free time: {available} min. Time gap {gap} min.",
    "最早在 {deadline} 前出現缺口：需 {required} 分鐘，已登錄 {available} 分鐘，缺 {shortfall} 分鐘。":
        "The first shortfall is before {deadline}: {required} min needed, {available} min registered, "
        "{shortfall} min short.",
    "各截止時間前的已登錄時間足以涵蓋需完成的已知工時。":
        "Registered time before each deadline covers the known work due by then.",
    "缺剩餘工時（未計入）": "No remaining estimate (not counted)",
    "無截止時間（不計入缺口）": "No deadline (not counted in the gap)",
    "範圍之後才截止": "Due after this range",
    "時間足夠只代表已登錄時間的總量不短缺，不代表已安排時段或保證完成；實際先後請用任務排序。":
        "Enough time only means registered time is not short in total; it is not a schedule or a guarantee. "
        "Use the schedule for the order of work.",
    "已超過截止時間。": "The deadline has passed.",
    "截止前沒有已登錄的可用時段。": "No free time is registered before the deadline.",
    "截止前已登錄時間不足。": "Not enough registered time before the deadline.",
    "受阻於：{tasks}。": "Blocked by: {tasks}.",
    "缺 {minutes} 分鐘。": "{minutes} min short.",
    "截止前已登錄時間足夠。": "Enough registered time before the deadline.",
    "截止前已登錄": "Registered before deadline",
    "無法如期完成或安排的原因": "Why it may not finish or be scheduled",
    "範圍內沒有未完成的待辦。": "No open tasks in this range.",
    "前置受阻": "Blocked by prerequisite",

    # Tabs and chat
    "課業問答": "Ask",
    "資料查詢": "Course data",
    "待辦與時段": "Tasks & schedule",
    "請完成模型設定；Cloudflare 需設定帳戶 ID，Ollama 需指定已安裝模型。資料查詢可直接使用。":
        "Finish the model settings: Cloudflare needs an account ID, Ollama an installed model. Course data works without them.",
    "已要求關閉思考，但服務仍回傳思考內容；目前 Ollama 版本或模型可能不支援此設定。":
        "Thinking was turned off but the service still returned reasoning; this Ollama version or model may not support it.",
    "模型回報回答未完成（length）。請取消或提高自訂輸出上限，並檢查剩餘上下文；調整後重新提問。此狀況已記錄於匯出結果。":
        "The model reported an incomplete answer (length). Remove or raise the output limit, check the remaining context, "
        "then ask again. This is recorded in the export.",
    "下載對話與執行紀錄（JSON）": "Download conversation and run log (JSON)",
    "請先按「檢查連線」，確認遠端服務提供指定模型。": "Press “Check connection” first to confirm the remote service offers the model.",
    "有一份尚未保存的回答所屬聊天室已刪除。你仍可下載這份回答，原聊天室不會恢復。":
        "An unsaved answer belongs to a deleted chat. You can still download it; the chat will not come back.",
    "下載已刪聊天室的未儲存回答": "Download the unsaved answer from the deleted chat",
    "放棄這份回答": "Discard this answer",
    "這份回答尚未保存。請先重試保存或下載留存；未保存前關閉網頁會遺失這份回答。":
        "This answer is not saved yet. Retry saving or download it; closing the page now loses it.",
    "下載尚未儲存的回答": "Download the unsaved answer",
    "重試保存回答": "Retry saving",
    "放棄未儲存的回答": "Discard the unsaved answer",
    "例如：資料結構作業三什麼時候截止？": "e.g. When is Data Structures assignment 3 due?",
    "不接模型也能問，例如：{question}": "No model? Ask in Chinese, e.g. {question}",
    "重新送出上一題": "Resend the last question",
    "此聊天室已在另一個分頁更新，請重新載入並確認最新對話後再送出。":
        "This chat was updated in another tab. Reload and check the latest messages before sending.",
    "處理中…": "Working…",
    "讀取課程與待辦資料": "Reading course and task data",
    "模型規劃查詢": "Model planning the queries",
    "核對並保存修改": "Checking and saving changes",
    "執行查詢工具": "Running query tools",
    "模型撰寫回答": "Model writing the answer",
    "查核代理審查": "Reviewer agent checking",
    "依查核意見修正": "Revising after review",
    "{stage}…（已 {seconds} 秒）": "{stage}… ({seconds} s so far)",
    "✓ {stage}（累計 {seconds} 秒）": "✓ {stage} ({seconds} s in total)",
    "{stage}失敗（{seconds} 秒）": "{stage} failed ({seconds} s)",
    "完成（{seconds} 秒）": "Done ({seconds} s)",
    "未完成": "Not finished",
    "未呼叫模型 · 寒暄快速回覆，未讀取課程資料 · 總計 {seconds:.2f} 秒":
        "No model call · greeting fast reply, no course data read · total {seconds:.2f} s",
    "總計 {seconds:.2f} 秒": "total {seconds:.2f} s",
    "資料準備 {seconds:.2f} 秒": "preparation {seconds:.2f} s",
    "模型往返 {seconds:.2f} 秒": "model round trip {seconds:.2f} s",
    "輸入 {prompt} / 輸出 {completion} token": "input {prompt} / output {completion} tokens",
    "未知": "unknown",
    "token 用量未提供": "token usage not reported",
    "尚未獨立查證": "Not independently verified",
    "程式核對：通過（本輪由程式直接產生回答）": "Program check: passed (answer produced by the program)",
    "規劃：與證據不一致，已攔截": "Plan: contradicted the data, blocked",
    "規劃：已移除與證據不符的句子，其餘通過程式核對": "Plan: sentences that contradicted the data were removed; the rest passed the program check",
    "規劃：無法確認，已改為詢問": "Plan: could not be confirmed, asked instead",
    "規劃：已依查核意見修正並通過程式核對": "Plan: revised after review and passed the program check",
    "規劃：修正版未通過程式核對，採用原版": "Plan: revision failed the program check, original kept",
    "規劃：由程式依問題直接處理，未交查核代理": "Plan: handled by the program from the question, not sent for review",
    "規劃：輸出未完成，未交查核代理": "Plan: output incomplete, not sent for review",
    "規劃：查核代理未完成審查，只經程式核對": "Plan: reviewer agent did not finish, program check only",
    "規劃：程式核對與查核代理皆通過": "Plan: passed the program check and the reviewer agent",
    "規劃：簡單查詢，僅經程式核對": "Plan: simple lookup, program check only",
    "回答：簡單查詢，僅經程式核對": "Answer: simple lookup, program check only",
    "回答：與證據不一致，已攔截": "Answer: contradicted the data, blocked",
    "回答：已移除與證據不符的句子，其餘通過程式核對": "Answer: sentences that contradicted the data were removed; the rest passed the program check",
    "回答：無法確認，已改為詢問": "Answer: could not be confirmed, asked instead",
    "回答：已依查核意見修正並通過程式核對": "Answer: revised after review and passed the program check",
    "回答：修正版未通過程式核對，採用原版": "Answer: revision failed the program check, original kept",
    "回答：由程式依問題直接處理，未交查核代理": "Answer: handled by the program from the question, not sent for review",
    "回答：輸出未完成，未交查核代理": "Answer: output incomplete, not sent for review",
    "回答：查核代理未完成審查，只經程式核對": "Answer: reviewer agent did not finish, program check only",
    "回答：程式核對與查核代理皆通過": "Answer: passed the program check and the reviewer agent",
    "未驗證（System 1）": "Unverified (System 1)",
    "來源與工具紀錄（第 {number} 則回答）": "Sources and tool log (answer {number})",
    "資料來源": "Data sources",
    "工具": "Tool",
    "編號": "ID",
    "標題": "Title",
    "工具呼叫": "Tool calls",
    "參數": "Arguments",
    "本輪保存結果": "Saved in this turn",
    "完整紀錄": "Full record",
    "協作紀錄": "Collaboration log",
    "操作紀錄": "Operation log",
    "聊天與表單的每次寫入，以及寫入檢查拒絕的操作。只記錄欄位名稱，不記錄內容。":
        "Every write from chat or the forms, and operations the write check refused. Only field names are kept, never their contents.",
    "結果篩選": "Filter by outcome",
    "全部": "All",
    "成功": "Succeeded",
    "失敗": "Failed",
    "未執行（已拒絕）": "Not run (refused)",
    "聊天": "Chat",
    "表單": "Form",
    "允許": "Allowed",
    "拒絕": "Refused",
    "沒有符合的操作紀錄。": "No matching operations.",
    "時間（UTC）": "Time (UTC)",
    "對象": "Targets",
    "變更欄位": "Changed fields",
    "錯誤": "Error",
    "依固定順序執行的角色；planner、answerer 與兩個查核代理（plan_reviewer、answer_reviewer）是模型請求，其餘由程式執行。被查核的階段最多交回修正一次。拒絕的呼叫不會送到工具服務。":
        "Roles run in a fixed order; planner, answerer and the two reviewer agents (plan_reviewer, answer_reviewer) are "
        "model requests, the rest is the program. A reviewed stage goes back for revision at most once. "
        "Denied calls never reach the tool service.",
    "查核與修正紀錄": "Review and revision log",
    "每個模型階段每次嘗試的輸入雜湊、問題、決定與採用理由；完整輸出在下方完整紀錄。":
        "Input hash, findings, decision and reason for every attempt of each model stage; full outputs are in the full record below.",
    "階段": "Stage",
    "第幾次": "Attempt",
    "發現的問題": "Findings",
    "理由": "Reason",
    "輸入雜湊": "Input hash",
    "動作": "Action",
    "決策": "Decision",
    "結果": "Outcome",
    "耗時（秒）": "Time (s)",
    "摘要": "Summary",

    # Chat rooms and task choice
    "聊天室": "Chats",
    "新增聊天室": "New chat",
    "新聊天室": "New chat",
    "選擇聊天室": "Choose chat",
    "管理聊天室": "Manage chat",
    "聊天室名稱": "Chat name",
    "儲存聊天室名稱": "Save chat name",
    "清除對話": "Clear messages",
    "刪除聊天室": "Delete chat",
    "刪除後將移除此聊天室的所有訊息與記憶。": "Deleting removes every message and memory in this chat.",
    "確認刪除聊天室": "Confirm delete",
    "取消刪除": "Cancel",
    "對話會自動保存，直到你手動清除或刪除。": "Chats are saved automatically until you clear or delete them.",
    "目前任務：": "Current task: ",
    "目前任務已不在待辦清單中，請重新選擇。": "The current task is no longer in your list; choose again.",
    "選擇目前任務": "Choose current task",
    "同名待辦可依剩餘工時與工作說明選擇。選定後可用「這件任務」接續操作。":
        "Tasks with the same name show their remaining work and notes. After choosing, you can say “this task”.",
    "目前任務": "Current task",
    "請選擇待辦": "Choose a task",
    "選定任務": "Use this task",
    "取消目前任務": "Clear current task",

    # Course data tab
    "課程資料": "Course data",
    "資料來自 SQLite。這裡顯示原始紀錄；AI 回答不會改寫資料庫。":
        "From SQLite. These are the raw records; AI answers never change the database. Course content is in Chinese.",
    "課程篩選": "Course",
    "全部課程": "All courses",
    "資料類別": "Data type",
    "截止時間是作業欄位的原始值。另請查看同課程的公告，資料中保留了改期情境。":
        "Due dates are the assignment field's original values. Check the course's announcements too: some deadlines were changed.",
    "此範圍沒有資料。": "No records in this range.",
    "討論 {post}": "Post {post}",
    "（沒有文字內容）": "(no text)",
    "課程資訊": "Courses",
    "授課教師": "Instructors",
    "課程大綱": "Syllabus",
    "公告": "Announcements",
    "作業": "Assignments",
    "我的繳交紀錄": "My submissions",
    "教材活動": "Learning activities",
    "講義段落": "Handout sections",
    "附件": "Attachments",
    "附件文字與位置": "Attachment text and location",
    "線上測驗": "Online quizzes",
    "我的測驗紀錄": "My quiz attempts",
    "我的點名": "My attendance",
    "成績配分": "Grade weights",
    "我的成績明細": "My grade items",
    "我的總成績": "My course grades",
    "討論區（非官方）": "Discussion (unofficial)",
    "停課日": "No-class days",
    "課程": "Course",
    "課程編號": "Course ID",
    "名稱": "Name",
    "內容": "Content",
    "公告編號": "Announcement ID",
    "發布時間": "Posted",
    "發布人": "Author",
    "作業編號": "Assignment ID",
    "開始時間": "Start",
    "系統截止時間": "System due date",
    "繳交方式": "Submission",
    "作業類型": "Type",
    "章節": "Unit",
    "已公布分數": "Published score",
    "已公布實際得分": "Published actual score",
    "成績已公布": "Score published",
    "成績備註": "Score note",
    "繳交時間": "Submitted",
    "學號": "Student ID",
    "點名時間": "Check-in",
    "備註": "Note",
    "檔名": "File name",
    "格式": "Format",
    "位置類型": "Location type",
    "頁／投影片／段落": "Page/slide/section",
    "段落標題": "Section title",
    "教材內容": "Material text",
    "課程簡介": "Introduction",
    "英文簡介": "English introduction",
    "評分方式": "Grading",
    "遲交規則": "Late policy",
    "教師姓名": "Instructor",
    "角色": "Role",
    "課程代碼": "Course code",
    "科目代碼": "Subject code",
    "學分": "Credits",
    "星期": "Weekday",
    "上課時間": "Class time",
    "教室": "Room",
    "配分比例": "Weight (%)",
    "總成績已公布": "Course grade published",
    "已公布總成績": "Published course grade",
    "已公布原始成績": "Published raw grade",
    "測驗編號": "Quiz ID",
    "開放時間": "Opens",
    "滿分": "Max score",
    "作答次數": "Attempt",
    "交卷方式": "Submission method",
    "原因": "Reason",
    "結束時間": "End",
    "完成指標": "Completion rule",

    # Planner tab
    "任務排序": "Task schedule",
    "依已保存的剩餘工時、可用時段、截止時間、學習目標與前置任務產生預計安排；不會修改實際進度。":
        "Plans from saved remaining work, free time, deadlines, learning goals and prerequisites. It never changes saved progress.",
    "規劃日期": "Plan date",
    "本次可用分鐘": "Minutes available now",
    "產生任務排序": "Generate schedule",
    "正在產生任務排序…": "Generating the schedule…",
    "按「產生任務排序」查看今天的預計安排與風險。": "Press “Generate schedule” to see today's planned work and risks.",
    "待辦、時段、日期或可用分鐘已變更，先前的排序已過期。請按「產生任務排序」重新產生。":
        "Tasks, free time, date or minutes changed, so the previous schedule is out of date. Press “Generate schedule” again.",
    "MCP 執行紀錄": "MCP run log",
    "已登錄可用時間": "Registered free time",
    "預計投入": "Planned",
    "本次可排餘額": "Unplanned budget",
    "未安排的任務": "Not scheduled",
    "已逾期。": "Overdue.",
    "截止前已登錄時間不足，缺 {minutes} 分鐘（含較早截止與前置的工作）。":
        "Not enough registered time before the deadline: {minutes} min short (counting earlier deadlines and prerequisites).",
    "欄位": "Columns",
    "性質": "Kind",
    "說明": "Meaning",
    "欄位說明": "What the columns mean",
    "風險提醒": "Risks",
    "預計時段、預計投入、假設執行後剩餘": "Planned time, Planned, Left after plan",
    "預測": "Prediction",
    "本次排程的安排，尚未保存為實際進度。": "This plan's allocation; not saved as actual progress.",
    "已記錄投入、已保存剩餘估計、已保存剩餘工時、狀態、剩餘工作說明、截止":
        "Recorded time spent, Saved remaining estimate, Saved remaining, Status, What is left, Deadline",
    "已保存資料": "Saved data",
    "排程時待辦保存的值；排程不會修改。": "Values saved on the task when the plan was made; planning never changes them.",
    "分析": "Analysis",
    "預計結束是否晚於截止，以及截止前已登錄時間是否足夠；後者與工作負擔分析同一規則，含較早截止與前置的工作。":
        "Whether planned work ends after the deadline, and whether registered time before the deadline is enough "
        "(same rules as the workload analysis, counting earlier deadlines and prerequisites).",
    "排序依據、未安排原因": "Why this order, Why not scheduled",
    "排程規則": "Scheduling rules",
    "排程工具依截止時間、前置任務、重要性與學習目標給出的理由。":
        "Reasons from the scheduling tool, based on deadlines, prerequisites, importance and learning goals.",
    "目前已保存的實際進度": "Saved progress",
    "當時保存的實際進度": "Progress saved at that time",
    "引用第 {number} 則回答的原排程，未重新排程、未修改資料。表中工時與進度是當時保存的值，之後可能已更新。":
        "This is the original plan from answer {number}; nothing was re-planned or changed. Minutes and progress are "
        "the values saved then and may have changed since.",
    "依據：第 {number} 則回答保存的排程工具紀錄；完整內容可在該則回答的來源與工具紀錄查看。":
        "Basis: the scheduling tool record saved with answer {number}; see that answer's tool log for the full record.",
    "我的待辦": "My tasks",
    "初始資料為模擬情境，新增內容會儲存在本機。規劃使用左側設定的情境時間。":
        "Starting data is simulated; anything you add is saved on this computer. Planning uses the scenario time on the left.",
    "任務": "Task",
    "風險": "Risk",
    "截止時間": "Deadline",
    "剩餘分鐘": "Remaining (min)",
    "已做分鐘": "Done (min)",
    "預估分鐘": "Estimate (min)",
    "狀態": "Status",
    "重要性": "Importance",
    "來源": "Source",
    "前置任務": "Prerequisites",
    "未能辨識的前置任務": "Unrecognised prerequisite",
    "風險比較已保存的剩餘工時（含未完成的前置任務）與截止前已登錄的可用時段，截止較早的任務會先占用時間；這是容量檢查，不是排程。":
        "Risk compares saved remaining work (including unfinished prerequisites) with registered free time before "
        "each deadline, earlier deadlines first; it is a capacity check, not a schedule.",
    "已逾期": "Overdue",
    "時間不足": "Not enough time",
    "缺剩餘工時": "Needs estimate",
    "無截止時間": "No deadline",
    "時間足夠": "Enough time",
    "個人": "Personal",
    "小組": "Group",
    "待辦": "To do",
    "進行中": "In progress",
    "等待中": "Waiting",
    "已完成": "Done",
    "低": "Low",
    "中": "Medium",
    "高": "High",
    "新增待辦": "Add task",
    "設定截止時間": "Has a deadline",
    "待辦名稱": "Task name",
    "預估工時（分鐘）": "Estimate (minutes)",
    "任務來源": "Source",
    "截止日期": "Due date",
    "截止時刻": "Due time",
    "請填寫待辦名稱。": "Enter a task name.",
    "編輯待辦、進度與狀態": "Edit task, progress and status",
    "編輯項目": "Task to edit",
    "已確認剩餘工時": "Remaining work is known",
    "保留截止時間": "Has a deadline",
    "任務名稱": "Task name",
    "原估分鐘": "Original estimate (min)",
    "已投入分鐘": "Minutes spent",
    "預估剩餘分鐘": "Minutes remaining",
    "剩餘工作說明": "What is left",
    "任務重要性": "Importance",
    "前置工作": "Prerequisites",
    "任務截止日期": "Due date",
    "任務截止時刻": "Due time",
    "關聯學習目標": "Learning goals",
    "儲存進度": "Save progress",
    "任務狀態": "Status",
    "儲存任務狀態": "Save status",
    "可用時段": "Free time",
    "時段按日期登錄，沒有每週重複規則。": "Slots are entered per date; there are no weekly repeats.",
    "日期": "Date",
    "開始": "Start",
    "結束": "End",
    "分鐘": "Minutes",
    "尚未登錄可用時段，排程與風險檢查需要可用時段。": "No free time registered yet; scheduling and risk checks need it.",
    "可用日期": "Date",
    "開始時刻": "Start time",
    "結束時刻": "End time",
    "新增可用時段": "Add free time",
    "結束時間需晚於開始時間。": "The end time must be after the start time.",
    "移除時段": "Slot to remove",
    "移除選取時段": "Remove slot",
    "{day} {start}–{end}（{minutes} 分鐘）": "{day} {start}–{end} ({minutes} min)",
    "學習目標": "Learning goals",
    "目標": "Goal",
    "優先程度": "Priority",
    "啟用": "Active",
    "新增或修改學習目標": "Add or edit a learning goal",
    "不限課程": "Any course",
    "新增目標": "New goal",
    "選擇目標": "Goal",
    "目標優先程度": "Priority",
    "關聯課程": "Course",
    "啟用目標": "Active",
    "儲存學習目標": "Save goal",
    "將課程作業加入待辦": "Add course assignments to tasks",
    "顯示課程作業與公告": "Show assignments and announcements",
    "目前沒有尚未登錄的課程作業。": "Every course assignment is already in your tasks.",
    "課程作業": "Assignment",
    "原始期限：": "Original due date: ",
    "目前繳交紀錄：": "Submission record: ",
    "核對公告後的截止日期": "Due date after checking announcements",
    "核對公告後的截止時刻": "Due time after checking announcements",
    "個人預估工時（分鐘）": "Your estimate (minutes)",
    "已核對最新公告的期限與繳交方式": "I checked the latest announcements for the deadline and submission method",
    "登錄課程待辦": "Add to tasks",
    "請先核對公告與期限。": "Check the announcements and deadline first.",

    # Plan view (shared by the planner tab; the chat answer stays Chinese)
    "未提供": "not given",
    "無": "none",
    "{minutes} 分鐘": "{minutes} min",
    "依已登錄時段": "registered free time",
    "{date} 預計安排": "Planned for {date}",
    "可試排 {count} 段，共 {minutes} 分鐘。本輪未修改進度或行事曆。": "The proposed plan has {count} blocks totaling {minutes} minutes. Progress and calendar entries are unchanged.",
    "這天沒有登錄可用時段，或已登錄的時段已結束。": "No time slots are registered for this day, or all registered slots have ended.",
    "已有可用時段，但目前沒有符合條件的待辦可排入。": "Time is available, but no eligible tasks can be scheduled.",
    "以下是依已保存待辦產生的計畫。本輪未修改實際進度，也未新增行事曆事件。":
        "A plan built from your saved tasks. It did not change saved progress or add calendar events.",
    "已登錄可用時間 {available} 分鐘；本次預算 {budget}；預計投入 {planned} 分鐘；本次可排餘額 {left} 分鐘。":
        "Registered free time {available} min; budget {budget}; planned {planned} min; unplanned budget {left} min.",
    "「假設執行後剩餘」是預測，尚未保存為實際進度。投入 0 分鐘只表示未記錄投入，不能據此推論從未開始或沒有完成工作；完成狀態另列於表中。":
        "“Left after plan” is a prediction, not saved progress. 0 minutes spent only means none was recorded; "
        "it does not show the task was never started. Completion is the Status column.",
    "依據：本輪排程工具回傳的時段、任務、工時、狀態、排序原因與可用時間；完整識別碼可在來源與工具紀錄查看。":
        "Basis: slots, tasks, minutes, status, reasons and free time returned by the scheduling tool; full IDs are in the tool log.",
    "預計結束晚於截止時間。": "Planned to finish after the deadline.",
    "截止當天仍有未排完工時，存在逾期風險。": "Work is left unscheduled on the due date; it may be late.",
    "{task}：{risk}": "{task}: {risk}",
    "預計時段": "Planned time",
    "（部分）": " (partial)",
    "假設執行後剩餘": "Left after plan",
    "截止": "Deadline",
    "排序依據": "Why this order",
    "重要性：{importance}；前置任務：{dependencies}。{reason}": "Importance: {importance}; prerequisites: {dependencies}. {reason}",
    "{status}；{reason}": "{status}; {reason}",
    "前置任務尚未完成、缺少紀錄或形成循環。": "Prerequisites are unfinished, missing or circular.",
    "任務目前等待中。": "The task is waiting.",
    "缺少預估工時，請補上剩餘分鐘數。": "No estimate; add the remaining minutes.",
    "剩餘工時為零，請確認是否完成或補上後續工作。": "Zero minutes remain; mark it done or add the remaining work.",
    "剩餘可用時間不足。": "No free time left in this plan.",
    "本次日期之後（{start}）至截止前，已登錄可用 {registered} 分鐘；本任務目前需 {needed} 分鐘。":
        "From {start} until the deadline, {registered} min of free time is registered; this task needs {needed} min.",
    "若留待之後處理，已登錄時段不足。": "If left for later, the registered time is not enough.",
    "尚未驗證其他任務共用時段及前置工作，不能保證截止前可完成。":
        "Shared time with other tasks and prerequisites are not checked, so finishing on time is not guaranteed.",
    "已保存剩餘工時": "Saved remaining",
    "未安排原因": "Why not scheduled",
    "已記錄投入": "Recorded time spent",
    "已保存剩餘估計": "Saved remaining estimate",
    "本次沒有可排入的任務。": "No task could be scheduled.",
    "沒有未安排的待辦。": "Every task was scheduled.",
    "無已登錄任務": "No tasks",
    "剩餘 {minutes} 分鐘": "{minutes} min left",
    "剩餘工時待確認": "remaining work unknown",
    "已投入 {minutes} 分鐘": "{minutes} min spent",
    "截止 {time}": "due {time}",
    "（{details}）": " ({details})",
    "；": "; ",
    "（同名第 {number} 筆）": " (same name #{number})",
    "（另一筆）": " (another)",
}

# Backend messages are written in Chinese. Translate the known sentences; anything
# left untranslated is shown in full rather than half-translated.
MESSAGE_PATTERNS = [(re.compile(pattern), replacement) for pattern, replacement in [
    (r"Workers AI 在 ([0-9.]+) 秒內未收到完整回應。", r"Workers AI did not return a complete response within \1 seconds. "),
    (r"Cloudflare 憑證檢查逾時（([0-9.]+) 秒），請確認網路後重試。", r"Cloudflare credential check timed out after \1 seconds. Check your network and try again."),
    (r"Cloudflare Workers AI 回傳 HTTP (\d+)。", r"Cloudflare Workers AI returned HTTP \1. "),
    (r"模型服務回傳 HTTP (\d+)。", r"The model service returned HTTP \1. "),
    (r"Cloudflare 回傳 HTTP (\d+)。", r"Cloudflare returned HTTP \1. "),
    (r"請等待 (\d+) 秒後再試。", r"Wait \1 seconds and try again. "),
    (r"原因未能判定（(\w+)）；", r"cause undetermined (\1); "),
    (r"MCP 工具 (\w+) 執行失敗，請檢查輸入與資料。", r"MCP tool \1 failed; check the input and data."),
]]
MESSAGE_SENTENCES = {
    "這是本機等待上限，原因尚未確認；可調整「單次請求等待上限（秒）」後手動重試。":
        "This is the local wait limit; the cause is unconfirmed. Adjust Per-request timeout and retry manually.",
    "今日 Workers AI 免費額度已用完（3036），台灣時間 08:00 重置。":
        "Today's Workers AI free allowance is exhausted (3036); it resets at 08:00 Taiwan time.",
    "Workers AI 推論容量已滿（3040），請稍後再試。":
        "Workers AI inference capacity is full (3040); try again later.",
    "Cloudflare 服務端已回報請求逾時，延長本機等待上限不一定能解決。":
        "Cloudflare reported a server-side request timeout; increasing the local timeout may not resolve it.",
    "請確認 Cloudflare token 與 Workers AI 權限。": "Check the Cloudflare token and Workers AI permissions.",
    "請確認帳戶範圍、Workers AI 權限及模型是否開放給 Workers Free。":
        "Check account scope, Workers AI permissions, and model availability on Workers Free.",
    "請確認 Workers Free 方案及可用免費額度。": "Check the Workers Free plan and remaining free allowance.",
    "請確認 Workers AI 每日免費額度與頻率限制，稍後再試。":
        "Check Workers AI daily free allowance and rate limits, then try again later.",
    "請確認模型、帳戶權限與 Workers AI 服務狀態。": "Check the model, account permissions, and Workers AI service status.",
    "無法連線 Ollama。": "Cannot connect to Ollama: ",
    "原因未能判定；": "cause undetermined; ",
    "請稍候再試。": "Try again shortly. ",
    "頻率限制由伺服器控制。": "The server controls the rate limit.",
    "請確認 ZeroTier 已連線，並請負責人檢查閘道與 VPN 防火牆。":
        "check that ZeroTier is connected and ask the owner to check the gateway and VPN firewall.",
    "這台電腦的 Python 使用系統代理伺服器連線但失敗；請確認代理／VPN 軟體正在執行，或關閉系統代理後重開介面。":
        "Python on this computer used the system proxy and failed; make sure the proxy/VPN app is running, "
        "or turn off the system proxy and restart the app.",
    "找不到主機（DNS）；請確認網址拼字與目前入口，或改用其他網路／DNS。":
        "host not found (DNS); check the URL and current entry, or try another network/DNS.",
    "HTTPS 憑證驗證失敗；防毒軟體或公司網路可能攔截 HTTPS，請關閉 HTTPS 掃描或改用其他網路。":
        "HTTPS certificate check failed; antivirus or a company network may intercept HTTPS. "
        "Turn off HTTPS scanning or switch networks.",
    "HTTPS 連線失敗；請關閉 VPN、代理或防毒 HTTPS 掃描後再試。":
        "HTTPS connection failed; turn off VPN, proxy or antivirus HTTPS scanning and try again.",
    "連線被拒絕；本機請確認 ollama serve 正在執行，遠端請確認目前入口。":
        "connection refused; locally, check that ollama serve is running; remotely, check the current entry.",
    "連線被中途中斷；通常是 VPN、防毒軟體或防火牆切斷連線，請暫時關閉後重試或改用其他網路。":
        "connection cut off, usually by a VPN, antivirus or firewall; turn it off temporarily or switch networks.",
    "網路無法到達；請確認這台電腦已連上網際網路，或關閉 VPN 後再試。":
        "network unreachable; check that this computer is online, or turn off the VPN.",
    "防火牆或安全軟體禁止 Python 連線；請允許 Python 存取網路後再試。":
        "a firewall or security app blocks Python; allow Python network access and try again.",
    "本機請確認 ollama serve，遠端請確認網路並向負責人取得目前入口。":
        "locally, check ollama serve; remotely, check the network and ask the owner for the current entry.",
    "API base URL 需為有效 HTTP(S) 網址，不可包含帳密、金鑰或 query string。":
        "The API base URL must be a valid HTTP(S) URL without credentials, keys or a query string.",
    "API key 不可放在 URL 中，請只填入金鑰欄位。": "Never put the API key in the URL; use the key field only.",
    "API base URL 需包含 /v1。": "The API base URL must include /v1.",
    "含 API key 的遠端連線必須使用 HTTPS；只有 localhost／loopback 與指定 ZeroTier 閘道可使用 HTTP。":
        "Remote connections with an API key must use HTTPS; only localhost/loopback and the designated ZeroTier gateway may use HTTP.",
    "API key 格式無效，請重新貼上金鑰。": "The API key format is invalid; paste the key again.",
    "服務不接受此請求參數；若已設定思考模式，請改回「模型預設」或確認 Ollama 版本支援 reasoning_effort。":
        "The service rejected the request parameters; if you set a thinking mode, switch back to Model default "
        "or check that Ollama supports reasoning_effort.",
    "請確認 API key（CLI 為 OLLAMA_API_KEY）是否正確。": "Check the API key (OLLAMA_API_KEY for the CLI).",
    "請確認 API key 的存取權限。": "Check the API key's access rights.",
    "請確認模型名稱存在、網址包含 /v1，或向負責人取得目前入口。":
        "Check that the model exists and the URL includes /v1, or ask the owner for the current entry.",
    "遠端入口或模型服務無法使用，請聯絡負責人。": "The remote entry or model service is unavailable; contact the owner.",
    "服務忙碌，請等待其他請求結束後再試。": "The service is busy; wait for other requests to finish.",
    "遠端入口已失效或離線，請向負責人取得目前入口。": "The remote entry has expired or is offline; ask the owner for the current one.",
    "服務要求重新導向；為保護金鑰不會轉送，請取得正確入口。":
        "The service asked for a redirect; the key is not forwarded, so get the correct entry.",
    "請確認服務狀態與目前入口。": "Check the service status and current entry.",
    "模型回應逾時，請稍後重試或聯絡負責人確認模型執行狀況。":
        "The model timed out; try again later or ask the owner to check the model. ",
    "模型回應逾時，請稍後重試。": "The model timed out; try again later. ",
    "模型服務未回傳有效 JSON，遠端入口可能失效，請確認目前入口。":
        "The model service did not return valid JSON; the remote entry may have expired.",
    "模型服務回傳格式錯誤。": "The model service returned an unexpected format.",
    "模型清單格式錯誤。": "The model list has an unexpected format.",
    "請填入 ollama list 顯示的完整模型名稱。": "Enter the full model name shown by ollama list.",
    "模型沒有回傳文字回答。": "The model returned no text.",
    "模型已耗盡輸出預算，但尚未產生可顯示的回答；請取消或提高自訂上限，並檢查模型上下文容量。":
        "The model used up its output budget before producing an answer; remove or raise the limit and check the context size.",
    "無法連線本機 MCP，請確認套件已安裝且資料檔可讀取。":
        "Cannot connect to the local MCP; check that packages are installed and data files are readable.",
    "MCP 連線中斷，請重新執行本機工具服務。": "The MCP connection dropped; restart the local tool service.",
    "MCP 連線已關閉，本次操作未取得結果。": "The MCP connection closed before this operation returned.",
    "本機 MCP 操作失敗，請確認輸入、資料與套件安裝。": "The local MCP operation failed; check the input, data and packages.",
    "MCP 沒有提供此工具。": "MCP does not offer this tool.",
    "無法讀取已記住的連線設定，請清除連線後重新輸入。":
        "Cannot read the remembered connection; clear the connection and enter it again.",
    "無法記住連線設定，請重新輸入。": "Cannot remember the connection; enter it again.",
    "無法記住連線設定，請確認本機使用者資料夾可寫入。":
        "Cannot remember the connection; check that your user folder is writable.",
    "無法清除已記住的連線設定，請確認本機使用者資料夾可寫入。":
        "Cannot clear the remembered connection; check that your user folder is writable.",
    "無法開啟聊天儲存空間，請確認資料夾可寫入。": "Cannot open chat storage; check that the folder is writable.",
    "無法讀寫聊天紀錄，請確認儲存空間可用後重試。": "Cannot read or write chats; check storage and try again.",
    "找不到此聊天室，可能已在另一個分頁刪除。請重新選擇聊天室。":
        "This chat was not found; it may have been deleted in another tab. Choose a chat again.",
    "此聊天室已在另一個分頁更新。請重新載入並確認最新對話後再送出。":
        "This chat was updated in another tab. Reload and check the latest messages before sending.",
    "聊天室名稱需為 1 至 120 個字。": "Chat names must be 1 to 120 characters.",
    "資料已被其他操作更新，請重新讀取後再修改。": "The data was changed by another operation; reload before editing.",
    "前置任務需屬於目前學生，且不能是任務本身。": "Prerequisites must be this student's tasks and not the task itself.",
    "前置任務不能形成循環。": "Prerequisites cannot form a cycle.",
    "預估工時需大於零。": "The estimate must be more than zero.",
    "請填寫待辦名稱。": "Enter a task name.",
    "結束時間需晚於開始時間。": "The end time must be after the start time.",
    "時間需包含時區。": "Times need a time zone.",
}
CJK = re.compile(r"[　-ヿ一-鿿＀-￯]")


def default_language():
    try:
        record = json.loads(LANGUAGE_PATH.read_text(encoding="utf-8"))
        saved = record.get("language") if isinstance(record, dict) else None
        if isinstance(saved, str) and saved in LANGUAGES:
            return saved
    except (OSError, ValueError):
        pass
    value = os.getenv("TRONCLASS_UI_LANGUAGE", "en")
    return value if value in LANGUAGES else "en"


def save_language(language):
    if language not in LANGUAGES:
        raise ValueError("Unsupported interface language")
    LANGUAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=LANGUAGE_PATH.parent,
                                         prefix="ui-language-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"language": language}, handle)
        temporary.replace(LANGUAGE_PATH)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def current_language():
    import streamlit as st
    value = st.session_state.get("ui_language")
    return value if value in LANGUAGES else default_language()


def tr(text, lang=None, **values):
    lang = lang or current_language()
    template = EN.get(text, text) if lang == "en" else text
    return template.format(**values) if values else template


def tr_joined(text, lang=None, separator="；"):
    """A line made of known phrases, such as the verification line: each phrase is translated on its own."""
    lang = lang or current_language()
    if lang != "en" or not text:
        return text
    return "; ".join(EN.get(part, part) for part in text.split(separator))


def tr_message(text, lang=None):
    """Translate a backend message when every part is known; otherwise keep it whole."""
    lang = lang or current_language()
    if lang != "en" or not text or not CJK.search(text):
        return text
    if text in EN:
        return EN[text]
    translated = text
    for pattern, replacement in MESSAGE_PATTERNS:
        translated = pattern.sub(replacement, translated)
    for source in sorted(MESSAGE_SENTENCES, key=len, reverse=True):
        translated = translated.replace(source, MESSAGE_SENTENCES[source])
    if CJK.search(translated):
        return f"{text} (message in Chinese)"
    return translated.strip()


def duration(minutes, lang=None):
    lang = lang or current_language()
    hours, rest = divmod(int(minutes), 60)
    if lang == "en":
        return f"{hours} h {rest} min" if hours else f"{rest} min"
    return f"{hours} 小時 {rest} 分" if hours else f"{rest} 分鐘"
