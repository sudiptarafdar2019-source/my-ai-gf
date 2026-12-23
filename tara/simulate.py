"""Chat with Tara in a terminal, with fast-forward. No Telegram needed."""
import asyncio
from .config import Settings, clock
from .engine import Engine
from .llm import LLM
from .store import Store


class SimBody:
    def __init__(self, show=print):
        self.show, self.sent, self.sys = show, [], []

    async def open(self): pass
    async def wait(self, s): clock.frozen += s
    async def typing(self, s): clock.frozen += s
    async def recording(self, s): clock.frozen += s

    async def text(self, t):
        self.sent.append((clock.now(), t))
        self.show(f"  [{clock.dt():%a %H:%M}] Tara: {t}")

    async def voice(self, b): await self.text("(voice note)")
    async def photo(self, data, ext): await self.text("(photo)")

    async def system(self, t):
        self.sys.append(t)
        self.show("  ⚙ " + t.replace("\n", "\n    "))


async def advance(eng, seconds, until_reply=False, step=None):
    """Moves time forward. Stops early once she has sent something, if asked."""
    end, n = clock.frozen + seconds, len(eng.body.sent)
    while clock.frozen < end:
        await eng.tick()
        if until_reply and len(eng.body.sent) > n:
            return True
        busy = eng.t["pending"] or eng.store.q("SELECT 1 FROM messages WHERE appraised=0 LIMIT 1")
        clock.frozen += step or (10 if busy and seconds < 7200 else 60 if busy else 300)
    return False


async def main():
    if not Settings.openrouter_key:
        raise SystemExit("Add OPENROUTER_API_KEY to .env first.")
    clock.frozen = clock.now()
    Settings.data.mkdir(parents=True, exist_ok=True)
    store = Store(Settings.data / "practice.db")
    eng = Engine(store, LLM(on_cost=lambda u: store.set("cost", store.get("cost", 0) + u)), SimBody())
    clock.frozen = max(clock.frozen, store.get("sim_time", 0))
    print("Test chat with Tara (separate from the live one). /skip 3h or /skip 2d moves time. /scores shows her feelings. Ctrl+C to leave.\n")
    while True:
        try:
            line = (await asyncio.to_thread(input, f"[{clock.dt():%a %H:%M}] You: ")).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line.startswith("/skip"):
            try:
                n = line.split()[1]
                await advance(eng, float(n[:-1]) * {"m": 60, "h": 3600, "d": 86400}[n[-1]])
            except (IndexError, KeyError, ValueError):
                print("  Use /skip 30m, /skip 3h or /skip 2d")
        elif line:
            await eng.hear(line)
            if not line.startswith("/") and not await advance(eng, 40 * 3600, until_reply=True, step=15):
                print("  (no reply)")
        store.set("sim_time", clock.frozen)
