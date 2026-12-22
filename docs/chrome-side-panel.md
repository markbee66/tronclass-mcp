# Chrome side panel · Chrome 側邊欄

The extension keeps the course page visible while students ask questions, check sources or manage personal tasks. The label **Sample data** applies on every site. Chrome provides the side panel. The existing local Streamlit app supplies the interface, MCP client, agents and verification.

看課程頁時，按擴充功能圖示即可在旁邊問問題、查看依據或管理個人待辦。側欄固定標示「模擬資料」。瀏覽器負責顯示，本機程式沿用既有的 MCP 查詢、代理與查核機制。

## Setup · 安裝

1. Use Chrome 116 or newer. Run `Start-Panel.bat` in the project root on Windows. Leave the terminal open. It starts the same local service as `Start-App.bat` without opening a browser tab. If that service is already running on this version, reuse it.

   使用 Chrome 116 以上版本。執行專案根目錄的 `Start-Panel.bat`，保留視窗。若已在執行這版的 `Start-App.bat`，直接沿用該服務即可。

2. Open `chrome://extensions`, enable Developer mode and choose **Load unpacked**. Select the `chrome-extension` folder containing `manifest.json`. If using the ZIP, extract it first. Pin the extension in Chrome.

   開啟 `chrome://extensions`，啟用開發人員模式，按「載入未封裝項目」，選取含有 `manifest.json` 的 `chrome-extension` 資料夾。使用 ZIP 時先解壓縮。將擴充功能釘選至工具列。

3. Click the extension icon while viewing any page. The default port is 8501. If the launcher shows a different number, select **連線 · Port**, enter that number, and click **重連 · Connect**. After a successful connection the extension remembers only the port. Reload the extension in Chrome after changing its files.

   在任意頁面點圖示。預設使用 8501。若啟動視窗列出的連接埠不同，按「連線」，填入該數字後重連。擴充功能只記住上次成功連線的連接埠。更新擴充功能檔案後請在管理頁按重新載入。

4. Open the upper-left menu inside the assistant to choose language, chat and model settings. The panel starts with Cloudflare Workers AI selected. Supported direct queries require no model account. The panel and full page share saved chats and tasks but have separate UI sessions. Reload if a conversation was changed elsewhere.

   助理左上角可調整語言、聊天室和模型設定。側欄預選 Cloudflare Workers AI。支援的本機查詢不需要金鑰。側欄與完整版共用已存聊天和待辦，介面設定各自運作。同一聊天室若在別處更新，請重新載入。

## Evaluation · 展示證據

**Before** — The student switched between a course tab and the standalone assistant. **After** — The toolbar opens a side panel beside the active tab. For a fair comparison, capture the same question with the same reference date in both interfaces. Use a simulated course page or remove identifying information from screenshots.

**改善前**要切換分頁，**改善後**可保留課程頁並在側欄提問。兩張截圖請使用相同日期及問題。使用模擬頁面或先遮蔽個資。

With the default reference date of 2026-10-31, ask **幫我找這周要完成的報告**. Expect one overdue report and two separate personal tasks on the original sample data. Expand the evidence section to show MCP tool calls. Personal task results can differ after edits.

以模擬日期 2026-10-31 詢問「幫我找這周要完成的報告」。初始範例會列出一份逾期報告及兩筆個人待辦。展開來源可核對工具。修改過的待辦可能不同。

![Narrow extension view with a local MCP answer](chrome-panel-example.png)

The screenshot shows the extension page at 365 px in an isolated Chrome test profile. A separate toolbar action test confirmed a native SIDE_PANEL context. No live model request was needed.

## Data boundary · 資料邊界

Chrome side panel → localhost Streamlit → existing MCP client and authorized tools → sample course SQLite and local personal data. Model-backed requests follow the existing provider settings. The extension requests only the [Chrome sidePanel permission](https://developer.chrome.com/docs/extensions/reference/api/sidePanel). It has no content script or site permissions. It does not read the current tab, school login, cookies or live course records. The local app may send questions and supporting data to the selected model provider. Do not enter school credentials.

Chrome 側欄只連本機介面，不會讀取目前分頁、校方帳密、Cookie 或真實課程。需要生成模型的問題仍由原系統依設定送至所選服務。請勿輸入校方密碼。這是回應評審操作便利性建議的原型，沒有宣稱校方授權串接。
