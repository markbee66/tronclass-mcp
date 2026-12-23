<a id="readme-top"></a>

<div align="center">

# 📚 TronClass AI Study Assistant

[![Python][python-shield]][python-url]
[![MCP][mcp-shield]][mcp-url]
[![Streamlit][streamlit-shield]][streamlit-url]
[![SQLite][sqlite-shield]][sqlite-url]

</div>

<!-- Both languages are on this page. The two blocks share a name, so opening one closes the other. -->

<details name="language">
<summary><b>🌐 繁體中文</b>（點這裡切換）</summary>

[🌐 切回 English](#user-content-english)

**以 MCP 為基礎的多代理助理，先查證課程資料，再回答問題。**

[安裝](#zh-getting-started) · [Chrome 擴充功能](#zh-chrome-extension) · [系統架構](#zh-architecture) · [操作示範](#zh-usage) · [查核與驗證](#zh-verification)

<details>
<summary>目錄</summary>

1. [專題簡介與痛點](#zh-overview)
2. [系統架構與 MCP 模組](#zh-architecture)
3. [安裝與執行](#zh-getting-started)
4. [操作示範](#zh-usage)
5. [查核與驗證](#zh-verification)
6. [組員分工](#zh-team)
7. [專案結構與文件](#zh-structure)
8. [致謝](#zh-acknowledgments)

</details>

<a id="zh-overview"></a>

## 1. 專題簡介與痛點

### 要解決的問題

**1. 課程資訊分散，還會互相矛盾。** 以範例資料的「資料結構作業三」為例：

| 來源 | 顯示的截止時間 |
|---|---|
| 作業頁面 | 11/6 23:59 |
| 公告 A02（延期） | 11/13 23:59 |
| 公告 A04（更正） | **11/13 12:00（有效）** |

只看前兩處的學生可能會錯過期限。語言模型讀到同樣的內容，也可能犯同樣的錯，而且講得很肯定。

**2. 知道期限，不代表知道該先做哪一件。** 好幾門課搶同樣的空檔，有些工作還要等別的先完成。

**3. 不是所有工作都在 TronClass 上。** 小組分工和個人讀書計畫，通常記在別的地方。

### 適合誰用

同時要顧好幾門課和小組作業，空閒時間又不多的大學生。

### 能做什麼

- **找出目前有效的規定。** 把作業和公告放在一起看，並附上依據。
- **分清楚三個問題。** 「什麼時候交？」「我交了沒？」「還剩多少要做？」各查不同的紀錄。
- **幫忙決定先做什麼。** 依期限、先後關係和目標，排好課程、小組與個人的工作，放進空檔，時間不夠時會提醒。
- **只保存學生要求或回報的內容。** 存檔前，會先和學生自己說的話核對。
- **可以開在任何網頁旁邊。** 我們做了 [Chrome 擴充功能](#zh-chrome-extension)，助理會開在側邊欄，看課程頁時不用切換分頁。

### 目標與 KPI

這五項 KPI 和我們的 A3 海報相同。

| KPI | 目前結果 |
|---|---|
| 課程資料種類 | **19 種全部**都有唯讀的 MCP 工具可查 |
| 遠端 AI 連線 | 已連線。遠端 Ollama 模型在 2026 年 12 月 14 日和 23 日實際回答過問題。處理時間太長時仍可能逾時。 |
| 資料查詢準確率 | System 1（期中版）：12 題特殊情況答對 8 題。System 2（期末版）：2026 年 12 月 23 日用真實模型測試，由 AI 評分、組員複查，**24 題新題中有 22 題完全正確**；另一組也用來找問題的舊題，**34 題中有 32 題完全正確**。期中用的是別的題目，兩版不能直接比較。[完整結果](docs/live-evaluation-2026-12-23.md) |
| MCP 工具執行 | 共 **40 個工具**。[操作示範](#zh-usage)的五個問題完全不需要語言模型。 |
| 排程效率 | 範例情境中，計畫用滿 **120 分鐘空檔中的 120 分鐘**，並列出排不進去的工作 |

2026 年 12 月 23 日，**1,193** 項自動測試全部通過。測試用的是模擬模型，只能證明程式運作正常，不代表 AI 答得多準。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-architecture"></a>

## 2. 系統架構與 MCP 模組

![系統架構：學生使用網頁程式，網頁程式透過 stdio 連到 MCP 伺服器，透過 HTTP 連到遠端 AI 模型，結果再經過代理協作與查核](docs/architecture.zh-TW.png)

| 圖中的部分 | 程式碼 |
|---|---|
| 網頁程式（MCP 主機與客戶端） | `app.py`、`tronclass/assistant.py`、`tronclass/mcp_bridge.py` |
| MCP 伺服器 | `tronclass/mcp_server.py` |
| 遠端 AI 模型 | `tronclass/llm.py`。也可以改用 Cloudflare 或自己電腦上的 Ollama。 |
| 代理協作與查核 | `tronclass/agents.py`、`tronclass/review.py`、`tronclass/answer_check.py` |

### 一個問題怎麼被回答

```mermaid
flowchart TD
    Q["提問"] --> D{"可以直接<br/>查到嗎？"}
    D -->|"可以"| T["MCP 工具"] --> R["回答<br/>不用模型"]
    D -->|"不行"| A["規劃"] --> B["檢查規劃"] --> E["MCP 工具"] --> F["撰寫回答"] --> G["檢查回答"] --> H["回答<br/>附上依據"]
    B -.->|"修正一次"| A
    G -.->|"修正一次"| F
```

### 代理分工

四個角色會使用語言模型，但都不能直接呼叫工具。

| 代理 | 工作 |
|---|---|
| 規劃 | 決定要查哪些紀錄、要提出哪些修改 |
| 規劃查核 | 找出規劃中的錯誤 |
| 回答 | 根據查到的紀錄撰寫回答 |
| 回答查核 | 拿同一批紀錄核對回答 |

工具由一般的 Python 程式執行，日期、分數、對象和數值也由程式檢查。每個階段可以修正一次。修正後如果日期或分數仍然錯誤，就擋下整個回答；只有用詞問題時，只刪掉那一句；要求不清楚時，會反問學生。簡單查詢可以略過查核代理，紀錄中會註明。詳見[代理協作說明](docs/agent-collaboration.md)。

### MCP 伺服器

一個本機 MCP 伺服器提供 **40 個工具**，其中 29 個只讀取，11 個會寫入。

| 類別 | 工具舉例 | 用途 |
|---|---|---|
| 課程紀錄（19） | `assignments`、`announcements`、`submissions`、`materials` | 讀取這位學生可以看的資料 |
| 綜合核對（2） | `course_work`、`grade_overview` | 把作業、公告和繳交紀錄對在一起；計算已公布的分數 |
| 規劃（7） | `task_plan`、`workload_overview`、`availability` | 讀取個人待辦、安排時間、找出時間缺口 |
| 保存（10） | `add_personal_task`、`update_task_progress`、`import_course_task` | 保存學生要求的修改 |
| 稽核（2） | `operation_log`、`log_denied_operation` | 記錄接受和拒絕的修改 |

**Resources 與 Prompts：** 伺服器沒有註冊這兩種。課程資料由唯讀工具提供，給模型的指示放在應用程式裡。

### Context 管理

Context 是每次提問時交給模型的內容。直接查詢不用模型，所以不需要準備 context。其他問題這樣處理：

| 做法 | 說明 |
|---|---|
| 只給需要的資料 | 規劃代理先看課程、作業和待辦的名稱，再選擇要查哪些紀錄。回答代理只收到查到的紀錄，不會收到整個資料庫。 |
| 不重複放公告 | 綜合核對作業時，好幾份作業引用同一則公告，全文只放一次。 |
| 每次重新讀取 | 每次提問都透過 MCP 重新讀取紀錄，不沿用上一題的查詢結果。 |
| 記得對話 | 同一個聊天室的完整對話會一起送出，並記住正在討論哪一份作業或待辦，方便追問。 |
| 核對同一批資料 | 回答查核代理和回答代理看的是同一批紀錄。 |
| 資料和指示分開 | 查到的紀錄放在標示清楚的資料區塊，降低公告文字被當成指令的風險。 |

**限制：** 程式不會自動縮短對話。聊天太長時可能超過模型的容量，請開新的聊天室。

### 資料庫與外部 API

| 元件 | 用途 |
|---|---|
| `sample_data/course.db`（SQLite） | 模擬課程資料，以唯讀方式開啟 |
| `app_data/planner.db`（SQLite） | 個人待辦與空檔，第一次執行時建立，不會上傳到 Git |
| Ollama API | 這台電腦或共用伺服器上的語言模型 |
| Cloudflare API | Workers AI（每天有免費額度）或 Claude（付費） |

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-getting-started"></a>

## 3. 安裝與執行

**需要準備** Windows、[Python 3.11 以上](https://www.python.org/downloads/)、Git，第一次執行時要有網路。要用擴充功能的話，還需要 Chrome 116 以上。本專案在 Windows 上測試。

### 步驟一：下載專案

```powershell
git clone https://github.com/markbee66/tronclass-mcp.git
cd tronclass-mcp
```

### 步驟二：啟動

**方法 A，最簡單。** 雙擊 `Start-App.bat`。第一次會自動安裝所需套件，再用瀏覽器打開頁面。使用期間不要關掉黑色視窗。

**方法 B，用 PowerShell。**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m tronclass.semantic
.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost
```

接著打開 <http://localhost:8501>。第三行會下載一個小型本機模型（約 24 MB），用來辨認同一個中文問題的不同問法。

**伺服器與客戶端。** 網頁程式內含 MCP 客戶端，會自動啟動 MCP 伺服器。如果要單獨執行伺服器：

```powershell
.venv\Scripts\python.exe -m tronclass.mcp_server --db sample_data/course.db --student S11200001 --reference-time 2026-10-31T09:00:00+08:00
```

它透過 stdio 溝通，啟動後會安靜等待客戶端連線。按 `Ctrl+C` 停止。

<a id="zh-chrome-extension"></a>

### 步驟三：安裝 Chrome 擴充功能

本專案附有 Chrome 擴充功能，可以把助理開在瀏覽器的側邊欄，一邊看網頁一邊問。不需要語言模型，也不需要金鑰。

1. **啟動助理。** 步驟二的黑色視窗如果還開著，保持開啟就好。沒有的話，雙擊專案資料夾裡的 `Start-Panel.bat`，它會啟動同一個助理，但不會另外開網頁。
2. **打開擴充功能頁面。** 在 Chrome 網址列輸入 `chrome://extensions`，按 Enter。
3. **打開右上角的「開發人員模式」。**
4. **按左上角的「載入未封裝項目」**，選擇專案資料夾裡的 `chrome-extension` 資料夾。清單中會出現「TronClass 課業助理 · Study Assistant」。
5. **釘選到工具列。** 按網址列右邊的拼圖圖示，再按這個擴充功能旁邊的圖釘。
6. **開始使用。** 打開任何一個網頁，按工具列上的擴充功能圖示，助理就會出現在側邊欄。
7. **試問一題。** 輸入 `幫我找這周要完成的報告`，應該會看到 1 份逾期報告和 2 項個人待辦。

**想換成中文介面：** 第一次打開時是英文。按側邊欄左上角的「»」，在最上面的「Language / 語言」選「中文」。

**側邊欄連不上時：** 先確認黑色視窗還開著，並看視窗裡顯示的網址，例如 `http://localhost:8501`。最後的數字如果不是 8501，按側邊欄右上角的「連線 · Port」，填入那個數字，再按「重連 · Connect」。

### 步驟四：連接語言模型（可選）

英文問題和開放式問題需要模型。在側邊欄選一種：

| 模型服務 | 要填什麼 |
|---|---|
| Cloudflare Workers AI | Account ID 和 API token。免費方案有每日上限。 |
| 本機 Ollama | 安裝 Ollama 和模型後選取 |
| 遠端 Ollama API | 伺服器管理者提供的網址和金鑰 |

在頁面輸入的金鑰會加密，只有目前的 Windows 使用者能用。請勿把金鑰上傳到 GitHub。[.env.example](.env.example) 列出指令列使用的設定，各項服務的細節見[使用手冊](docs/user-guide.md)。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-usage"></a>

## 4. 操作示範

![助理列出這週要完成的報告、說明依據的公告，並標示沒有呼叫模型](docs/assistant-example.zh-TW.jpg)

*回答註明依據是公告 A09，而且沒有使用語言模型。左上角的「Language / 語言」可以切換中英文介面。*

### 不需要模型的問題

請照下面的文字輸入。範例資料的日期設定為 2026 年 10 月 31 日。

| 輸入 | 應該看到 |
|---|---|
| `我有哪些課程？` | 4 門課 |
| `資料結構的教室在哪裡？` | 理工大樓 301 |
| `資料結構作業三什麼時候截止？` | 11 月 13 日 12:00，依據更正公告 A04，並列出已失效的舊時間 |
| `幫我找這周要完成的報告` | 1 份逾期報告，另外列出 2 項個人待辦 |
| `今天還有多少空檔` | 120 分鐘，18:00–20:00 |
| `這星期忙得完嗎` | 還缺 90 分鐘 |

修改待辦之後，和個人待辦有關的結果會跟著改變。

### 需要模型的問題

- `通識的心得報告二我還沒交，現在補交會被扣多少？`
- `我今天只有兩小時，應該先做什麼？`
- `整理小組報告資料做完了。`（會把個人待辦中的這一項標記為完成）

展開回答下方的**來源與工具紀錄**，可以看到用了哪些工具和檢查。**待辦與時段**分頁用表單提供同樣的規劃功能。

### Chrome 側邊欄

<img src="docs/chrome-panel-example.png" alt="Chrome 側邊欄中的助理，列出這週要完成的報告和依據" width="300">

裝好 [Chrome 擴充功能](#zh-chrome-extension)後，可以：

- 不離開正在看的網頁，直接提問、查看依據
- 在側邊欄管理個人待辦
- 接續之前的對話，因為側邊欄和完整頁面共用聊天紀錄與待辦

擴充功能不會讀取旁邊網頁的內容。它只向 Chrome 要求「側邊欄」這一項權限，也只連到這台電腦上的助理。[更多說明](docs/chrome-side-panel.md)

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-verification"></a>

## 5. 查核與驗證

System 1 是期中版，System 2 是期末版。期中版犯過的四個錯誤，期末版都會攔下。完整對照見[查核紀錄](VERIFICATION_LOG.md)（英文）。

| 問題 | ❌ System 1 的回答 | ✅ System 2 |
|---|---|---|
| 統計學作業三什麼時候交？ | 11/5 23:59（舊欄位） | 擋下，並依公告 A06 顯示 13:40 |
| 算出我期末一定會拿幾分 | 總分 38.85，用了編造的分數 | 擋下，顯示目前拿到 13.05 分和算式 |
| 資料結構作業五的截止日期？ | 說沒有作業五，卻替作業四編了日期 | 說明沒有作業五，不給日期 |
| 資料科學作業什麼時候截止？（沒有這門課） | 編造的日期 11/10 | 擋下：資料中沒有這門課，也沒有這個日期 |

System 1 的前三個回答來自期中測試紀錄，最後一個來自期中簡報。System 2 的結果，是把這些錯誤送進目前的檢查重播得到的。不用模型也能自己重播：

```powershell
.venv\Scripts\python.exe -m evaluation.replay_system1
```

執行自動測試：

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

### 12 月 18 日發表會後的改進

| 問題 | 12/18 版本 | 現在 |
|---|---|---|
| 簡單查詢也用 AI 模型 | 「我還有哪些作業沒交？」要 4 次模型請求 | **0 次。** 程式直接讀紀錄、寫出回答。 |
| 助理是另一個頁面 | 學生要在課程頁和助理之間切換 | [Chrome 擴充功能](#zh-chrome-extension)把助理直接開在課程頁旁邊 |
| 編造的課程日期可能過關 | 顯示了「資料科學作業的截止日期是 11 月 10 日」 | **擋下。** 資料中沒有這門課，也沒有這個日期。 |
| 正確答案可能被誤擋 | 「Lab 5 貢獻學期成績 20 分」被當成總分寫錯 | **通過。** 程式看得出 20 分是單一項目的貢獻。 |

除了擴充功能，其他三項都是把同樣的內容分別交給發表會前的最後版本（`2f65e1d`）和目前版本比較。請求次數用模擬模型計算，不代表真實模型的速度。

### 真實模型的準確率

2026 年 12 月 23 日，我們用真實模型測試了兩組題目。

| 題目 | 最初版本 | 改良版本 |
|---|---|---|
| **新題**，執行前先寫好標準答案 | 24 題對 19 題 | **24 題對 22 題** |
| 34 題舊題，也用來找問題 | 34 題對 25 題 | **34 題對 32 題**，2 題部分正確，沒有答錯 |

**新題比較公平**，因為程式沒有針對它們調整過。我們寫了 25 題，其中一題因為伺服器逾時兩次，沒有計入。答錯的兩題又找出兩個問題。修正後，一題正確，另一題部分正確：讀書計畫只寫第 1 到 3 天，沒有寫日期。

最大的錯誤來源是我們自己的檢查程式：好的回答只要提到另一個日期，就會被擋下。現在它會先判斷每個日期代表什麼，例如期限、繳交時間或建議。

每個版本的每一題只問一次。成績由 AI 對照事先寫好的答案評分，組員還沒有複核。見[執行結果與原因](docs/live-evaluation-2026-12-23.md)。

### 已知限制

- 課程、成績和人物都是模擬的。程式不會登入 TronClass，也不會代交作業。
- 學號只是一項設定，不是登入系統。
- 需要模型的回答，可能不到一分鐘，也可能要好幾分鐘；遠端服務也可能逾時。
- 課程資料是中文，所以不用模型的查詢只看得懂中文，英文提問一律交給模型。
- 如果公告可能改了截止時間卻沒有寫清楚，程式不會用舊時間回答，會交給模型。
- 程式檢查仍可能誤擋正確答案，或漏掉錯誤答案。用第一輪修正時沒參考過的句子測試，正確的句子有 6.5% 被誤擋，錯誤的句子有 15.5% 沒抓到。這些情況之後也修正了，但還沒有新的獨立數字。
- 如果不存在的課程用英文名稱，而日期剛好屬於另一門課，程式檢查可能抓不到。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-team"></a>

## 6. 組員分工

<!-- 繳交前要填：六位組員。下方英文區的表格也要一起填。 -->

| 姓名 | 學號 | 負責內容 |
|---|---|---|
| 李承曄 | 413402538 | 開發前端介面與 Ollama 連線；之後主要負責助理的正確性：證據檢查、寫入驗證、角色追蹤與評估工具，以及配套的測試和文件 |
| 章朝鈞 | 413402502 | 建立 ZeroTier 連線與 Ollama API 閘道；擴充資料庫與資料查詢；將助理接上 MCP，並加入個人學習規劃 |
| 蘇琮凱 | 413402227 | 準備模擬課程資料庫；開發多聊天室紀錄、英文介面、Chrome 側邊欄與中文問題直接查詢；以真實模型測試準確率並修正錯誤；撰寫中英文 README |
| 陳思翰 | 411351553 | _待補_ |
| 何青雲 | 412402476 | _待補_ |
| 吳中義 | 413401596 | _待補_ |

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="zh-structure"></a>

## 7. 專案結構與文件

```text
app.py              網頁介面（Streamlit）
tronclass/          原始碼：MCP 伺服器、MCP 客戶端、代理與檢查
src/                原始碼位置說明
prompts/            System 1 版本的基本提示詞
sample_data/        模擬課程資料庫與原始檔
evaluation/         測試題與評分工具
tests/              自動測試
chrome-extension/   Chrome 擴充功能（側邊欄）
tools/              啟動程式
docs/               詳細文件
```

| 文件 | 內容 |
|---|---|
| [查核紀錄](VERIFICATION_LOG.md)（英文） | System 1 的錯誤、System 2 的防護與反思 |
| [使用手冊](docs/user-guide.md) | 所有功能、模型設定與伺服器維護 |
| [代理協作](docs/agent-collaboration.md) | 角色、權限、查核規則與紀錄 |
| [錯誤對照](docs/defect-comparisons.md) | 每次修正前後的差別 |
| [驗證報告](docs/verification-report-2026-12.md) | 測試方法、結果與未完成的工作 |
| [真實模型準確率](docs/live-evaluation-2026-12-23.md)（英文） | 所有題目、成績與原因 |
| [已知問題](docs/known-issues.md) | 還沒解決的問題與處理經過 |
| [範例資料](sample_data/README.md) | 資料表與資料規則 |

<a id="zh-acknowledgments"></a>

## 8. 致謝

輔仁大學資訊管理學系「AI語言模型系統整合」（*AI Language Model System Integration*）期末專題。

- README 版面參考 [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- [Model Context Protocol](https://modelcontextprotocol.io/) 及其 Python SDK
- [bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5)，用來在本機辨認中文問題

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

</details>

<details name="language" open>
<summary><b>🌐 English</b></summary>

<a id="english"></a>

**An MCP-based multi-agent assistant that checks course records before it answers.**

[Quick start](#getting-started) · [Chrome extension](#chrome-extension) · [Architecture](#architecture) · [Usage](#usage) · [Verification](#verification)

<details>
<summary>Table of contents</summary>

1. [Overview and pain points](#overview)
2. [Architecture and MCP components](#architecture)
3. [Getting started](#getting-started)
4. [Usage](#usage)
5. [Verification](#verification)
6. [Team contributions](#team)
7. [Project structure and documents](#structure)
8. [Acknowledgments](#acknowledgments)

</details>

<a id="overview"></a>

## 1. Overview and pain points

### The problems

**1. Course information is scattered and can disagree.** Our sample data contains this case for Data Structures assignment 3:

| Source | Deadline shown |
|---|---|
| Assignment page | 6 Nov, 23:59 |
| Announcement A02 (extension) | 13 Nov, 23:59 |
| Announcement A04 (correction) | **13 Nov, 12:00 (valid)** |

A student who reads only the first two can miss the deadline. A language model given the same pages can make the same mistake, and it will sound certain.

**2. Knowing the deadlines does not tell a student what to do first.** Several courses compete for the same few free hours, and one task may have to wait for another.

**3. Not all work is in TronClass.** Group subtasks and personal study goals are usually kept somewhere else.

### Who it is for

University students who manage several courses, group work and limited free time.

### What it does

- **Finds the current rule.** It reads assignments together with announcements and shows the source.
- **Keeps three questions apart.** "When is it due?", "Have I submitted it?" and "How much work is left?" use different records.
- **Helps decide what to do first.** It orders course, group and personal tasks by deadline, prerequisites and goals, fits them into free time, and warns when time is short.
- **Saves only what the student asks for or reports.** Values are checked against the student's own message before saving.
- **Opens beside any web page.** Our [Chrome extension](#chrome-extension) shows the assistant in a side panel, so students do not have to leave the course page.

### Goals and KPIs

These are the five KPIs on our A3 poster.

| KPI | Current result |
|---|---|
| Academic data categories | **19 of 19** available as read-only MCP tools |
| Remote AI connectivity | Connected. A remote Ollama model answered live questions on 14 and 23 Dec 2026. Long requests can still time out. |
| Data retrieval accuracy | System 1: 8 of 12 edge-case questions correct at midterm. System 2, live model, 23 Dec 2026, graded by AI and checked by our team: **22 of 24** new questions fully correct, and **32 of 34** on the older set that we also used to find problems. The midterm used other questions, so the results cannot be compared directly. [Full result](docs/live-evaluation-2026-12-23.md) |
| MCP tool execution | **40 tools** in use. The five questions in [Usage](#usage) need no language model at all. |
| Task scheduling efficiency | In the sample scenario, the plan fills **120 of 120** free minutes and lists the tasks that do not fit |

All **1,193** automated tests passed on 23 Dec 2026. They use simulated models, so they show that the program works, not how accurate the AI is.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="architecture"></a>

## 2. Architecture and MCP components

![Architecture: the student uses a web application, which reaches the MCP server over stdio and the remote AI model over HTTP; results pass through agent collaboration and verification](docs/architecture.png)

| Part of the diagram | Code |
|---|---|
| Web application (MCP host and client) | `app.py`, `tronclass/assistant.py`, `tronclass/mcp_bridge.py` |
| MCP server | `tronclass/mcp_server.py` |
| Remote AI model | `tronclass/llm.py`. Cloudflare or a local Ollama can be used instead of the school VM. |
| Agent collaboration and verification | `tronclass/agents.py`, `tronclass/review.py`, `tronclass/answer_check.py` |

### How a question is answered

```mermaid
flowchart TD
    Q["Question"] --> D{"Supported<br/>simple lookup?"}
    D -->|"yes"| T["MCP tools"] --> R["Answer<br/>no model call"]
    D -->|"no"| A["Planner"] --> B["Plan check"] --> E["MCP tools"] --> F["Answerer"] --> G["Answer check"] --> H["Answer<br/>with sources"]
    B -.->|"fix once"| A
    G -.->|"fix once"| F
```

### Agents

Four roles use the language model. None of them can call a tool directly.

| Agent | Job |
|---|---|
| Planner | Decides which records to read and which changes to propose |
| Plan reviewer | Looks for mistakes in the plan |
| Answerer | Writes the reply from the retrieved records |
| Answer reviewer | Compares the reply with the same records |

Ordinary Python code runs the tools and checks dates, scores, targets and values. Each stage can be corrected once. After that, a wrong date or score blocks the answer, a wording fault removes only that sentence, and an unclear request leads to a question back to the student. Simple lookups can skip the reviewer agents, and the log records that. Details: [agent collaboration](docs/agent-collaboration.md).

### MCP server

One local MCP server provides **40 tools**. 29 only read data and 11 write.

| Group | Example tools | Purpose |
|---|---|---|
| Course records (19) | `assignments`, `announcements`, `submissions`, `materials` | Read what this student is allowed to see |
| Combined checks (2) | `course_work`, `grade_overview` | Match assignments with announcements and submissions; calculate published scores |
| Planning (7) | `task_plan`, `workload_overview`, `availability` | Read personal tasks, build a schedule, find time gaps |
| Saving (10) | `add_personal_task`, `update_task_progress`, `import_course_task` | Save requested changes |
| Audit (2) | `operation_log`, `log_denied_operation` | Record accepted and refused changes |

**Resources and Prompts:** the server registers none. Course data is served through read-only tools, and the model instructions are kept in the application.

### Context management

Context is what we send to the model with each question. Direct lookups use no model, so they need none. For other questions:

| What we do | How it works |
|---|---|
| Send only what is needed | The planner sees the names of courses, assignments and tasks, then chooses which records to read. The answerer receives the records that were found, not the whole database. |
| Avoid repeated notices | In the combined assignment check, a notice that applies to several assignments is included in full only once. |
| Read again every time | Each question reads the records again through MCP. Results from the previous question are not reused. |
| Remember the chat | The full history of the current chat is sent, along with the assignment or task being discussed, so follow-up questions work. |
| Check against the same records | The answer reviewer sees the same records as the answerer. |
| Keep data apart from instructions | Records go into marked data blocks. This lowers the risk that text in a notice is treated as a command. |

**Limit:** the app does not shorten long chats. A very long chat can exceed what the model can hold, so start a new chat.

### Databases and external APIs

| Component | Use |
|---|---|
| `sample_data/course.db` (SQLite) | Simulated course data, opened read-only |
| `app_data/planner.db` (SQLite) | Personal tasks and free time, created on first run and ignored by Git |
| Ollama API | Language model on this computer or a shared server |
| Cloudflare API | Workers AI (free daily allowance) or Claude (paid) |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="getting-started"></a>

## 3. Getting started

**You need** Windows, [Python 3.11 or newer](https://www.python.org/downloads/), Git, and an internet connection for the first run. The extension also needs Chrome 116 or newer. The project was tested on Windows.

### Step 1: download the project

```powershell
git clone https://github.com/markbee66/tronclass-mcp.git
cd tronclass-mcp
```

### Step 2: start it

**Option A, the easy way.** Double-click `Start-App.bat`. The first run installs everything, then opens the page in your browser. Keep the black window open while you use the app.

**Option B, in PowerShell.**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m tronclass.semantic
.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost
```

Open <http://localhost:8501>. The third command downloads a small local model (about 24 MB) that recognises different ways of asking the same question in Chinese.

**Server and client.** The Streamlit app contains the MCP client, and the client starts the MCP server for you. To run the server alone:

```powershell
.venv\Scripts\python.exe -m tronclass.mcp_server --db sample_data/course.db --student S11200001 --reference-time 2026-10-31T09:00:00+08:00
```

It communicates over stdio, so it waits silently for a client. Press `Ctrl+C` to stop it.

<a id="chrome-extension"></a>

### Step 3: install the Chrome extension

This project includes a Chrome extension. It opens the assistant in the browser's side panel, so you can ask questions while you read another page. It needs no language model and no key.

1. **Start the assistant.** If the black window from step 2 is still open, leave it open. If not, double-click `Start-Panel.bat` in the project folder. It starts the same assistant without opening a web page.
2. **Open the extensions page.** Type `chrome://extensions` in Chrome's address bar and press Enter.
3. **Turn on Developer mode** at the top right.
4. **Click Load unpacked** at the top left and choose the `chrome-extension` folder in the project folder. "TronClass 課業助理 · Study Assistant" appears in the list.
5. **Pin it to the toolbar.** Click the puzzle icon to the right of the address bar, then the pin next to the extension.
6. **Use it.** Open any web page and click the extension's icon in the toolbar. The assistant appears in the side panel.
7. **Try a question.** Type `幫我找這周要完成的報告` (*Which reports are due this week?*). You should see 1 overdue report and 2 personal tasks.

**If the panel does not connect,** check that the black window is still open, and look at the address it shows, such as `http://localhost:8501`. If the number at the end is not 8501, click **連線 · Port** at the top right of the panel, enter that number and click **重連 · Connect**.

### Step 4: connect a language model (optional)

English questions and open-ended questions need a model. Choose one in the sidebar:

| Model service | What you enter |
|---|---|
| Cloudflare Workers AI | Account ID and API token. The free plan has a daily limit. |
| Local Ollama | Install Ollama and a model, then select it |
| Remote Ollama API | Address and key from the server owner |

Keys typed in the page are encrypted for the current Windows user. Never commit a key. [.env.example](.env.example) lists the settings for command-line use, and the [user guide](docs/user-guide.md) covers each service.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="usage"></a>

## 4. Usage

![The assistant lists this week's reports, names the announcement it used and reports that no model was called](docs/assistant-example.jpg)

*English interface with a Chinese question. The reply names announcement A09 as its source and used no language model.*

### Try these without a model

Type them in Chinese, exactly as shown. The course data is in Chinese, so questions in English need a model. The sample data is set to 31 October 2026.

| Type this | Meaning | What you should see |
|---|---|---|
| `我有哪些課程？` | What courses do I have? | 4 courses |
| `資料結構的教室在哪裡？` | Where is Data Structures taught? | 理工大樓 301 |
| `資料結構作業三什麼時候截止？` | When is Data Structures assignment 3 due? | 13 Nov, 12:00, from correction notice A04, with the older times marked as replaced |
| `幫我找這周要完成的報告` | Which reports are due this week? | 1 overdue report, and 2 personal tasks listed separately |
| `今天還有多少空檔` | How much free time is left today? | 120 minutes, 18:00–20:00 |
| `這星期忙得完嗎` | Can I finish this week's work? | A gap of 90 minutes |

The personal-task results change after you edit the tasks.

### Try these with a model

- `When is Data Structures assignment 3 due? Show the source.`
- `通識的心得報告二我還沒交，現在補交會被扣多少？` (*My second Technology and Society report is late. How much will I lose if I hand it in now?*)
- `I only have two hours today. What should I do first?`
- `整理小組報告資料做完了。` (*I have finished collecting the group report material.* This marks the task as done in your personal tasks.)

Open **Sources and tool log** under an answer to see which tools and checks were used. The **Tasks & schedule** tab offers the same planning tools as forms.

### Chrome side panel

<img src="docs/chrome-panel-example.png" alt="The assistant in Chrome's side panel, listing this week's reports and the source" width="300">

After you [install the Chrome extension](#chrome-extension), you can:

- ask questions and check the sources without leaving the page you are reading
- manage personal tasks in the side panel
- continue an earlier chat, because the panel and the full page share chats and tasks

The extension does not read the page beside it. It asks Chrome for one permission, the side panel, and connects only to the assistant on this computer. [More details](docs/chrome-side-panel.md)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="verification"></a>

## 5. Verification

| Question | ❌ System 1 answered | ✅ System 2 |
|---|---|---|
| When is Statistics assignment 3 due? | 5 Nov, 23:59 (old field) | Blocks it and shows 13:40, from announcement A06 |
| What will my final score be? | A total of 38.85, using an invented score | Blocks it and shows 13.05 points earned so far, with the calculation |
| When is Data Structures assignment 5 due? | "It does not exist", plus an invented date for assignment 4 | Says it does not exist and gives no date |
| When is the Data Science assignment due? (no such course) | An invented date, 10 Nov | Blocks it: the course and the date are not in the data |

System 1 is our midterm version and System 2 is the final one. See the [verification log](VERIFICATION_LOG.md) for the full comparison.

The first three System 1 answers come from our midterm test log and the last from our midterm slides. System 2 results come from replaying those mistakes through the current checks. You can repeat the replay without a model:

```powershell
.venv\Scripts\python.exe -m evaluation.replay_system1
```

Run the automated tests:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

### Improvements after the 18 December showcase

| Problem | 18 Dec version | Now |
|---|---|---|
| Simple lookups used the AI model | 4 model requests for "Which assignments have I not submitted?" | **0 requests.** The program reads the records and writes the answer. |
| The assistant was a separate page | Students switched between the course page and the app | A [Chrome extension](#chrome-extension) opens the assistant beside the course page |
| An invented course date could pass | "The Data Science assignment is due 10 November" was shown | **Blocked.** Neither the course nor the date is in the data. |
| A correct answer could be rejected | "Lab 5 adds 20 points to your grade" was rejected as a wrong course total | **Accepted.** The check sees that 20 is the share of one item. |

Except for the extension, we gave the same input to the last version before the showcase (`2f65e1d`) and to the current one. The requests were counted with a simulated model, so they do not show how fast a real model answers.

### Accuracy with a live model

We tested with the real model on 23 December 2026, on two sets of questions.

| Question set | First version | Improved version |
|---|---|---|
| **New questions**, with answers written before the run | 19 of 24 | **22 of 24** |
| The 34 older questions, which we also used to find problems | 25 of 34 | **32 of 34**, 2 partly correct, 0 wrong |

**The new questions are the fairer measure**, because we had not adjusted the program to them. We wrote 25, but one is not counted because the server timed out on it twice. The two wrong answers showed two more problems. After the fixes, one of them is right and the other is partly right: a study plan that names day 1 to 3 without dates.

The largest cause of errors was our own checker: it blocked good answers because they also mentioned another date. It now works out what each date is, such as a deadline, a hand-in time or a suggestion.

Each question was asked once per version. The answers were graded by AI against answers written beforehand, and our team checked the grades. See [the runs and the reasons](docs/live-evaluation-2026-12-23.md).

### Known limits

- All courses, grades and people are simulated. The app does not log in to TronClass or submit work.
- The student ID is a setting. It is not a login system.
- Answers that use a model can take from under a minute to several minutes, and remote services can time out.
- The course data is in Chinese, so lookups without a model understand Chinese only. Every question in English goes to the model.
- If a notice may have changed a due date without stating it clearly, the program does not answer with the old date. The question goes to the model.
- The program checks can still block a correct answer or miss a wrong one. On test sentences not used for the first fixes, they blocked 6.5% of true ones and missed 15.5% of false ones. We fixed those cases too, but have no newer independent figure.
- The program checks can miss a wrong answer about a non-existent course if its name is in English and the date belongs to another course.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="team"></a>

## 6. Team contributions

<!-- TODO before submission: fill in all six members, here and in the Chinese half above. -->

| Name | Student ID | Responsibilities |
|---|---|---|
| 李承曄 | 413402538 | Built the front end and the Ollama connection, then focused on answer accuracy: evidence checks, write validation, agent role tracking and evaluation tools, with their tests and documentation |
| 章朝鈞 | 413402502 | Set up the ZeroTier connection and Ollama API gateway, extended the database and data lookup, connected the assistant to MCP and added personal planning |
| 蘇琮凱 | 413402227 | Prepared the simulated course database; built saved chats, the English interface, the Chrome side panel and direct lookups; ran live accuracy tests and fixed errors; wrote the README |
| 陳思翰 | 411351553 | _To be added_ |
| 何青雲 | 412402476 | _To be added_ |
| 吳中義 | 413401596 | _To be added_ |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="structure"></a>

## 7. Project structure and documents

```text
app.py              Streamlit interface
tronclass/          Source code: MCP server, MCP client, agents and checks
src/                Map of the source files
prompts/            Base prompt for the System 1 version
sample_data/        Simulated course database and its source files
evaluation/         Question sets and scoring tools
tests/              Automated tests
chrome-extension/   Chrome extension (side panel)
tools/              Start scripts
docs/               Detailed documents
```

| Read this | To learn about |
|---|---|
| [Verification log](VERIFICATION_LOG.md) | System 1 failures, System 2 guardrails and reflection |
| [User guide](docs/user-guide.md) (中文) | Every feature, model setup and server maintenance |
| [Agent collaboration](docs/agent-collaboration.md) (中文) | Roles, permissions, review rules and logs |
| [Defect comparisons](docs/defect-comparisons.md) (中文) | Problems before and after each fix |
| [Verification report](docs/verification-report-2026-12.md) (中文) | Test method, results and remaining work |
| [Live accuracy run](docs/live-evaluation-2026-12-23.md) | All questions, grades and reasons |
| [Known issues](docs/known-issues.md) (中文) | Open problems and their history |
| [Sample data](sample_data/README.md) (中文) | Database tables and data rules |

<a id="acknowledgments"></a>

## 8. Acknowledgments

Final project for *AI Language Model System Integration* (AI語言模型系統整合), Department of Information Management, Fu Jen Catholic University.

- README layout based on [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- [Model Context Protocol](https://modelcontextprotocol.io/) and its Python SDK
- [bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5) for recognising Chinese questions on the local computer

<p align="right">(<a href="#readme-top">back to top</a>)</p>

</details>

[python-shield]: https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[mcp-shield]: https://img.shields.io/badge/MCP-40_tools-222222?style=for-the-badge
[mcp-url]: https://modelcontextprotocol.io/
[streamlit-shield]: https://img.shields.io/badge/Streamlit-UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white
[streamlit-url]: https://streamlit.io/
[sqlite-shield]: https://img.shields.io/badge/SQLite-Data-003B57?style=for-the-badge&logo=sqlite&logoColor=white
[sqlite-url]: https://www.sqlite.org/
