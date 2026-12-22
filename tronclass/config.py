"""Settings shared by the Streamlit app and batch evaluation."""

import os
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SECRETS_PATH = ROOT / ".streamlit" / "secrets.toml"
DEFAULT_CLOUDFLARE_MODEL = "anthropic/claude-haiku-4.5"
DEFAULT_WORKERS_MODEL = "@cf/qwen/qwen3.8-27b"
# Reviewed Workers Free candidates; keep paid models out of this UI option.
WORKERS_FREE_MODELS = (DEFAULT_WORKERS_MODEL, "@cf/zai-org/glm-4.7-flash")
WORKERS_REASONING_LEVELS = ("default", "off", "low", "medium", "xhigh")
WORKERS_THINKING_MODES = {
    DEFAULT_WORKERS_MODEL: WORKERS_REASONING_LEVELS,
    "@cf/zai-org/glm-4.7-flash": ("default", "on", "off"),
}
REMOTE_OLLAMA_MODEL = "tronclass-system1:latest"
REMOTE_OLLAMA_THINKING_PROFILE = "qwen3.8-27b"
ZEROTIER_GATEWAY_URL = "http://10.152.227.98:8080/v1"
# Ollama /v1/chat/completions thinking control. "default" sends nothing, so the
# model's own setting applies; native /api/chat "think" is not used on /v1.
THINKING_MODES = ("default", "off", "low", "medium", "xhigh", "on")  # Ollama on aliases medium; GLM on enables thinking.


def is_zerotier_gateway(base_url):
    """Match only the developer-controlled VPN origin, never a user allowlist."""
    try:
        url = urlparse(base_url)
        gateway = urlparse(ZEROTIER_GATEWAY_URL)
        return (url.scheme, url.hostname, url.port) == (gateway.scheme, gateway.hostname, gateway.port)
    except ValueError:
        return False


def local_config() -> dict:
    """Read the explicit project config, never search parent directories for keys."""
    if not SECRETS_PATH.is_file():
        return {}
    try:
        with SECRETS_PATH.open("rb") as source:
            values = tomllib.load(source)
    except (OSError, ValueError):
        raise ValueError("無法讀取 .streamlit/secrets.toml，請確認 TOML 格式。") from None
    if any(not isinstance(values.get(section, {}), dict) for section in ("app", "cloudflare")):
        raise ValueError("本機設定的 app 與 cloudflare 必須是 TOML table。")
    return values


def cloudflare_value(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        value = local_config().get("cloudflare", {}).get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"{name} 需為字串。")
    return value.strip()


def cloudflare_token() -> str:
    # Deliberately kept out of Settings, repr, asdict, conversation and eval logs.
    return cloudflare_value("CLOUDFLARE_API_TOKEN")


