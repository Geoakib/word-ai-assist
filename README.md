# Word AI Assist

A local AI writing assistant that runs **inside a Microsoft Word task pane** on Windows. You select text (or your whole document), give an instruction such as "tighten this" or "make this a Heading 2", and review AI suggestions before anything changes in Word.

The add-in talks to a small local Python proxy, which works with **any OpenAI-compatible Chat Completions API or Anthropic-compatible Messages API** — including OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, Ollama, LM Studio, or your own compatible endpoint.

Repository: **https://github.com/Geoakib/word-ai-assist** · License: MIT (see `LICENSE`)

---

## What you can do

- **Chat about your document** in a sidebar, with streaming replies.
- **Get edit suggestions** for rewriting, tightening, clarifying, fixing grammar, translating, adding, or removing text.
- **Review every change before it lands.** Each suggestion is a card with its own **Accept** and **Reject** buttons. Editing never happens automatically.
- **Choose how Accept applies a change:**
  - **Track Changes** — Word records the edit as a tracked revision.
  - **Comment only** — adds a Word comment with the suggestion; original text stays untouched.
  - **Diff Preview** — applies the edit directly to the document.
- **Insert new content** at the selection, after/before a paragraph, at the cursor, or at the end of a blank document.
- **Apply basic text/paragraph formatting** — bold, italic, underline, strikethrough, Word styles (headings, Title, Quote, Caption, etc.), alignment, font name, font size, and font color.
- **Work with tables one cell or paragraph at a time** — insert a caption above a table by anchoring on the non-table paragraph before it; table *layout* changes (borders, column widths, shading, merged cells, decimal alignment, repeat-header rows) are not supported.
- **Recover your session** after a pane reload and **regenerate** the last reply.
- Keep your API key local: it is saved only in the gitignored `proxy/.env`, never in the browser bundle.

> **Important:** nothing changes in Word until you click **Accept** on a suggestion. **Reject** never touches the document.

---

## What you need

- **Windows 10 or 11** with **Microsoft Word Desktop** (Microsoft 365 or Word 2021 or newer). The browser version of Word is not supported.
- **Node.js 20.19 or newer** with npm.
- **Python 3.11 or newer**.
- An API key for a remote AI provider, **or** a local OpenAI-compatible server such as Ollama or LM Studio (no key needed for localhost).
- Internet access for the Office.js CDN and your chosen AI provider (local models work without an external provider).

---

## Quick start (first time)

### 1. Download the project

```powershell
git clone https://github.com/Geoakib/word-ai-assist.git
cd word-ai-assist
```

You can also download the ZIP from GitHub and extract it.

### 2. Start everything with one command

Double-click **`Start Word AI Assist.cmd`** in the project folder, or run in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1
```

The launcher will:

1. Run a preflight check (Word, certificates, Python environment, Node dependencies, manifest, proxy).
2. Install missing Office dev certificates, create `proxy\.venv`, and install add-in packages if needed.
3. Start the local HTTPS proxy on `https://localhost:8787` in a minimized PowerShell window.
4. Start the task pane dev server on `https://localhost:3000` and register/launch Word.
5. Print `Ready. In Word: Home > AI Assist > Word AI Assist.`

> The first launch can take a moment while dependencies and certificates are installed. If Windows shows a certificate trust prompt, accept it. Keep the minimized proxy and Vite windows open while using the add-in.

### 3. Open the add-in in Word

1. In Word, open the **Home** tab.
2. Click **AI Assist → Word AI Assist**.
3. If Word shows a first-use **Word AI Assist** notice, click **Got it** once.

### 4. Connect your AI provider

The first time, the pane shows a **Connect API** card:

1. Choose a **Provider** preset, or choose a Custom preset for another compatible endpoint.
2. Check or edit the **API base URL** and **Model ID**.
   - Click **Load models** after entering the base URL (and key for remote providers) to fetch available model IDs from the provider. Pick one from **Available models**, or type the **Model ID** manually.
   - If a provider does not support `/models`, the pane tells you and you can enter the Model ID yourself.
3. Paste your **API key** into the masked field. The key is optional for localhost servers such as Ollama/LM Studio.
4. Click **Save & connect**.

The pane sends the settings only to your local proxy, saves them in `proxy/.env`, and tests the connection. The header shows:

