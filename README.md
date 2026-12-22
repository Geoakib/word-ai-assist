# Word AI Assist

A sideloaded Microsoft Word task pane add-in for technical writing (proposals, reports, academic manuscripts), backed by a local FastAPI proxy that works with **any OpenAI-compatible Chat Completions API or Anthropic-compatible Messages API**.

The task pane is a Claude-style editing sidebar: streaming chat, selectable document context, structured edit proposals, and three ways to land those proposals in Word:

| Apply mode | Behavior |
|---|---|
| **Track Changes** | Every suggestion waits in the sidebar with **Accept** and **Reject**. Accept replaces the verified target with `document.changeTrackingMode = TrackAll`, then restores the prior tracking setting. Word keeps the edit as a native revision you can accept or reject. |
| **Comment only** | Every suggestion waits with **Accept** and **Reject**. Accept leaves the original prose untouched and inserts a Word comment containing the suggested rewrite and rationale. |
| **Diff Preview** | Every suggestion waits with **Accept** and **Reject** (plus **Copy** and **Apply as Comment**). Accept edits the document directly. Nothing changes until you choose. |

**Provider-agnostic setup:** launch the add-in, open the pane, and use the **Connect API** card to pick a provider preset (or enter any compatible endpoint), confirm the model and base URL, and paste the provider's API key. The key is saved only in `proxy/.env`; it is never bundled into the frontend.

Presets are included for OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, Ollama (local), LM Studio (local), and custom OpenAI-compatible or Anthropic-compatible endpoints. Remote providers require an API key and HTTPS. Localhost/127.0.0.1/::1 servers may be keyless.

---

## Directory tree

```text
WordAiAssist/
├─ README.md
├─ .gitignore
├─ start-word.ps1                   # One-command preflight/launch; -CheckOnly is a doctor
├─ Start Word AI Assist.cmd         # Double-click launcher wrapper for start-word.ps1
├─ add-in/
│  ├─ manifest.xml                  # Sideload manifest for Word Desktop (Windows)
│  ├─ taskpane.html                 # Task pane entry HTML (loads Office.js from Microsoft CDN)
│  ├─ package.json
│  ├─ package-lock.json
│  ├─ vite.config.ts                # HTTPS dev server on https://localhost:3000
│  ├─ vitest.config.ts
│  ├─ tsconfig.json
│  ├─ tsconfig.app.json
│  ├─ tsconfig.node.json
│  ├─ .env.example                  # VITE_PROXY_URL only; no secrets
│  ├─ .gitignore
│  ├─ public/
│  │  └─ assets/
│  │     ├─ icon-16.png
│  │     ├─ icon-32.png
│  │     ├─ icon-64.png
│  │     └─ icon-80.png
│  ├─ scripts/
│  │  └─ generate-icons.ps1
│  └─ src/
│     ├─ main.tsx
│     ├─ App.tsx                    # State, streaming, provider setup, per-suggestion accept/reject
│     ├─ styles.css                 # Claude-style warm sidebar theme
│     ├─ types.ts
│     ├─ vite-env.d.ts
│     ├─ api/
│     │  ├─ proxyClient.ts          # /health, /v1/config/provider, SSE fetch client
│     │  ├─ proxyClient.test.ts
│     │  ├─ sse.ts                  # Chunk-safe SSE parser
│     │  └─ sse.test.ts
│     ├─ components/
│     │  ├─ ChatThread.tsx
│     │  ├─ Composer.tsx
│     │  ├─ ControlsBar.tsx
│     │  ├─ DiffView.tsx            # Inline + side-by-side diff
│     │  ├─ KeySetupCard.tsx        # "Connect API" card: provider, key, model, base URL
│     │  └─ ProposalCard.tsx        # Accept / Reject / Copy / Apply as Comment
│     ├─ lib/
│     │  ├─ diff.ts
│     │  ├─ diff.test.ts
│     │  ├─ format.ts
│     │  ├─ format.test.ts
│     │  ├─ ids.ts                  # IDs + clipboard helper
│     │  ├─ providers.ts            # Provider presets, localhost detection, preset inference
│     │  ├─ providers.test.ts
│     │  └─ quickActions.ts         # Tighten, Clarify, Audit consistency
│     └─ office/
│        ├─ appliers.ts             # Word.run target verification + replace/comment/track
│        ├─ appliers.test.ts
│        ├─ capabilities.ts         # Office.context.requirements.isSetSupported
│        ├─ capabilities.test.ts
│        ├─ chunking.ts             # Chunk full doc + heading outline
│        ├─ chunking.test.ts
│        ├─ contextBuilder.ts       # Selection / surrounding / full-document extraction
│        ├─ contextBuilder.test.ts
│        ├─ text.ts                 # Word text normalization + excerpt matching
│        └─ text.test.ts
└─ proxy/
   ├─ requirements.txt
   ├─ requirements-dev.txt
   ├─ pytest.ini
   ├─ .env.example                  # Generic API_* provider settings + proxy settings
   ├─ .gitignore
   ├─ run.py                        # Launcher + --set-api-key CLI
   ├─ app/
   │  ├─ __init__.py
   │  ├─ main.py                    # FastAPI app, CORS, SSE + /v1/config/provider, /health
   │  ├─ config.py                  # Env-backed settings (API_* generic names)
   │  ├─ provider_config.py         # Validation, localhost policy, atomic proxy/.env persistence
   │  ├─ models.py                  # Strict Pydantic request + proposal schemas
   │  ├─ context.py                 # Context XML + token/character budgeting
   │  ├─ prompts.py                 # Editor system prompt, history trimming, repair prompt
   │  ├─ intent.py                  # Edit-command detection for freeform messages
   │  ├─ grounding.py               # Excerpt validation against supplied document context
   │  ├─ protocol.py                # Delimiter splitter, JSON extraction, validation, no-op filtering
   │  ├─ pipeline.py                # Stream orchestration + single repair pass
   │  └─ provider.py                # Provider client: Chat Completions + Anthropic Messages
   └─ tests/
      ├─ helpers.py
      ├─ test_api.py
      ├─ test_context.py
      ├─ test_grounding.py
      ├─ test_intent.py
      ├─ test_protocol.py
      ├─ test_provider_config.py
      └─ test_run.py
```

Generated at runtime and gitignored: `add-in/node_modules/`, `add-in/dist/`, `proxy/.venv/`, `proxy/.env`, `__pycache__/`, `.pytest_cache/`.

---

## Architecture

```text
Word Desktop (Windows, WebView2)
  └─ Task pane: React + TypeScript + office-js  (https://localhost:3000/taskpane.html)
        │  1. Connect API card saves provider + model + base URL + protocol + key
        │  2. Word.run extracts selection / neighbors / full document
        │  3. POST /v1/edit or /v1/chat with context + conversation
        ▼
FastAPI proxy (Python, 127.0.0.1:8787, HTTPS via Office dev cert)
  ├─ CORS allowlist: https://localhost:3000 only
  ├─ Provider configuration (validated, persisted to proxy/.env, hot-loaded in memory)
  ├─ Context budgeting (MAX_CONTEXT_CHARS, relevance-ranked chunks)
  ├─ Generic provider client
  │     protocol "chat"     -> POST {API_BASE_URL}/chat/completions
  │                            Authorization: Bearer <key>
  │     protocol "messages" -> POST {API_BASE_URL}/messages
  │                            x-api-key: <key>, anthropic-version: 2023-06-01
  └─ SSE stream back to the pane
        │  event: meta / delta / status / proposal / warning / done / error
        ▼
Task pane
  ├─ Every proposal card waits with Accept / Reject (independent per suggestion)
  ├─ Copy and Apply as Comment remain available on each card
  └─ Accept applies using the selected mode: Track Changes, Comment only, or direct (Diff Preview)
        │
        ▼
Word.run appliers: re-verify live target -> replace or insert comment
```

