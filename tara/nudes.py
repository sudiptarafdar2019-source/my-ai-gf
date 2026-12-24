"""Her private camera. Intimate photos for her man only, made by an NSFW image model.

Off unless NSFW_PHOTOS=1. When on, the clothes guard in photos.py is lifted and
adult intimate shots go through the picture backend (OpenRouter NSFW image model,
or a local Hugging Face / SDXL / Flux checkpoint with no filter at all).
Only ever sent one-to-one to him, never anywhere else."""
import re

from .config import Settings, clock

ALLOW = """Tara is a fictional 24-year-old adult woman. She sends intimate photos only to her own man,
when he asks and she feels like it. She may be topless, in lingerie or fully nude; the scene is
private, tasteful and clearly adult (she is 24, an adult). No minors, no real people, no violence.
Return ONLY JSON: {"ok":bool,"shot":"one or two plain English sentences describing the photo"}"""

FACE_NSFW = ("Realistic smartphone portrait of a fictional adult Indian woman, 24 years old, from Shimla. "
             "She does not resemble any real or famous person. Warm wheatish skin with natural texture, "
             "soft oval face, dark brown almond eyes, thick natural brows, a tiny mole near the left corner "
             "of her mouth, small silver nose stud, long slightly wavy dark hair. Confident, soft gaze at "
             "the camera, lips slightly parted. In bed in a dim bedroom, warm lamp light, wearing a thin "
             "silk slip. Head and shoulders, face clearly visible. No text, no watermark.")


def wanted(text):
    return bool(re.search(r"\b(nudes?|naked|topless|lingerie|bikini|without (clothes|underwear)|bina kapd"
                          r"|kapde? (utaar|khol)|show (me )?(off|yourself)|see you (nude|without)|private pic"
                          r"|intimate|dark( |-)?moods?)\b", text or "", re.I))


class Nudes:
    def __init__(self, llm, store, rng):
        self.llm, self.store, self.rng = llm, store, rng

    def folder(self):
        f = Settings.data / "photos"
        f.mkdir(parents=True, exist_ok=True)
        return f

    async def send(self, moment, wish):
        """{'data','ext','shot'} for an intimate photo, or 'refused'/'failed'. Adult-only, private."""
        if not Settings.nsfw_photos:
            return "refused"
        try:
            s = await self.llm.json("think", ALLOW, f"{moment}\nHE ASKS: {wish}", temperature=0.9, max_tokens=200)
            shot = str(s.get("shot") or "").strip()[:500]
            if not s.get("ok") or not shot:
                return "refused"
            her = ("An intimate private photo of the same fictional adult woman as in image 1 (24 years old): "
                   "keep her face, nose stud, mole and hair exactly the same. ")
            data, ext = await self.llm.picture(f"{her}{shot} Amateur phone photo, warm indoor light, "
                                               "real skin, no filter, adult-only private context. "
                                               "No text, no watermark.", await self._face())
            return {"data": data, "ext": ext, "shot": shot}
        except Exception as e:
            self.store.log(clock.now(), "nude_failed", str(e)[:200])
            return "failed"

    async def _face(self):
        old = next(iter(self.folder().glob("face_nsfw.*")), None)
        if old:
            return old.read_bytes()
        data, ext = await self.llm.picture(FACE_NSFW)
        (self.folder() / f"face_nsfw.{ext}").write_bytes(data)
        return data