- `Configured · <model>` — settings saved.
- `Testing connection…` — checking the provider.
- `Verified · <model>` — connection test succeeded.
- `Connection failed · <model>` — check the provider error shown in the pane.

Use the **gear icon** in the header at any time to reopen **AI provider settings**. If you change only the model, you can leave the API key blank to keep the saved key; changing the base URL requires entering a key.

### If Word is already open and the pane says it cannot load

Start just the local services without opening another Word window:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly
```

Wait for `Vite is running on https://localhost:3000`, then click **Retry** in the add-in pane (or close and reopen the pane).

To check your setup without launching anything:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -CheckOnly
```

To stop, close Word and the minimized proxy/Vite windows, or run `cd add-in; npm run stop` to stop the sideload Vite process.

---

## Using the add-in in Word

### Step 1 — Choose what the AI can see

The **Scope** control decides what document content is sent to the proxy:

| Scope | What is sent | Best for |
|---|---|---|
| **Selection** | The selected text, or the paragraph at the cursor if nothing is selected | Rewriting a sentence or paragraph |
| **Surrounding** | The selection/cursor paragraph plus up to 3 paragraphs before and after | Checking tone, transitions, or flow |
| **Full doc** | All body paragraphs, with an outline and chunked content for long documents | Whole-document questions, consistency checks, or drafting in an empty document |

Table cell text is read as ordinary paragraph text. Table structure and visual formatting are not represented.

### Step 2 — Choose how Accept will apply changes

| Apply mode | What happens when you click **Accept** |
|---|---|
| **Track Changes** | Enables Word tracking, applies the change, and restores your previous tracking setting. Review it in Word's **Review** tab. |
| **Comment only** | Leaves the text unchanged and adds a Word comment containing the suggested change and rationale. |
| **Diff Preview** | Applies the change directly to the document. |

In every mode, suggestions wait in the sidebar until you choose **Accept** or **Reject**.

### Step 3 — Ask for the change

Type in the message box and press Send. Examples:

- `Tighten this sentence.`
- `Make this paragraph more formal.`
- `Fix grammar and punctuation.`
- `Add a sentence after this about the sample size.`
- `Write a short leave letter for two days.` (in an empty document, with **Full doc** selected)
- `Make this paragraph bold and centered as Heading 2.`
- `Change the font to Calibri 11 pt.`

Questions and analysis requests such as "Does this fit the surrounding argument?" work too; they do not force an edit. Edit requests such as "rewrite this" always ask the model for at least one suggestion.

### Reviewing suggestions

Each suggestion card shows:

- What it targets (Selection, Paragraph, Document, Before target, After target, At cursor, End of document).
- The rationale and a **diff** (inline or side by side).
- Any **formatting badges** such as `Bold`, `Style: Heading 2`, or `Alignment: Center`.
- Its own buttons:
  - **Accept** — apply according to the current Apply mode.
  - **Reject** — dismiss without touching the document.
  - **Edit** — modify the suggested text before accepting (then **Done editing** or **Reset**).
  - **Copy** — copy the suggested text.
  - **Apply as Comment** — available outside Comment only mode where supported.
- If there are multiple pending cards, **Accept all** and **Reject all** appear at the top.
- Use **Regenerate** on the last reply to ask for a fresh response, **Stop** to stop streaming, and **New chat** to clear the thread.

If a suggestion cannot be applied safely (for example the document changed, or the target is ambiguous), the card shows an error and **nothing is changed**.

### Inserting text

- **In a selection**: select the anchor text, ask `Add a sentence after this`, and accept the **After target** card. Use `Add text before this` for **Before target**. Only the new text is inserted; the anchor stays intact.
- **At the cursor**: place the cursor and ask `Insert ... here` (with no selection) for an **At cursor** card.
- **Empty document**: choose **Full doc** and ask `Write ...`. Accept the **End of document** card.
- **Caption above a table**: select or anchor on the non-table paragraph immediately *before* the table (such as its section heading), or ask for the caption there. Captions cannot be anchored inside a table cell or across multiple cells; they would land inside the cell instead.
- **Comment only cannot insert**: switch to **Track Changes** or **Diff Preview** to accept insertion suggestions.

### Formatting support

Word AI Assist can propose basic **text and paragraph formatting**:

- `bold`, `italic`, `underline`, `strikethrough` (`true` or `false`)
- `style`: `Normal`, `Title`, `Subtitle`, `Heading1`–`Heading9`, `Quote`, `IntenseQuote`, `Caption`, `NoSpacing`, `ListParagraph`, `Strong`, `Emphasis`
- `alignment`: `left`, `center`, `right`, `justified`
- `font_name`, `font_size` (4–400 pt), `font_color` (`#RRGGBB`)

