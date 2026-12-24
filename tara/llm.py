"""OpenRouter client. Every call returns parsed JSON, or raises LLMDown so she simply replies later."""
import asyncio, base64, json, re
import httpx
from .config import Settings


class LLMDown(Exception):
    pass


def parse_json(text):
    text = re.sub(r"^```\w*|```$", "", (text or "").strip(), flags=re.M).strip()
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("no JSON in reply")
    return json.loads(text[i:j + 1], strict=False)


class LLM:
    def __init__(self, on_cost=None):
        self.http = httpx.AsyncClient(timeout=90, headers={"Authorization": f"Bearer {Settings.openrouter_key}", "X-Title": "Tara"})
        self.on_cost = on_cost or (lambda usd: None)

    async def _call(self, model, messages, temperature, max_tokens, tools=None):
        effort = "low" if model in (Settings.model_talk, Settings.model_call) else "none"   # without this, some models spend every token on thinking
        body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens + 1200,
                "response_format": {"type": "json_object"}, "usage": {"include": True}, "reasoning": {"effort": effort}}
        if tools:
            body["tools"] = tools
        url = "https://openrouter.ai/api/v1/chat/completions"
        r = await self.http.post(url, json=body)
        if r.status_code == 400:      # this model doesn't accept one of the options
            for k in ("reasoning", "response_format", "temperature"):
                body.pop(k)
            r = await self.http.post(url, json=body)
        if r.status_code in (401, 402):
            raise LLMDown(f"OpenRouter refused: {r.status_code}. Check the key and the credit balance.")
        r.raise_for_status()
        d = r.json()
        if "choices" not in d:
            raise ValueError(str(d.get("error", d))[:200])
        self.on_cost(float((d.get("usage") or {}).get("cost") or 0))
        m = d["choices"][0]["message"]
        out = parse_json(m["content"])
        if tools:                     # keep a link only if the search really returned it
            real = {str((x.get("url_citation") or {}).get("url")).rstrip("/") for x in m.get("annotations") or []}
            out["url"] = out.get("url") if str(out.get("url")).rstrip("/") in real else ""
        return out

    async def web(self, system, user):
        """One question answered from a real web search."""
        tool = [{"type": "openrouter:web_search", "parameters": {"engine": "exa", "max_results": 5, "max_total_results": 10}}]
        try:
            return await self._call(Settings.model_think, [{"role": "system", "content": system}, {"role": "user", "content": user}], 0.4, 600, tool)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMDown(f"web search: {type(e).__name__}: {e}"[:200])

    async def json(self, role, system, user, temperature=0.9, max_tokens=1500):
        first = {"talk": Settings.model_talk, "call": Settings.model_call}.get(role, Settings.model_think)
        # The long, unchanging system text goes first so providers can cache it.
        msgs = [{"role": "system", "content": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]},
                {"role": "user", "content": user}]
        err = None
        for model in (first, first, Settings.model_backup):
            try:
                return await self._call(model, msgs, temperature, max_tokens)
            except LLMDown:
                raise
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
                err = e
                await asyncio.sleep(1.5)
        raise LLMDown(f"{type(err).__name__}: {err}")

    async def picture(self, prompt, reference=None):
        """Makes one image. Returns its bytes and file ending."""
        body = {"model": Settings.model_photo, "prompt": prompt, "aspect_ratio": "4:5", "resolution": "1K"}
        if reference:
            kind = "png" if reference[:4] == b"\x89PNG" else "webp" if reference[:4] == b"RIFF" else "jpeg"
            body["input_references"] = [{"type": "image_url", "image_url": {"url": f"data:image/{kind};base64," + base64.b64encode(reference).decode()}}]
        try:
            r = await self.http.post("https://openrouter.ai/api/v1/images", json=body, timeout=120)
            if r.status_code >= 400:
                raise LLMDown(f"photo: OpenRouter said {r.status_code}: {r.text[:120]}")
            d = r.json()
            self.on_cost(float((d.get("usage") or {}).get("cost") or 0))
            data = base64.b64decode(d["data"][0]["b64_json"])
            return data, {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[d["data"][0].get("media_type") or "image/png"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMDown(f"photo: {type(e).__name__}: {e}"[:200])

    async def look(self, jpeg):
        """One line about a photo he sent."""
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": 'Describe this photo in one plain sentence. Do not identify any real person. Reply as JSON: {"photo": "..."}'},
            {"type": "image_url", "image_url": {"url": url}}]}]
        try:
            return str((await self._call(Settings.model_think, msgs, 0.2, 200)).get("photo") or "a photo")
        except (LLMDown, httpx.HTTPError, ValueError, KeyError, TypeError):
            return "a photo that did not load for her"
