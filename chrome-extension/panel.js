const frame = document.querySelector("iframe");
const statusBox = document.querySelector("section");
const config = document.querySelector("#config");
const port = document.querySelector("#port");
const settings = document.querySelector("#settings");
const help = document.querySelector("#help");
let origin, timer;

function showSettings(open) {
  config.hidden = !open;
  settings.setAttribute("aria-expanded", String(open));
  if (open) port.focus();
}

function connect() {
  if (!port.reportValidity()) return;
  clearTimeout(timer);
  showSettings(false);
  const number = String(port.valueAsNumber);
  origin = "http://localhost:" + number;
  frame.hidden = help.hidden = true;
  statusBox.hidden = false;
  statusBox.querySelector("h1").textContent = "正在連接本機助理…";
  timer = setTimeout(() => {
    statusBox.querySelector("h1").textContent = "等待本機助理回應";
    help.hidden = false;
  }, 8000);
  frame.src = origin + "/?sidepanel=1";
}

window.addEventListener("message", event => {
  if (event.source !== frame.contentWindow || event.origin !== origin ||
      event.data !== "tronclass-panel-ready-v1") return;
  clearTimeout(timer);
  localStorage.setItem("port", new URL(origin).port);
  statusBox.hidden = true;
  frame.hidden = false;
});
settings.onclick = () => showSettings(config.hidden);
config.onsubmit = event => { event.preventDefault(); connect(); };
document.querySelector("#retry").onclick = connect;
port.value = localStorage.getItem("port") || "8501";
if (!port.validity.valid) port.value = "8501";
connect();