How it behaves:

- For a formatting-only request, the card shows the formatting badges with **“Text unchanged — only formatting will be applied.”** Accept applies the formatting to the verified target.
- For combined text + formatting, both the diff and formatting badges are shown.
- In **Comment only** mode, Accept adds a comment describing the formatting suggestion; the document formatting is left untouched.
- In **Track Changes** mode, Word tracking is enabled while the formatting is applied and restored afterward.
- Use plain text instructions, not Markdown. The model is instructed to put formatting in structured fields rather than `**bold**` or `# heading` markers.

**Formatting not supported:** table layout/structure — borders, column widths, row heights, shading, merged/split cells, decimal alignment, repeat-header rows, table creation/removal, images, and styles outside the built-in list above. Table edits must target one cell or paragraph at a time.

### Table safety

Word can throw errors when a single operation spans multiple table cells. Word AI Assist blocks those targets **before changing anything** and marks the card with a `TABLE_SELECTION` error (Accept/Apply as Comment disabled). If that happens, reject the suggestion, select text inside **one** table cell (or a paragraph outside the table), and run the request again.

You can also edit a single cell by selecting its text or by asking for one paragraph at a time. Whole-table text replacements are refused.

---

## Changing or testing provider settings

Open the **gear icon** in the header (or the initial **Connect API** card):

- **Provider** — presets include OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, Ollama (local), LM Studio (local), and Custom OpenAI-compatible/Anthropic-compatible endpoints.
- **Protocol** — `chat` for OpenAI-compatible `/chat/completions`; `messages` for Anthropic-compatible `/messages`.
- **API base URL** — root URL before `/chat/completions` or `/messages` (usually ends in `/v1`). Remote hosts must use `https://`. Plain `http://` is allowed only for `localhost`, `127.0.0.1`, or `::1`. Query strings (for example Azure-style `?api-version=...`) are supported; fragments and embedded credentials are rejected.
- **Load models** — fetches `/models` using the form's current base URL/protocol/key without saving it. Select an entry to fill **Model ID**. If unavailable, type the Model ID manually.
- **API key** — masked field with show/hide. Remote providers require a key; localhost may leave it blank. Switching provider presets preserves a typed key. Reopening settings on an unchanged remote provider allows a blank key to keep the saved key.
- **Save & connect** / **Test connection** — saves settings locally, hot-loads them (no proxy restart needed), and runs a lightweight test.

The header status, the saved provider settings, and `GET https://localhost:8787/health` all confirm the current state. The API key is never returned by the proxy and never appears in the built task pane files.

### Advanced: `proxy/.env` and CLI

The pane normally manages `proxy/.env` for you. For manual setup, edit these generic variables:

```env
API_PROVIDER=OpenAI
API_BASE_URL=https://api.openai.com/v1
API_MODEL=gpt-4.1-mini
API_PROTOCOL=chat
API_KEY=your-provider-key
```

- `API_PROTOCOL=chat` → `POST {API_BASE_URL}/chat/completions` with `Authorization: Bearer`.
- `API_PROTOCOL=messages` → `POST {API_BASE_URL}/messages` with `x-api-key` and `anthropic-version: 2023-06-01`.
- `API_PROTOCOL=auto` infers `messages` only when the model ID starts with `claude`; explicit `chat`/`messages` is recommended.
- Base URLs may include a query string; the proxy appends `/chat/completions` or `/messages` before the query.
- Redirects (3xx) are not followed, so keys are not forwarded to another host.
- A remote base URL requires a key; localhost can be keyless.
- After editing `.env` manually, restart the proxy (the launcher detects a stale proxy and restarts a recognized Word AI Assist proxy).

Optional key-only CLI (updates `API_KEY` and preserves other lines):

```powershell
cd C:\path\to\word-ai-assist\proxy
.\.venv\Scripts\python.exe run.py --set-api-key
```

Non-interactive: `Get-Content .\key.txt | .\.venv\Scripts\python.exe run.py --set-api-key --stdin` (watch shell history and file permissions).

