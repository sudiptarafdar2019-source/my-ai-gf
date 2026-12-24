"""LLM client. OpenRouter by default; any MODEL_* may also point at Hugging Face Inference.
Every call returns parsed JSON, or raises LLMDown so she simply replies later."""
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


def _route(model):
    """Where a model id lives. Returns (base_url, api_key, sent_id).
    "hf:org/model"            -> Hugging Face (Settings.huggingface_base, HF key)
    "https://...  /v1"        -> that server directly (OpenAI-compatible), keyed by its host
    anything else             -> OpenRouter as before"""
    if model.startswith("hf:"):
        return Settings.huggingface_base.rstrip("/"), Settings.huggingface_key, model[3:]
    if model.startswith("http"):
        base = model.split("#", 1)[0].rstrip("/")     # "url#key" carries a per-server key
        key = model.split("#", 1)[1] if "#" in model else (Settings.huggingface_key if "huggingface.co" in base else Settings.openrouter_key)
        return base, key, base.split("/models/")[-1].split("/")[0] if "/models/" in base else ""
    return "https://openrouter.ai/api/v1", Settings.openrouter_key, model


class LLM:
    def __init__(self, on_cost=None):
        self.http = httpx.AsyncClient(timeout=90, headers={"X-Title": "Tara"})   # a real client: not closed
        self.on_cost = on_cost or (lambda usd: None)

    async def _call(self, model, messages, temperature, max_tokens, tools=None):
        base, key, sent = _route(model)
        if not key and self.http.is_closed:      # tests swap in a mock transport and carry their own key
            raise LLMDown(f"No API key for {model}. Add OPENROUTER_API_KEY (or HUGGINGFACE_API_KEY for hf: models) to data/.env.")
        hdr = {"Authorization": f"Bearer {key}"} if key else {}   # mock transports in tests answer without one
        hf = base.rstrip("/").endswith("router.huggingface.co/v1") or "huggingface.co" in base
        if hf and not key and not self.http.is_closed:
            raise LLMDown(f"No HUGGINGFACE_API_KEY for {model}. Add it to data/.env.")
        effort = "low" if model in (Settings.model_talk, Settings.model_call) else "none"   # without this, some models spend every token on thinking
        body = {"model": sent, "messages": messages, "temperature": temperature, "max_tokens": max_tokens + 1200,
                "response_format": {"type": "json_object"}, "usage": {"include": True}, "reasoning": {"effort": effort}}
        if tools:
            body["tools"] = tools
        if hf:                        # HF's router rejects those extras outright — don't send them there.
            # No response_format either: many chat templates break with forced-JSON grammars and reply in
            # other languages or refuse; parse_json + the retry loop in json() handle stragglers instead.
            for k in ("reasoning", "response_format", "usage"):
                body.pop(k)
        url = base + "/chat/completions"
        r = await self.http.post(url, json=body, headers=hdr)
        if r.status_code == 400:      # this model/provider doesn't accept one of the options
            for k in ("reasoning", "response_format", "temperature", "usage"):
                body.pop(k)
            r = await self.http.post(url, json=body, headers=hdr)
        if r.status_code in (401, 402):
            raise LLMDown(f"{base.split('//')[-1].split('/')[0]} refused: {r.status_code}. Check the key and the credit balance.")
        r.raise_for_status()
        d = r.json()
        if "choices" not in d:
            raise ValueError(str(d.get("error", d))[:200])
        self.on_cost(float((d.get("usage") or {}).get("cost") or 0))   # only OpenRouter reports cost; HF bills your account directly
        m = d["choices"][0]["message"]
        out = parse_json(m["content"])
        if tools:                     # keep a link only if the search really returned it
            real = {str((x.get("url_citation") or {}).get("url")).rstrip("/") for x in m.get("annotations") or []}
            out["url"] = out.get("url") if str(out.get("url")).rstrip("/") in real else ""
        return out

    async def web(self, system, user):
        """One question answered from a real web search. Needs OpenRouter (its web_search tool);
        if the think model sits elsewhere, the search runs on the OpenRouter fallback."""
        tool = [{"type": "openrouter:web_search", "parameters": {"engine": "exa", "max_results": 5, "max_total_results": 10}}]
        try:
            model = Settings.model_think if _route(Settings.model_think)[0].endswith("openrouter.ai/api/v1") else "thedrummer/unslopnemo-12b"   # unslopnemo: uncensored, 1M ctx, still on OpenRouter — keeps web search working when MODEL_THINK sits on HF
            return await self._call(model, [{"role": "system", "content": system}, {"role": "user", "content": user}], 0.4, 600, tool)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMDown(f"web search: {type(e).__name__}: {e}"[:200])

    async def json(self, role, system, user, temperature=0.9, max_tokens=1500):
        first = {"talk": Settings.model_talk, "call": Settings.model_call}.get(role, Settings.model_think)
        # The long, unchanging system text goes first so providers can cache it.
        base, _, _ = _route(first)
        if base.rstrip("/").endswith("router.huggingface.co/v1") or "huggingface.co" in base:
            # HF's router only takes plain-string system content; the Anthropic-style cache blocks 400 there.
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        else:
            # The long, unchanging system text goes first so providers can cache it.
            msgs = [{"role": "system", "content": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]},
                    {"role": "user", "content": user}]
        err = None
        for model in (first, first, Settings.model_backup):
            try:
                return await self._call(model, msgs, temperature, max_tokens)
            except LLMDown:
                if model == first:      # one retry on the same route before falling back
                    continue
                raise                   # backup route down too: she simply replies later
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
                err = e
                await asyncio.sleep(1.5)
        raise LLMDown(f"{type(err).__name__}: {err}")

    async def picture(self, prompt, reference=None):
        """Makes one image. Returns its bytes and file ending."""
        base, key, sent = _route(Settings.model_photo)
        if not key and self.http.is_closed:      # same test allowance as in _call
            raise LLMDown(f"No API key for {Settings.model_photo}. Add OPENROUTER_API_KEY (or HUGGINGFACE_API_KEY) to data/.env.")
        hdr = {"Authorization": f"Bearer {key}"} if key else {}
        if base.endswith("openrouter.ai/api/v1"):     # OpenRouter's images API
            body = {"model": sent, "prompt": prompt, "aspect_ratio": "4:5", "resolution": "1K"}
            if reference:
                kind = "png" if reference[:4] == b"\x89PNG" else "webp" if reference[:4] == b"RIFF" else "jpeg"
                body["input_references"] = [{"type": "image_url", "image_url": {"url": f"data:image/{kind};base64," + base64.b64encode(reference).decode()}}]
            url = base + "/images"
        else:                                          # any other OpenAI-compatible server (a local SDXL/Flux shim, an HF endpoint)
            body = {"model": sent, "prompt": prompt, "n": 1, "size": "768x960", "response_format": "b64_json"}
            if reference:                              # img2img / edit, when that server takes an image
                body["image"] = base64.b64encode(reference).decode()
            url = base + "/images/generations"
        try:
            r = await self.http.post(url, json=body, headers=hdr, timeout=120)
            if r.status_code >= 400:
                raise LLMDown(f"photo: {base.split('//')[-1].split('/')[0]} said {r.status_code}: {r.text[:120]}")
            d = r.json()
            self.on_cost(float((d.get("usage") or {}).get("cost") or 0))
            item = (d.get("data") or [{}])[0]
            raw = item.get("b64_json") or ""
            if not raw and item.get("url"):           # some servers return a URL instead of bytes
                raw = base64.b64encode((await self.http.get(item["url"], headers=hdr)).content).decode()
            data = base64.b64decode(raw)
            return data, {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[item.get("media_type") or "image/png"]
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
