# TronClass 課業助理：Streamlit + SQLite + Ollama / Cloudflare Claude

依《期中報告討論整理：AI 語言模型系統整合》建立的 System 1 基礎程式。聊天頁與自動測試共用 `answer()`，從 SQLite 讀出目前學生可見的完整資料，再交給單一模型；唯一例外是對話開頭的純寒暄，直接回覆固定招呼（見「回應延遲」）。公告改期、作業欄位未更新、討論區非官方資訊等情境原樣保留，供測試觀察模型表現。

期中維持「單一 LLM + 基本 prompt + 資料」，尚未加入 MCP、RAG、Coordinator、驗證 agent 或自動更正答案。這些模組可於期末接入既有介面。

## 本次交付與 Ollama 接手

已完成 Streamlit 聊天／資料查詢、SQLite 唯讀資料層、可替換的模型 adapter、批次測試入口，以及程式整合測試。2026-10-30 已在學校虛擬機驗證 Ollama 模型 API 的 GPU 推論、HTTPS 連線與金鑰保護；這不代表完整課業問答正確率已驗證。目前 Cloudflare Claude 的實測則因帳戶餘額不足回傳 HTTP 402，不代表已完成模型回答驗證。

Ollama 負責人可先指定已安裝模型，再啟動同一個介面。遠端共用模型請依下方介面步驟輸入網址與金鑰；CLI／批次評估仍可使用 `OLLAMA_BASE_URL` 與 `OLLAMA_API_KEY`。以下為本機啟動範例：

```powershell
$env:LLM_PROVIDER = "ollama"
$env:OLLAMA_BASE_URL = "http://localhost:11434/v1"
$env:OLLAMA_MODEL = "填入 ollama list 顯示的完整名稱"
.venv\Scripts\python.exe -m streamlit run app.py
```

模型 HTTP 串接集中在 `tronclass/llm.py`，System 1 流程及基本 prompt 分別在 `tronclass/system1.py`、`prompts/system1.txt`；前端透過 `tronclass/factory.py` 呼叫共用契約。正式 AI 測試題尚需由目前 3 題示例擴充至 15–20 題，每題重複 5–10 次，並人工整理 Verification Log。

## 共用學校虛擬機的 Ollama API

組員在自己的電腦執行本專案，SQLite 查詢、Streamlit 介面與 Python 流程仍在組員電腦；模型推論經 **WireGuard VPN → portproxy → 現有 API 閘道 → Ollama** 交給學校虛擬機的 GPU。虛擬機有固定公開 IP，但 API 只透過 VPN 位址提供；WireGuard、Ollama 與 API 閘道由虛擬機負責人維持運作。組員需安裝 WireGuard，不用安裝 Ollama、下載模型或登入 Cloudflare。

### 組員設定

#### 從 Streamlit 介面連線（建議）

