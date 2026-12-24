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


# Defaults are NSFW-friendly models that exist on OpenRouter today (checked against
# https://openrouter.ai/api/v1/models, 2026-12-24). The old defaults — sao10k/l3-stardust-70b,
# neverscale/neverdream-v2-7b, weaverai/weaver-llama-3.3-70b — were delisted, which is why she
# stopped answering; gryphe/mythomax-l2-13b still exists but only has a 4K context, too small
# for what you send her. Every one can be swapped in data/.env without touching the code.
# A model id may also point at Hugging Face Inference: "hf:org/model" or an explicit
# "https://..." URL — see tara/llm.py:_route.
class Settings:
    openrouter_key = env("OPENROUTER_API_KEY")
    huggingface_key = env("HUGGINGFACE_API_KEY")   # optional; lets MODEL_* use "hf:org/model" ids
    huggingface_base = env("HUGGINGFACE_BASE", "https://router.huggingface.co/v1")  # hosted router;
    # for a dedicated Inference Endpoint put its own ".../v1" URL here instead
    model_talk = env("MODEL_TALK", "thedrummer/cydonia-24b-v4.1")       # writes her chat messages and roleplay (131K ctx)
    model_think = env("MODEL_THINK", "qwen/qwen3-next-80b-a3b-instruct")  # understands your messages, plans her day (262K ctx, cheap, strong Hindi/Hinglish)
    model_call = env("MODEL_CALL", "cognitivecomputations/dolphin-mistral-24b-venice-edition")  # talks on calls (fast, 128K ctx)
    model_backup = env("MODEL_BACKUP", "radixark/daisyrose-27b")        # backup if one fails (262K ctx)
    web_searches = int(env("WEB_SEARCHES", "12"))   # most web searches in one day; 0 turns them off
    model_photo = env("MODEL_PHOTO", "google/gemini-3-pro-image")   # must accept a reference image; the old
    # black-forest-labs/flux.1-kontext-pro was delisted from OpenRouter. Hosted image APIs block explicit content —
    # for uncensored photos run a local SDXL/Flux checkpoint with LoRAs on the VPS (e.g. Stable Diffusion WebUI
    # or ComfyUI) and point MODEL_PHOTO at it — see README.
    photos_per_day = int(env("PHOTOS_PER_DAY", "8"))   # 0 turns her photos off
    nsfw_photos = env("NSFW_PHOTOS") == "1"   # 1 lets her send intimate photos to you (needs an NSFW image model)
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
