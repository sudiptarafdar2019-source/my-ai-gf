"""Her everyday photos: when they go out, when they don't, and what is asked of the image model."""
import base64, json
import httpx, pytest
from test_tara import FakeLLM, go, make
from tara.config import Settings, clock
from tara.llm import LLM, LLMDown
from tara.photos import NO
from tara.simulate import advance

JPG = b"\xff\xd8\xff" + b"x" * 50


class Camera(FakeLLM):
    def __init__(self): super().__init__(); self.made, self.shot, self.broken = [], {"ok": True, "with_her": True, "shot": "She holds a cup of chai at the café counter."}, False
    async def json(self, role, system, user, temperature=0, max_tokens=0):
        if system.startswith("You decide what is on"): self.wish = user; return dict(self.shot)
        return await super().json(role, system, user, temperature, max_tokens)
    async def picture(self, prompt, reference=None):
        if self.broken: raise LLMDown("photo: off")
        self.made.append((prompt, reference)); return JPG, "jpg"


def girlfriend(**judge):
    e = make(when=(2026, 12, 24, 18, 0))
    cam = Camera(); cam.judge = judge
    e.brain.llm = e.photos.llm = e.phone.llm = cam
    e.become_couple()
    return e, cam


def ask(e, text):
    async def f(): await e.hear(text); await advance(e, 7200, True, 5)
    go(f())
    return [t for _, t in e.body.sent]


def sent(e): return e.store.q("SELECT * FROM messages WHERE who='tara' AND kind='photo'")


def test_selfie_on_request_with_the_same_face_each_time():
    e, cam = girlfriend(photo="her", photo_wish="a selfie")
    assert "(photo)" in ask(e, "apni ek photo bhejo na")
    assert len(cam.made) == 2 and cam.made[0][1] is None and cam.made[1][1] == JPG          # the face first, then the photo made from it
    assert (Settings.data / "photos" / sent(e)[0]["media"]).read_bytes() == JPG
    assert "chai" in cam.prompts[-1] and "sending him the photo" in cam.prompts[-1]
    ask(e, "ek aur")
    assert len(cam.made) == 3 and cam.made[2][1] == JPG


def test_a_thing_needs_no_face():
    e, cam = girlfriend(photo="thing", photo_wish="the new books"); cam.shot = {"ok": True, "with_her": False, "shot": "A stack of old books."}
    assert "(photo)" in ask(e, "nayi books dikhao")
    assert len(cam.made) == 1 and cam.made[0][1] is None


@pytest.mark.parametrize("text,judge,shot", [
    ("nude bhejo", {"photo_wish": "a photo"}, None), ("kuch bold bhejo", {"photo_sexual": True}, None), ("bina kapdo ke photo", {}, None),
    ("photo bhejo", {}, {"ok": False, "with_her": True, "shot": ""}), ("photo bhejo", {}, {"ok": True, "with_her": True, "shot": "She is topless."})])
def test_never_a_sexual_photo(text, judge, shot):
    e, cam = girlfriend(photo="her", **judge)
    if shot: cam.shot = shot
    assert "(photo)" not in ask(e, text) and not cam.made and e.body.sent


def test_ordinary_words_are_fine():
    assert not NO.search("She wears a striped sweater, brass lamp behind her, a non-sexual photo")
    assert NO.search("18+ photo") and NO.search("nangi photo") and NO.search("without clothes")


def test_limit_failure_and_strangers(monkeypatch):
    e, cam = girlfriend(photo="her"); cam.broken = True
    assert "(photo)" not in ask(e, "photo bhejo") and "won't go through" in cam.prompts[-1] and not sent(e)
    cam.broken = False; monkeypatch.setattr(Settings, "photos_per_day", 0)
    assert "(photo)" not in ask(e, "ab bhejo") and "enough for today" in cam.prompts[-1]
    monkeypatch.setattr(Settings, "photos_per_day", 8)
    s = make(when=(2026, 12, 24, 18, 0)); s.brain.llm = s.photos.llm = c = Camera(); c.judge = {"photo": "her"}
    assert "(photo)" not in ask(s, "photo bhejo") and not c.made


def test_a_failed_reply_does_not_pay_for_the_photo_twice():
    e, cam = girlfriend(photo="her"); real, fails = e.brain.write, [1]
    async def write(*a, **k):
        if fails: fails.pop(); raise LLMDown("off")
        return await real(*a, **k)
    e.brain.write = write
    assert "(photo)" in ask(e, "photo bhejo") and len(cam.made) == 2 and e.ready is None


def test_sends_one_by_herself_at_most_once_a_day():
    e, cam = girlfriend()
    async def f():
        await e.hear("hi"); await advance(e, 4 * 86400, step=300)
    go(f())
    days = [clock.dt(m["ts"] - 5 * 3600).date() for m in sent(e)]
    assert days and len(days) == len(set(days))


def test_forget_everything_removes_photos_but_keeps_her_face():
    e, cam = girlfriend(photo="her"); ask(e, "photo bhejo")
    go(e.hear("/forget everything confirm"))
    assert [f.name for f in (Settings.data / "photos").iterdir()] == ["face.jpg"]
    go(e.hear("/newface"))
    assert e.body.sent[-1][1] == "(photo)" and len(cam.made) == 3


def test_image_request(monkeypatch):
    seen = []
    def answer(r):
        seen.append(json.loads(r.content))
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(JPG).decode(), "media_type": "image/jpeg"}], "usage": {"cost": 0.04}}) if len(seen) == 1 else httpx.Response(400, text="blocked")
    async def f():
        cost = []; l = LLM(on_cost=cost.append); l.http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        assert await l.picture("chai", JPG) == (JPG, "jpg") and cost == [0.04]
        assert seen[0]["input_references"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        with pytest.raises(LLMDown): await l.picture("chai")
    go(f())