1. 從 [WireGuard 官方網站](https://www.wireguard.com/install/)安裝 WireGuard，匯入負責人**私下提供的個人設定檔**，啟用連線。每人使用自己的設定檔；設定檔內含私鑰，不得提交 Git、共用給其他人或貼到公開 README、issue、PR、截圖與聊天紀錄。
2. 在自己電腦的專案資料夾**雙擊 `Start-App.bat`**。第一次會自動建立 `.venv` 並安裝套件（約一兩分鐘，需要網路與 Python 3.11 以上；沒有 Python 時視窗會提示下載位置），之後雙擊會直接開啟瀏覽器。介面只在你自己的電腦提供：優先使用 `http://localhost:8501`，連接埠被占用時依序改用 8502、8503 等，以視窗顯示並自動開啟的實際網址為準。使用時保持黑色視窗開啟，關閉視窗即停止。啟動檔不讀取也不設定任何金鑰。熟悉指令者仍可依下方「啟動」手動執行；XAMPP 不負責啟動它。若透過有網路限制的執行環境啟動，外連仍會受該環境限制，請回到自己電腦直接雙擊啟動。
3. 頁面開啟時已預設「模型服務」**Ollama**、「Ollama 連線方式」**遠端 Ollama API**，不需另外點選；底層仍使用 `provider=ollama`。這個介面預設不受 `LLM_PROVIDER` 或 `[app] provider` 影響，這兩項設定仍用於 CLI／批次評估；要用本機 Ollama 或 Cloudflare 時在左側切換即可。
4. 確認 WireGuard 已連線後，在 **API base URL** 填入 `http://10.213.47.1:8080/v1`，必須包含 `/v1`。WireGuard 已加密 VPN 傳輸，此開發者指定的固定 VPN 位址可用 HTTP 加金鑰；其他含金鑰的遠端連線仍必須使用 HTTPS（localhost／loopback 可用 HTTP）。網址不可包含金鑰、帳密、query string 或 fragment，也不要填伺服器公開 IP。
5. 在遮蔽的 **API key** 欄位輸入負責人私下提供的金鑰（公開示例：`fake-team-key-do-not-use`）。金鑰只留在目前 Streamlit session，不會存檔或修改全域環境變數；介面不會自動讀取 `OLLAMA_API_KEY`。
6. **模型名稱** 唯讀顯示 `tronclass-system1:latest`，遠端模式沒有模型輸入框或下拉選單，一般組員只需設定 API 網址與 API key。按 **檢查連線** 後會查詢 `/models` 並確認該模型存在；不存在就顯示明確錯誤，不會改用其他模型。畫面 rerun 不會自動查詢清單。
7. 檢查成功後送出課業問題。檢查連線與問答共用目前網址、金鑰及固定模型設定，請求由 Python 後端發送，仍使用 `stream=false`。切換網址、金鑰或連線方式會清除過期連線狀態、模型清單及原對話，需重新檢查。清單存在只代表服務列出該模型，實際推論仍需送出問題驗收。
8. 使用完畢按 **清除連線／金鑰**，移除遠端網址、金鑰與對話，唯讀模型名稱保留。session 結束後需重新輸入。切換到 **本機 Ollama** 可連接沒有金鑰的本機服務，仍可手動輸入或從模型清單選擇模型；原有 **Cloudflare → Claude** 的模型設定與憑證功能保留。

遠端模型的唯一執行設定來源是 `tronclass/config.py` 的 `REMOTE_OLLAMA_MODEL`。開發者要調整部署模型時只修改此常數並重新啟動 Streamlit；介面顯示、連線檢查與問答都引用這個值，不受 `OLLAMA_MODEL` 或舊 session 模型欄位覆寫。此為介面使用設定，API 閘道不新增模型限制，仍只負責既有頻率限制及安全保護。CLI／本機 Ollama 仍可使用 `OLLAMA_MODEL`。

HTTP 例外的唯一設定來源是同檔的 `WIREGUARD_GATEWAY_URL`，不可由環境變數或 UI 覆寫。只有 scheme、host、port 全部相同才符合例外；同 IP 不同 port、其他私有 IP 或主機都不接受 HTTP 加金鑰，既有 `/v1` 與 URL 安全檢查仍適用。UI 的 API base URL 欄位只是選擇連線目標，不能增加 HTTP 例外。

若缺少設定，依欄位提示補齊。無法連線或逾時時，先確認 WireGuard 已連線，再請負責人檢查閘道；HTTP 401 請確認金鑰，404 請確認完整模型名稱與 `/v1`，429 請依 `Retry-After` 提示等待，頻率限制由伺服器控制。為保護金鑰，程式不跟隨重新導向，請使用正確 API 入口。

#### CLI／環境變數方式（保留相容性）

先取得已包含本節金鑰支援的專案版本；如果先前手動套用過 `tronclass-api-key.patch`，請先檢查自己的 diff，勿重複套用。依下方「啟動」建立 Python 3.11 以上的 `.venv` 並安裝依賴，再私下取得個人 WireGuard 設定檔與 API key，先連線 VPN：

| 項目 | 範例／說明 |
|---|---|
| API base URL | `http://10.213.47.1:8080/v1`，需先連上 WireGuard 並包含 `/v1` |
| 模型名稱 | 本次部署為 `tronclass-system1:latest`，由 `qwen3:8b` 建立，context 設為 32768 |
| API key | 負責人提供的組員存取金鑰，不是 WireGuard 私鑰、Cloudflare token 或 Ollama 雲端金鑰 |

CLI／批次評估可在專案根目錄的同一個 PowerShell 設定：

```powershell
$env:LLM_PROVIDER = "ollama"
$env:OLLAMA_BASE_URL = "http://10.213.47.1:8080/v1"
$env:OLLAMA_MODEL = "tronclass-system1:latest"
# 將金鑰貼在密碼欄，避免把它直接寫進命令歷史。
$apiCredential = Get-Credential -UserName "api" -Message "請在密碼欄貼上組員 API key"
$env:OLLAMA_API_KEY = $apiCredential.GetNetworkCredential().Password

# 先測模型清單；後續批次命令請參考下方「批次 AI 測試」。
Invoke-RestMethod "$env:OLLAMA_BASE_URL/models" -Headers @{Authorization = "Bearer $env:OLLAMA_API_KEY"}
```

以上環境設定保留給 CLI／批次評估使用；Streamlit 請依上方介面步驟輸入網址與金鑰，再按「檢查連線」。啟動器開啟的 `localhost` 網址是組員自己的介面，不是虛擬機 API；連接埠以啟動視窗顯示為準。程式會在模型清單與問答請求都加上 `Authorization: Bearer ...`；CLI 金鑰從環境讀取，介面金鑰由目前 session 注入，不放入 `Settings`、模型 metadata 或匯出紀錄。本機無驗證的 Ollama 不需要金鑰。

WireGuard 只提供到學校虛擬機的 VPN 連線，`LLM_PROVIDER` 仍是 `ollama`；下方「Cloudflare → Claude」是另一種由雲端模型運算、使用不同憑證與計費的服務。

### 虛擬機負責人的啟動、停用與換金鑰

API 閘道只做金鑰驗證、路徑保護與每分鐘頻率限制，不限制已安裝模型、輸出 token、上下文、訊息長度或工具呼叫參數。OpenAI 相容的 `tools`、`tool_calls`、工具訊息與生成參數會原樣轉送；模型及 Ollama 自身的限制仍適用。MCP 工具由組員的 client 執行，這個模型 API 不提供虛擬機的 shell 或檔案操作。

虛擬機端需要 PowerShell 7、Python 3.11 以上與 WireGuard。Ollama 只監聽 loopback 的 11434，現有閘道只監聽 `127.0.0.1:11435`；不要改成 `0.0.0.0`、公開 IP 或 VPN IP，也不要對外開放 11434／11435。VPN 的 TCP 8080 由 Windows portproxy 接收，轉到 loopback 閘道。

#### WireGuard、portproxy 與防火牆（管理員設定）

1. 在虛擬機安裝並啟用 WireGuard 伺服器，VPN 位址為 `10.213.47.1`，監聽 **UDP 51820**。個人 peer 的連線端點使用 `<伺服器公開 IP>:51820`，每位組員使用獨立私鑰與 VPN 位址；路由須可到達 `10.213.47.1`。伺服器與個人設定檔、私鑰一律放在 repo 外，以私密管道交付，不得提交或貼到公開處。本文件不存放實際公開 IP、金鑰或 WireGuard 設定檔。
2. 以管理員 PowerShell 檢查既有 portproxy；**已正確設定就保留，不重複新增**。只在尚未設定時新增下列規則；若原規則有誤，先修正該規則的監聽位址與目的地，不要建立任何監聽所有介面或公開 IP 的規則：

```powershell
netsh interface portproxy show v4tov4
# 僅首次新增；listenaddress 必須是 WireGuard VPN 位址。
netsh interface portproxy add v4tov4 listenaddress=10.213.47.1 listenport=8080 connectaddress=127.0.0.1 connectport=11435 protocol=tcp
```

portproxy 的 `listenaddress` 指定接收介面，`connectaddress` 指定轉送目的地；可參考 [Microsoft portproxy 說明](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface)。

3. Windows 防火牆針對本服務僅開 **UDP 51820**，以及**目的地為 VPN 位址、來源限實際 VPN 網段的 TCP 8080**。先檢查現有規則；正確的規則不用重建，既有允許任意來源的 8080／11434／11435 規則須停用或縮限。以下僅供尚未建立規則時使用，將 `<VPN 網段/CIDR>` 換成實際私有 VPN 網段；不要直接照貼佔位字，也不要將來源改成 Any。學校／上游防火牆對本服務只需允許到 `<伺服器公開 IP>` 的 UDP 51820，不開公網 TCP 8080、11434 或 11435：

```powershell
New-NetFirewallRule -DisplayName "TronClass WireGuard UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 51820 -Profile Any
New-NetFirewallRule -DisplayName "TronClass API from VPN" -Direction Inbound -Action Allow -Protocol TCP -LocalAddress 10.213.47.1 -LocalPort 8080 -RemoteAddress "<VPN 網段/CIDR>" -Profile Any
```

`LocalAddress` 與 `RemoteAddress` 限制可參考 [Microsoft 防火牆規則說明](https://learn.microsoft.com/en-us/powershell/module/netsecurity/new-netfirewallrule)。啟動腳本不修改 WireGuard、portproxy 或防火牆；既有 SSH、SMB、系統服務與更新仍由虛擬機／學校管理員維護。

#### 啟動、驗證與停用閘道

在專案根目錄執行：

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-gateway.txt
# 第一次或要撤銷舊金鑰時使用 -RotateKey。
.\tools\Start-SharedOllamaApi.ps1 -RotateKey -RequestsPerMinute 30
```

啟動腳本先確認 Ollama 與閘道都只監聽 loopback，檢查帶金鑰的模型清單請求成功、匿名請求回傳 401，僅啟動及檢查閘道，不再建立外部入口，也不產生 `endpoint.txt`。任何啟動步驟失敗都會停止此次建立的程序。金鑰不出現在程序參數、終端輸出或存取 log。舊參數 `-LocalOnly` 與 `-CloudflaredPath` 保留接受，但均不再有作用。

- 私有狀態目錄是 `$env:LOCALAPPDATA\TronClassOllamaAPI`，不在 Git checkout 裡；ACL 僅授權目前 Windows 使用者與 SYSTEM。管理員或已取得同一使用者權限的程式仍可能讀取，這不是整台虛擬機的安全保證。
- 在狀態目錄的 `api-key.txt` 取得金鑰，私下交給組員；API base URL 固定填 `http://10.213.47.1:8080/v1`，不使用舊入口檔。金鑰、WireGuard 設定檔與私鑰不得提交或公開；程序狀態與 log 也不要貼到公開處。
- 連上 VPN 的組員可先執行 `Test-NetConnection 10.213.47.1 -Port 8080`，再於介面填入網址與金鑰，按「檢查連線」。VPN 內匿名存取 `/v1/models` 仍須回 401；金鑰正確才回模型清單。最後送出一題問題驗證推論，與自動化 mock 測試分開。
- 預設所有組員共用 **30 次／滑動 60 秒**，模型清單與問答都計入；超過時回傳 `429` 與 `Retry-After`。沒有每小時配額或同時執行數限制；單次複雜任務仍可能消耗大量 GPU／記憶體，請觀察壓力測試。
- 調整頻率：先停止再以 `Start-SharedOllamaApi.ps1 -RequestsPerMinute 120` 啟動；不帶 `-RotateKey` 會保留金鑰。限制由虛擬機端設定，client 不能自行提高。重啟會重置記憶體中的計數。
- 緊急停止：執行 `.\tools\Stop-SharedOllamaApi.ps1`，只停止記錄且啟動時間匹配的程序，本機 Ollama 保留。停止閘道不會停用 WireGuard、portproxy 或防火牆規則；需撤銷個別 VPN 存取時，由負責人移除該 peer。
- 金鑰疑似外洩：先停止，再以 `-RotateKey` 啟動，私下重新發送新 API key；固定 VPN 網址不變。若 WireGuard 私鑰或個人設定檔外洩，另撤銷對應 peer 並重新配發，不能只換 API key。只刪 README 或把 repo 改私人不會撤銷憑證。
- 虛擬機、WireGuard 與閘道需持續運作；本腳本不設定開機自動啟動。組員與負責人皆不得用未獲授權的真實學生資料測試。
- 對外只提供帶金鑰的 `GET /v1/models` 與 `POST /v1/chat/completions`；管理 API、docs、其他路徑、query 憑證及帶 Origin 的瀏覽器跨站請求都被拒絕。不跟隨上游重新導向、不把組員金鑰轉送給 Ollama，也不回傳上游錯誤細節。
- 問答下載及批次 JSONL／CSV 改記 `connection`（WireGuard 為 `remote_wireguard`），不記錄真實 `base_url`；設定中的 DB／prompt 路徑只輸出檔名，模型與其他實驗參數保留。這不會清除過去匯出的檔案，也不會遮蔽使用者自己寫進問題或答案的內容。

| 症狀 | 處理方式 |
|---|---|
| VPN 未連線／無法連線 Ollama | 先確認 WireGuard 已啟用、有近期握手，且個人設定檔包含到 `10.213.47.1` 的路由；無握手時請負責人檢查 `<伺服器公開 IP>:51820`、UDP 51820 與 peer 設定，不要停用 VPN 後直接連公開 IP |
| VPN 已連線但 TCP 8080 不通 | 負責人確認 WireGuard 介面、portproxy 的 VPN 監聽位址與 loopback 轉送目的地、限 VPN 網段的 Windows 防火牆規則，以及閘道是否啟動；程式會自動對指定 WireGuard 位址略過所有代理，依作業系統路由直接連線 |
| HTTP 401 | 已到達閘道但金鑰缺少或錯誤；介面更新 API key 欄位，CLI 確認 `OLLAMA_API_KEY`；換金鑰後重新取得，不要在錯誤回報貼金鑰 |
| HTTP 429 | 按 `Retry-After` 等待；模型清單也計入次數，大量測試由負責人調高頻率，client 不自動重試 |
| HTTP 404 | 確認網址含 `/v1`、固定模型存在、路徑屬於允許的 API |
| HTTP 502 | 負責人檢查 loopback Ollama 與閘道，不要開放原生 Ollama 或管理 API |
| 逾時、模型繁忙或任務太長 | 先依提示「請確認 WireGuard 已連線」檢查 VPN，再檢查閘道、GPU／Ollama、模型 context 與 client timeout；閘道不額外限制生成長度，不自動補送模型請求 |
| 其他 HTTPS／本機入口顯示連線原因 | 依安全錯誤提示檢查系統代理、DNS、HTTPS 憑證或防火牆；回報僅附錯誤類型，勿附網址、金鑰、代理位址或 WireGuard 設定檔 |

## Cloudflare → Claude

介面左側可切換 **Cloudflare → Claude** 與 **Ollama**（本機或遠端），不需改動 System 1、SQLite 或測試題。Cloudflare 使用帳戶 REST API 的 Anthropic Messages 格式，預設模型為 `anthropic/claude-haiku-4.5`。底層 adapter 會把共用 messages 中的 system 訊息移到 Anthropic 的 `system` 欄位，其餘對話順序保持一致。

將 `.streamlit/secrets.example.toml` 複製為 `.streamlit/secrets.toml`，只在本機填入帳戶 ID 與 token。該檔已被 Git 忽略；金鑰不放在 `Settings`、模型 metadata 或匯出紀錄中。環境變數可覆寫同名設定，程式不會自動讀取上層 `.env`。

```toml
[app]
provider = "cloudflare"

[cloudflare]
CLOUDFLARE_ACCOUNT_ID = "填入帳戶 ID"
CLOUDFLARE_API_TOKEN = "只在本機填入 token"
CLOUDFLARE_MODEL = "anthropic/claude-haiku-4.5"
```

端點由帳戶 ID 組成 `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/messages`；未指定 `CLOUDFLARE_GATEWAY_ID` 時使用帳戶的 default Gateway。這條路徑使用 Cloudflare token，第三方模型透過 Unified Billing 計費，需 Workers AI Read 權限與可用 credits。[Cloudflare 官方 REST API 說明](https://developers.cloudflare.com/ai-gateway/usage/rest-api/)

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

學生可見資料約 4 萬字元，並非 token 數；還需加上 prompt、歷史訊息及輸出空間。請依模型 tokenizer、支援長度與硬體設定足夠的 context，確認服務實際載入的 context，避免把輸入截斷造成的故障誤當模型推理錯誤。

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

**寒暄快速回覆。** 對話第一句且整句只由固定寒暄詞組成（例如「你好」「嗨」「hello」「早安」，可夾標點或空白）時，System 1 直接回覆固定招呼，不讀取課程資料、不呼叫模型。判斷是 `tronclass/system1.py` 的 `GREETINGS` 固定詞集比對，不另外請模型分類。以下仍走原本完整流程：

- 「你好，幫我算各科成績」「hello, 作業三何時截止？」等混合需求。
- 「你好嗎」「你好像算錯了」等只是包含「你好」的句子。
- 已有對話歷史時的任何訊息（可能指涉前文）。

快速回覆的紀錄為 `route=greeting`、`model_called=false`，`usage`、`finish_reason`、模型往返時間皆為 null，不填虛構的 token 用量。其他問題的資料範圍、可查課程、模型與輸出長度設定都不變。

**思考模式（Ollama）。** 左側「思考模式」可選「模型預設／關閉／開啟」；CLI 用 `OLLAMA_THINKING=default|off|on`，空白為 `default`。

| 選項 | `/v1/chat/completions` 請求 |
|---|---|
| 模型預設（預設） | 不送任何思考參數，沿用模型設定；本專案的 qwen3 衍生模型預設會思考 |
| 關閉 | `reasoning_effort: "none"` |
| 開啟 | `reasoning_effort: "medium"`；只支援開／關的模型視為開啟，有分級的模型選 medium |

依據 [Ollama OpenAI 相容 API](https://docs.ollama.com/api/openai-compatibility) 的 `reasoning_effort`，並已在近期版本的本機 Ollama 實測：`none` 時不再回傳思考內容。原生 `/api/chat` 的 `think` 欄位不適用於 `/v1`（實測會被忽略），也不使用其他服務的 `enable_thinking`。舊版 Ollama 可能不支援 `reasoning_effort`；若回傳 HTTP 400，介面會提示改回「模型預設」，不會自動重試。`ollama show <模型>` 可確認模型是否有 thinking 能力。Cloudflare Claude 沒有此設定。

程式不靠隱藏思考文字來假裝關閉思考。只記錄服務回傳的思考內容長度 `reasoning_characters`；服務沒回傳該欄位時為 null，代表未知。選「關閉」卻仍收到思考內容時，介面會警告。思考內容不顯示、不匯出。關閉思考可能影響跨課程計算等複雜題的品質，請用相同題目比較後再決定。遠端連線時參數由閘道原樣轉送，能否生效取決於虛擬機上的 Ollama 版本，需依下方步驟在虛擬機確認。

**測量欄位。** 每次回答的 metadata 記錄：

- `timing.preparation_seconds`：讀取 SQLite、組 prompt。
- `timing.model_request_seconds`：模型 HTTP 往返，包含網路／VPN、排隊、模型載入、prompt 處理、思考與生成；client 無法再細分，**不等於思考時間**。
- `timing.total_seconds`，以及服務實際回傳的 `usage`、`finish_reason`、`reasoning_characters`。

服務沒有提供的欄位保留 null，不自行估算。介面在回答下方顯示這些值；批次 CSV 新增 `route`、`model_called`、`thinking`、`preparation_seconds`、`model_request_seconds`、`prompt_tokens`、`completion_tokens`、`reasoning_characters`，空白代表未知或不適用。課程資料約 39,572 字元（字元數，不是 token 數）；實際 token 數以服務回傳的 `prompt_tokens` 為準。

**人工效能比較。** 會實際呼叫模型，不屬於自動測試：

```powershell
$env:OLLAMA_MODEL = "tronclass-system1:latest"
.venv\Scripts\python.exe -m evaluation.latency --thinking default off --repeat 2
```

依序比較寒暄、單科查詢、跨課程計算、多輪追問四種情境。每行 JSON 只含耗時、token 與字元數，不印網址、金鑰、回答或課程內容。遠端每次模型請求都計入每分鐘 30 次限制，請把 `--repeat` 設小。各情境共用課程資料前綴；模型仍載入時，後續請求可能沿用 Ollama 的 prompt 快取，第一個完整請求通常較慢。請重複數次，並比較相同位置的結果。

在執行 Ollama 的機器上連 localhost 時可加 `--native`：改以原生 `/api/chat` 送出相同 messages（取代而非另外加送 `/v1` 請求），讀取 `load_duration`、`prompt_eval_duration`、`eval_duration`（秒）等欄位，區分模型載入、prompt 處理與生成。此選項只允許 loopback；介面與閘道都不使用、也不開放原生路由。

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
| System 1 | `tronclass/system1.py`、`prompts/system1.txt` | `answer(AnswerRequest)`；基本 prompt 與完整可見資料 |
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

System 2 可新增獨立 Coordinator，實作 `AssistantBackend.answer()` 後調整 factory；不要在 `app.py` 加 MCP 呼叫或驗證迴圈。`AnswerResult` 已預留 `tool_calls`、`sources`、`verification`，前端能顯示這些欄位。System 1 預設為空、未驗證，不會把模型自行聲稱的來源當成程式驗證結果。

## 設定

`.env.example` 是環境變數參考，程式**不會自動讀取 `.env`**。Cloudflare 也可從上述本機 secrets.toml 讀取設定。聊天頁可切換服務、temperature、情境時間；本機 Ollama 與 Cloudflare 可調整模型，遠端 Ollama 使用上述集中設定的唯讀模型。Ollama 網址可修改，Cloudflare 網址由帳戶設定產生。本機 Ollama 模型名稱不設預設值，程式不會自動下載模型。

| 環境變數 | 預設值 |
|---|---|
| `TRONCLASS_DB_PATH` | `sample_data/course.db`，相對路徑以專案根目錄起算 |
| `TRONCLASS_STUDENT_ID` | `S11200001` |
| `LLM_PROVIDER` | `ollama`，可由本機 `[app] provider` 選為 `cloudflare`；用於 CLI／批次評估，Streamlit 介面固定以遠端 Ollama 開啟 |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` |
| `OLLAMA_MODEL` | 空白，需填已安裝的完整名稱 |
| `OLLAMA_API_KEY` | CLI／批次使用，遠端閘道有金鑰保護時必填，不匯出；Streamlit 改用 session 密碼欄位 |
| `CLOUDFLARE_ACCOUNT_ID` | 空白，使用 Cloudflare 時必填 |
| `CLOUDFLARE_API_TOKEN` | 只從本機設定或環境讀取，不匯出 |
| `CLOUDFLARE_MODEL` | `anthropic/claude-haiku-4.5` |
| `CLOUDFLARE_GATEWAY_ID` | 空白，使用帳戶 default Gateway |
| `LLM_TEMPERATURE` | `0` |
| `LLM_SEED` | `42` |
| `LLM_TIMEOUT_SECONDS` | `180` |
| `LLM_MAX_TOKENS` | Ollama：未指定，空白／0 不送上限；Claude：`2048`，需正整數 |
| `OLLAMA_THINKING` | `default`（不送參數）；`off`／`on` 送出 `reasoning_effort`，僅 Ollama |
| `REFERENCE_TIME` | `2026-10-31T09:00:00+08:00` |

情境時間固定於範例最新公告（10/30 20:45）之後，供重現測試，不代表實際今天。正式比較時請與資料、prompt 一起固定。資料層不另行推算截止日或判定公告優先級。

## 批次 AI 測試

只驗證題目、SQLite 與 prompt，不呼叫模型：

```powershell
.venv\Scripts\python.exe -m evaluation.run --dry-run
```

使用 Ollama 時，依模型設定執行：

```powershell
$env:OLLAMA_MODEL = "你們固定的模型名稱"
.venv\Scripts\python.exe -m evaluation.run --cases evaluation/cases.example.json --repeat 5
```

使用 Cloudflare 時，可保留本機 secrets.toml 的 `[app] provider="cloudflare"`，或設定 `$env:LLM_PROVIDER="cloudflare"`，再執行同一個 evaluation 命令。此模式會使用帳戶額度；請先確認小型問答成功，再執行大量測試。程式不會在兩種服務間自動 fallback，以免混用不同模型的實驗結果。

每題獨立重複 5 次；多輪測試可在題目增加 `history` 陣列，`role` 限 `user` / `assistant`。正式測試可改為 5–10 次，不會把上一題回答帶入下一題。

結果逐次立即寫入 `results/` 的 JSONL 與 UTF-8 CSV，既有檔案不會被覆寫。可用 `--output results/run_name.jsonl` 指定新檔名。保存內容包含：

- 問題、預期答案、題型、人工判分標準、實際回答。
- 時間、耗時、provider、請求／回傳模型名稱、temperature、實際適用的 seed、輸出上限、連線類型（不含真實 API 網址）、情境時間。
- 可見資料、prompt、完整 messages 的 SHA-256，以及服務回傳的 token usage／finish reason。
- 路徑（`greeting`／`full`）、是否呼叫模型、思考模式、資料準備與模型往返秒數；寒暄題不呼叫模型，dry-run 另列 `model_calls`。
- 執行錯誤、人工正誤欄位及備註。連線錯誤記為 error，**不算 AI 回答錯誤**。

CSV 的 `human_correct`、`review_notes` 供整理 Verification Log；目前不做關鍵字自動判分，也不把 HTTP 成功當正確。請先人工標記有效回答，再以相同題目和標準比較 System 1 / System 2。

正式測試請額外留存 `ollama list`、`ollama show <模型>` 的輸出與模型 digest；名稱或 tag 本身不能保證權重沒有改變。temperature 0 與固定 seed 也不保證跨版本／硬體完全一致。

## 程式測試

```powershell
.venv\Scripts\python.exe -m pytest -q
```

使用原始 SQLite fixture、Streamlit AppTest、本機模擬 HTTP 模型服務，不需要下載模型。測試隔離本機設定與環境中的 Ollama／Cloudflare 憑證，僅使用假金鑰與假服務，涵蓋 session 隔離、設定切換及匯出防洩漏。這些測試驗證程式整合，實際模型推理與錯誤率需另行執行上方 AI 測試。

## 範例資料

`sample_data/` 由原 repository 的 `tronclass-ai-assistant-data-github.zip` 解出，保留原始 README、JSON／Markdown、附件、建庫程式，沒有修改課程內容。

SQLite 連線使用 `mode=ro`、參數化查詢。課程依 mock schema 的 `student_course_grades` 對應；個人紀錄限目前學生、教材限 `visibility='student'`、未公布的分數與評語不送入 UI 或模型。原始教師資料保留作為 fixture，但不包含在學生匯出中。

這是固定模擬學生的本機原型，環境變數中的學號不是登入驗證。未來若接真實多使用者服務，需由登入身分決定 student_id。

每次查詢建立並關閉唯讀連線，不共用跨執行緒 SQLite 物件。聊天與測試都從資料庫產生 context，不使用可能過期或含未遮蔽欄位的 `all_data_for_prompt.md`。

模型介面依 [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)；介面測試使用 [Streamlit AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest)。
