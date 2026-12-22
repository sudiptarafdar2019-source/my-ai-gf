"""Phone notifications (Web Push). Works on iPhone once the app is on the Home Screen and has a real https address."""
import asyncio, base64, json, logging
from .config import Settings, clock

log = logging.getLogger("tara")


class Push:
    def __init__(self, store):
        self.store, self._key = store, None

    def key(self):
        if not self._key:
            from py_vapid import Vapid02
            path = Settings.data / "push.pem"
            self._key = Vapid02.from_file(str(path)) if path.exists() else Vapid02()
            if not path.exists():
                self._key.generate_keys()
                self._key.save_key(str(path))
                path.chmod(0o600)
        return self._key

    def public(self):
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        raw = self.key().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    def add(self, sub):
        self.store.x("INSERT OR REPLACE INTO devices VALUES(?,?,?)", sub["endpoint"], json.dumps(sub), clock.now())

    async def send(self, text):
        for d in self.store.q("SELECT * FROM devices"):
            if await asyncio.to_thread(self._send, json.loads(d["sub"]), text) in (404, 410):    # he removed the app
                self.store.x("DELETE FROM devices WHERE endpoint=?", d["endpoint"])

    def _send(self, sub, text):
        from pywebpush import WebPushException, webpush
        try:
            return webpush(sub, json.dumps({"title": "Tara", "body": text[:160]}), vapid_private_key=self.key(),
                           vapid_claims={"sub": Settings.public_url or "https://example.com"}, ttl=86400, timeout=10,
                           headers={"Urgency": "high"}).status_code
        except WebPushException as e:
            code = e.response.status_code if e.response is not None else 0
            log.warning("notification failed: %s", code or type(e).__name__)
            return code
        except Exception as e:
            log.warning("notification failed: %s", type(e).__name__)
