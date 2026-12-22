"""Runtime configuration for TripDesk."""
from dataclasses import dataclass
from pathlib import Path
import os
import secrets

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def model_provider() -> str:
    provider = os.getenv("TRIPDESK_PROVIDER", "auto").lower()
    if provider == "auto":
        return "gemini" if os.getenv("GEMINI_API_KEY", "").strip() else "openai"
    if provider not in {"gemini", "openai"}:
        raise ValueError("TRIPDESK_PROVIDER must be auto, gemini or openai")
    return provider


def model_configured() -> bool:
    key = "GEMINI_API_KEY" if model_provider() == "gemini" else "OPENAI_API_KEY"
    return bool(os.getenv(key, "").strip())


def _flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes"}


def _local_secret(directory: Path) -> str:
    path = directory / "jwt.key"
    if not path.exists():
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(secrets.token_urlsafe(48))
        except FileExistsError:
            pass
    return path.read_text().strip()


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    jwt_secret: str
    mode: str = "demo"
    checkpoint_dsn: str = ""
    secure_cookies: bool = False
    allow_registration: bool = True
    session_seconds: int = 86400
    requests_per_minute: int = 20
    semantic_policy_search: bool = False
    public_origin: str = ""
    safety_backend: str = "moderation"
    live_daily_limit: int = 30

    def __post_init__(self):
        if self.mode not in {"demo", "live"}:
            raise ValueError("TRIPDESK_MODE must be demo or live")
        if len(self.jwt_secret.encode()) < 32:
            raise ValueError("JWT signing secret must contain at least 32 bytes")
        if self.safety_backend not in {"moderation", "nemo"}:
            raise ValueError("Invalid safety backend")
        if self.session_seconds < 60 or self.requests_per_minute < 1 or self.live_daily_limit < 1:
            raise ValueError("Invalid session duration or request limit")

    @classmethod
    def from_env(cls):
        directory = Path(os.getenv("TRIPDESK_DATA_DIR", str(ROOT / "data"))).resolve()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure = _flag("TRIPDESK_SECURE_COOKIES")
        secret = os.getenv("TRIPDESK_JWT_SECRET", "")
        if secure and not secret:
            raise ValueError("Set TRIPDESK_JWT_SECRET before enabling secure cookies")
        mode = os.getenv("TRIPDESK_MODE", "auto").lower()
        if mode == "auto":
            mode = "live" if model_configured() else "demo"
        return cls(
            data_dir=directory,
            jwt_secret=secret or _local_secret(directory),
            mode=mode,
            checkpoint_dsn=os.getenv("TRIPDESK_CHECKPOINT_DSN", ""),
            secure_cookies=secure,
            allow_registration=_flag("TRIPDESK_ALLOW_REGISTRATION", True),
            session_seconds=int(os.getenv("TRIPDESK_SESSION_SECONDS", "86400")),
            requests_per_minute=int(os.getenv("TRIPDESK_REQUESTS_PER_MINUTE", "20")),
            semantic_policy_search=_flag("TRIPDESK_SEMANTIC_POLICY_SEARCH"),
            public_origin=os.getenv("TRIPDESK_PUBLIC_ORIGIN", "").rstrip("/"),
            safety_backend=os.getenv("TRIPDESK_SAFETY_BACKEND", "moderation"),
            live_daily_limit=int(os.getenv("TRIPDESK_LIVE_DAILY_LIMIT", "30")),
        )