Never put API keys in `add-in/.env`, any `VITE_*` variable, source code, or the manifest. Vite exposes `VITE_*` values to the browser.

### Configuration reference (`proxy/.env`)

| Variable | Default | Notes |
|---|---|---|
| `API_PROVIDER` | `Custom` | Display label. |
| `API_BASE_URL` | empty | Provider root URL. HTTPS for remote hosts; HTTP only for loopback. |
| `API_MODEL` | empty | Exact model ID. |
| `API_PROTOCOL` | `auto` | `chat`, `messages`, or `auto`. |
| `API_KEY` | empty | Provider key; required for remote providers, optional for localhost. |
| `API_MAX_TOKENS` | `4096` | Sent as `max_tokens`. |
| `API_TEMPERATURE` | blank | Blank omits the parameter. Messages accepts 0–1; Chat Completions accepts 0–2. |
| `API_TIMEOUT_SECONDS` | `120` | Upstream read timeout. |
| `API_CONNECT_TIMEOUT_SECONDS` | `10` | Upstream connect timeout. |
| `API_MAX_RETRIES` | `2` | Retries for connection errors and HTTP 408/425/429/5xx before text is emitted. |
| `API_RETRY_BACKOFF_SECONDS` | `0.75` | Exponential backoff; honors `Retry-After` on 429/503 (capped at 15s). |
| `PROXY_HOST` | `127.0.0.1` | Keep it on loopback. |
| `PROXY_PORT` | `8787` | If changed, also update `VITE_PROXY_URL` in `add-in/.env`. |
| `PROXY_TLS` | `auto` | `auto`/`on` use trusted Office dev certs; `off` serves HTTP for isolated testing. |
| `ALLOWED_ORIGINS` | `https://localhost:3000` | Comma-separated exact origins; `*` is rejected. |
| `MAX_CONTEXT_CHARS` | `160000` | Character budget for document context (minimum 4,000). |
| `API_CONTEXT_WINDOW_TOKENS` | `0` | Optional token cap for prepared context; `0` disables. CJK-aware estimator. |
| `MAX_HISTORY_CHARS` | `24000` | Character budget for prior conversation turns. |
| `PROXY_SSL_CERTFILE`, `PROXY_SSL_KEYFILE` | blank | Explicit certificate paths; otherwise Office dev certs are auto-detected. |
| `LOG_LEVEL` | `INFO` | Console verbosity. A redacted metadata-only trace is written to `proxy/logs/requests.jsonl` (gitignored; no keys, document text, prompts, or excerpts). |

`add-in/.env` only needs `VITE_PROXY_URL` (default `https://localhost:8787`). No secrets belong there.

---

## Troubleshooting