@dataclass(frozen=True)
class Settings:
    db_path: Path = ROOT / "sample_data" / "course.db"
    student_id: str = "S11200001"
    base_url: str = "http://localhost:11434/v1"
    model: str = ""
    temperature: float = 0.0
    seed: int = 42
    timeout_seconds: float = 180.0
    max_tokens: int | None = None
    reference_time: str = "2026-10-31T09:00:00+08:00"
    prompt_path: Path = ROOT / "prompts" / "system1.txt"
    provider: str = "ollama"
    cloudflare_account_id: str = ""
    cloudflare_gateway_id: str = ""
    thinking: str = "default"
    auto_thinking: bool = False
    thinking_profile: str = ""
    direct_course_queries: bool = False

    def __post_init__(self):
        if self.thinking_profile not in {"", "qwen3.8-27b", "glm-4.7-flash"}:
            raise ValueError("Unknown thinking model profile")
        if self.provider not in {"ollama", "cloudflare", "cloudflare_workers"}:
            raise ValueError("LLM_PROVIDER 需為 ollama、cloudflare 或 cloudflare_workers。")
        if self.thinking not in THINKING_MODES:
            raise ValueError("OLLAMA_THINKING 需為 default、off、low、medium 或 xhigh（舊版 on 等同 medium）。")
        if self.provider == "cloudflare" and self.thinking != "default":
            raise ValueError("思考模式設定只適用於 Ollama。")
        if self.provider == "cloudflare_workers" and self.thinking != "default":
            if self.thinking not in WORKERS_THINKING_MODES.get(self.model, ("default",)):
                raise ValueError("Workers AI 思考設定無效：Qwen3.8 使用 default／off／low／medium／xhigh，GLM 使用 default／on／off。")
        url = urlparse(self.base_url)
        if self.base_url and (url.scheme not in {"http", "https"} or not url.netloc or url.query or url.fragment or url.username or url.password):
            raise ValueError("模型網址需為 http(s) 網址，例如 http://localhost:11434/v1")
        if not self.base_url and self.provider == "ollama":
            raise ValueError("請填入 Ollama 模型網址。")
        if self.provider in {"cloudflare", "cloudflare_workers"}:
            if self.cloudflare_account_id and not re.fullmatch(r"[a-fA-F0-9]{32}", self.cloudflare_account_id):
                raise ValueError("Cloudflare 帳戶 ID 需為 32 位十六進位字元。")
            if self.base_url and url.hostname not in {"api.cloudflare.com", "localhost", "127.0.0.1", "::1"}:
                raise ValueError("Cloudflare 模式僅允許官方 API 網址。")
            if url.hostname == "api.cloudflare.com" and (url.scheme != "https" or url.port not in {None, 443}):
                raise ValueError("Cloudflare 官方 API 必須使用 HTTPS。")
            if self.provider == "cloudflare" and self.model and not self.model.startswith("anthropic/"):
                raise ValueError("Cloudflare Claude 模型名稱需以 anthropic/ 開頭。")
            if self.provider == "cloudflare_workers" and self.model and self.model not in WORKERS_FREE_MODELS:
                raise ValueError("Workers AI 免費額度模式僅支援清單中的模型。")
            if self.provider == "cloudflare" and self.temperature > 1:
                raise ValueError("Claude 的 temperature 必須介於 0 到 1。")
        moment = datetime.fromisoformat(self.reference_time)
        if moment.tzinfo is None:
            raise ValueError("情境時間需包含時區，例如 2026-10-31T09:00:00+08:00")
        if not 0 <= self.temperature <= 2:
            raise ValueError("temperature 必須介於 0 到 2。")
        if self.provider == "cloudflare" and self.max_tokens is None:
            object.__setattr__(self, "max_tokens", 2048)
        if self.timeout_seconds <= 0 or (self.max_tokens is not None and self.max_tokens < 1):
            raise ValueError("逾時秒數與自訂最大輸出 token 數必須大於零。")

    @classmethod
    def from_env(cls, provider=None):
        provider = provider or os.getenv("LLM_PROVIDER", local_config().get("app", {}).get("provider", "ollama"))
        account = cloudflare_value("CLOUDFLARE_ACCOUNT_ID") if provider in {"cloudflare", "cloudflare_workers"} else ""
        if provider in {"cloudflare", "cloudflare_workers"}:
            suffix = "/v1" if provider == "cloudflare" else ""
            base_url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai{suffix}" if account else ""
            model = (cloudflare_value("CLOUDFLARE_MODEL", DEFAULT_CLOUDFLARE_MODEL) if provider == "cloudflare"
                     else cloudflare_value("CLOUDFLARE_WORKERS_MODEL", DEFAULT_WORKERS_MODEL) or DEFAULT_WORKERS_MODEL)
        else:
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").rstrip("/")
            model = os.getenv("OLLAMA_MODEL", "").strip()
        raw_budget = os.getenv("LLM_MAX_TOKENS", "").strip()
        max_tokens = None if provider != "cloudflare" and raw_budget in {"", "0"} else int(raw_budget or "2048")
        thinking = (os.getenv("OLLAMA_THINKING", "").strip().lower() or "default") if provider == "ollama" else "default"
        if provider == "cloudflare_workers":
            thinking = cloudflare_value("CLOUDFLARE_WORKERS_THINKING", "default").lower() or "default"
        path = Path(os.getenv("TRONCLASS_DB_PATH", "sample_data/course.db")).expanduser()
        return cls(
            db_path=(ROOT / path).resolve() if not path.is_absolute() else path.resolve(),
            student_id=os.getenv("TRONCLASS_STUDENT_ID", "S11200001"),
            provider=provider,
            cloudflare_account_id=account,
            cloudflare_gateway_id=cloudflare_value("CLOUDFLARE_GATEWAY_ID") if provider == "cloudflare" else "",
            base_url=base_url,
            model=model,
            temperature=float(os.getenv("LLM_TEMPERATURE", "0")),
            seed=int(os.getenv("LLM_SEED", "42")),
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "600" if provider == "cloudflare_workers" else "180")),
            max_tokens=max_tokens,
            thinking=thinking,
            auto_thinking=os.getenv("TRONCLASS_AUTO_THINKING", "").lower() in {"1","true"},
            thinking_profile=os.getenv("TRONCLASS_THINKING_PROFILE", ""),
            direct_course_queries=os.getenv("TRONCLASS_DIRECT_COURSE_QUERIES", "").lower() in {"1","true"},
            reference_time=os.getenv("REFERENCE_TIME", "2026-10-31T09:00:00+08:00"),
        )