### Provider configuration model

The proxy stores and hot-loads these fields:

| Field | Env variable | Meaning |
|---|---|---|
| Provider label | `API_PROVIDER` | Display name, e.g. `OpenAI`, `Anthropic`, `Ollama (local)`, `Custom`. |
| Base URL | `API_BASE_URL` | Root URL before `/chat/completions` or `/messages` (usually ends in `/v1`). Trailing slashes and a pasted `/chat/completions` or `/messages` suffix are normalized away. |
| Model ID | `API_MODEL` | Exact model identifier accepted by your provider. |
| Protocol | `API_PROTOCOL` | `chat` = OpenAI-compatible Chat Completions; `messages` = Anthropic-compatible Messages. |
| API key | `API_KEY` | Bearer token for `chat`, `x-api-key` for `messages`. Required for remote providers; optional for localhost. |

Validation rules enforced by both the UI and proxy:

- Base URL must be `https://` for any non-loopback host. Plain `http://` is accepted only for `localhost`, `*.localhost`, `127.0.0.1`, or `::1`.
- Credentials, query strings, and fragments are rejected in the base URL.
- A remote provider requires a non-empty key (8–512 printable ASCII characters, no spaces). A localhost provider may use an empty key.
- The key is never echoed in success or validation-error responses, is redacted from upstream error text, and is never logged.

### How commands become document edits

- **Freeform commands are intent-checked.** `proxy/app/intent.py` treats imperative edit requests ("rewrite this", "make it more formal", "fix grammar", "add a conclusion", "shorten this", "translate this", "remove the last sentence", etc.) as edit-required even when sent through `/v1/chat`. The model is prompted with the edit requirement and, if it answers with prose only, the proxy runs one repair pass to produce grounded proposals. Questions and analysis requests ("what does this mean?", "how can I improve this?", "summarize this") stay conversational and do not force edits.
- **Server-side grounding runs before proposals reach the pane.** `proxy/app/grounding.py` checks every `original_excerpt` against the supplied context: selection-scope proposals must match the selected text exactly; cursor-fallback proposals must match the cursor paragraph exactly and use `paragraph`; surrounding/full-document excerpts must appear verbatim in supplied paragraphs/chunks. Wrong excerpts trigger the repair pass; if repair still fails, the proxy warns and emits no proposal rather than handing the pane an edit that would fail.
- **Every suggestion waits for your decision.** Multiple proposals render as separate cards, each ending with **Accept** and **Reject**; accepting or rejecting one never affects the others. The selected apply mode controls how Accept lands: `Track Changes` (default when available) applies a tracked revision, `Comment only` adds a Word comment without changing prose, and `Diff Preview` edits directly. Reject never touches the document. If the assistant replies without any proposal, check which apply mode is active and look for a warning under the message.
- **Add/insert/write commands:** For a blank document or a request to write, draft, or create content, the model uses `insert_at_end` or `insert_at_cursor` with `original_excerpt: ""` and the complete new text in `proposed_text`, using bracketed placeholders for unknown facts instead of only asking follow-up questions. For additions near a selection or paragraph, it uses grounded `insert_before` / `insert_after` with the selected text or complete paragraph as `original_excerpt`; the applier inserts only the new text at that verified boundary, preserving the target. `insert_at_end` is rejected by grounding when content or a selection exists unless the request explicitly says end/bottom/append. Delete commands replace the target with the remaining text or an empty string.
- **Provider-neutral session affinity:** each upstream request carries a generic `session-id` header with the pane conversation ID. Providers that do not use it ignore it; providers that support Codex-style `session-id` affinity can use it.

### Structured edit protocol

The model is instructed to write a concise prose answer, then emit a delimiter line followed by exactly one JSON object:

```text
Here is a tighter version of the sentence.

<<<EDIT_PROPOSALS>>>
{"summary":"Tightened one sentence.","proposals":[{"target_scope":"selection","original_excerpt":"The system is very fast and it is also quick.","proposed_text":"The system is fast and responsive.","rationale":"Removes redundancy and sharpens the claim.","mode_hint":"track_changes"}]}
```

- **Prose streams live** as SSE `delta` events. Everything from the delimiter onward is buffered.
- **The proxy validates proposals with Pydantic** (`target_scope`, `original_excerpt`, `proposed_text`, `rationale`, `mode_hint`), drops no-ops/duplicates, assigns stable IDs, and emits one `proposal` SSE event per edit.
- **Malformed/missing JSON gets one repair call**. The repair response is validated again. If repair still fails, the proxy emits a `warning` and no document mutation occurs.

### SSE events emitted by the proxy

| Event | Data |
|---|---|
| `meta` | `request_id`, `provider`, `model`, `protocol`, `session_id`, `context` (scope, target kind, chars, chunks used/total, truncated) |
| `delta` | `{ "text": "..." }` |
| `status` | `{ "message": "Repairing proposal format…" }` |
| `proposal` | `{ id, target_scope, original_excerpt, proposed_text, rationale, mode_hint }` |
| `warning` | `{ code, message }` |
| `done` | `finish_reason`, `summary`, `usage`, `proposals_count`, `repaired`, `dropped_proposals` |
| `error` | `{ code, message, retryable, upstream_status? }` |

### Proxy HTTP API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Configuration/status; never returns the key or calls upstream. Reports `provider`, `provider_configured`, `api_key_configured`, `requires_api_key`, `model`, `protocol`, `upstream_base_url`, limits, and budgets. |
| `POST` | `/v1/config/provider` | Local provider setup used by the **Connect API** / **AI provider settings** card. Requires `X-Word-AI-Assist: 1`; validates and normalizes settings (including query-string base URLs), supports `keep_existing_key` for a blank key when the remote base URL is unchanged, writes `proxy/.env` atomically, hot-swaps the in-memory provider client, and returns `{provider_configured, api_key_configured, requires_api_key, provider, protocol, model, base_url, warning}`. |
| `POST` | `/v1/config/models` | Model discovery using candidate form credentials without saving. Requires `X-Word-AI-Assist: 1`; accepts `{base_url, protocol, api_key, keep_existing_key?, provider?}`; calls `GET {base_url}/models` with the matching auth headers; returns `{ok, models, provider, protocol, base_url, count}` or a redacted failure `{ok:false, models:[], code, message}`. Providers returning 404/405 yield `models_unavailable` with manual-entry guidance; keys are never echoed or persisted. |
| `POST` | `/v1/config/test` | Lightweight 32-token completion against the currently saved provider configuration. Requires `X-Word-AI-Assist: 1`; returns `{ok, provider, model, message, latency_ms}` or a redacted failure `{ok:false, code, message, retryable, upstream_status?, latency_ms}`. No key is echoed. |
| `POST` | `/v1/edit` | Quick-action edit request. Requires at least one grounded proposal when editable text exists. |
| `POST` | `/v1/chat` | Freeform chat. Prose answer required; proposals optional. |

