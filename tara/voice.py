"""Voice notes through Sarvam (optional: only active when SARVAM_API_KEY is set)."""
import asyncio, base64
import httpx
from imageio_ffmpeg import get_ffmpeg_exe
from .config import Settings


async def ffmpeg(data, *args):
    p = await asyncio.create_subprocess_exec(get_ffmpeg_exe(), "-loglevel", "error", "-i", "pipe:0", *args, "pipe:1",
                                             stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await p.communicate(data)
    if p.returncode:
        raise RuntimeError(err.decode()[:200])
    return out


class Voice:
    base = "https://api.sarvam.ai"

    def __init__(self):
        self.http = httpx.AsyncClient(timeout=60, headers={"api-subscription-key": Settings.sarvam_key})

    async def speak(self, text):
        """Hindi speech as OGG/Opus, the format Telegram shows as a voice note. None if it fails."""
        try:
            r = await self.http.post(self.base + "/text-to-speech", json={
                "text": text, "language_code": "hi-IN", "model": Settings.voice_model, "speaker": Settings.voice_speaker, "speech_sample_rate": 24000})
            r.raise_for_status()
            wav = base64.b64decode(r.json()["audios"][0])
            return await ffmpeg(wav, "-c:a", "libopus", "-b:a", "32k", "-ac", "1", "-f", "ogg")
        except (httpx.HTTPError, KeyError, IndexError, ValueError, RuntimeError, OSError):
            return None

    async def listen(self, audio):
        try:
            r = await self.http.post(self.base + "/speech-to-text", files={"file": ("note.ogg", audio, "audio/ogg")},
                                     data={"model": "saaras:v4", "mode": "translit", "language_code": "unknown"})
            r.raise_for_status()
            return r.json().get("transcript") or ""
        except (httpx.HTTPError, ValueError):
            return ""
