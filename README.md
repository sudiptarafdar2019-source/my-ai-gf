# Tara

A private AI companion with a past, a family, moods, a memory and her own daily life. She runs on your own server, in one container. You talk to her in a web app on your phone, and on Telegram, where you can also call each other.

She is a fictional adult, the romance is never explicit, and she says she is an AI if you sincerely ask.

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

| Job | Env key | Default model | Other NSFW options on OpenRouter |
|---|---|---|---|
| Writes her chat messages and roleplay | `MODEL_TALK` | `sao10k/l3-stardust-70b` | `nousresearch/hermes-4-405b`, `gryphe/mythomax-l2-13b`, `mythologyai/steerable-hermes-3-70b`, `cognitivecomputations/dolphin-mixtral-8x22b` |
| Understands your messages, plans her day | `MODEL_THINK` | `gryphe/mythomax-l2-13b` | `sao10k/l3-eureka-upscale`, `neverscale/neverdream-v2-7b`, `nousresearch/hermes-3-llama-3.1-405b` |
| Talks on calls | `MODEL_CALL` | `neverscale/neverdream-v2-7b` | `sao10k/l3-lunaris-8b`, `gryphe/mythomist-7b` (small + fast for live calls) |
| Backup if one fails | `MODEL_BACKUP` | `weaverai/weaver-llama-3.3-70b` | `nousresearch/hermes-4-70b`, `openrouter/alpha-blend` |
| Photos | `MODEL_PHOTO` | `black-forest-labs/flux.1-kontext-pro` | see below — for intimate photos, use Hugging Face locally |

Example `data/.env`:

```bash
OPENROUTER_API_KEY=sk-or-...
MODEL_TALK=sao10k/l3-stardust-70b
MODEL_THINK=gryphe/mythomax-l2-13b
MODEL_CALL=neverscale/neverdream-v2-7b
MODEL_BACKUP=weaverai/weaver-llama-3.3-70b
MODEL_PHOTO=black-forest-labs/flux.1-kontext-pro
```

### Intimate photos (`NSFW_PHOTOS`)

Set `NSFW_PHOTOS=1` in `.env` to let her send intimate/nude photos to you (one-to-one only). With it off, she refuses softly like before. The code path is wired and tested; what actually appears in the pictures depends on the image backend:

- **Hosted image APIs block explicit content.** For real nudes, generate them yourself on the VPS from Hugging Face checkpoints: pick an uncensored SDXL or Flux checkpoint + character/LoRA adapters from https://huggingface.co (Civitai checkpoints are mirrored on HF), run [Stable Diffusion WebUI](https://github.com/AUTOMATIC1111/stable-diffusion-webui) or [ComfyUI](https://github.com/comfyanonymous/ComfyUI), and route `MODEL_PHOTO` to it (an OpenAI-compatible `/v1/images/generations` shim works with a small adapter in `tara/llm.py:picture`). Needs a GPU VPS (≥ 8 GB VRAM for SDXL). Keep the reference face in `data/photos` (`face.*`, `face_nsfw.*`) so she looks the same in every photo.
- **No GPU?** Uncensored *text* models still do any kind of intimate roleplay in chat and calls (that part works out of the box with the defaults above); photos stay suggestive but clothed unless you add a local image model.

## Good to know

- An automated Telegram user account carries some risk of a ban. Her memory is stored here, so it survives.
- She looks things up with real web searches, at most 12 a day (about 1 to 2 US cents each). Set `WEB_SEARCHES` in `data/.env` to change it, 0 for off. She reads about videos; she can't watch them.
- She sends everyday photos of herself, her moment or a thing when you ask, and about one a day by herself. They are made by an image model (about 4 US cents each, at most 8 a day; `PHOTOS_PER_DAY` in `data/.env`, 0 for off). Her face is made once and kept in `data/photos`; `/newface` makes another. Photos are always clothed and never sexual.
- Calls need her Telegram account and a Sarvam key. Each call uses paid AI and voice credit, and ends after about 25 minutes.
- What is said on a call goes to Sarvam (speech) and OpenRouter (words). The text is kept in her memory; the sound is not saved.
- Calls use [py-tgcalls](https://github.com/pytgcalls/pytgcalls) (LGPL-3.0).
- Photos and voice notes from you work on Telegram only. The web app takes text.

## Tests

`pip install -r requirements.txt pytest && pytest`