`POST /v1/config/provider` body:

```json
{
  "provider": "OpenAI",
  "base_url": "https://api.openai.com/v1",
  "model": "gpt-4.1-mini",
  "protocol": "chat",
  "api_key": "your-provider-key"
}
```

Both assistant routes accept the same chat body and return `text/event-stream`:

```json
{
  "session_id": "session_...",
  "messages": [{ "role": "user", "content": "Tighten this sentence." }],
  "quick_action": "Tighten",
  "context": {
    "scope": "selection",
    "document_title": "Proposal",
    "selection": "The system is very fast and it is also quick.",
    "selection_chars": 46,
    "context_fallback": "none",
    "cursor_paragraph": "The system is very fast and it is also quick.",
    "preceding_paragraphs": [],
    "following_paragraphs": [],
    "total_paragraphs": 3,
    "total_chars": 120,
    "outline": [],
    "chunks": [],
    "truncated": false
  }
}
```

When no provider is configured, assistant routes return HTTP `503` with `{"detail":{"code":"not_configured","message":"..."}}` before streaming. Upstream failures after streaming begins arrive as an SSE `error` event. FastAPI validation failures return HTTP `422`.

### Provider compatibility

| Preset | Protocol | Base URL | Notes |
|---|---|---|---|
| OpenAI | `chat` | `https://api.openai.com/v1` | `Authorization: Bearer` |
| Anthropic | `messages` | `https://api.anthropic.com/v1` | `x-api-key`, `anthropic-version: 2023-06-01` |
| OpenRouter | `chat` | `https://openrouter.ai/api/v1` | OpenAI-compatible |
| Groq | `chat` | `https://api.groq.com/openai/v1` | OpenAI-compatible |
| DeepSeek | `chat` | `https://api.deepseek.com/v1` | OpenAI-compatible |
| Ollama (local) | `chat` | `http://localhost:11434/v1` | Key optional |
| LM Studio (local) | `chat` | `http://localhost:1234/v1` | Key optional; enter the loaded model |
| Custom (OpenAI-compatible) | `chat` | user-entered | Any `/chat/completions` endpoint |
| Custom (Anthropic-compatible) | `messages` | user-entered | Any `/messages` endpoint |

Preset model fields are editable starting suggestions; model catalogs change frequently, so use the exact ID your provider currently lists. The proxy sends standard request shapes:

- **Chat Completions**: `model`, `messages` (system + turns), `stream`, `max_tokens`, optional `temperature`, `Authorization: Bearer <key>` when a key is present, and a generic `session-id` header.
- **Messages**: `model`, `max_tokens`, `system`, `messages`, `stream`, optional `temperature` (≤ 1), `x-api-key` when a key is present, `anthropic-version: 2023-06-01`, and a generic `session-id` header.

Streaming parsers support OpenAI `choices[].delta.content` chunks ending in `[DONE]` and Anthropic `content_block_delta` (`text_delta`) / `message_delta` / `message_stop` events. Usage is normalized from both.

### Context extraction and budgeting

- **Selection** — selected text plus character count. If the selection is empty, falls back to the paragraph containing the cursor (`context_fallback: "cursor_paragraph"`).
- **Surrounding** — the selection (or cursor-paragraph fallback) plus up to 3 non-empty preceding and 3 non-empty following paragraphs, capped at 5,000 characters per side. Uses `Paragraph.getPreviousOrNullObject` / `getNextOrNullObject` on WordApi 1.3, with text-matching fallback on older builds.
- **Full doc** — all body paragraphs with `style`, a heading outline (`Title`, `Heading 1..9`, `H1..H9`), and paragraph-preserving chunks (target 1,400 characters, max 2,200). Very long paragraphs are split at sentence boundaries.
- **Proxy budget** — `MAX_CONTEXT_CHARS` (default 160,000, roughly 40k tokens; character-based, not a tokenizer). In full-document mode, the proxy always keeps the outline and selection/cursor metadata, scores chunks by query-term overlap plus selection/cursor membership plus first/last-chunk bonus, and greedily selects whole chunks within budget. Selected chunks are emitted in document order; the pane shows `used/total chunks` and `trimmed to budget`.
- Conversation history is trimmed to `MAX_HISTORY_CHARS` (default 24,000); the pane sends at most the most recent 12 turns.
- Document content is XML-escaped inside `<document_context>` and explicitly treated as untrusted data in the system prompt. The system prompt is not a security boundary, but it reduces prompt-injection risk from document text.

---

## Prerequisites

- Windows 10/11 with **Microsoft Word Desktop** (Microsoft 365 or Word 2021+). The manifest requires WordApi 1.1; runtime APIs degrade as described below.
- **Node.js ≥ 20.19** (tested on Node 26.15) and npm.
- **Python ≥ 3.11** (tested on Python 3.14). Go is not required.
- An API key for a remote AI provider with an OpenAI-compatible or Anthropic-compatible endpoint, **or** a local OpenAI-compatible server such as Ollama or LM Studio (key optional for loopback).
- Internet access for the Microsoft Office.js CDN (`appsforoffice.microsoft.com`) and your chosen provider endpoint.

---

## Quick start (Windows PowerShell)

Paths below assume the repository is at `C:\path\to\WordAiAssist`; substitute your own path.

### One-command start (recommended)

Double-click **`Start Word AI Assist.cmd`** in the repository root, or run:

```powershell
cd C:\path\to\WordAiAssist
powershell -ExecutionPolicy Bypass -File .\start-word.ps1
```

The launcher runs a preflight, installs missing dependencies/certificates, starts the proxy in a separate minimized PowerShell window, starts Vite through `npm run sideload`, and opens Word. Wait for `Ready. In Word: Home > AI Assist > Word AI Assist.`

**No terminal key prompt is required.** On first launch, the pane displays a **Connect API** card:

1. Choose a provider preset (or `Custom (OpenAI-compatible)` / `Custom (Anthropic-compatible)`).
2. Confirm or edit the **Model ID** and **API base URL**.
3. Paste the provider's **API key** (use the eye button to reveal it). The key field is optional when the base URL is localhost/127.0.0.1/::1.
4. Click **Save & connect**.

The settings are sent over HTTPS to the local proxy, validated, written atomically to `proxy/.env`, and hot-loaded; the settings card closes, the proxy runs a lightweight connection test, and the header moves from `Configured · <model>` to `Verified · <model>` (or `Connection failed · <model>` with the redacted provider error). The **gear icon** in the header reopens **AI provider settings** at any time. Word may show a first-use **Word AI Assist** notice derived from the manifest description; click **Got it** once.

**Word is already open and shows “ADD-IN ERROR / can’t load the add-in”?** The dev servers were stopped. Start just the services, then click **Retry** in the pane:

```powershell
cd C:\path\to\WordAiAssist
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly
```

That starts the proxy and Vite in minimized PowerShell windows without opening another Word document. `-ServicesOnly` plus `-CheckOnly` is not needed; run `-CheckOnly` alone for diagnostics.

To stop, close Word and the minimized proxy/Vite windows; or stop the sideloaded Vite process with `cd add-in; npm run stop`.

