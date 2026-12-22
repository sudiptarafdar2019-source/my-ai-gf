"""Starts everything: her memory, her brain, the web app and, if it is set up, Telegram."""
import asyncio, logging
from . import telegram
from .config import Settings, clock
from .engine import Engine
from .hub import Hub
from .llm import LLM
from .store import Store
from .voice import Voice
from .web import serve

log = logging.getLogger("tara")


async def run():
    Settings.data.mkdir(parents=True, exist_ok=True)
    store = Store(Settings.data / "tara.db")
    hub = Hub(store)
    llm = LLM(on_cost=lambda usd: store.set("cost", store.get("cost", 0) + usd))
    voice = Voice() if Settings.sarvam_key else None
    eng = Engine(store, llm, hub, voice)
    if store.get("version") != Settings.version:
        store.set("version", Settings.version)
        if eng.t["pending"] and clock.now() >= eng.heart.s["away_until"]:      # after an update nobody waits on the old timing
            eng.t["open_at"] = min(eng.t["open_at"], clock.now() + 60)
    await serve(eng, hub)
    log.info("The web app is open.")
    if Settings.tg_api_id and Settings.tg_api_hash and Settings.owner:
        try:
            hub.telegram = await telegram.connect(eng, llm, voice)
        except Exception as e:                      # Telegram trouble must not take the web app down
            log.warning("Telegram didn't connect: %s: %s", type(e).__name__, e)
    if hub.telegram and voice:
        try:
            from .calls import Calls
            calls = Calls(hub.telegram.c, eng, voice, hub.telegram.him)
            await calls.start()
            eng.calls = hub.telegram.calls = calls
        except Exception as e:
            log.warning("Calls are off: %s: %s", type(e).__name__, e)
    was_live, told_at = False, 0
    while True:
        try:
            await eng.tick()
            live = clock.now() < eng.t["live_until"]
            if live != was_live:
                hub.online(live)
            if hub.telegram and (live != was_live or live and clock.now() - told_at > 50):
                await hub.telegram.online(live)
                told_at = clock.now()
            was_live = live
        except (ConnectionError, OSError) as e:
            log.warning("network: %s", e)
        except Exception:
            log.exception("something failed; she continues in a minute")
            await asyncio.sleep(55)
        if hub.telegram and not hub.telegram.c.is_connected():
            raise SystemExit("Telegram connection lost")   # Docker starts her again
        await asyncio.sleep(3)
