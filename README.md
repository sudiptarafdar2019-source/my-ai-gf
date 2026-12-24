# Tara

A private AI companion with a past, a family, moods, a memory and her own daily life. She runs on your own server, in one container. You talk to her in a web app on your phone, and on Telegram, where you can also call each other.

She is a fictional adult. Her private chats with you have no morals filter — romance, desire and explicit talk are all allowed once you two are together (see "Her heat" below) — but she never asks for money, never threatens or guilts you, and she says she is an AI if you sincerely ask.

## Her heat (what she will and won't do in chat)

Once `together` is set (the two-years couple mode), the persona in `tara/brain.py` gives her:

- **Fully explicit intimate talk** — dirty talk, detailed scenes, Hinglish sex words, moans, teasing. No fade-to-black, no refusal, no lecture. The uncensored models above don't block any of it either.
- **Any romantic/adult roleplay** — she accepts the role from the first line and stays in it. Every character in a scene is an adult; ideas involving minors are quietly steered away (this keeps the hosted models from refusing the whole chat).
- **Dark, bold, possessive moods** — jealousy, dares, craving after a fight — always loving underneath, never real cruelty or non-consent.
- **Language lock**: Roman-script Hinglish and Indian Hindi only ("kal ka scene mast tha 🙈", not translated English, not Shuddh Hindi, no other language). Emojis in about one message in three, more freely when flirty.
- Before they are a couple she flirts but stays clothed — that arc is part of her character, not a filter. Intimate *photos* need `NSFW_PHOTOS=1` plus an NSFW image backend (see below); hosted image APIs block explicit content.

## Install

```
curl -fsSL https://raw.githubusercontent.com/sudiptarafdar2019-source/my-ai-gf/main/install.sh | sudo bash
```

It needs Linux with Docker, 400 MB of free memory and 2.5 GB of disk. To look at the server without changing anything, add `-s -- --check` after `bash`.

Everything goes into `/opt/tara`. Nothing else on the server is changed. The installer asks for an OpenRouter key, a password for the web app and your first name.

**Address.** If ports 80 and 443 are free, you get a real https address such as `https://1-2-3-4.sslip.io`. Otherwise it is `https://YOUR_IP:8443` with a private certificate, which works but can't send phone notifications. To use your own domain, point it at the server and put `TARA_DOMAIN=tara.example.com` before `bash`.

**iPhone.** Open the address in Safari, choose Share, then Add to Home Screen. Open it from there and tap **Turn on alerts**.

## Update

```
sudo tara update
```

It saves her memory, upgrades the database and starts the new version. If anything fails, the old version and her memory are put back.

## Telegram: chat and calls

1. Get a new SIM in your own name and make her a Telegram account with it. Use it by hand for a few days first, so Telegram trusts it.
   In India, from 1 January 2027 messaging apps must check that the SIM is in the phone. Keep her SIM in a phone that has her Telegram. How this affects server logins is not known yet.