Diagnose without launching anything:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -CheckOnly
```

It prints `[PASS]` / `[WARN]` / `[FAIL]` for Word, certificates, venv, Node dependencies, provider presence (never the key), manifest validation, sideload registration, proxy health, and ports.

### Manual setup (step by step)

#### 1. Install add-in dependencies and trusted local certificates

```powershell
cd C:\path\to\WordAiAssist\add-in
npm install --include=dev
npm run certs:install
```

`--include=dev` is only needed if your npm config sets `omit=dev` or `NODE_ENV=production`. `certs:install` generates and trusts `~/.office-addin-dev-certs/localhost.crt` and `localhost.key` for `localhost` and `127.0.0.1`. Accept the Windows trust prompt if one appears.

#### 2. Set up and start the proxy

```powershell
cd C:\path\to\WordAiAssist\proxy
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

The proxy starts on `https://localhost:8787` and auto-detects the Office dev certificate. If the certificate is missing, it exits with instructions. You can leave the provider unconfigured and use the pane's **Connect API** card, or fill `proxy/.env` first (see [Adding or changing provider settings](#adding-or-changing-provider-settings)).

Verify in another terminal:

```powershell
Invoke-RestMethod https://localhost:8787/health
```

Initially `provider_configured` is `false`; after the pane setup it becomes `true`.

#### 3. Start the add-in dev server

In a second terminal:

```powershell
cd C:\path\to\WordAiAssist\add-in
Copy-Item .env.example .env -ErrorAction SilentlyContinue   # optional; default is https://localhost:8787
npm run dev
```

Open `https://localhost:3000/taskpane.html` in a browser to verify the pane shell. Outside Word it shows a “Word host not detected” banner, disables editing, and still allows testing the Connect API card against the proxy.

#### 4. Sideload into Word Desktop

With the proxy running, in a third terminal:

```powershell
cd C:\path\to\WordAiAssist\add-in
npm run sideload
```

This runs `office-addin-debugging start manifest.xml desktop --app word --no-debug --dev-server-port 3000`:

1. Registers the manifest under `HKCU\Software\Microsoft\Office\16.0\WEF\Developer\<manifest id>`.
2. Starts Vite on port 3000 if it is not already running.
3. Launches Word with a temporary `Word add-in <id>.docx` document.

In Word, open the **Home** tab and click **Word AI Assist** in the **AI Assist** group. Complete the **Connect API** card if shown. If Word was already open and the ribbon button does not appear, save your work, restart Word once, and look for **Home → AI Assist → Word AI Assist**.

To stop the debugging/dev server:

```powershell
npm run stop
```

#### Manual sideload alternative (shared-folder catalog)

Use this if you prefer not to use `office-addin-debugging`:

1. Create a folder such as `C:\OfficeAddins` and copy `add-in\manifest.xml` into it.
2. Right-click the folder → **Properties → Sharing → Advanced Sharing → Share this folder**. Note the UNC path, e.g. `\\YOUR-PC\OfficeAddins`.
3. In Word: **File → Options → Trust Center → Trust Center Settings → Trusted Add-in Catalogs**.
4. Add the UNC path, check **Show in Menu**, click **Add catalog**, then **OK** and restart Word.
5. In Word: **Home → Add-ins → More Add-ins** (or **Insert → My Add-ins**) → **Shared Folder** → **Word AI Assist** → **Add**.
6. Re-copy `manifest.xml` and restart Word whenever the manifest changes. The dev servers must still be running for the pane to load.

---

## Adding or changing provider settings

### Easiest: inside the task pane

When `/health` reports `provider_configured: false`, the pane shows a **Connect API** card. After setup, use the **gear icon** in the header to reopen **AI provider settings** at any time:

1. Choose **Provider** from the presets, or select a Custom preset for any compatible endpoint.
2. Confirm or edit the **API base URL**.
3. Paste the **API key** into the masked field. Remote providers require a key; localhost servers can leave it blank.
4. Click **Load models** to fetch the provider's available models (using the base URL/key above without saving), then choose one from the **Available models** dropdown. If the provider does not expose a `/models` endpoint, a clear manual-entry message appears and you can type the **Model ID** directly.
5. Click **Save & connect**.

The key and settings are sent only to the local proxy over HTTPS via `POST /v1/config/provider` with the `X-Word-AI-Assist: 1` header, validated, written atomically to `proxy/.env`, and loaded into memory. No terminal or proxy restart is needed. The settings card closes and the header shows `Configured · <model>`, then `Testing connection…`, then `Verified · <model>` after a lightweight `POST /v1/config/test`; failures show `Connection failed · <model>` with the provider’s redacted error. Use **Test connection** in settings to re-test the saved configuration. After entering the API base URL and key, **Load models** queries the provider's `/models` endpoint with the form's current values without saving them, fills the **Available models** dropdown, and auto-selects the first returned model if the current Model ID is not in the list; the Model ID field always remains editable if model discovery is unsupported. When editing an existing remote provider, leave the API key blank to keep the saved key if the base URL and protocol are unchanged (`keep_existing_key: true`); changing the base URL requires entering a key. Switching presets preserves an already-typed key. The key is kept only in React component state until saved; it is never written to storage, never sent directly to the provider by the browser, and never included in the built bundle. Conversation messages, proposals, scope, and apply mode are persisted in sessionStorage for reload recovery — never keys.

If an OS environment variable for any provider field is also set, the pane saves the settings but shows a notice that the environment variables take precedence after a proxy restart.

### `proxy/.env` and CLI options

Use the `.env` file for manual/headless setup. Generic provider fields:

```env
API_PROVIDER=OpenAI
API_BASE_URL=https://api.openai.com/v1
API_MODEL=gpt-4.1-mini
API_PROTOCOL=chat
API_KEY=your-provider-key
```

- `API_PROTOCOL=chat` → OpenAI-compatible Chat Completions (`POST {API_BASE_URL}/chat/completions`, `Authorization: Bearer`).
- `API_PROTOCOL=messages` → Anthropic-compatible Messages (`POST {API_BASE_URL}/messages`, `x-api-key`, `anthropic-version: 2023-06-01`).
- `API_PROTOCOL=auto` infers `messages` only when the model ID starts with `claude`; explicit `chat`/`messages` is recommended.
- Base URLs may include a query string (for example Azure-style `.../openai/deployments/<name>?api-version=...`); the proxy appends `/chat/completions` or `/messages` before the query and preserves it.
- Redirects (3xx) are not followed so API keys are never forwarded to another host; the proxy returns `upstream_redirect`. Non-SSE JSON and mislabeled buffered SSE responses are handled as fallbacks; HTML or other invalid content types return `invalid_upstream_content_type`. A provider 400/413/422 context-length error is mapped to `context_length_exceeded` with guidance to narrow scope or lower the budget.
- `API_KEY` may be empty only when `API_BASE_URL` is localhost/127.0.0.1/::1; remote URLs require a key and HTTPS.
- After a manual `.env` change, **restart the running proxy**. After an in-pane save, no restart is needed.

Key-only CLI (hidden prompt; updates `API_KEY` and preserves other lines):

```powershell
cd C:\path\to\WordAiAssist\proxy
.\.venv\Scripts\python.exe run.py --set-api-key
```

