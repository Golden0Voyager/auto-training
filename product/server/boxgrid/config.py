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


def get_settings() -> Settings:
    db_path = Path(os.environ.get("BOXGRID_DB", str(DEFAULT_DB))).expanduser()
    token_dir = Path(
        os.environ.get("GARMIN_TOKEN_DIR", str(Path.home() / ".garmin-mcp-lite"))
    ).expanduser()
    user_id = os.environ.get("BOXGRID_USER_ID", "u_local")
    return Settings(db_path=db_path, garmin_token_dir=token_dir, default_user_id=user_id)