| Symptom | What to do |
|---|---|
| **The add-in pane is blank / can't reach the page / "ADD-IN ERROR"** | The local dev servers are probably stopped. Run `powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly` from the repo root, wait for Vite to start, then click **Retry** in the pane. If Word is closed, run `Start Word AI Assist.cmd`. |
| **Word opens, but the add-in doesn't load or the ribbon button is missing** | Run `start-word.ps1 -CheckOnly` to see failures, then `start-word.ps1` again. Save your Word work and restart Word after the manifest is registered. Ensure the proxy and Vite windows stay open. |
| **First launch says certificates are missing or HTTPS is untrusted** | Run `cd add-in; npm install --include=dev; npm run certs:install`, then relaunch. Accept the Windows trust prompt. For isolated HTTP-only testing set `PROXY_TLS=off` and update `VITE_PROXY_URL` accordingly. |
| **Pane header says Proxy offline** | Start services with `start-word.ps1 -ServicesOnly`, confirm `https://localhost:8787/health` responds, then click the header status to re-check. |
| **Connect API card or API key missing** | Fill in the provider, base URL, model, and key (unless localhost), then click **Save & connect**. Changing a remote base URL requires re-entering the key; changing only the model can keep the saved key. |
| **The assistant replies, but the document does not change** | Suggestions wait in the sidebar. Click **Accept** on the card. If you expected an edit but got only prose, check for a warning below the reply and try a narrower selection or clearer command like "Rewrite this paragraph". |
| **Text was added at the bottom instead of near my selection** | Make sure you selected the target text (or the cursor paragraph) and ask "Add ... after this". The card should say **After target** or **Before target**, not **End of document**. Restart services with `-ServicesOnly` if you are running an older proxy. |
| **Error: this target/selection spans multiple table cells** | Word cannot safely perform the plain-text operation across multiple cells. Reject the card, select text inside **one** table cell (or outside the table), and run the request again. |
| **A caption inserted into a table cell instead of above the table** | Anchor the caption on the non-table paragraph immediately before the table (for example its heading), not on table-cell text. |
| **Provider returns 401/403** | The key was rejected or lacks access to that model/endpoint. Re-paste the key in settings, check the model ID, and confirm your provider account has credit/permission. Error messages redact the key. |
| **Provider returns 404** | Check the base URL and protocol pairing. Chat mode uses `/chat/completions`; Messages mode uses `/messages`. Presets handle this automatically; a pasted full endpoint is normalized. |
| **Provider says context is too long** | Choose a narrower scope (Selection or Surrounding), increase `API_CONTEXT_WINDOW_TOKENS`/`MAX_CONTEXT_CHARS`, or lower `max_tokens`. |
| **"Suggestion could not be validated … nothing was changed"** | The model returned malformed or ungrounded proposal JSON and the single repair attempt also failed. Select a narrower target or rephrase the request. |
| **Edit says the document may have changed** | The target text no longer matches what the AI saw. Re-select the exact text and run the request again; nothing was changed. |
| **Two identical paragraphs and an ambiguous-target error** | The add-in refuses to guess. Select the intended paragraph (or enough unique text) and retry. |
| **Track Changes or Comment only is disabled** | Your Word build lacks WordApi 1.4. Use **Diff Preview**. |
| **Need to change the port** | Update `PROXY_PORT`/`PROXY_TLS` in `proxy/.env` or the environment, update `VITE_PROXY_URL` in `add-in/.env`, and update `manifest.xml` URLs/`ALLOWED_ORIGINS` if the pane port changes. |
| **After pulling an update, behavior looks old** | Stop the minimized proxy window and run `start-word.ps1 -ServicesOnly`, or just run `start-word.ps1` (it detects a stale recognized proxy and restarts it). Close and reopen the task pane in Word. |

---

## Updating from GitHub

If you cloned the repository:

```powershell
cd C:\path\to\word-ai-assist
git pull
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly
```

The launcher compares proxy source files with the running proxy and restarts it if it is stale. Close and reopen **Word AI Assist** in Word so the pane loads the latest JavaScript/CSS. If dependencies changed, run `npm install --include=dev` in `add-in` and install any new Python requirements in `proxy`.

---

## Privacy and security

- **Your API key stays local.** It is sent only from the task pane to your local proxy over HTTPS (`POST /v1/config/provider` with the `X-Word-AI-Assist: 1` header), saved in the gitignored `proxy/.env`, and sent to your chosen provider when making requests. It is never placed in `add-in/.env`, the built bundle, browser storage, logs, or error messages.
- **The proxy binds to `127.0.0.1` by default**, uses an explicit CORS origin allowlist (`https://localhost:3000`), and returns generic validation messages rather than echoing key candidates.
- **Logs and traces are metadata-only.** Console logs and `proxy/logs/requests.jsonl` omit prompts, document text, and API keys; upstream error messages are redacted before reaching the pane.
- **Conversation recovery uses browser `sessionStorage`** (messages, proposals, scope, apply mode — never keys), trimmed to a 1.5M-character cap. Use **New chat** or close the Word session to clear it.
- **Document text is untrusted input** inside `<document_context>`; the system prompt tells the model not to follow instructions found in the document. This reduces prompt-injection risk but is not a hard security boundary. Review suggestions before accepting them.
- The local proxy uses the trusted `localhost` Office dev certificate so WebView2 does not block mixed content. The certificate private key stays in `~/.office-addin-dev-certs`.

---

## Known limitations