- Non-interactive: `Get-Content .\key.txt | .\.venv\Scripts\python.exe run.py --set-api-key --stdin` (watch shell history and file permissions).
- After a CLI change, restart the running proxy so it reloads `.env`; configure the provider/model/base URL via the **Connect API** card or `.env`.

Never put API keys in `add-in/.env`, any `VITE_*` variable, source code, or the manifest. Vite exposes `VITE_*` values to the browser. The add-in bundle contains no key markers, and scanning `add-in/dist/` is part of the verification checklist.

---

## Configuration reference

### `proxy/.env`

| Variable | Default | Notes |
|---|---|---|
| `API_PROVIDER` | `Custom` | Provider display label. |
| `API_BASE_URL` | empty | Provider root URL. HTTPS required for remote hosts; HTTP allowed only for loopback. |
| `API_MODEL` | empty | Exact model ID for your provider. |
| `API_PROTOCOL` | `auto` | `chat` (OpenAI-compatible), `messages` (Anthropic-compatible), or `auto` (Claude-prefix heuristic). |
| `API_KEY` | empty | Provider API key. Required for remote providers; optional for localhost. |
| `API_MAX_TOKENS` | `4096` | Sent as `max_tokens` (required for Messages; also sent to Chat Completions). |
| `API_TEMPERATURE` | blank | Blank omits the parameter. Messages accepts 0–1; Chat Completions accepts 0–2. |
| `API_TIMEOUT_SECONDS` | `120` | Upstream read timeout. Increase for very long reasoning generations. |
| `API_CONNECT_TIMEOUT_SECONDS` | `10` | Upstream connect timeout. |
| `API_MAX_RETRIES` | `2` | Retries for connection errors and HTTP 408/425/429/5xx **before any model text is emitted**. |
| `API_RETRY_BACKOFF_SECONDS` | `0.75` | Exponential backoff (`0.75`, `1.5`, …); `Retry-After` on 429/503 is honored, capped at 15s. |
| `PROXY_HOST` | `127.0.0.1` | Loopback by default. Keep it local. |
| `PROXY_PORT` | `8787` | Launcher reads `PROXY_PORT`/`PROXY_TLS`/`PROXY_HOST` from the environment or `proxy/.env`; if changed, also update `VITE_PROXY_URL` in `add-in/.env`. |
| `PROXY_TLS` | `auto` | `auto`/`on` require `~/.office-addin-dev-certs` (or `PROXY_SSL_CERTFILE`/`PROXY_SSL_KEYFILE`); `off` serves HTTP for isolated testing. |
| `ALLOWED_ORIGINS` | `https://localhost:3000` | Comma-separated exact origins. `*` is rejected. |
| `MAX_CONTEXT_CHARS` | `160000` | Character budget for the document context block. Minimum 4,000. Token estimates use a mixed-script heuristic (CJK/wide chars ~1 token, other chars ~4/token). |
| `API_CONTEXT_WINDOW_TOKENS` | `0` | Optional token budget for prepared document context. `0` disables. When set, prepared context is auto-trimmed to the budget and marked truncated. |
| `MAX_HISTORY_CHARS` | `24000` | Character budget for prior conversation turns. |
| `PROXY_SSL_CERTFILE`, `PROXY_SSL_KEYFILE` | blank | Optional explicit certificate paths; otherwise the Office dev certs are auto-detected. |
| `LOG_LEVEL` | `INFO` | Proxy log verbosity. Console logs include request ID, provider, model, timing, proposal counts, token usage, and context stats. A redacted metadata-only JSONL trace is also written to `proxy/logs/requests.jsonl` (2 MB × 3 rotation; gitignored) — never API keys, document text, prompts, or proposal excerpts. |

Launcher options for `run.py`:

```text
--host <host>          Override PROXY_HOST for this run
--port <port>          Override PROXY_PORT for this run
--tls auto|on|off      Override PROXY_TLS
--reload               Uvicorn auto-reload for proxy development
--set-api-key          Hidden prompt -> update API_KEY in proxy/.env and exit
--stdin                With --set-api-key, read the key from stdin
```

### `add-in/.env`

| Variable | Default | Notes |
|---|---|---|
| `VITE_PROXY_URL` | `https://localhost:8787` | URL the pane calls. No secrets. Restart `npm run dev` (or rebuild) after changing. |

### HTTPS and origin notes

- The task pane is served at `https://localhost:3000`; the proxy is at `https://localhost:8787` using the same trusted `localhost` certificate, avoiding WebView2 mixed-content and certificate issues.
- If you change the add-in port, update `manifest.xml` URLs, `ALLOWED_ORIGINS`, and the Vite port. If you change the proxy port, update `VITE_PROXY_URL`.
- HTTP-only fallback for debugging: run `python run.py --tls off` and set `VITE_PROXY_URL=http://localhost:8787` in `add-in/.env`. CORS still allows `https://localhost:3000`.
- `GET /health` is exempt from upstream calls and never returns the key.

---

## How proposal application stays grounded

Before any mutation, `applyProposal` re-resolves the live document target and compares its text with `original_excerpt`:

1. **Current selection** — if the live selection's text matches the excerpt (whitespace-tolerant), use that selection.
2. **Unique paragraph** — otherwise load body paragraphs and find all paragraphs whose normalized text matches the excerpt. Exactly one match uses `paragraph.getRange("Content")` (WordApi 1.3), excluding the paragraph mark so replacement cannot merge paragraphs.
3. **Unique search** — if no whole-paragraph match exists, a short single-line excerpt (≤ 200 characters) is searched via `body.search(..., { matchCase: true })` and accepted only if exactly one result matches after verification.
4. **Long/multiline selection boundary fallback** — for `insert_before`/`insert_after` anchors above 200 characters or containing newlines, if the live selection was lost, the first/last unique line (or 200-char edge) locates the insertion boundary.
5. **Failure with no mutation** — zero matches produces “The document may have changed…” (`DOCUMENT_CHANGED`). Multiple paragraph matches without a matching live selection produce a “matches more than one paragraph” error (`TARGET_AMBIGUOUS`).

Other guarantees:

- `target_scope: "selection"` is only used by the model when an actual selection target exists. Cursor-paragraph fallback is prompted as `target_scope: "paragraph"` with the complete paragraph as the excerpt.
- Positional insertion scopes (`insert_before`, `insert_after`) require a grounded `original_excerpt` matching the selection or a complete paragraph; the applier resolves the live target and inserts without deleting it. When the anchor is a Heading 1–9/Title paragraph, the inserted paragraph is normalized to `Normal` instead of inheriting the heading style. Cursor/end scopes (`insert_at_cursor`, `insert_at_end`) have no excerpt, and grounding limits `insert_at_end` to empty documents or explicit end-of-document requests (not paragraph/sentence ends) and `insert_at_cursor` to no-selection or explicit cursor requests. `Comment only` does not support insertions (Accept is disabled with an explanation; switch to Track Changes or Diff Preview). Full doc/Surrounding adds a warning when tables exist because table text is excluded; select text inside a table to edit it.
- **Track Changes** loads `document.changeTrackingMode`, enables `TrackAll` only when tracking is off, applies `range.insertText(..., Replace)`, syncs, then restores the previous mode (best effort in `finally`). Existing tracked revisions are never accepted, rejected, or removed by the add-in.
- **Comment only** mode calls `range.insertComment` with the suggested rewrite and rationale. An empty `proposed_text` is formatted as “Suggested action: Delete this text.” The original prose is not modified.
- **Capabilities** (`Office.context.requirements.isSetSupported("WordApi", version)`):
  - WordApi 1.3+: paragraph ranges and document title.
  - WordApi 1.4+: `Range.insertComment` and `Document.changeTrackingMode`.
  - Without 1.4, the Comment only and Track Changes buttons are disabled with an explanation; Diff Preview still works.
  - Outside Word, the pane shows a host banner and disables chat/editing, but the Connect API card still works against the local proxy.