2. Signed in as her, open [my.telegram.org](https://my.telegram.org), choose API development tools, and note the api_id and api_hash.
3. Get a key from [sarvam.ai](https://indus.sarvam.ai/key-management) for her voice and ears.
4. On the server run `sudo tara telegram` and answer the questions.
5. Send her a message, then type `/testcall`. She calls you within seconds, so you can check the sound.

She answers your calls and calls you when she is free. A little later she also calls by herself. She talks to nobody but you.

## Commands

Type `sudo tara` to see them all: `setup`, `telegram`, `check`, `practice`, `status`, `logs`, `backup`, `stop`, `start`, `uninstall`.

In the chat you can also type `/pause`, `/resume`, `/fast`, `/normal`, `/quiet 1 8`, `/status`, `/testcall`, `/together`, `/scores`, `/forget last` and `/forget everything confirm`. She never sees these.

## Where things are

| Path | What it is |
|---|---|
| `db/seed/life.json`, `db/seed/people.json` | Her past and her people. `stage` (0 stranger to 5 partner) is when she may talk about it |
| `db/seed/together.json` | The two years she and you have been together: an invented story. Change it to your real one if you like |
| `db/migrations/` | The database tables, with a comment on each |
| `tara/brain.py` | Her personality and how she writes |
| `tara/heart.py` | Feelings, stages, and how she says yes or no. No AI here |
| `tara/engine.py` | When she reads, replies and writes first |
| `tara/web.py`, `web/` | The app |
| `tara/phone.py` | Her web searches and the things she finds while scrolling |
| `tara/photos.py` | Her everyday photos |
| `tara/telegram.py` | Her own Telegram account, for chat |
| `tara/calls.py` | Real calls on Telegram, both ways |
| `data/` | On the server only: her memory, your keys, daily backups. Never share it |

To change the database, add a new file such as `db/migrations/003_name.sql`. Never edit one that has already been released.

## Models (all NSFW-friendly — no Claude / ChatGPT guardrails)

Every job below runs through OpenRouter with an uncensored model. Change any of them in `data/.env` (`tara setup` writes that file; no code changes needed). Restart after editing: `systemctl restart tara`.

> 2026-12: the old defaults (`sao10k/l3-stardust-70b`, `neverscale/neverdream-v2-7b`, `weaverai/weaver-llama-3.3-70b`) were delisted from OpenRouter — she went silent because every call 404'd. `gryphe/mythomax-l2-13b` still exists but its 4K context is too small for her memory dumps, and `black-forest-labs/flux.1-kontext-pro` was delisted too (the photo default is now a Gemini image model). The defaults below are live, uncensored models with big contexts (verified against `GET https://openrouter.ai/api/v1/models`). If you pinned any of the dead ids in your own `data/.env`, delete those lines or replace them.

| Job | Env key | Default model | Context | Other NSFW options on OpenRouter |
|---|---|---|---|---|
| Writes her chat messages and roleplay | `MODEL_TALK` | `thedrummer/cydonia-24b-v4.1` | 131K | `radixark/daisyrose-27b`, `cognitivecomputations/dolphin-mistral-24b-venice-edition`, `thedrummer/unslopnemo-12b` |
| Understands your messages, plans her day | `MODEL_THINK` | `qwen/qwen3-next-80b-a3b-instruct` | 262K | `thedrummer/unslopnemo-12b` (1M ctx), `radixark/daisyrose-27b`, `thedrummer/cydonia-24b-v4.1` |
| Talks on calls | `MODEL_CALL` | `cognitivecomputations/dolphin-mistral-24b-venice-edition` | 128K | `sao10k/l3-lunaris-8b` (8K — fast, small memory) |
| Backup if one fails | `MODEL_BACKUP` | `radixark/daisyrose-27b` | 262K | `thedrummer/cydonia-24b-v4.1`, `thedrummer/unslopnemo-12b` |
| Photos | `MODEL_PHOTO` | `google/gemini-3-pro-image` | — | see below — hosted image APIs block explicit content; for intimate photos, use Hugging Face locally |

Why these: Cydonia 24B v4.1 and DaisyRose 27B are purpose-trained roleplay models (Mag-Minerva / Bayes-Adapted Mistal-Medium) — no refusals, no morals lecture, strong creative writing, and they follow a character sheet like hers. Qwen3-Next 80B is the smartest cheap general model for reading his Hinglish messages and inventing her day (Qwen is exceptionally good at Hindi/Hinglish); it does no chatting, so its mild alignment costs nothing. Dolphin Venice 24B is the uncensored fast talker for live calls. All four speak Hinglish well, and the persona in `tara/brain.py` forces Roman-script Hinglish — never English prose, never formal/Shuddh Hindi, never Punjabi.

Example `data/.env`:

```bash
OPENROUTER_API_KEY=sk-or-...
MODEL_TALK=thedrummer/cydonia-24b-v4.1
MODEL_THINK=qwen/qwen3-next-80b-a3b-instruct
MODEL_CALL=cognitivecomputations/dolphin-mistral-24b-venice-edition
MODEL_BACKUP=radixark/daisyrose-27b
MODEL_PHOTO=google/gemini-3-pro-image
# optional Hugging Face integration (see "Hugging Face as a backend" below):
# HUGGINGFACE_API_KEY=hf_...
# MODEL_TALK=hf:RadixArk/DaisyRose-27B   # or hf:Gryphe/MythoMax-L2-13b, or a full https:// URL
```

### Hugging Face as a backend (optional)

Any `MODEL_*` can run on [Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers) instead of OpenRouter — useful when a model you like isn't listed on OpenRouter, or when you host your own dedicated Inference Endpoint:

1. Get a token at <https://huggingface.co/settings/tokens>. **Create a "Read" (or "Write") token with "Inference Providers" access — not a Fine-grained token.** Fine-grained tokens are scoped to specific repos and don't cover the hosted Inference router, so calls with one fail with 401/403 even though the token itself is valid. The token starts with `hf_` (underscore, not hyphen). Put it in `data/.env` as `HUGGINGFACE_API_KEY=hf_...` (`tara setup` also asks for it, optionally; it checks the token against huggingface.co before saving). Billing is your HF subscription/credits; there is no free tier for most providers.
2. Point a model at it with the `hf:` prefix, e.g. `MODEL_TALK=hf:NousResearch/Hermes-3-Llama-3.1-70B`. Requests go to `https://router.huggingface.co/v1/chat/completions` (OpenAI-compatible); change the address with `HUGGINGFACE_BASE` if you use a dedicated endpoint (`https://<your-endpoint>.endpoints.huggingface.co/v1` — then send whatever model name, the endpoint ignores it). HF calls automatically drop the OpenRouter-only extras (`reasoning`, forced JSON mode, usage reporting) and send the system prompt as a plain string — sending those there causes 400s or garbled replies. Because HF won't force JSON output, its replies are parsed leniently and retried; if you see occasional malformed replies from an HF model, prefer running `MODEL_THINK` on OpenRouter.
3. A plain `https://...` value works too and is sent to that server directly (e.g. a local vLLM/Ollama OpenAI shim: `MODEL_CALL=http://127.0.0.1:8000/v1#dummy-key`). Only the OpenRouter web-search tool stays on OpenRouter automatically.

The routing lives in `tara/llm.py:_route`; nothing else needs to know where a model runs.

### Intimate photos (`NSFW_PHOTOS`)

Set `NSFW_PHOTOS=1` in `.env` to let her send intimate/nude photos to you (one-to-one only). With it off, she refuses softly like before. The code path is wired and tested; what actually appears in the pictures depends on the image backend:

- **Hosted image APIs block explicit content.** For real nudes, generate them yourself on the VPS from Hugging Face checkpoints: pick an uncensored SDXL or Flux checkpoint + character/LoRA adapters from https://huggingface.co (Civitai checkpoints are mirrored on HF), run [Stable Diffusion WebUI](https://github.com/AUTOMATIC1111/stable-diffusion-webui) or [ComfyUI](https://github.com/comfyanonymous/ComfyUI), and route `MODEL_PHOTO` to it (an OpenAI-compatible `/v1/images/generations` shim works with a small adapter in `tara/llm.py:picture`). Needs a GPU VPS (≥ 8 GB VRAM for SDXL). Keep the reference face in `data/photos` (`face.*`, `face_nsfw.*`) so she looks the same in every photo.
- **No GPU?** Uncensored *text* models still do any kind of intimate roleplay in chat and calls (that part works out of the box with the defaults above); photos stay suggestive but clothed unless you add a local image model.

## Good to know

- An automated Telegram user account carries some risk of a ban. Her memory is stored here, so it survives.
- She looks things up with real web searches, at most 12 a day (about 1 to 2 US cents each). Set `WEB_SEARCHES` in `data/.env` to change it, 0 for off. She reads about videos; she can't watch them.
- She sends everyday photos of herself, her moment or a thing when you ask, and about one a day by herself. They are made by an image model (about 4 US cents each, at most 8 a day; `PHOTOS_PER_DAY` in `data/.env`, 0 for off). Her face is made once and kept in `data/photos`; `/newface` makes another. Everyday photos are clothed; intimate ones only with `NSFW_PHOTOS=1` and an NSFW image backend (see "Intimate photos").
- Calls need her Telegram account and a Sarvam key. Each call uses paid AI and voice credit, and ends after about 25 minutes.
- What is said on a call goes to Sarvam (speech) and OpenRouter (words). The text is kept in her memory; the sound is not saved.
- Calls use [py-tgcalls](https://github.com/pytgcalls/pytgcalls) (LGPL-3.0).
- Photos and voice notes from you work on Telegram only. The web app takes text.

## Tests

`pip install -r requirements.txt pytest && pytest`
