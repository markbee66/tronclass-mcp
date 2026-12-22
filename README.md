<a id="readme-top"></a>

<div align="center">

# 📚 TronClass Study Assistant

**An MCP-based multi-agent assistant that checks course records before it answers.**

課業助理：先查證課程資料，再回答學生的問題

[![Python][python-shield]][python-url]
[![MCP][mcp-shield]][mcp-url]
[![Streamlit][streamlit-shield]][streamlit-url]
[![SQLite][sqlite-shield]][sqlite-url]

[Quick start](#getting-started) · [Architecture](#architecture) · [Failure cases and fixes](docs/defect-comparisons.md) · [Full user guide (中文)](docs/user-guide.md)

</div>

<details>
<summary>Table of contents · 目錄</summary>

1. [Overview and pain points · 專題簡介與痛點](#overview)
2. [Architecture and MCP components · 系統架構與 MCP 模組](#architecture)
3. [Getting started · 安裝與執行](#getting-started)
4. [Usage · 操作示範](#usage)
5. [Verification · 查核與驗證](#verification)
6. [Team contributions · 組員分工](#team)
7. [Project structure and documents · 專案結構與文件](#structure)
8. [Acknowledgments · 致謝](#acknowledgments)

</details>

<a id="overview"></a>

## 1. Overview and pain points · 專題簡介與痛點

> **中文摘要**：作業頁、更正公告和個人進度常常對不起來。本系統替學生查出目前有效的規定、附上依據，再協助安排時間。全部使用模擬資料，沒有連接校方系統。

### The problem

Course information is spread over several pages, and the pages can disagree. Our sample data contains this case for Data Structures assignment 3:

| Source | Deadline shown |
|---|---|
| Assignment page | 6 Nov, 23:59 |
| Announcement A02 (extension) | 13 Nov, 23:59 |
| Announcement A04 (correction) | **13 Nov, 12:00 (valid)** |

A student who reads only the first two can miss the deadline. A language model given the same pages can make the same mistake, and it will sound certain.

### Who it is for

University students who manage several courses, group work and limited free time.

### What it does

- **Finds the current rule.** It reads assignments together with announcements and shows the source.
- **Keeps three questions apart.** "When is it due?", "Have I submitted it?" and "How much work is left?" use different records.
- **Plans around real free time.** It orders tasks by deadline, prerequisites and goals, and warns when time is short.
- **Saves only what the student asked for.** Values are checked against the student's own message before saving.

### Goals and KPIs

| Goal | How we measure it | Current status |
|---|---|---|
| Correct, sourced answers | Correct answers on [20 acceptance](evaluation/cases.acceptance.json) and [14 follow-up](evaluation/cases.round2.json) questions, 5 runs each, graded by a person | Question sets ready. **The full graded run is not done, so we do not claim an accuracy rate.** |
| No wrong or unrequested saves | Saved values compared with the student's request | Covered by automated tests. Graded live-model run pending. |
| No model cost for simple lookups | Generative model calls per supported question | **0 calls** for the five questions in [Usage](#usage) |
| Stable code | Automated tests passed | **1,009 of 1,009** (23 Dec 2026). They use simulated models and do not measure AI accuracy. |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="architecture"></a>

## 2. Architecture and MCP components · 系統架構與 MCP 模組

> **中文摘要**：介面把問題交給協調器。協調器透過 MCP 工具讀寫資料，模型只負責規劃、撰寫和查核，不能直接碰資料庫。

```mermaid
flowchart TB
    U["Student"] --> UI["Streamlit UI<br/>app.py"]
    UI --> O["Orchestrator + MCP client<br/>assistant.py, mcp_bridge.py"]
    O <-->|"plan, answer, review"| M["Language model<br/>Ollama or Cloudflare"]
    O <-->|"MCP over stdio"| S["MCP server<br/>mcp_server.py, 40 tools"]
    S -->|"read only"| C[("Course data<br/>course.db")]
    S <-->|"read and checked writes"| P[("Personal tasks<br/>planner.db")]
```

### How a question is answered

```mermaid
flowchart LR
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

Ordinary Python code runs the tools and checks dates, scores, targets and values. Each stage can be corrected once. If the problem remains, the system blocks the answer or asks the student. Simple lookups can skip the reviewer agents, and the log records that. Details: [agent collaboration](docs/agent-collaboration.md).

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

### Databases and external APIs

| Component | Use |
|---|---|
| `sample_data/course.db` (SQLite) | Simulated course data, opened read-only |
| `app_data/planner.db` (SQLite) | Personal tasks and free time, created on first run and ignored by Git |
| Ollama API | Language model on this computer or a shared server |
| Cloudflare API | Workers AI (free daily allowance) or Claude (paid) |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="getting-started"></a>

## 3. Getting started · 安裝與執行

> **中文摘要**：Windows 雙擊 `Start-App.bat` 即可。不設定模型也能試用下方的五個中文問題。

**You need** Windows, [Python 3.11 or newer](https://www.python.org/downloads/), Git, and an internet connection for the first run. The project was tested on Windows.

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

**Server and client.** The Streamlit app contains the MCP client, and the client starts the MCP server for you. To run the server alone, for example to connect another MCP client:

```powershell
.venv\Scripts\python.exe -m tronclass.mcp_server --db sample_data/course.db --student S11200001 --reference-time 2026-10-31T09:00:00+08:00
```

It communicates over stdio, so it waits silently for a client. Press `Ctrl+C` to stop it.

### Step 3: connect a language model (optional)

English questions and open-ended questions need a model. Choose one in the sidebar:

| Model service | What you enter |
|---|---|
| Cloudflare Workers AI | Account ID and API token. The free plan has a daily limit. |
| Local Ollama | Install Ollama and a model, then select it |
| Remote Ollama API | Address and key from the server owner |

Keys typed in the page are encrypted for the current Windows user. Never commit a key. [.env.example](.env.example) lists the settings for command-line use, and the [user guide](docs/user-guide.md) covers each service.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="usage"></a>

## 4. Usage · 操作示範

![The assistant lists this week's reports, names the announcement it used and reports that no model was called](docs/assistant-example.jpg)

*English interface with a Chinese question. The reply names announcement A09 as its source and used no language model.*

### Try these without a model · 不需模型

Type them in Chinese, exactly as shown. The sample data is set to 31 October 2026.

| Type this | Meaning | What you should see |
|---|---|---|
| `我有哪些課程？` | What courses do I have? | 4 courses |
| `資料結構的教室在哪裡？` | Where is Data Structures taught? | 理工大樓 301 |
| `幫我找這周要完成的報告` | Which reports are due this week? | 1 overdue report, and 2 personal tasks listed separately |
| `今天還有多少空檔` | How much free time is left today? | 120 minutes, 18:00–20:00 |
| `這星期忙得完嗎` | Can I finish this week's work? | A gap of 90 minutes |

The personal-task results change after you edit the tasks.

### Try these with a model · 需要模型

- `When is Data Structures assignment 3 due? Show the source.`
- `I only have two hours today. What should I do first?`

Open **Sources and tool log** under an answer to see which tools and checks were used. The **Tasks & schedule** tab offers the same planning tools as forms.

### Chrome side panel · Chrome 側邊欄

Run `Start-Panel.bat` and load the `chrome-extension` folder in Chrome to use the assistant beside another page. It cannot read that page. See the [setup steps](docs/chrome-side-panel.md).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="verification"></a>

## 5. Verification · 查核與驗證

> **中文摘要**：下表是開發時實際修正的問題。修正結果由程式測試驗證，真實模型的完整評分尚未完成。

| Problem we found | Earlier behaviour | What stops it now |
|---|---|---|
| Answer contradicts the record | Said the score was 99 when the published points add up to 27.5 | The answer check compares scores and dates with the records |
| Invented information | Gave a deadline for assignment 5, which does not exist | The system says it cannot find the item and lists the real ones |
| Lost context | A follow-up about assignment 2 returned every grade | The chat remembers which assignment is being discussed |
| Wrong value saved | "An hour and a half" was saved as 1 minute | The save is refused unless the number matches the message |

The lost-context case comes from a recorded user session. The other three replay a scripted model reply, so both versions receive the same input. Inputs, outputs and tests are in [defect comparisons](docs/defect-comparisons.md).

Run the automated tests:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

### Known limits

- All courses, grades and people are simulated. The app does not log in to TronClass or submit work.
- The student ID is a setting. It is not a login system.
- Answers that use a model can take from under a minute to several minutes, and remote services can time out.
- Lookups without a model understand Chinese only.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="team"></a>

## 6. Team contributions · 組員分工

<!-- TODO before submission: fill in the real names and student IDs, and have every member confirm the work listed. The areas below were drafted from commit history. -->

| Name · 姓名 | Student ID · 學號 | GitHub | Responsibilities · 負責模組 |
|---|---|---|---|
| _To be added_ | _To be added_ | [@markbee66](https://github.com/markbee66) | Task planning, chat memory, learning profile, model-free lookups, Cloudflare support |
| _To be added_ | _To be added_ | [@lee-cheng-leaf](https://github.com/lee-cheng-leaf) | First Streamlit and database version, reviewer agents, answer and save checks, workload analysis, evaluation tools |
| _To be added_ | _To be added_ | [@js81jydi](https://github.com/js81jydi) | MCP connection, personal task planning, course queries, remote model settings |
| _To be added_ | _To be added_ | [@stonewallpublic](https://github.com/stonewallpublic) | Shared Ollama gateway, private network access, response settings |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="structure"></a>

## 7. Project structure and documents · 專案結構與文件

```text
app.py              Streamlit interface
tronclass/          MCP server, MCP client, agents and checks
prompts/            Base prompt for the System 1 version
sample_data/        Simulated course database and its source files
evaluation/         Question sets and scoring tools
tests/              Automated tests
chrome-extension/   Chrome side panel
tools/              Start scripts
docs/               Detailed documents
```

| Read this | To learn about |
|---|---|
| [User guide](docs/user-guide.md) (中文) | Every feature, model setup and server maintenance |
| [Agent collaboration](docs/agent-collaboration.md) (中文) | Roles, permissions, review rules and logs |
| [Defect comparisons](docs/defect-comparisons.md) (中文) | Problems before and after each fix |
| [Verification report](docs/verification-report-2026-12.md) (中文) | Test method, results and remaining work |
| [Known issues](docs/known-issues.md) (中文) | Open problems and their history |
| [Sample data](sample_data/README.md) (中文) | Database tables and data rules |

<a id="acknowledgments"></a>

## 8. Acknowledgments · 致謝

Final project for *AI Language Model System Integration* (AI語言模型系統整合), Department of Information Management, Fu Jen Catholic University.

- README layout based on [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- [Model Context Protocol](https://modelcontextprotocol.io/) and its Python SDK
- [bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5) for recognising Chinese questions on the local computer

<p align="right">(<a href="#readme-top">back to top</a>)</p>

[python-shield]: https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[mcp-shield]: https://img.shields.io/badge/MCP-40_tools-222222?style=for-the-badge
[mcp-url]: https://modelcontextprotocol.io/
[streamlit-shield]: https://img.shields.io/badge/Streamlit-UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white
[streamlit-url]: https://streamlit.io/
[sqlite-shield]: https://img.shields.io/badge/SQLite-Data-003B57?style=for-the-badge&logo=sqlite&logoColor=white
[sqlite-url]: https://www.sqlite.org/
