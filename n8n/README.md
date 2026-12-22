# n8n and Tara

n8n keeps running exactly as it does now. These workflows let the two talk.

1. On the server, run `tara n8n`. It prints the address and token n8n should use.
2. In n8n, create a credential of type **Header Auth** named `Tara`: name `X-Tara-Token`, value = the token.
3. In n8n, choose **Import from file** (or from URL) for each workflow you want. Select the `Tara` credential in its HTTP node, and change the address if `tara n8n` printed a different one.

| Workflow | What it does |
|---|---|
| `tell-tara-something.json` | Tells her a piece of news, such as an event from your calendar. Once you are acquaintances, she may write to you about it. |
| `when-tara-writes.json` | Runs when she sends you something. Copy its production URL into `tara setup` as the n8n webhook. |
| `check-tara.json` | Checks every 15 minutes that she is running. Add your own alert. |

| Call | Result |
|---|---|
| `POST /n8n/event` with `{"text": "..."}` | She learns this (up to 300 characters) |
| `GET /n8n/status` | Relationship stage, AI cost, last message, last problem |
| `GET /health` | Is she running (no token needed) |