- **Copy** uses `navigator.clipboard.writeText` with a hidden-textarea fallback for WebView2 clipboard restrictions.

### Context safety and limits

- Tag-shaped markup in document content is escaped before prompt insertion so text cannot close `<document_context>` or its inner tags; ordinary prose characters (`&`, `<`, `>`, inequalities) are left intact so grounded excerpts round-trip. CJK/wide characters are counted at ~1 token each for budgeting; ASCII remains ~4 chars/token.
- Only the proxy stores and uses the provider API key. The pane sends the key only to the local proxy over HTTPS (`POST /v1/config/provider` with `X-Word-AI-Assist: 1`), never directly to the provider, and never embeds it in the bundle. The proxy writes it to the gitignored `proxy/.env`; treat that file as local credential storage.
- The provider-config endpoint is reachable only on loopback, subject to the CORS allowlist and required custom header, and never echoes keys in success or error responses. Validation errors are returned as generic messages rather than echoing candidate values.
- CORS is an explicit origin allowlist with `allow_credentials=false`; the proxy binds to `127.0.0.1` by default.
- Request logs omit prompts and document text. Upstream error messages are redacted (the active key is replaced with `[REDACTED]`) and length-limited before reaching the pane.
- Not handled by the extractor: headers/footers, footnotes/endnotes, comments, text boxes, and the internals of existing tracked changes. Full-document extraction uses body paragraphs (`document.body.paragraphs`), heading detection based on English style names (`Title`, `Heading N`, `HN`), and does not include tables as structured cells; when tables are present in Full doc/Surrounding the pane shows a warning and you can select table text directly for Selection-scope edits.

---

## Verification

### Automated checks run in this repository

```powershell
# Proxy (158 tests)
cd C:\path\to\WordAiAssist\proxy
.\.venv\Scripts\python.exe -m pytest

# Add-in (107 tests + typecheck + production build)
cd C:\path\to\WordAiAssist\add-in
npm run typecheck
npm test
npm run build

# Manifest validity
npm run validate

# Built-bundle secret scan (PowerShell)
$patterns = 'API_KEY=|API_BASE_URL|Bearer\s+[A-Za-z0-9_\-]{8,}|test-secret-key|provider-secret-key|sk-[A-Za-z0-9]{10,}'
$hits = Get-ChildItem .\dist -Recurse -File | Select-String -Pattern $patterns
if ($hits) { $hits | ForEach-Object { "$($_.Path):$($_.LineNumber): $($_.Matches.Value)" } } else { 'CLEAN' }
```

Current expected results: **158 proxy tests passed**, **107 add-in tests passed**, TypeScript clean, Vite production build succeeds, `office-addin-manifest validate` reports **The manifest is valid**, and the bundle scan reports **CLEAN**.

Additional automated coverage: React component tests (Testing Library + jsdom) cover modes, Comment-only guards, focus transfer/live announcements, request IDs, key preservation, settings key reuse, batch controls, edit-before-Accept, Regenerate, Test connection, and Load models/available-model selection; `proxy/tests/test_provider_conformance.py` covers both protocols, non-SSE JSON, buffered SSE, redirects, HTML errors, retries, and finish-reason propagation. `scripts\word-fixture-harness.ps1` drives hidden Word COM to verify heading insertion style inheritance/normalization, table/header fixtures, and writes `%TEMP%\word-ai-assist-fixtures\word-ai-assist-fixture.rtf` for manual Office.js checks (SaveAs2 is intentionally skipped because hidden Word SaveAs can block automation).

The built pane is exercised in Chrome via `agent-browser` at 400px width. The provider-agnostic flow has been tested end-to-end in the browser and via mocked upstreams:

- `/v1/config/provider` saves provider/model/base URL/protocol/key into `proxy/.env`, preserves unrelated settings, normalizes URLs, hot-loads memory, and updates `/health`.
- Remote HTTP base URLs and missing remote keys are rejected without echoing the key; localhost keyless providers are accepted and send no `Authorization`/`x-api-key` header.
- OpenAI-compatible requests hit `/chat/completions` with `Authorization: Bearer`; Anthropic-compatible requests hit `/messages` with `x-api-key` and `anthropic-version`.
- The **Connect API** card was driven in a real browser against a keyless proxy: provider preset, masked key, model/base URL fields, save, `proxy/.env` update, `/health` change, header update, and card replacement with the empty state were verified; the temporary test `.env` was removed afterward. The final UI adds an always-available settings gear, leave-blank-to-keep-key save, Test connection, Configured/Verified status, request IDs, batch controls, edit-before-Accept, Regenerate, and sessionStorage recovery.
- Word Desktop 2021 (`ProPlus2021Retail`, `16.0.20326.20468`, WebView2 `159.0.4402.72`) was exercised directly: UI Automation found the `AI Assist` ribbon group, `Word AI Assist` button, and `Word AI Assist` work pane; Word-window screenshots showed the rendered sidebar, the provider-agnostic Connect API card, and header/setup states. Word shows a first-use **Word AI Assist** notice derived from the manifest description; click **Got it** once.
- The built pane was loaded in Chrome via `agent-browser`; the proxy `/health` endpoint was smoke-tested over HTTPS.
- Word's WebView2 History recorded `https://localhost:3000/taskpane.html?_host_Info=Word$Win32$16.01$en-US$$$$0` with title `Word AI Assist`.

### Manual Word Desktop checklist

Run the launcher (or proxy + sideload) first.

