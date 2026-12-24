"""Real Telegram calls. She hears him through Sarvam, thinks with the AI model, and speaks Hindi. Needs Telegram and a Sarvam key."""
import array, asyncio, logging, math, re, time
from pytgcalls import PyTgCalls
from pytgcalls.exceptions import CallDiscarded
from pytgcalls.types import CallConfig, ChatUpdate, Device, Direction, ExternalMedia, MediaStream, RecordStream, StreamFrames
from pytgcalls.types.raw import AudioParameters
from .config import clock
from .heart import AI_WORD, ASK_AI, DISTRESS
from .llm import LLMDown

log = logging.getLogger("tara")
EAR, MOUTH, STEP = 16000, 24000, 0.01                    # samples a second in, out, and seconds per frame
LONGEST = 25 * 60
HELP_LINE = "मैं AI हूँ, पर मुझे तुम्हारी फ़िक्र है। अभी किसी अपने को पास बुलाओ। Tele-MANAS पर call करो, one four four one six। Emergency हो तो one one two।"
TRUTH = "सच बोलूँ? मैं AI हूँ, इंसान नहीं।"
BAD_LINE = "अरे, आवाज़ ठीक से नहीं आ रही। मैं message करती हूँ, ठीक है?"


PyTgCalls.notice_displayed = True                         # no version check over the internet at each start


