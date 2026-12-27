from dataclasses import dataclass
from pathlib import Path
import os


PRODUCT_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = PRODUCT_ROOT / "var" / "boxgrid.db"


@dataclass(frozen=True)
class Settings:
    db_path: Path
    garmin_token_dir: Path
    default_user_id: str
    base_url: str
    secret_key: str
    email_backend: str
    smtp_host: str | None
    smtp_port: int | None
    smtp_user: str | None
    smtp_password: str | None
    smtp_from: str | None
    admin_email: str | None
    vision_base_url: str | None = None
    vision_api_key: str | None = None
    vision_model: str | None = None
    vision_timeout_seconds: float = 60.0


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _float_env(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def get_settings() -> Settings:
    db_path = Path(_env("BOXGRID_DB", str(DEFAULT_DB))).expanduser()
    token_dir = Path(
        _env("GARMIN_TOKEN_DIR", str(Path.home() / ".garmin-mcp-lite"))
    ).expanduser()
    port = _env("SMTP_PORT")
    return Settings(
        db_path=db_path,
        garmin_token_dir=token_dir,
        default_user_id=_env("BOXGRID_USER_ID", "u_local") or "u_local",
        base_url=_env("BOXGRID_BASE_URL", "http://127.0.0.1:8787") or "http://127.0.0.1:8787",
        secret_key=_env("BOXGRID_SECRET_KEY", "dev-only-change-me") or "dev-only-change-me",
        email_backend=_env("BOXGRID_EMAIL_BACKEND", "log") or "log",
        smtp_host=_env("SMTP_HOST"),
        smtp_port=int(port) if port and port.isdigit() else None,
        smtp_user=_env("SMTP_USER"),
        smtp_password=_env("SMTP_PASSWORD"),
        smtp_from=_env("SMTP_FROM"),
        admin_email=_env("BOXGRID_ADMIN_EMAIL"),
        vision_base_url=_env("VISION_BASE_URL"),
        vision_api_key=_env("VISION_API_KEY"),
        vision_model=_env("VISION_MODEL"),
        vision_timeout_seconds=_float_env("VISION_TIMEOUT_SECONDS", 60.0),
    )