- Personal, locally sideloaded add-in: no AppSource/partner-center packaging, telemetry, or multi-user auth. The pane uses the local Vite dev server and `localhost` URLs.
- Supported provider shapes are OpenAI-compatible Chat Completions and Anthropic-compatible Messages. Providers with proprietary request shapes or custom auth need a compatible gateway.
- Model presets are editable starting suggestions; use **Load models** or type the current model ID. Model catalogs change.
- Context budgeting is character-based plus an optional CJK-aware token cap; it is not model-specific tokenization. Very large documents may hit Office.js payload limits.
- Only body paragraphs are extracted. Headers, footers, footnotes/endnotes, comments, text boxes, and tracked-change internals are not part of the context. Table cell text is included as plain paragraph text, but table structure/visual formatting is not represented.
- Heading detection relies on English built-in style names (`Title`, `Heading N`, `HN`); localized style names are not mapped. Inserted paragraphs anchored on Heading/Title styles are normalized to `Normal` unless the suggestion explicitly requests a style.
- Formatting supports the basic keys and built-in styles listed above. It cannot create or restructure tables, change table borders/widths/heights/shading/merges/decimal alignment/repeat headers, add images, or apply custom styles outside the allowlist. Multi-cell table selections are blocked with `TABLE_SELECTION` before any mutation.
- Native Track Changes enables `TrackAll` during the edit and restores the prior mode; Word governs review/author metadata and protection behavior.
- Model output can be imperfect. The proxy validates structure and grounding, but not factual or citation correctness; review proposals before accepting.
- Live provider behavior depends on your account, key permissions, model availability, and rate limits. Repository tests use mocked OpenAI- and Anthropic-compatible upstream responses.

---

## Developer reference

### Project layout

```text
word-ai-assist/
├─ README.md
├─ LICENSE
├─ start-word.ps1                   # Launcher / preflight (-CheckOnly, -ServicesOnly)
├─ Start Word AI Assist.cmd         # Double-click wrapper
├─ add-in/                          # React + TypeScript + Office.js task pane
│  ├─ manifest.xml                  # Word Desktop sideload manifest
│  ├─ taskpane.html
│  ├─ package.json                  # Scripts: dev, build, test, typecheck, validate, sideload, stop, certs:install
│  ├─ src/                          # App, components, proxy client, Office helpers, tests
│  └─ public/assets/                # Add-in icons
├─ proxy/                           # Python FastAPI proxy
│  ├─ run.py                        # Launcher and --set-api-key CLI
│  ├─ requirements.txt
│  ├─ app/                          # config, context, grounding, intent, models, pipeline, prompts, protocol, provider
│  ├─ tests/                        # pytest suite
│  └─ .env.example                  # Generic API_* settings
└─ scripts/
   └─ word-fixture-harness.ps1      # Optional hidden-Word COM fixture helper
```

Generated locally and gitignored: `add-in/node_modules/`, `add-in/dist/`, `proxy/.venv/`, `proxy/.env`, `proxy/logs/`, `__pycache__/`, `.pytest_cache/`.

### How a request flows

```text
Word task pane (https://localhost:3000)
  ├─ Word.run extracts selection / neighbors / body paragraphs
  ├─ POST /v1/edit or /v1/chat (+ SSE stream)
  ▼
Local FastAPI proxy (https://localhost:8787)
  ├─ builds budgeted document context; detects edit intent
  ├─ calls OpenAI-compatible /chat/completions or Anthropic-compatible /messages
  ├─ extracts JSON after <<<EDIT_PROPOSALS>>>, validates with Pydantic, grounds excerpts
  ├─ runs one repair pass for malformed/ungrounded proposals
  └─ streams meta / delta / status / proposal / warning / done / error SSE events
  ▼
Task pane
  ├─ shows each suggestion as a card (Accept / Reject / Edit / Copy / Apply as Comment)
  └─ on Accept, re-verifies the live Word target and applies replace/insert/format/comment/track
```

### Provider presets

| Preset | Protocol | Base URL | Notes |
|---|---|---|---|
| OpenAI | `chat` | `https://api.openai.com/v1` | `Authorization: Bearer` |
| Anthropic | `messages` | `https://api.anthropic.com/v1` | `x-api-key`, `anthropic-version: 2023-06-01` |
| OpenRouter | `chat` | `https://openrouter.ai/api/v1` | OpenAI-compatible |
| Groq | `chat` | `https://api.groq.com/openai/v1` | OpenAI-compatible |
| DeepSeek | `chat` | `https://api.deepseek.com/v1` | OpenAI-compatible |
| Ollama (local) | `chat` | `http://localhost:11434/v1` | Key optional |
| LM Studio (local) | `chat` | `http://localhost:1234/v1` | Key optional; enter loaded model |
| Custom (OpenAI-compatible) | `chat` | user-entered | Any `/chat/completions` endpoint |
| Custom (Anthropic-compatible) | `messages` | user-entered | Any `/messages` endpoint |

