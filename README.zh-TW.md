<a id="readme-top"></a>

<div align="center">

# 📚 TronClass 課業助理

**以 MCP 為基礎的多代理助理，先查證課程資料，再回答問題。**

[English](README.md) ｜ **繁體中文**

[![Python][python-shield]][python-url]
[![MCP][mcp-shield]][mcp-url]
[![Streamlit][streamlit-shield]][streamlit-url]
[![SQLite][sqlite-shield]][sqlite-url]

[安裝](#getting-started) · [系統架構](#architecture) · [操作示範](#usage) · [查核與驗證](#verification)

</div>

<details>
<summary>目錄</summary>

1. [專題簡介與痛點](#overview)
2. [系統架構與 MCP 模組](#architecture)
3. [安裝與執行](#getting-started)
4. [操作示範](#usage)
5. [查核與驗證](#verification)
6. [組員分工](#team)
7. [專案結構與文件](#structure)
8. [致謝](#acknowledgments)

</details>

<a id="overview"></a>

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

### 目標與 KPI

這五項 KPI 和我們的 A3 海報相同。

| KPI | 目前結果 |
|---|---|
| 課程資料種類 | **19 種全部**都有唯讀的 MCP 工具可查 |
| 遠端 AI 連線 | 已連線。遠端 Ollama 模型在 2026 年 12 月 14 日和 23 日實際回答過問題。處理時間太長時仍可能逾時。 |
| 資料查詢準確率 | System 1（期中版）：12 題特殊情況答對 8 題。System 2（期末版）：2026 年 12 月 23 日用真實模型測試，由 AI 評分，**24 題新題中有 22 題完全正確**；另一組也用來找問題的舊題，**34 題中有 32 題完全正確**。期中用的是別的題目，兩版不能直接比較。[完整結果](docs/live-evaluation-2026-12-23.md) |
| MCP 工具執行 | 共 **40 個工具**。[操作示範](#usage)的五個問題完全不需要語言模型。 |
| 排程效率 | 範例情境中，計畫用滿 **120 分鐘空檔中的 120 分鐘**，並列出排不進去的工作 |

2026 年 12 月 23 日，**1,193** 項自動測試全部通過。測試用的是模擬模型，只能證明程式運作正常，不代表 AI 答得多準。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="architecture"></a>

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

### 資料庫與外部 API

| 元件 | 用途 |
|---|---|
| `sample_data/course.db`（SQLite） | 模擬課程資料，以唯讀方式開啟 |
| `app_data/planner.db`（SQLite） | 個人待辦與空檔，第一次執行時建立，不會上傳到 Git |
| Ollama API | 這台電腦或共用伺服器上的語言模型 |
| Cloudflare API | Workers AI（每天有免費額度）或 Claude（付費） |

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="getting-started"></a>

## 3. 安裝與執行

**需要準備** Windows、[Python 3.11 以上](https://www.python.org/downloads/)、Git，第一次執行時要有網路。本專案在 Windows 上測試。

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

**伺服器與客戶端。** 網頁程式內含 MCP 客戶端，會自動啟動 MCP 伺服器。如果要單獨執行伺服器，例如連接其他 MCP 客戶端：

```powershell
.venv\Scripts\python.exe -m tronclass.mcp_server --db sample_data/course.db --student S11200001 --reference-time 2026-10-31T09:00:00+08:00
```

它透過 stdio 溝通，啟動後會安靜等待客戶端連線。按 `Ctrl+C` 停止。

### 步驟三：連接語言模型（可選）

英文問題和開放式問題需要模型。在側邊欄選一種：

| 模型服務 | 要填什麼 |
|---|---|
| Cloudflare Workers AI | Account ID 和 API token。免費方案有每日上限。 |
| 本機 Ollama | 安裝 Ollama 和模型後選取 |
| 遠端 Ollama API | 伺服器管理者提供的網址和金鑰 |

在頁面輸入的金鑰會加密，只有目前的 Windows 使用者能用。請勿把金鑰上傳到 GitHub。[.env.example](.env.example) 列出指令列使用的設定，各項服務的細節見[使用手冊](docs/user-guide.md)。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="usage"></a>

## 4. 操作示範

![助理列出這週要完成的報告、說明依據的公告，並標示沒有呼叫模型](docs/assistant-example.zh-TW.jpg)

*回答註明依據是公告 A09，而且沒有使用語言模型。左上角的「Language / 語言」可以切換中英文介面。*

### 不需要模型的問題

請照下面的文字輸入。範例資料的日期設定為 2026 年 10 月 31 日。

| 輸入 | 應該看到 |
|---|---|
| `我有哪些課程？` | 4 門課 |
| `資料結構的教室在哪裡？` | 理工大樓 301 |
| `幫我找這周要完成的報告` | 1 份逾期報告，另外列出 2 項個人待辦 |
| `今天還有多少空檔` | 120 分鐘，18:00–20:00 |
| `這星期忙得完嗎` | 還缺 90 分鐘 |

修改待辦之後，和個人待辦有關的結果會跟著改變。

### 需要模型的問題

- `資料結構作業三什麼時候截止？請附上依據。`
- `我今天只有兩小時，應該先做什麼？`
- `整理小組報告資料做完了。`（會把個人待辦中的這一項標記為完成）

展開回答下方的**來源與工具紀錄**，可以看到用了哪些工具和檢查。**待辦與時段**分頁用表單提供同樣的規劃功能。

### Chrome 側邊欄

執行 `Start-Panel.bat`，再到 Chrome 載入 `chrome-extension` 資料夾，就能在其他網頁旁邊使用助理。它不會讀取那個網頁的內容。見[設定步驟](docs/chrome-side-panel.md)。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="verification"></a>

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
| 助理是另一個頁面 | 學生要在課程頁和助理之間切換 | [Chrome 側邊欄](docs/chrome-side-panel.md)直接開在課程頁旁邊 |
| 編造的課程日期可能過關 | 顯示了「資料科學作業的截止日期是 11 月 10 日」 | **擋下。** 資料中沒有這門課，也沒有這個日期。 |
| 正確答案可能被誤擋 | 「Lab 5 貢獻學期成績 20 分」被當成總分寫錯 | **通過。** 程式看得出 20 分是單一項目的貢獻。 |

除了側邊欄，其他三項都是把同樣的內容分別交給發表會前的最後版本（`2f65e1d`）和目前版本比較。請求次數用模擬模型計算，不代表真實模型的速度。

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
- 不用模型的查詢只看得懂中文。
- 程式檢查仍可能誤擋正確答案，或漏掉錯誤答案。用第一輪修正時沒參考過的句子測試，正確的句子有 6.5% 被誤擋，錯誤的句子有 15.5% 沒抓到。這些情況之後也修正了，但還沒有新的獨立數字。
- 如果不存在的課程用英文名稱，而日期剛好屬於另一門課，程式檢查可能抓不到。

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="team"></a>

## 6. 組員分工

<!-- 繳交前要填：六位組員。README.md 的英文表格也要一起填。 -->

| 姓名 | 學號 | 負責模組 |
|---|---|---|
| _待補_ | _待補_ | _待補_ |
| _待補_ | _待補_ | _待補_ |
| _待補_ | _待補_ | _待補_ |
| _待補_ | _待補_ | _待補_ |
| _待補_ | _待補_ | _待補_ |
| _待補_ | _待補_ | _待補_ |

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

<a id="structure"></a>

## 7. 專案結構與文件

```text
app.py              網頁介面（Streamlit）
tronclass/          原始碼：MCP 伺服器、MCP 客戶端、代理與檢查
src/                原始碼位置說明
prompts/            System 1 版本的基本提示詞
sample_data/        模擬課程資料庫與原始檔
evaluation/         測試題與評分工具
tests/              自動測試
chrome-extension/   Chrome 側邊欄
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

<a id="acknowledgments"></a>

## 8. 致謝

輔仁大學資訊管理學系「AI語言模型系統整合」（*AI Language Model System Integration*）期末專題。

- README 版面參考 [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- [Model Context Protocol](https://modelcontextprotocol.io/) 及其 Python SDK
- [bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5)，用來在本機辨認中文問題

<p align="right">(<a href="#readme-top">回到頂端</a>)</p>

[python-shield]: https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[mcp-shield]: https://img.shields.io/badge/MCP-40_tools-222222?style=for-the-badge
[mcp-url]: https://modelcontextprotocol.io/
[streamlit-shield]: https://img.shields.io/badge/Streamlit-UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white
[streamlit-url]: https://streamlit.io/
[sqlite-shield]: https://img.shields.io/badge/SQLite-Data-003B57?style=for-the-badge&logo=sqlite&logoColor=white
[sqlite-url]: https://www.sqlite.org/
