"""tara check: tries every service once and says in plain words what works."""
from .config import Settings
from .llm import LLM, LLMDown
from .phone import LOOK_UP
from .store import Store


async def check():
    cost = []
    llm = LLM(on_cost=cost.append)

    async def attempt(name, job, ok):
        try:
            r = await job
            print(f"{'OK     ' if ok(r) else 'PROBLEM'} {name}" + ("" if ok(r) else f": {str(r)[:200]}"))
        except LLMDown as e:
            print(f"PROBLEM {name}: {e}")

    ask = 'Return ONLY JSON: {"hello":"a two-word Hinglish greeting"}'
    await attempt("AI that writes her messages", llm.json("talk", ask, "Go.", max_tokens=100), lambda r: r.get("hello"))
    await attempt("AI that understands yours", llm.json("think", ask, "Go.", max_tokens=100), lambda r: r.get("hello"))
    if Settings.web_searches:
        await attempt("Web search on her phone", llm.web(LOOK_UP, "Search for: Kalka Shimla railway official page"), lambda r: r.get("found") and r.get("url"))
    if Settings.photos_per_day:
        await attempt("Her photos", llm.picture("A phone photo of a cup of chai on a wooden café table, window light, no people, no text."), lambda r: len(r[0]) > 5000)
    if Settings.sarvam_key:
        from .voice import Voice
        v = Voice()
        sound = b"".join([x async for x in v.stream("हेलो, सुन रहे हो?", 16000)])
        print("OK      Her voice" if sound else "PROBLEM Her voice: Sarvam sent no sound. Check the key and the credit.")
        if sound:
            heard = await v.listen_pcm(sound, 16000)
            print(f"OK      Her ears (heard: {heard})" if heard else "PROBLEM Her ears: Sarvam understood nothing.")
    else:
        print("OFF     Voice and calls: no Sarvam key yet")
    if Settings.tg_api_id and Settings.owner:
        s = Store(Settings.data / "tara.db").get("telegram_status", "she hasn't started yet")
        print(("OK     " if s == "connected" else "PROBLEM"), "Telegram:", s)
    else:
        print("OFF     Telegram: not set up yet")
    print(f"This check cost about ${sum(cost):.3f}.")