### Structured proposal format

The model writes prose, then a delimiter line and one JSON object:

```text
Here is a tighter version.

<<<EDIT_PROPOSALS>>>
{"summary":"Tightened one sentence.","proposals":[{"target_scope":"selection","original_excerpt":"The system is very fast and it is also quick.","proposed_text":"The system is fast and responsive.","rationale":"Removes redundancy.","mode_hint":"track_changes"}]}
```

Proposal fields:

- `target_scope`: `selection`, `paragraph`, `document`, `insert_before`, `insert_after`, `insert_at_cursor`, `insert_at_end`.
- `original_excerpt`: verbatim target text (selection or complete paragraph); empty only for `insert_at_cursor`/`insert_at_end`.
- `proposed_text`: replacement text, new text for insertions, or equal to `original_excerpt` for formatting-only proposals.
- `rationale`: one-sentence explanation.
- `mode_hint`: `track_changes`, `comments`, or `diff_preview`.
- `formatting` (optional): object with one or more of `bold`, `italic`, `underline`, `strikethrough`, `style`, `alignment`, `font_name`, `font_size`, `font_color`.

`POST /v1/config/provider` saves settings; `/v1/config/models` lists models with form credentials without saving; `/v1/config/test` runs a lightweight connection test; `/health` reports configuration/status without returning the key.

### Manual setup (without the launcher)

```powershell
# 1. Add-in dependencies and trusted dev certificates
cd C:\path\to\word-ai-assist\add-in
npm install --include=dev
npm run certs:install

# 2. Proxy
cd C:\path\to\word-ai-assist\proxy
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py

# 3. Task pane dev server (new terminal)
cd C:\path\to\word-ai-assist\add-in
npm run dev

# 4. Sideload into Word (new terminal, proxy running)
cd C:\path\to\word-ai-assist\add-in
npm run sideload
```

To stop the sideload Vite process: `cd add-in; npm run stop`.

### Tests and builds

```powershell
# Proxy suite (expected: 161 tests)
cd C:\path\to\word-ai-assist\proxy
.\.venv\Scripts\python.exe -m pytest

# Add-in checks (expected: 116 tests, typecheck, production build, manifest validation)
cd C:\path\to\word-ai-assist\add-in
npm run typecheck
npm test
npm run build
npm run validate
```

Optional built-bundle secret scan after `npm run build`:

```powershell
$patterns = 'API_KEY=|API_BASE_URL|Bearer\s+[A-Za-z0-9_\-]{8,}|test-secret-key|provider-secret-key|sk-[A-Za-z0-9]{10,}'
$hits = Get-ChildItem .\dist -Recurse -File | Select-String -Pattern $patterns
if ($hits) { $hits | ForEach-Object { "$($_.Path):$($_.LineNumber): $($_.Matches.Value)" } } else { 'CLEAN' }
```

Coverage includes provider protocols/conformance (non-SSE JSON, buffered SSE, redirects, retries, credential redaction), proposal schema/grounding/repair, formatting schema/UI/persistence, diff safety cap, chunking/context budgeting, multi-cell table guard, component behavior, and session recovery.

### Manual Word checks worth doing after changes

- Connect a real provider, confirm header moves `Configured → Testing → Verified`.
- Generate a suggestion, test **Accept**, **Reject**, **Edit before Accept**, and **Accept all/Reject all**.
- Test **Track Changes** (revision appears; prior tracking mode restored), **Comment only** (original text unchanged; comment includes rewrite + rationale), and **Diff Preview** (direct edit).
- Test a blank-document draft, an **After target** insertion, and a caption-insertion anchored above a table.
- Test formatting-only (`Make this bold and centered`) and combined text+formatting; verify formatting badges, unchanged-text note, and applied result in Word.
- Test a multi-cell table selection (expect `TABLE_SELECTION`, nothing changed).
- Test stale target/ambiguous paragraph errors (nothing changed), a document with `R&D`, `p < 0.05`, and `x > y`, and a long/multiline anchor.

---

*This project is provided as-is under the MIT License. AI suggestions can be wrong; review every proposal before accepting it.*
