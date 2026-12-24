"""Her hands: carries what she does to the web app and to Telegram. She answers wherever he last wrote."""
import asyncio, logging, time
from .config import Settings, clock
from .push import Push

log = logging.getLogger("tara")


class Hub:
    def __init__(self, store):
        self.store, self.push, self.telegram = store, Push(store), None
        self.state, self.notices, self.watched_at = "", [], 0      # state: '', 'online', 'typing', 'recording'
        self.jobs, self.asked_on_web = set(), False
        self.trouble = ""                                           # why Telegram isn't working, in plain words

    def later(self, job):
        """Runs something in the background, so a slow phone network never holds her up."""
        t = asyncio.create_task(job)
        self.jobs.add(t)
        t.add_done_callback(self.jobs.discard)

    async def try_telegram(self, job):
        """A Telegram problem must never swallow her reply: it is still stored and shown in the web app."""
        try:
            await job
            self.trouble = ""
        except Exception as e:
            self.trouble = f"Telegram refused: {type(e).__name__}: {e}"[:200]
            log.warning(self.trouble)

    def telegram_status(self):
        if not (Settings.tg_api_id and Settings.owner):
            return "not set up"
        t = self.store.get("tg_ignored")
        other = f" She ignored a message from {t[1]}, because she only answers @{Settings.owner.lstrip('@')}." if t and clock.now() - t[0] < 86400 else ""
        return (self.trouble or ("connected" if self.telegram else "connecting")) + other

    def body(self):
        """Telegram, if his last message came from there."""
        last = self.store.q("SELECT via FROM messages WHERE who='him' ORDER BY id DESC LIMIT 1")
        web = last and last[0]["via"] == "web" and time.time() - self.watched_at < 120      # he is reading in the web app right now
        return None if web or not last else self.telegram

    def online(self, yes):
        self.state = "online" if yes else ""
        self.store.set("last_seen", clock.now())

    async def open(self):
        self.online(True)
        await (self.try_telegram(self.body().open()) if self.body() else asyncio.sleep(1.2))

    async def seen(self):
        """Marks his messages read right away, so blue ticks don't wait for her typing to finish."""
        b = self.body()
        if b and hasattr(b, "seen"):
            await self.try_telegram(b.seen())

    async def wait(self, s):
        await asyncio.sleep(s)

    async def doing(self, state, s):
        self.state = state
        try:
            b = self.body()
            await (self.try_telegram(b.typing(s) if state == "typing" else b.recording(s)) if b else asyncio.sleep(s))
        finally:
            self.state = "online"

    async def typing(self, s): await self.doing("typing", s)
    async def recording(self, s): await self.doing("recording", s)

    async def text(self, t):
        await self.deliver(t, lambda b: b.text(t))

    async def voice(self, ogg):
        await self.deliver("🎤 Voice note", lambda b: b.voice(ogg))

    async def photo(self, data, ext):
        await self.deliver("📷 Photo", lambda b: b.photo(data, ext))

    async def deliver(self, preview, send):
        b = self.body()
        if b:
            await self.try_telegram(send(b))
        elif time.time() - self.watched_at > 6:          # the app isn't open on his screen
            self.later(self.push.send(preview))

    async def system(self, t):
        """Answers to commands such as /status. Not part of the chat."""
        if self.telegram and not self.asked_on_web:
            await self.telegram.system(t)
        else:
            self.notices.append(t)