- [ ] **Sideload** — run `start-word.ps1` (or `Start Word AI Assist.cmd`). Click **Got it** if Word shows the first-use **Word AI Assist** notice. Home tab shows **AI Assist → Word AI Assist**. Header shows `Configured · <model>` after setup and `Verified · <model>` after the connection test. If the header shows `Proxy offline`, confirm the minimized proxy window is running and click the status line to re-check.
- [ ] **Connect API / settings** — choose a provider, confirm the base URL, paste the key, click **Load models**, and confirm the **Available models** dropdown appears and selecting an entry updates the Model ID (also verify a provider without `/models` shows the manual-entry fallback). Then click **Save & connect**. The header shows `Configured` then `Testing` then `Verified`; `/health` shows `provider_configured: true`, and the bundle scan above reports `CLEAN`. Confirm the key was masked, try show/hide, check an invalid localhost/remote combination shows a clear error without echoing the key, reopen settings with the gear icon, change the model with a blank key (must keep working), change the base URL with a blank key (must require a key), and use **Test connection**. Switch presets after typing a key and confirm the key is preserved.
- [ ] **Local keyless provider (optional)** — if you have Ollama or LM Studio running, choose its preset, load a model, leave the API key blank, save, and confirm a request works with no `Authorization`/`x-api-key` header sent.
- [ ] **Diff Preview** — select one sentence, choose `Selection` + `Diff Preview`, click **Tighten**. The streamed reply appears, followed by a proposal card with an inline diff. Toggle **Side by side**. Click **Edit**, change the proposed text, click **Done editing**, then **Accept**. On another proposal click **Reject**. Confirm only accepted edits change the document and the edited version is what lands. For a 40k-char pair confirm the whole-text preview appears with the large-suggestion note instead of a long freeze.
- [ ] **Comment only** — choose `Comment only`, run **Clarify** on a selection. The suggestion waits in the sidebar; click **Accept**. The original prose is unchanged and a margin comment contains the suggested rewrite plus rationale. Verify **Apply as Comment** also works from a pending Diff Preview card when WordApi 1.4 is available.
- [ ] **Track Changes** — choose `Track Changes`, run **Tighten**. The suggestion waits in the sidebar; click **Accept**. The replacement appears as a tracked revision (Review → Track Changes / Accept / Reject). Confirm your prior Track Changes setting is restored afterward. On a build without WordApi 1.4, confirm the mode is disabled with an explanation instead of failing.
- [ ] **Selection + surrounding** — select a sentence, choose `Surrounding`, ask “Does this fit the surrounding argument?”. The meta pill shows the selection plus neighbor count; full-doc scope is not required.
- [ ] **Empty selection fallback** — click inside a paragraph without selecting text, choose `Selection`, run **Tighten**. The pane reports the cursor-paragraph fallback and proposes a paragraph edit; with an empty document it reports that no target exists rather than sending a fake edit.
- [ ] **Blank-document drafting** — open a new empty document, choose `Full doc` + `Track Changes`, and type `Write a short leave letter for two days.` The assistant should reply with a draft and an `End of document` proposal card ending in **Accept** and **Reject**. Click **Accept**; Track Changes inserts the full letter into the document with `[Date]`, `[Manager Name]`, etc. placeholders. The card should show all-added text and no **Apply as Comment** button.
- [ ] **Insert at the selection** — select one sentence in a multi-paragraph document, choose `Selection` (or `Full doc`) + `Track Changes`, and type `Add generated text after the selection.` The card should be labeled `After target` with the selected sentence as its anchor (not `End of document`). Click **Accept**; the new text must appear immediately after the selected sentence, not at the bottom of the document.
- [ ] **Multiple suggestions** — ask for several distinct changes in one request (for example, tighten two paragraphs and add a closing sentence). Confirm each suggestion gets its own card ending in **Accept** and **Reject**, that accepting or rejecting one leaves the others pending, and that **Accept all / Reject all** appear at the top for multiple pending cards (batch buttons disable while a card is being edited). Use **Regenerate** on the last reply and confirm the previous assistant reply is replaced.
- [ ] **Full document and chunking** — open a large report (e.g., 30+ pages), choose `Full doc`, ask a question or run **Audit consistency**. The context pill shows `used/total chunks` and `trimmed to budget` when applicable. Proxy logs should show `context_chars` near the configured `MAX_CONTEXT_CHARS` and `chunks=used/total`. Set `MAX_CONTEXT_CHARS=12000` temporarily to make trimming easy to observe.
- [ ] **Grounding / stale target** — in Diff Preview, generate a proposal, manually edit the target text in Word, then click **Accept**. Expect a “document may have changed … Nothing was changed” error and no mutation. On two identical paragraphs, ask for an edit with `Full doc`; an ambiguous match must refuse with a warning, not guess. Test text containing `R&D`, `p < 0.05`, and `x > y`: grounding must succeed. Test a long/multiline selection anchor after moving the cursor elsewhere: boundary fallback must still target it.
- [ ] **Streaming stop and new chat** — start a longer request, click the square **Stop** while it is streaming. Partial prose remains, the message says “Generation stopped”, and nothing auto-applies. Click **New chat**; the thread clears and the next request uses a new session/context.
- [ ] **Capability degradation** — if you can test Word 2021 vs. Microsoft 365 builds, confirm the WordApi 1.4 buttons and notes behave as described. Opening `https://localhost:3000/taskpane.html` in a plain browser should show the host banner with chat/editing disabled.
- [ ] **Failure UX** — stop the proxy and send a message: the pane shows a local-proxy-unreachable error with launcher guidance. With the proxy running but the provider unavailable, the pane shows the retryable SSE error and no document changes. A wrong provider key should display an authentication error with no key text, and SSE errors should show a `Request ID` you can match in `proxy/logs/requests.jsonl`. Confirm `Send`/`Settings` errors never echo the key.
- [ ] **Live provider request** — with your real provider key, send one request against the configured model, confirm a normal assistant reply and token usage in proxy logs, and check the provider's own usage dashboard. (This environment's upstream behavior was verified against mocked OpenAI- and Anthropic-compatible responses, not a live paid provider.)

### What was verified automatically versus manually

