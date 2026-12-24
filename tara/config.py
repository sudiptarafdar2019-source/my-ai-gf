"""Settings (read from .env) and the clock. The simulator moves the clock; nothing else calls time.time()."""
import os, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
TZ = ZoneInfo("Asia/Kolkata")


def load_env(path=ROOT / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


load_env()
load_env(Path(os.environ.get("DATA_DIR") or ROOT / "data") / ".env")   # where "tara setup" saves the keys


def env(name, default=""):
    return os.environ.get(name, "") or default


class Settings:
    openrouter_key = env("OPENROUTER_API_KEY")
    model_talk = env("MODEL_TALK", "anthropic/claude-sonnet-5.6")
    model_think = env("MODEL_THINK", "anthropic/claude-haiku-5.5")
    model_call = env("MODEL_CALL", model_think)   # calls need a fast one
    model_backup = env("MODEL_BACKUP", "deepseek/deepseek-v4.1-flash")
    web_searches = int(env("WEB_SEARCHES", "12"))   # most web searches in one day; 0 turns them off
    model_photo = env("MODEL_PHOTO", "google/gemini-nano-banana-2.1")   # must accept a reference image
    photos_per_day = int(env("PHOTOS_PER_DAY", "8"))   # 0 turns her photos off
    app_password = env("APP_PASSWORD")        # opens the web app
    public_url = env("PUBLIC_URL")            # set by install.sh
    version = env("TARA_VERSION", "dev")
    sarvam_key = env("SARVAM_API_KEY")
    voice_speaker = env("VOICE_SPEAKER", "priya")
    voice_model = env("VOICE_MODEL", "bulbul:v3")
    tg_api_id = env("TG_API_ID")
    tg_api_hash = env("TG_API_HASH")
    owner = env("OWNER")  # your username (without @) or your numeric Telegram id
    his_name = env("HIS_NAME")
    data = Path(env("DATA_DIR", str(ROOT / "data")))


class Clock:
    offset = 0.0
    frozen = None

    def now(self):
        return self.frozen if self.frozen is not None else time.time() + self.offset

    def dt(self, ts=None):
        return datetime.fromtimestamp(self.now() if ts is None else ts, TZ)


clock = Clock()
