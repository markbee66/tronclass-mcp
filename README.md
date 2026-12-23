<a id="readme-top"></a>

<div align="center">

# 📚 TronClass AI Study Assistant

**An MCP-based multi-agent assistant that checks course records before it answers.**

課業助理：先查證課程資料，再回答學生的問題

[![Python][python-shield]][python-url]
[![MCP][mcp-shield]][mcp-url]
[![Streamlit][streamlit-shield]][streamlit-url]
[![SQLite][sqlite-shield]][sqlite-url]

[Quick start](#getting-started) · [Architecture](#architecture) · [Verification log](VERIFICATION_LOG.md) · [Full user guide (中文)](docs/user-guide.md)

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

> **中文摘要**：課程資訊分散又互相矛盾，學生也很難判斷該先做哪一件。本系統查出目前有效的規定、附上依據，再依工作量和可用時間安排順序。全部使用模擬資料，沒有連接校方系統。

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

### Goals and KPIs

These are the five KPIs on our A3 poster.

| KPI | Current result |
|---|---|
| Academic data categories | **19 of 19** available as read-only MCP tools |
| Remote AI connectivity | Connected. A remote Ollama model answered live questions on 14 and 23 Dec 2026. Long requests can still time out. |
| Data retrieval accuracy | System 1: 8 of 12 edge-case questions correct at midterm. System 2, live model, 23 Dec 2026, graded by AI: **22 of 24** new questions fully correct, and **32 of 34** on the older set that we also used to find problems. The midterm used other questions, so the results cannot be compared directly. [Full result](docs/live-evaluation-2026-12-23.md) |
| MCP tool execution | **40 tools** in use. The five questions in [Usage](#usage) need no language model at all. |
| Task scheduling efficiency | In the sample scenario, the plan fills **120 of 120** free minutes and lists the tasks that do not fit |

All **1,193** automated tests passed on 23 Dec 2026. They use simulated models, so they show that the program works, not how accurate the AI is.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="architecture"></a>

## 2. Architecture and MCP components · 系統架構與 MCP 模組

> **中文摘要**：網頁程式同時是 MCP 客戶端，透過 MCP 工具讀寫資料。模型只負責規劃、撰寫和查核，不能直接碰資料庫。

![Architecture: the student uses a web application, which reaches the MCP server over stdio and the remote AI model over HTTP; results pass through agent collaboration and verification](docs/architecture.png)

| Part of the diagram | Code |
|---|---|
| Web application (MCP host and client) | `app.py`, `tronclass/assistant.py`, `tronclass/mcp_bridge.py` |
| MCP server | `tronclass/mcp_server.py` |
| Remote AI model | `tronclass/llm.py`. Cloudflare or a local Ollama can be used instead of the school VM. |
| Agent collaboration and verification | `tronclass/agents.py`, `tronclass/review.py`, `tronclass/answer_check.py` |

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
- `整理小組報告資料做完了。` (*I have finished collecting the group report material.* This marks the task as done in your personal tasks.)

Open **Sources and tool log** under an answer to see which tools and checks were used. The **Tasks & schedule** tab offers the same planning tools as forms.

### Chrome side panel · Chrome 側邊欄

Run `Start-Panel.bat` and load the `chrome-extension` folder in Chrome to use the assistant beside another page. It cannot read that page. See the [setup steps](docs/chrome-side-panel.md).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="verification"></a>

## 5. Verification · 查核與驗證

> **中文摘要**：期中版（System 1）的四個錯誤，期末版（System 2）都會攔下，完整對照見 [VERIFICATION_LOG.md](VERIFICATION_LOG.md)。用真實模型測試，新題 24 題對 22 題，原本的 34 題對 32 題（由 AI 評分）。12 月 18 日發表會後的改進也列在下方。

| Question | ❌ System 1 answered | ✅ System 2 |
|---|---|---|
| When is Statistics assignment 3 due? | 5 Nov, 23:59 (old field) | Blocks it and shows 13:40, from announcement A06 |
| What will my final score be? | A total of 38.85, using an invented score | Blocks it and shows 13.05 points earned so far, with the calculation |
| When is Data Structures assignment 5 due? | "It does not exist", plus an invented date for assignment 4 | Says it does not exist and gives no date |
| When is the Data Science assignment due? (no such course) | An invented date, 10 Nov | Blocks it: the course and the date are not in the data |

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
| The assistant was a separate page | Students switched between the course page and the app | A [Chrome side panel](docs/chrome-side-panel.md) opens beside the course page |
| An invented course date could pass | "The Data Science assignment is due 10 November" was shown | **Blocked.** Neither the course nor the date is in the data. |
| A correct answer could be rejected | "Lab 5 adds 20 points to your grade" was rejected as a wrong course total | **Accepted.** The check sees that 20 is the share of one item. |

Except for the side panel, we gave the same input to the last version before the showcase (`2f65e1d`) and to the current one. The requests were counted with a simulated model, so they do not show how fast a real model answers.

### Accuracy with a live model

We tested with the real model on 23 December 2026, on two sets of questions.

| Question set | First version | Improved version |
|---|---|---|
| **New questions**, with answers written before the run | 19 of 24 | **22 of 24** |
| The 34 older questions, which we also used to find problems | 25 of 34 | **32 of 34**, 2 partly correct, 0 wrong |

**The new questions are the fairer measure**, because we had not adjusted the program to them. We wrote 25, but one is not counted because the server timed out on it twice. The two wrong answers showed two more problems. After the fixes, one of them is right and the other is partly right: a study plan that names day 1 to 3 without dates.

The largest cause of errors was our own checker: it blocked good answers because they also mentioned another date. It now works out what each date is, such as a deadline, a hand-in time or a suggestion.

Each question was asked once per version. The answers were graded by AI against answers written beforehand, and a team member has not checked the grades yet. See [the runs and the reasons](docs/live-evaluation-2026-12-23.md).

### Known limits

- All courses, grades and people are simulated. The app does not log in to TronClass or submit work.
- The student ID is a setting. It is not a login system.
- Answers that use a model can take from under a minute to several minutes, and remote services can time out.
- Lookups without a model understand Chinese only.
- The program checks can still block a correct answer or miss a wrong one. On test sentences not used for the first fixes, they blocked 6.5% of true ones and missed 15.5% of false ones. We fixed those cases too, but have no newer independent figure.
- The program checks can miss a wrong answer about a non-existent course if its name is in English and the date belongs to another course.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="team"></a>

## 6. Team contributions · 組員分工

<!-- TODO before submission: fill in all six members. -->

| Name · 姓名 | Student ID · 學號 | Responsibilities · 負責模組 |
|---|---|---|
| _To be added_ | _To be added_ | _To be added_ |
| _To be added_ | _To be added_ | _To be added_ |
| _To be added_ | _To be added_ | _To be added_ |
| _To be added_ | _To be added_ | _To be added_ |
| _To be added_ | _To be added_ | _To be added_ |
| _To be added_ | _To be added_ | _To be added_ |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<a id="structure"></a>

## 7. Project structure and documents · 專案結構與文件

```text
app.py              Streamlit interface
tronclass/          Source code: MCP server, MCP client, agents and checks
src/                Map of the source files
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
| [Verification log](VERIFICATION_LOG.md) | System 1 failures, System 2 guardrails and reflection |
| [User guide](docs/user-guide.md) (中文) | Every feature, model setup and server maintenance |
| [Agent collaboration](docs/agent-collaboration.md) (中文) | Roles, permissions, review rules and logs |
| [Defect comparisons](docs/defect-comparisons.md) (中文) | Problems before and after each fix |
| [Verification report](docs/verification-report-2026-12.md) (中文) | Test method, results and remaining work |
| [Live accuracy run](docs/live-evaluation-2026-12-23.md) | All questions, grades and reasons |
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