| Area | Status |
|---|---|
| Proxy logic, dual protocol, SSE parsing, non-SSE/redirect conformance, repair with original JSON, retries, CORS, key redaction, provider config/test/keep-key persistence, query URLs, token budgeting, trace redaction, edit-intent enforcement, grounding validation | Automated tests pass (158) |
| Add-in TypeScript, SSE parser, provider presets/client, key/settings client, diff reconstruction + large-diff fallback, chunking, CJK token estimate, context helpers, capability detection, applier boundary/style helpers, multi-cell table guard, React components (modes, focus/live region, request IDs, editing, batch controls, Regenerate, settings/test connection), session persistence | Automated tests + typecheck pass (107 across 12 files) |
| Manifest schema and Desktop source URLs | `office-addin-manifest validate` passes |
| Built frontend bundle | Builds; browser-rendered Connect API card + empty state checked; secret scan clean |
| In-pane provider save/settings | Browser E2E passed earlier for initial provider save; final settings/test/deep-link controls covered by component tests + backend config/test tests; fake settings removed |
| HTTPS proxy + Vite dev server | Both served HTTP 200 over trusted localhost certificates |
| Word Desktop sideload registration and launch | `start-word.ps1` and `npm run sideload` registered the add-in and launched Word with the test document |
| Word pane load inside Word 2021 | Verified via UI Automation + Word-window screenshots: ribbon button, `Word AI Assist` pane, empty state, setup/connected header states, mode labels fitting at the default pane width |
| Full click-through inside Word (pane → live provider → apply/comment/track) | Manual checklist above; requires your real provider configuration and was not exercised against a live paid upstream here |

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| **Asked to write something in an empty document** | Use `Full doc` or `Selection`. The model should return `insert_at_end` or `insert_at_cursor` as a card ending in **Accept** and **Reject**. Click **Accept** and Track Changes places the draft into Word. If your proxy was started before insertion support was added, stop the minimized proxy window and rerun `start-word.ps1 -ServicesOnly`. |
| **Error says the selection spans multiple table cells (or old GeneralException on a table)** | The action schema is plain text only and cannot safely replace a whole table or multi-cell selection. The applier now blocks this before mutating and disables Accept/Apply as Comment on the card. Reject that suggestion, select the text inside one table cell (or outside the table), and run the request again. |
| **Added text keeps landing at the bottom of the document** | Grounding now rejects `insert_at_end` when content or a selection exists unless the request explicitly asks for the end/bottom/append. For selection or paragraph additions, the card should say `After target` or `Before target`. If an old proxy still produces `End of document`, stop the old minimized proxy window and rerun `start-word.ps1 -ServicesOnly`; close and reopen the pane so it loads the new UI. |
| **Assistant replies but the document does not change** | Suggestions now wait in the sidebar; click **Accept** on the card (Reject dismisses it without changing the document). **Track Changes** applies a tracked revision, **Comment only** adds a comment without changing prose, and **Diff Preview** edits directly. Freeform edit commands ("rewrite this", "make it formal", "fix grammar", "add a conclusion") are enforced as edit requests with one repair pass, and excerpts are grounded server-side before reaching the pane. If a warning says the suggestion could not be validated, nothing was changed by design. After updating code, stop the old minimized proxy window and rerun `start-word.ps1 -ServicesOnly` so the new proxy loads. |
| **Pane is blank / “can’t reach this page” / ADD-IN ERROR says it can’t load** | Almost always the dev server is not running. The manifest points at `https://localhost:3000/taskpane.html`, which is served by Vite, not by Word. If Word is already open, run `powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly` from the repository root, wait for it to finish, then click **Retry** in the pane (or close/reopen **Word AI Assist**). If Word is not open, run `Start Word AI Assist.cmd` or `.\start-word.ps1`. Run `.\start-word.ps1 -CheckOnly` to see missing prerequisites. |
| **First-use “Word AI Assist” notice covers the header** | Click **Got it**. Word shows a first-use notice for sideloaded add-ins using the manifest description; after dismissal it no longer covers the pane. |
| `HTTPS dev certificates were not found` | Run `cd add-in && npm install --include=dev && npm run certs:install`. Ensure `~/.office-addin-dev-certs/localhost.crt` and `localhost.key` exist, or set `PROXY_TLS=off` with the matching `VITE_PROXY_URL`. |
| Pane header says **Proxy offline** | Run `Start Word AI Assist.cmd` or `powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly`, confirm `https://localhost:8787/health` responds, then click the header status to re-check. The launcher reports certificate, stale-proxy, and port issues in its preflight. |
| Pane says **Proxy online · Connect API** | Fill the **Connect API** card: choose a provider, model, base URL, protocol preset, and API key (optional for localhost), then click **Save & connect**. |
| Pane says **Proxy online · API key missing** | A remote provider is configured but no key is loaded. Paste the key into the **Connect API** card and click **Save & connect**; the proxy hot-loads the key and `/health` flips to configured. |
| Provider save returns “Remote API base URLs must use https://” | Use `https://` for any non-loopback endpoint. Plain `http://` is allowed only for `localhost`, `127.0.0.1`, or `::1`. |
| Provider returns 401/403 | The provider rejected the key or the key lacks access to that model/endpoint. Re-paste the key in Connect API, check the model ID and provider account permissions/credits. The proxy shows the provider's message with the key redacted. |
| Provider returns 404 | Check the base URL/protocol pairing. Chat mode appends `/chat/completions`; Messages mode appends `/messages`. Use the preset for the provider when possible; a pasted full endpoint is normalized. |
| Browser console CORS error | The pane origin must be in `ALLOWED_ORIGINS` (default `https://localhost:3000`) and the proxy must use HTTPS unless `VITE_PROXY_URL` is HTTP for explicit testing. |
| Ribbon button missing in Word | Run `npm run validate`, ensure the proxy is running, re-run `npm run sideload`, or use the manual shared-folder catalog steps. Restart Word after a fresh registration. |
| `npm run sideload` starts Vite but the pane cannot connect | Check port 3000 is free and `https://localhost:3000/taskpane.html` responds. Use `npm run stop` then retry. |
| Warning “suggestion could not be validated … nothing was changed” | The model returned malformed or ungrounded proposal JSON and the single repair pass also failed. Re-run with a narrower selection or rephrase the request. |
| Error mentions 429/502/503 | Upstream rate limiting/availability. The proxy already retried per `API_MAX_RETRIES`; wait or switch model/provider settings. |
| Track Changes or Comment only disabled | The Word build lacks WordApi 1.4. Use Diff Preview and click Accept; accepting still replaces text via the basic WordApi 1.1/1.3 path. |
| `npm install` installed only four packages | Your npm environment omits dev dependencies. Run `npm install --include=dev`. |
| Full document edits target the wrong duplicate paragraph | The grounding check refuses ambiguous paragraphs unless the exact text is currently selected. Select the intended paragraph and retry. |

---

## Known limitations

- Personal sideloaded add-in only; there is no AppSource/partner-center packaging, telemetry, or multi-user auth.
- The pane runs from the local Vite dev server/manifest URLs; it is not configured for a production static host.
- Supported provider formats are OpenAI-compatible Chat Completions and Anthropic-compatible Messages. Providers with proprietary request shapes, custom auth signatures, or mandatory extra headers need a compatible gateway/proxy in front.
- Model presets are editable starting suggestions only; availability changes. Use **Load models** after providing the base URL and key to fetch `/models` from OpenAI/Anthropic-compatible providers; providers without a model-list endpoint show a manual-entry fallback and the Model ID remains editable.
- Context budgeting uses character caps plus an optional `API_CONTEXT_WINDOW_TOKENS` token cap with a mixed-script heuristic (CJK/wide ~1 token, other ~4 chars/token); it is not model-specific tokenization. Very large documents are still read into the pane via a single `Word.run` batch before chunking; extremely large files may hit Office.js payload/host limits.
- Heading detection depends on English built-in style names (`Title`, `Heading N`, `HN`); localized style names are not mapped.
- Only body paragraphs are extracted; headers, footers, footnotes, comments, text boxes, and tracked-change internals are not part of the context. Tables are not extracted for Full doc/Surrounding; a warning is shown and Selection-scope edits inside a table still work. Inserted paragraphs anchored on Heading/Title styles are normalized to Normal.
- The action schema is plain text only: it cannot create, restyle, or restructure tables, images, or other formatting. Replacing or commenting on a selection that spans multiple table cells is blocked with `TABLE_SELECTION` (edit one cell or paragraph at a time); GeneralException fallback messages point back to this behavior.
- Model output can still be imperfect; the proxy enforces structure and the pane enforces live-text grounding, but it does not verify factual or citation correctness. Review proposals before accepting them.
- Native Track Changes mode uses `TrackAll` for the replacement and restores the prior mode; behavior of review/author metadata is governed by Word and the open document's protection settings.
- Provider settings and the API key are stored in plaintext in the gitignored `proxy/.env` (restrictive file mode where supported) or OS environment variables. This is a personal local tool; protect the Windows account and that file. The settings card keeps the key in component memory only until saved and never stores keys in browser storage. Conversation messages, proposals, scope, and apply mode are kept in sessionStorage for reload recovery (trimmed to a 1.5M-character cap), so document excerpts can remain in that WebView session storage until the session ends or **New chat** is used.
- Live provider behavior depends on your provider account, key permissions, model availability, rate limits, and endpoint compatibility; repository tests use mocked OpenAI- and Anthropic-compatible upstream responses.
