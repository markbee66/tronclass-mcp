# Source code map · 原始碼位置

The source code is in [`tronclass/`](../tronclass/), and the web interface starts from [`app.py`](../app.py). The code stays there because the start scripts, tests and commands use those paths.

程式碼放在 `tronclass/`，網頁介面從 `app.py` 啟動。啟動檔、測試和指令都使用這些路徑，所以沒有搬進 `src/`。

| Part | File |
|---|---|
| MCP server (40 tools) | [mcp_server.py](../tronclass/mcp_server.py) |
| MCP client | [mcp_bridge.py](../tronclass/mcp_bridge.py), [mcp_host.py](../tronclass/mcp_host.py) |
| Client orchestrator | [assistant.py](../tronclass/assistant.py) |
| Multi-agent logic | [agents.py](../tronclass/agents.py), [review.py](../tronclass/review.py), [review_policy.py](../tronclass/review_policy.py) |
| Program checks | [answer_check.py](../tronclass/answer_check.py), [evidence.py](../tronclass/evidence.py) |
| Web interface | [app.py](../app.py), [planner_ui.py](../tronclass/planner_ui.py), [chat_ui.py](../tronclass/chat_ui.py) |
| Chrome side panel | [chrome-extension/](../chrome-extension/) |
| System 1 version | [system1.py](../tronclass/system1.py) |

To run it, see [Getting started](../README.md#getting-started).
