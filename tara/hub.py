"""Her hands: carries what she does to the web app and to Telegram. She answers wherever he last wrote."""
import asyncio, logging, time
import httpx
from .config import Settings, clock
from .push import Push

log = logging.getLogger("tara")


class Hub:
    def __init__(self, store):
        self.store, self.push, self.telegram = store, Push(store), None
        self.state, self.notices, self.watched_at = "", [], 0      # state: '', 'online', 'typing', 'recording'
        self.jobs, self.asked_on_web = set(), False

    def later(self, job):
        """Runs something in the background, so a slow phone network never holds her up."""
        t = asyncio.create_task(job)
        self.jobs.add(t)
        t.add_done_callback(self.jobs.discard)

    def body(self):
        """Telegram, if his last message came from there."""
        last = self.store.q("SELECT via FROM messages WHERE who='him' ORDER BY id DESC LIMIT 1")
        return self.telegram if last and last[0]["via"] == "telegram" else None

    def online(self, yes):
        self.state = "online" if yes else ""
        self.store.set("last_seen", clock.now())

    async def open(self):
        self.online(True)
        await (self.body().open() if self.body() else asyncio.sleep(1.2))

    async def wait(self, s):
        await asyncio.sleep(s)

    async def doing(self, state, s):
        self.state = state
        try:
            b = self.body()
            await (b.typing(s) if b and state == "typing" else b.recording(s) if b else asyncio.sleep(s))
        finally:
            self.state = "online"

    async def typing(self, s): await self.doing("typing", s)
    async def recording(self, s): await self.doing("recording", s)

    async def text(self, t):
        await self.deliver(t, lambda b: b.text(t))

    async def voice(self, ogg):
        await self.deliver("🎤 Voice note", lambda b: b.voice(ogg))

    async def deliver(self, preview, send):
        b = self.body()
        if b:
            await send(b)
        elif time.time() - self.watched_at > 6:          # the app isn't open on his screen
            self.later(self.push.send(preview))
        if Settings.n8n_webhook:
            self.later(self.tell_n8n(preview))

    async def tell_n8n(self, text):
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                (await c.post(Settings.n8n_webhook, json={"event": "tara_wrote", "text": text, "at": clock.dt().isoformat()})).raise_for_status()
        except httpx.HTTPError as e:
            log.warning("n8n didn't take the message: %s", type(e).__name__)

    async def system(self, t):
        """Answers to commands such as /status. Not part of the chat."""
        if self.telegram and not self.asked_on_web:
            await self.telegram.system(t)
        else:
            self.notices.append(t)
