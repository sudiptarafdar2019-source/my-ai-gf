"""Asks for the keys on the server itself, so they never pass through a chat or a repository."""
import getpass, os, re, secrets, sys
from .config import Settings

PATH = Settings.data / ".env"
MAIN = [
    ("OPENROUTER_API_KEY", "OpenRouter key (starts with sk-or-)", True, r"sk-or-\S+", True),
    ("APP_PASSWORD", "Choose a password for the web app (10 or more letters or numbers, no spaces)", True, r"[^\s\"'#=]{10,100}", True),
    ("HIS_NAME", "Your first name", False, r"[^\"'#=]{1,40}", True),
    ("SARVAM_API_KEY", "Sarvam key for Hindi voice notes (optional)", True, r"\S+", False),
    ("N8N_WEBHOOK_URL", "n8n webhook to call when she writes (optional)", False, r"https?://\S+", False),
]
TELEGRAM = [
    ("TG_API_ID", "api_id of HER account, from my.telegram.org", False, r"\d{4,12}", True),
    ("TG_API_HASH", "api_hash of HER account", True, r"[0-9a-f]{32}", True),
    ("OWNER", "YOUR OWN Telegram username, without @", False, r"[A-Za-z][A-Za-z0-9_]{3,31}|\d{5,15}", True),
]


def read():
    lines = PATH.read_text(encoding="utf-8").splitlines() if PATH.exists() else []
    return dict(x.split("=", 1) for x in lines if "=" in x and not x.startswith("#"))


def write(values):
    fd = os.open(PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join(f"{k}={v}\n" for k, v in values.items()))


def ask(questions, only_missing=False):
    Settings.data.mkdir(parents=True, exist_ok=True)
    values = read()
    values.setdefault("API_TOKEN", secrets.token_hex(24))
    write(values)
    todo = [q for q in questions if not (only_missing and (values.get(q[0]) or not q[4] and q[0] in values))]
    if not todo:
        return
    if not sys.stdin.isatty():
        if all(values.get(q[0]) for q in todo if q[4]):
            return                                      # only optional ones are open
        raise SystemExit("Some answers are missing. Run:  tara setup")
    print("\nWhat you type stays on this server. Keys and passwords don't show while you type or paste.\n")
    for key, label, secret, rule, needed in todo:
        old = values.get(key)
        hint = " [Enter keeps the current one]" if old else "" if needed else " [Enter skips]"
        while True:
            v = (getpass.getpass if secret else input)(f"{label}{hint}: ").strip().lstrip("@")
            if not v and (old or not needed):
                v = old or ""
                break
            if re.fullmatch(rule, v):
                break
            print("  That doesn't look right, please try again.")
        values[key] = v
        write(values)
    print("\nSaved.")
