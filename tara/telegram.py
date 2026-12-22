"""Optional: connects Tara to her own Telegram account. She talks to OWNER only; everyone else is ignored."""
import asyncio, io, logging
from telethon import TelegramClient, events, functions, types
from .config import Settings, clock

log = logging.getLogger("tara")
BIO = "AI character, not a real person. Runs privately."


def make_client():
    Settings.data.mkdir(parents=True, exist_ok=True)
    return TelegramClient(str(Settings.data / "tara"), int(Settings.tg_api_id), Settings.tg_api_hash,
                          catch_up=True, flood_sleep_threshold=120, device_model="Tara server", app_version="1.0")


class TelegramBody:
    """Her hands. 'open' is the moment she really opens the chat, so blue ticks and 'online' are true."""

    def __init__(self, client):
        self.c, self.peer, self.last_in, self.him, self.calls = client, None, 0, 0, None

    async def online(self, yes):
        await self.c(functions.account.UpdateStatusRequest(offline=not yes))

    async def open(self):
        await self.online(True)
        if self.last_in:
            await self.c.send_read_acknowledge(self.peer, max_id=self.last_in)
        await asyncio.sleep(1.5)

    async def wait(self, s):
        await asyncio.sleep(s)

    async def typing(self, s):
        async with self.c.action(self.peer, "typing"):
            await asyncio.sleep(s)

    async def recording(self, s):
        async with self.c.action(self.peer, "record-audio"):
            await asyncio.sleep(s)

    async def text(self, t):
        await self.c.send_message(self.peer, t, parse_mode=None, link_preview=False)

    async def voice(self, ogg):
        f = io.BytesIO(ogg)
        f.name = "voice.ogg"
        await self.c.send_file(self.peer, f, voice_note=True)

    async def system(self, t):
        await self.c.send_message(self.peer, "⚙️ " + t, parse_mode=None)


async def login():
    """Run once, by you, on the server. The phone number and code are typed here and go only to Telegram."""
    c = make_client()
    await c.start()
    await c(functions.account.UpdateProfileRequest(about=BIO))
    me = await c.get_me()
    print(f"\nLogged in as {me.first_name}. Her bio now says: {BIO}")
    await c.disconnect()


async def connect(eng, llm, voice):
    """Returns her Telegram hands, or None if the account isn't set up."""
    client = make_client()
    await client.connect()
    if not await client.is_user_authorized():
        log.warning("Telegram isn't logged in. Run: tara telegram")
        await client.disconnect()
        return None
    store, body = eng.store, TelegramBody(client)
    owner = Settings.owner.lstrip("@")
    owner_id = int(owner) if owner.isdigit() else await client.get_peer_id(owner)
    body.him = owner_id
    saved = store.get("peer")
    if saved:
        body.peer = types.InputPeerUser(*saved)
    elif not owner.isdigit():
        body.peer = await client.get_input_entity(owner)

    @client.on(events.NewMessage(incoming=True, from_users=[owner_id], func=lambda e: e.is_private))
    async def incoming(e):
        body.peer = await e.get_input_chat()
        body.last_in = max(body.last_in, e.id)
        store.set("peer", [body.peer.user_id, body.peer.access_hash])
        text, kind = e.raw_text or "", "text"
        if e.photo:
            kind = "photo"
            what = await llm.look(await e.download_media(bytes, thumb=-1)) if e.file.size < 8_000_000 else "a photo"
            text = f"[he sent a photo: {what}] {text}"
        elif e.voice or e.audio:
            kind = "voice"
            heard = await voice.listen(await e.download_media(bytes)) if voice and e.file.size < 5_000_000 else ""
            text = f"[voice note] {heard}" if heard else "[voice note, she couldn't play it properly]"
        elif e.sticker:
            kind, text = "sticker", f"[sticker {e.file.emoji or ''}]"
        elif e.media and not text:
            kind, text = "file", "[he sent a file or video she hasn't opened]"
        await eng.hear(text, kind, ext_id=f"tg{e.id}", ts=e.date.timestamp(), via="telegram")

    @client.on(events.Raw(types.UpdatePhoneCall))
    async def call(u):
        if not body.calls and isinstance(u.phone_call, types.PhoneCallRequested) and u.phone_call.admin_id == owner_id:
            await eng.hear("[he called her on Telegram; she didn't pick up]", "call", ext_id=f"call{u.phone_call.id}", via="telegram")

    await client.catch_up()
    log.info("Telegram is connected.")
    return body