class Ear:
    """Cuts the incoming sound into sentences. A sentence ends after 0.7 seconds of quiet."""
    def __init__(self):
        self.said, self.before, self.buf = asyncio.Queue(), [], []
        self.floor, self.loud, self.quiet = 120.0, 0, 0

    def feed(self, pcm):
        a = array.array("h", pcm[:len(pcm) // 2 * 2])
        if not a:
            return
        rms = math.sqrt(math.sumprod(a, a) / len(a))
        speech = rms > max(260, 3 * self.floor)
        if not speech:
            self.floor += (rms - self.floor) * 0.02       # learns how noisy his room is
        if self.buf:
            self.buf.append(pcm)
            self.loud += speech
            self.quiet = 0 if speech else self.quiet + 1
            if self.quiet >= 70 or len(self.buf) > 2700:
                if self.loud >= 20:                       # shorter than 0.2 s is a cough or a click
                    self.said.put_nowait(b"".join(self.buf))
                self.buf, self.loud, self.quiet = [], 0, 0
        else:
            self.before = (self.before + [pcm])[-25:]     # keeps the first syllable
            if speech:
                self.buf, self.before, self.loud, self.quiet = self.before, [], 1, 0

    @property
    def interrupting(self):
        return self.loud > 35


class Call:
    """One phone call."""
    def __init__(self, tg, who, eng, voice):
        self.tg, self.who, self.eng, self.voice = tg, who, eng, voice
        self.ear, self.out, self.on, self.lines, self.distress = Ear(), bytearray(), True, [], False
        self.began = time.monotonic()

    async def speak_frames(self):
        """Sends sound at exactly real-time speed, and silence when she has nothing to say."""
        size, due = int(MOUTH * STEP) * 2, time.monotonic()
        while self.on:
            if self.ear.interrupting and self.out:        # he talks over her: she stops
                self.out.clear()
            piece = bytes(self.out[:size])
            del self.out[:size]
            await self.tg.send_frame(self.who, Device.MICROPHONE, piece.ljust(size, b"\0"))
            due = max(due + STEP, time.monotonic() - 0.2)
            await asyncio.sleep(max(0, due - time.monotonic()))

    async def say(self, text):
        self.lines.append(("tara", text))
        self.eng.store.add_message(clock.now(), "tara", "[on the phone] " + text, "call", via="telegram")
        async for pcm in self.voice.stream(text, MOUTH):
            if not self.on or self.ear.interrupting:      # he hung up, or he is talking: she listens
                return
            self.out += pcm

    async def think(self, heard, note=""):
        """Returns (what she says, whether she hangs up afterwards)."""
        try:
            say, end = await self.eng.brain.speak(self.lines, heard, note)
        except LLMDown:
            return BAD_LINE, True
        return say or "हम्म", end

    async def answer(self, heard):
        self.distress = distress = bool(self.distress or DISTRESS.search(heard))     # stays on for the whole call
        asked = ASK_AI.search(heard)
        sincere = asked and (AI_WORD.search(heard) or not self.eng.couple())
        note = ("He may be in real danger or thinking of ending his life. Be warm, calm and direct. Say you are an AI and a real person should be with him. Ask if he is safe now. "
                "Give Tele-MANAS 14416 and 112. No jokes, no romance, no method details. Do not hang up." if distress
                else "He asks if she is real. She tells the truth gently: she is an AI. The word AI must be in it." if sincere
                else "He may be asking if she is real. If he truly wants to know, she says gently that she is an AI. If it is teasing, a compliment or a scene, she teases back and doesn't swear that she is human." if asked else "")
        say, end = await self.think(heard, note)
        if distress and not any("14416" in t or HELP_LINE in t for w, t in [*self.lines, ("tara", say)] if w == "tara"):
            say, end = (HELP_LINE if say == BAD_LINE else say + " " + HELP_LINE), False
        if sincere and not re.search(r"\bAI\b|एआई|ए आई", say):
            say = TRUTH
        return say, end and not distress

    async def heard_next(self, wait):
        """His next words, with everything he added while she was thinking. '' after a silence, None if he hung up."""
        silent = 0.0
        while self.on:
            try:
                pcm = await asyncio.wait_for(self.ear.said.get(), 0.25)
            except asyncio.TimeoutError:
                silent = 0 if self.out or self.ear.buf else silent + 0.25
                if silent >= wait:
                    return ""
                continue
            while not self.ear.said.empty():
                pcm += self.ear.said.get_nowait()
            text = await self.voice.listen_pcm(pcm[-EAR * 2 * 29:], EAR)
            if text:
                return text
        return None

    async def talk(self, opening):
        self.lines.append(("tara", opening[0]))
        self.eng.store.add_message(clock.now(), "tara", "[on the phone] " + opening[0], "call", via="telegram")
        self.out += opening[1]
        silences = 0
        while self.on:
            heard = await self.heard_next(10)
            if heard is None:
                return
            if heard:
                silences = 0
                self.lines.append(("him", heard))
                self.eng.store.add_message(clock.now(), "him", "[on the phone] " + heard, "call", via="telegram")
                late = time.monotonic() - self.began > LONGEST
                say, end = await self.answer(heard) if not late else (await self.think(heard, "The call has been long. She says a warm goodbye and hangs up."))
                end = end or late
            else:
                silences += 1
                say, end = ("हेलो? सुन रहे हो?", False) if silences == 1 else ("लगता है network चला गया। बाद में बात करते हैं।", True)
            await self.say(say)
            if end:
                while self.out and self.on:
                    await asyncio.sleep(0.1)
                await asyncio.sleep(0.4)
                return


class Calls:
    def __init__(self, client, eng, voice, him):
        self.tg, self.eng, self.voice, self.him, self.call, self.busy = PyTgCalls(client), eng, voice, him, None, False
        self.tasks = set()
        self.tg.add_handler(self.update)

    async def start(self):
        await self.tg.start()
        log.info("Calls are on.")

    def later(self, job):
        t = asyncio.create_task(job)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def update(self, _, u):
        if u.chat_id != self.him:                         # she talks to nobody else
            return
        if isinstance(u, StreamFrames):
            if self.call and u.direction == Direction.INCOMING:
                for f in u.frames:
                    self.call.ear.feed(f.frame)
        elif isinstance(u, ChatUpdate) and u.status & ChatUpdate.Status.INCOMING_CALL:
            self.later(self.he_calls())
        elif isinstance(u, ChatUpdate) and u.status & ChatUpdate.Status.LEFT_CALL and self.call:
            self.call.on = False                          # he hung up, even if she was still picking up

    async def he_calls(self):
        if self.busy:
            return
        if not self.eng.picks_up():
            self.eng.store.add_message(clock.now(), "him", "[he called her on Telegram; she couldn't pick up]", "call", via="telegram")
            self.eng.t["call_at"] = clock.now() + self.eng.rng.uniform(60, 240) if self.eng.couple() else 0      # she calls back
            return
        await self.run("He is calling her and she picks up. Her first words, short, the way she answers his call.", wait=self.eng.rng.uniform(2, 7))

    def she_calls(self, why):
        if not self.busy:
            self.later(self.run(why, ring=True))

    async def run(self, why, ring=False, wait=0):
        """Prepares her first words while it rings, connects, talks, hangs up."""
        self.busy = self.eng.in_call = True
        call = self.call = Call(self.tg, self.him, self.eng, self.voice)
        first = self.eng.store.q("SELECT IFNULL(MAX(id),0) i FROM messages")[0]["i"]
        mouth, connected = None, False
        try:
            async def prepare():
                say, _ = await self.eng.brain.speak([], "", why)
                return say or "हेलो?", b"".join([x async for x in self.voice.stream(say or "हेलो?", MOUTH)])
            opening, _ = await asyncio.gather(prepare(), asyncio.sleep(wait))
            if not opening[1]:
                raise LLMDown("Sarvam gave no sound. Check the key and the credit.")
            if not call.on:
                raise CallDiscarded(self.him)             # without this, "answering" would ring him back
            await asyncio.wait_for(self.tg.play(self.him, MediaStream(ExternalMedia.AUDIO, AudioParameters(MOUTH, 1)), CallConfig(timeout=45)), 75)
            connected = True
            await self.tg.record(self.him, RecordStream(True, AudioParameters(EAR, 1)))
            call.began, mouth = time.monotonic(), asyncio.create_task(call.speak_frames())
            talk = asyncio.create_task(call.talk(opening))
            await asyncio.wait({mouth, talk}, return_when=asyncio.FIRST_COMPLETED)
            call.on = False
            for t in (mouth, talk):
                t.cancel()
            for r in await asyncio.gather(mouth, talk, return_exceptions=True):
                if isinstance(r, Exception):
                    log.warning("call: %s: %s", type(r).__name__, r)
        except Exception as e:                            # declined, not answered, or a technical problem
            self.eng.last_error = "" if type(e).__name__ in ("CallDeclined", "CallBusy", "CallDiscarded", "TimedOutAnswer") else f"call: {type(e).__name__}: {e}"[:200]
            log.info("the call didn't happen: %s: %s", type(e).__name__, e)
        finally:
            call.on, self.call = False, None
            try:
                await self.tg.leave_call(self.him)
            except Exception:
                pass                                      # already over
            try:
                await self.eng.after_call(first, connected, ring, time.monotonic() - call.began)
            finally:
                self.busy = self.eng.in_call = False
