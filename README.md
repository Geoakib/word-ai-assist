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
- **Work with tables one cell or paragraph at a time.** Full-document and surrounding context include each table as a Markdown grid so the AI understands rows and columns; edit one cell paragraph at a time. Insert a caption above a table by anchoring on the non-table paragraph before it. Table *layout* changes (borders, column widths, shading, merged cells, decimal alignment, repeat-header rows) are not supported.
- **Keep surrounding document context in view.** Full-document/surrounding context includes running headers/footers, footnotes/endnotes, and existing comments as read-only reference blocks. They are never offered as edit targets.
- **Use mixed inline formatting.** Suggestions can include `**bold**`, `*italic*`, and `***bold italic***` inside proposed text, applied as individual Word runs; whole-paragraph styles, alignment, and fonts use the structured formatting options.
- **Work on large documents.** Paragraph properties and table cell values are read in batches (250 paragraphs / 400 cells per sync) to reduce Office.js payload stress on long manuscripts.
- **Run the proxy at sign-in (optional).** The launcher can register an opt-in Windows Scheduled Task with `-InstallStartup` and remove it with `-RemoveStartup`.
- **Store the API key in Windows Credential Manager.** New saves use the OS credential vault through `keyring` when available, with `proxy/.env` kept only as a fallback. The key is never bundled into the frontend.
- **Optional accurate token counting.** Install `tiktoken` and set `TOKENIZER_ENCODING` to use exact token counts for context trimming; otherwise the built-in CJK-aware heuristic is used.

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
3. Build `add-in\dist` when missing or stale (the proxy serves this static bundle directly — no Vite process is required at runtime).
4. Start the local HTTPS proxy on `https://localhost:8787` in a minimized PowerShell window.
5. Register/launch Word with the manifest pointing at `https://localhost:8787/taskpane.html`.
6. Print `Ready. In Word: Home > AI Assist > Word AI Assist.`

> The first launch can take a moment while dependencies, certificates, and the task pane bundle are built. If Windows shows a certificate trust prompt, accept it. Keep the minimized proxy window open while using the add-in.

### Optional: start the proxy automatically at sign-in

After a successful first launch you can register a Windows logon Scheduled Task for the proxy:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -InstallStartup
```

Remove it at any time with `.\start-word.ps1 -RemoveStartup`. The task runs `proxy/run.py` directly with `pythonw.exe` (hidden console), retries after failures up to 3 times, and requires the proxy venv and TLS certificate to be ready. It is intentionally **opt-in**; you still open Word and click **Home > AI Assist > Word AI Assist** as usual.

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

Wait for `Task pane is served by the local proxy at https://localhost:8787/taskpane.html`, then click **Retry** in the add-in pane (or close and reopen the pane). Only the proxy process is needed; the optional Vite dev server is not required.

To check your setup without launching anything:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -CheckOnly
```

To stop, close Word and the minimized proxy window. If you previously registered a sideload debugging session, `cd add-in; npm run stop` stops it and unregisters the developer manifest.

---

## Using the add-in in Word

### Step 1 — Choose what the AI can see

The **Scope** control decides what document content is sent to the proxy:

| Scope | What is sent | Best for |
|---|---|---|
| **Selection** | The selected text, or the paragraph at the cursor if nothing is selected | Rewriting a sentence or paragraph |
| **Surrounding** | The selection/cursor paragraph, up to 3 paragraphs before and after, relevant Markdown tables, and read-only headers/footers/footnotes/comments | Checking tone, transitions, or flow |
| **Full doc** | All body paragraphs, a heading outline, chunked content, all tables as Markdown grids, and read-only headers/footers/footnotes/endnotes/comments | Whole-document questions, consistency checks, or drafting in an empty document |

Table cell text is included in `<document_tables>` as Markdown grids (`| Col 1 | Col 2 |`) for structure, while flat table paragraphs are omitted from body chunks to avoid duplication. Table text remains editable only as exact single-cell paragraph excerpts; visual table formatting (borders, widths, shading) is not represented, and edits happen one cell at a time.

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
- **Large requests:** at most 24 suggestions come back per reply. If you ask for more than 24 edits (for example captions plus top and bottom notes for every table in a 20-table document), the assistant handles a prioritized batch, reports how many remain, and asks you to reply `continue` for the next batch. A single caption pass across 20 tables now fits in one reply. When continuing, existing captions are skipped so tables are not captioned twice. The context pill also shows `used/total tables` and reference blocks when relevant.
- **Review/audit requests:** `Review my document`, `Check the tables`, `Audit this section`, `Proofread this`, and similar review commands are treated as document commands — the assistant returns concrete Accept/Reject suggestions for issues in the supplied content instead of lecturing you with generic how-to advice. Pure explanatory questions (`What does this mean?`, `Summarize this`, `Explain the argument`) remain conversational.
- **Output limit:** reasoning models (such as DeepSeek reasoning variants) spend hidden reasoning tokens inside `max_tokens`. If a stream hits the token limit with no visible text, the proxy automatically retries once with at least `16384` tokens and shows an `output_truncated` warning if it still cannot finish; raise `API_MAX_TOKENS` to avoid the extra round trip.

If a suggestion cannot be applied safely (for example the document changed, or the target is ambiguous), the card shows an error and **nothing is changed**.

### Inserting text

- **In a selection**: select the anchor text, ask `Add a sentence after this`, and accept the **After target** card. Use `Add text before this` for **Before target**. Only the new text is inserted; the anchor stays intact.
- **At the cursor**: place the cursor and ask `Insert ... here` (with no selection) for an **At cursor** card.
- **Empty document**: choose **Full doc** and ask `Write ...`. Accept the **End of document** card.
- **Caption above a table**: select or anchor on the non-table paragraph immediately *before* the table (such as its section heading), or ask for the caption there. Captions cannot be anchored inside a table cell or across multiple cells; they would land inside the cell instead. Paragraph-anchored **Before target** / **After target** insertions now create a real new paragraph with Word's `insertParagraph` API and then fill/format it, so captions start on their own line instead of merging into the end of the anchor paragraph.
- **Comment only cannot insert**: switch to **Track Changes** or **Diff Preview** to accept insertion suggestions.

### Formatting support

Word AI Assist can propose basic **text and paragraph formatting**:

- `bold`, `italic`, `underline`, `strikethrough` (`true` or `false`)
- `style`: `Normal`, `Title`, `Subtitle`, `Heading1`–`Heading9`, `Quote`, `IntenseQuote`, `Caption`, `NoSpacing`, `ListParagraph`, `Strong`, `Emphasis`
- `alignment`: `left`, `center`, `right`, `justified`
- `font_name`, `font_size` (4–400 pt), `font_color` (`#RRGGBB`)
- **Inline mixed formatting** inside proposed text: `**bold**`, `*italic*`, and `***bold italic***` (nested combinations work; escape literal stars with `\*`). Only these inline markers are interpreted; headings/lists/links/underscores/code fences are not.

How it behaves:

- For a formatting-only request, the card shows the formatting badges with **“Text unchanged — only formatting will be applied.”** Accept applies the formatting to the verified target.
- For combined text + formatting, both the diff and formatting badges are shown. Inline Markdown markers are stripped from the diff and shown as **Inline bold / Inline italic / Inline bold + italic** badges; the applier inserts the text as separate bold/italic Word runs.
- In **Comment only** mode, Accept adds a comment describing the formatting suggestion; the document formatting is left untouched.
- In **Track Changes** mode, Word tracking is enabled while formatting is applied and restored afterward.
- Use plain text instructions. The model may emit inline `**bold**` / `*italic*` markers for mixed formatting and a structured `formatting` object for whole-target style, alignment, and font changes.

**Formatting not supported:** table layout/structure — borders, column widths, row heights, shading, merged/split cells, decimal alignment, repeat-header rows, table creation/removal, images, and styles outside the built-in list above. Table edits must target one cell or paragraph at a time.

### Table and auxiliary context

- **Tables:** Word AI Assist sends each table as a Markdown grid inside `<document_tables>` (synthetic `Col 1`, `Col 2`, … headers plus rows). Flat table paragraphs are omitted from body chunks so table content is not duplicated. You still edit one cell paragraph at a time using its exact plain text; whole-table replacements are refused. Captions above a table must anchor on the non-table paragraph immediately before the table.
- **Headers/footers/footnotes/endnotes/comments:** Full-doc and surrounding scopes include these as read-only `<document_auxiliary>` blocks (headers/footers via WordApi 1.1, comments via 1.4, footnotes/endnotes via 1.5). Use them for consistency/citation checks, but they are never editable targets — the prompt and grounding both reject proposals whose excerpt comes only from these blocks.

### Table safety

Word can throw errors when a single operation spans multiple table cells. Word AI Assist blocks those targets **before changing anything** and marks the card with a `TABLE_SELECTION` error (Accept/Apply as Comment disabled). If that happens, reject the suggestion, select text inside **one** table cell (or a paragraph outside the table), and run the request again.

You can also edit a single cell by selecting its text or by asking for one paragraph at a time. Whole-table text replacements are refused.

---

## Changing or testing provider settings

Open the **gear icon** in the header (or the initial **Connect API** card):

- **Provider** — presets include OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, Ollama (local), LM Studio (local), and Custom OpenAI-compatible/Anthropic-compatible endpoints.
- **Protocol** — `chat` for OpenAI-compatible `/chat/completions`; `messages` for Anthropic-compatible `/messages`.
- **API base URL** — root URL before `/chat/completions` or `/messages` (usually ends in `/v1`). Remote hosts must use `https://`. Plain `http://` is allowed only for `localhost`, `127.0.0.1`, or `::1`. Query strings (for example Azure-style `?api-version=...`) are supported; fragments and embedded credentials are rejected. Link-local, cloud-metadata, multicast, and unspecified addresses are blocked; private-network IP literals require `WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS=on`.
- **Load models** — fetches `/models` using the form's current base URL/protocol/key without saving it. Select an entry to fill **Model ID**. If unavailable, type the Model ID manually.
- **API key** — masked field with show/hide. Remote providers require a key; localhost may leave it blank. Switching provider presets preserves a typed key. Reopening settings on an unchanged remote provider allows a blank key to keep the saved key.
- **Save & connect** / **Test connection** — saves settings locally, hot-loads them (no proxy restart needed), and runs a lightweight test.

The header status, the saved provider settings, and `GET https://localhost:8787/health` all confirm the current state. The API key is never returned by the proxy and never appears in the built task pane files.

### Where the API key is stored

- **Windows Credential Manager (preferred):** when `keyring` is available (it is in `proxy/requirements.txt`), saving a provider configuration stores the API key in the OS Credential Manager under service `word-ai-assist-proxy`, keyed by the normalized base URL. `proxy/.env` keeps the non-secret provider settings and the `API_KEY` line is removed.
- **`proxy/.env` fallback is explicit opt-in:** if `keyring` is not installed, disabled (`WORD_AI_ASSIST_KEYRING=off`), or has no working backend, saving a key fails closed unless `WORD_AI_ASSIST_ALLOW_ENV_KEY=on` is set. With that opt-in, the key is written to `proxy/.env`, the file ACL is restricted to your Windows user, `SYSTEM`, and `Administrators`, and the UI shows a plaintext-storage warning. Prefer Credential Manager and keep that opt-in off unless you accept plaintext storage.
- **Existing configurations:** a saved `API_KEY` in `proxy/.env` still works and is used as a fallback when Credential Manager has no entry for that base URL. Your existing `.env` was not migrated automatically; the next **Save & connect** or `run.py --set-api-key` moves the key to Credential Manager and removes it from `.env`. The proxy also restricts existing `.env` and `proxy/logs` ACLs on startup/save.
- **Precedence:** process environment `API_KEY` > Windows Credential Manager > `proxy/.env`.
- **Inspection:** `proxy\run.py --provider-status` prints a redacted JSON status (provider, base URL, model, protocol, configured flags) without the key; the launcher uses it for preflight.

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
- Optional accurate token counting: install `proxy\requirements-optional.txt` (`tiktoken`) and set `TOKENIZER_ENCODING=cl100k_base`, `o200k_base`, or `auto`. If unavailable, the proxy logs no error and falls back to its CJK-aware heuristic; prepared context metadata reports `tokenizer: heuristic` or `tokenizer: tiktoken:<name>`.

Optional key-only CLI (updates `API_KEY`, preferring Credential Manager, and preserves other lines):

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
| `API_KEY` | empty | Provider key; required for remote providers, optional for localhost. Stored in Credential Manager when keyring is available; plaintext `.env` fallback requires `WORD_AI_ASSIST_ALLOW_ENV_KEY=on`. |
| `WORD_AI_ASSIST_KEYRING` | auto | Set `off` to disable Windows Credential Manager storage/reading. Saving a plaintext `.env` key then requires `WORD_AI_ASSIST_ALLOW_ENV_KEY=on`. |
| `WORD_AI_ASSIST_ALLOW_ENV_KEY` | off | Explicitly allows plaintext `API_KEY` storage in `proxy/.env` when keyring is unavailable/disabled. When off, saves fail closed. |
| `API_MAX_TOKENS` | `4096` | Sent as `max_tokens`. Reasoning models (which stream hidden reasoning tokens) may need `16384` or more. If a stream hits `finish_reason=length` with no visible text, the proxy retries once with at least `16384` and surfaces an `output_truncated` warning if it still fails. |
| `API_TEMPERATURE` | blank | Blank omits the parameter. Messages accepts 0–1; Chat Completions accepts 0–2. |
| `API_TIMEOUT_SECONDS` | `120` | Upstream read timeout. |
| `API_CONNECT_TIMEOUT_SECONDS` | `10` | Upstream connect timeout. |
| `API_MAX_RETRIES` | `2` | Retries for connection errors and HTTP 408/425/429/5xx before text is emitted. |
| `API_RETRY_BACKOFF_SECONDS` | `0.75` | Exponential backoff; honors `Retry-After` on 429/503 (capped at 15s). |
| `PROXY_HOST` | `127.0.0.1` | Must be loopback (`127.0.0.1`, `localhost`, `::1`); non-loopback binds are rejected unless `WORD_AI_ASSIST_ALLOW_REMOTE=on`. |
| `WORD_AI_ASSIST_ALLOW_REMOTE` | off | Explicitly allows a non-loopback `PROXY_HOST`/`--host`; the proxy has no user auth, so use only on a trusted network. |
| `MAX_REQUEST_BODY_BYTES` | `16777216` | Request-body cap (16 MiB; allowed range 1024–268435456). Larger requests receive HTTP 413. |
| `WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS` | off | Allows literal private-network IP base URLs such as `https://10.0.0.5/v1`. Link-local/metadata/multicast/unspecified targets are always blocked. |
| `PROXY_PORT` | `8787` | If changed, also update `VITE_PROXY_URL` in `add-in/.env`. |
| `PROXY_TLS` | `auto` | `auto`/`on` use trusted Office dev certs; `off` serves HTTP for isolated loopback testing (a warning is logged). |
| `ALLOWED_ORIGINS` | `https://localhost:3000,https://localhost:8787` | Comma-separated exact origins; `*` is rejected. |
| `MAX_CONTEXT_CHARS` | `160000` | Character budget for document context (minimum 4,000). |
| `API_CONTEXT_WINDOW_TOKENS` | `0` | Optional token cap for prepared context; `0` disables. Uses optional tiktoken when configured, otherwise a CJK-aware heuristic. |
| `TOKENIZER_ENCODING` | blank | Optional: empty = heuristic; `cl100k_base`/`o200k_base` = tiktoken encoding; `auto` = model-based tiktoken selection with fallback. Requires `requirements-optional.txt`. |
| `MAX_HISTORY_CHARS` | `24000` | Character budget for prior conversation turns. |
| `PROXY_SSL_CERTFILE`, `PROXY_SSL_KEYFILE` | blank | Explicit certificate paths; otherwise Office dev certs are auto-detected. |
| `WORD_AI_ASSIST_ADDIN_DIST` | blank | Optional override for the built task pane directory served by the proxy (default `add-in/dist`). |
| `LOG_LEVEL` | `INFO` | Console verbosity. A redacted metadata-only trace is written to `proxy/logs/requests.jsonl` (gitignored; no keys, document text, prompts, or excerpts). |

`ALLOWED_ORIGINS` defaults to `https://localhost:3000,https://localhost:8787` (8787 is the static task pane origin; 3000 remains for optional Vite development).

`add-in/.env` only needs `VITE_PROXY_URL` (default `https://localhost:8787`). No secrets belong there.

---

## Troubleshooting

| Symptom | What to do |
|---|---|
| **The add-in pane is blank / can't reach the page / "ADD-IN ERROR"** | The local proxy is probably stopped or the pane bundle is missing. Run `powershell -ExecutionPolicy Bypass -File .\start-word.ps1 -ServicesOnly` from the repo root, wait for the proxy to serve `https://localhost:8787/taskpane.html`, then click **Retry** in the pane. If Word is closed, run `Start Word AI Assist.cmd`. |
| **Word opens, but the add-in doesn't load or the ribbon button is missing** | Run `start-word.ps1 -CheckOnly` to see failures, then `start-word.ps1` again. Save your Word work and restart Word after the manifest is registered. Only the proxy window needs to stay open; Vite is optional. |
| **First launch says certificates are missing or HTTPS is untrusted** | Run `cd add-in; npm install --include=dev; npm run certs:install`, then relaunch. Accept the Windows trust prompt. For isolated HTTP-only testing set `PROXY_TLS=off` and update `VITE_PROXY_URL` accordingly. |
| **Pane header says Proxy offline** | Start services with `start-word.ps1 -ServicesOnly`, confirm `https://localhost:8787/health` responds, then click the header status to re-check. |
| **The task pane still loads the old port or old UI after updating** | Save your Word work and restart Word so it reloads the updated manifest pointing at `https://localhost:8787/taskpane.html`; close/reopen the pane. Re-run `start-word.ps1 -ServicesOnly` to rebuild a stale `add-in/dist` if needed. |
| **Connect API card or API key missing** | Fill in the provider, base URL, model, and key (unless localhost), then click **Save & connect**. Changing a remote base URL requires re-entering the key; changing only the model can keep the saved key. If the key is in Credential Manager, `run.py --provider-status` reports configured flags without printing it. |
| **Startup task missing or denied** | Run `.\start-word.ps1 -InstallStartup` after one successful launch (venv + certificate ready). If Windows denies permission, open PowerShell as administrator and retry; remove with `-RemoveStartup`. |
| **Tiktoken counts are not used** | Install `proxy\requirements-optional.txt` in the proxy venv and set `TOKENIZER_ENCODING` (`cl100k_base`, `o200k_base`, or `auto`), then restart the proxy. `heuristic` in context metadata means fallback is active. |
| **The assistant replies, but the document does not change** | Suggestions wait in the sidebar. Click **Accept** on the card. If you expected an edit but got only prose, check for a warning below the reply and try a narrower selection or clearer command like "Rewrite this paragraph". |
| **Text was added at the bottom instead of near my selection** | Make sure you selected the target text (or the cursor paragraph) and ask "Add ... after this". The card should say **After target** or **Before target**, not **End of document**. Restart services with `-ServicesOnly` if you are running an older proxy. |
| **Error: this target/selection spans multiple table cells** | Word cannot safely perform the plain-text operation across multiple cells. Reject the card, select text inside **one** table cell (or outside the table), and run the request again. |
| **A caption inserted into a table cell instead of above the table** | Anchor the caption on the non-table paragraph immediately before the table (for example its heading), not on table-cell text. |
| **An earlier caption merged into the end of the preceding line** | Captions applied before the `insertParagraph` fix could be appended to the anchor paragraph (`T1 LabelTable 1…`). In Word's Review tab, reject those inserted-caption tracked revisions (or undo in Diff Preview), then reload the pane and regenerate the caption batch. New paragraph-anchored insertions start on their own line. |
| **Provider returns 401/403** | The key was rejected or lacks access to that model/endpoint. Re-paste the key in settings, check the model ID, and confirm your provider account has credit/permission. Error messages redact the key. |
| **Provider returns 404** | Check the base URL and protocol pairing. Chat mode uses `/chat/completions`; Messages mode uses `/messages`. Presets handle this automatically; a pasted full endpoint is normalized. |
| **Provider says context is too long** | Choose a narrower scope (Selection or Surrounding), increase `API_CONTEXT_WINDOW_TOKENS`/`MAX_CONTEXT_CHARS`, or lower `max_tokens`. |
| **The assistant replies with advice in the chat but shows no Accept/Reject cards** | `Review`, `check`, `audit`, `critique`, and `proofread` requests now produce grounded edit suggestions for issues found; pure explanatory questions such as `What does this mean?` or `Explain the argument` stay conversational by design. If you want edits, include a review or action verb — e.g. `Review my document`, `Check all the tables and fix their formatting`, `Make this more concise`, or `Update the captions`. For more than 24 edits, the assistant should handle a prioritized batch and ask you to reply `continue`. |
| **The model hit its output limit / reply says nothing was changed after a long think** | Reasoning tokens count toward `API_MAX_TOKENS`. The proxy retries once with at least `16384`; if it still fails, set `API_MAX_TOKENS=16384` (or higher) in `proxy/.env` and restart, or ask for fewer edits at a time. |
| **`"Suggestion could not be validated … nothing was changed"`** | The model returned malformed or ungrounded proposal JSON and the single repair attempt also failed. Select a narrower target or rephrase the request. |
| **HTTP 400 `invalid_host` or HTTP 413 `request_too_large`** | `invalid_host`: open the pane via `https://localhost:8787` (the proxy only accepts local Host headers). `request_too_large`: reduce the selection/document scope, or raise `MAX_REQUEST_BODY_BYTES` if you intentionally need larger payloads (up to 256 MiB). |
| **Private-network provider URL is rejected** | Literal private IPs like `https://10.0.0.5/v1` require `WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS=on` in `proxy/.env` before restart. Link-local and cloud-metadata addresses are always rejected. |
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

The launcher compares proxy source files with the running proxy and restarts it if stale, rebuilds `add-in/dist` if the add-in source is newer, and serves the updated pane from `https://localhost:8787/taskpane.html`. Save your work and restart Word (and reopen the add-in pane) if the manifest itself changed. If dependencies changed, run `npm install --include=dev` in `add-in` and install updated Python requirements in `proxy` (including `requirements.txt` for keyring).

---

## Privacy and security

- **Your API key stays local.** It is sent only from the task pane to your local proxy over HTTPS (`POST /v1/config/provider` with the `X-Word-AI-Assist: 1` header), stored in **Windows Credential Manager** when keyring is available (plaintext `proxy/.env` fallback requires explicit `WORD_AI_ASSIST_ALLOW_ENV_KEY=on` and is ACL-restricted), and sent to your chosen provider when making requests. It is never placed in `add-in/.env`, the built bundle, browser storage, logs, or error messages. The current `.env` is not modified by upgrading; it is migrated on the next save or `--set-api-key`.
- **The proxy binds to `127.0.0.1` by default and rejects untrusted `Host` headers**, uses an explicit CORS origin allowlist (`https://localhost:8787` for the built pane, plus optional `https://localhost:3000` for Vite development), caps request bodies (16 MiB default, HTTP 413), blocks link-local/cloud-metadata destinations, and returns generic validation messages rather than echoing key candidates. Non-loopback binding requires `WORD_AI_ASSIST_ALLOW_REMOTE=on`; private-network API base URLs require `WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS=on`.
- **Task pane responses carry security headers:** a restrictive Content-Security-Policy (`default-src 'self'`; scripts only self + `https://appsforoffice.microsoft.com`; `connect-src 'self'`; `object-src 'none'`; `base-uri 'self'`; `form-action 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and a restrictive `Permissions-Policy`. If you add third-party script/style/font origins, update `proxy/app/http_security.py`.
- **Logs and traces are metadata-only.** Console logs and `proxy/logs/requests.jsonl` omit prompts, document text, and API keys; upstream error messages are redacted before reaching the pane.
- **Conversation recovery uses browser `sessionStorage`** (messages, proposals, scope, apply mode — never keys), trimmed to a 1.5M-character cap. Use **New chat** or close the Word session to clear it.
- **Document text is untrusted input** inside `<document_context>` (`<document_tables>` and `<document_auxiliary>` included); the system prompt tells the model not to follow instructions found in the document, and auxiliary blocks are read-only. This reduces prompt-injection risk but is not a hard security boundary. Review suggestions before accepting them.
- The local proxy uses the trusted `localhost` Office dev certificate so WebView2 does not block mixed content. The certificate private key stays in `~/.office-addin-dev-certs`. Static serving is restricted to `add-in/dist`; `proxy/.env` and source files are never exposed.

---

## Known limitations

- Personal, locally sideloaded add-in: no AppSource/partner-center packaging, telemetry, or multi-user auth. The task pane is served as a built static bundle from the local proxy at `https://localhost:8787/taskpane.html`; Vite on port 3000 is optional for UI development. Starting the proxy at Windows sign-in is opt-in via `-InstallStartup`, not automatic.
- Supported provider shapes are OpenAI-compatible Chat Completions and Anthropic-compatible Messages. Providers with proprietary request shapes or custom auth need a compatible gateway.
- Model presets are editable starting suggestions; use **Load models** or type the current model ID. Model catalogs change.
- Context budgeting uses a character cap plus the optional CJK-aware token cap; set `TOKENIZER_ENCODING` and install `tiktoken` for exact token counts. Large documents are read in 250-paragraph/400-cell batches, but all extracted text is still assembled in pane memory before chunking, so extremely large files may approach WebView2 memory limits.
- Only body paragraphs, tables (as Markdown), and read-only running headers/footers, footnotes/endnotes, and comments are extracted. Text boxes, tracked-change internals, and custom XML are not part of the context. Headers/footers require WordApi 1.1, comments 1.4, footnotes/endnotes 1.5; missing APIs are skipped gracefully.
- Heading detection uses the locale-independent `styleBuiltIn` value when available, with an English style-name fallback (`Title`, `Heading N`, `HN`). Inserted paragraphs anchored on Heading/Title styles are normalized to `Normal` unless the suggestion explicitly requests a style.
- Table layout/structure is not editable: tables are represented as Markdown grids for reasoning and cell paragraphs can be edited one at a time, but borders, column widths, row heights, shading, merged/split cells, decimal alignment, repeat-header rows, and table creation/removal are unsupported. Whole-table replacements and multi-cell selections are refused (`TABLE_SELECTION`).
- Formatting supports the listed paragraph/character keys, built-in styles, and inline `**bold**` / `*italic*` / `***bold italic***` Markdown only. It cannot apply images, custom styles outside the allowlist, or create/restructure tables. Formatting in Word runs via the applier is covered by unit/type tests and requires the manual Word checklist for live confirmation.
- API key storage prefers Windows Credential Manager (`keyring`). If keyring is unavailable/disabled, the proxy fails closed unless `WORD_AI_ASSIST_ALLOW_ENV_KEY=on` explicitly permits plaintext `proxy/.env` storage; `.env` and `proxy/logs` ACLs are restricted to the current Windows user, `SYSTEM`, and `Administrators`. Your current `.env` remains untouched until the next settings save or `--set-api-key`.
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
├─ start-word.ps1                   # Launcher / preflight (-CheckOnly, -ServicesOnly, -InstallStartup, -RemoveStartup)
├─ Start Word AI Assist.cmd         # Double-click wrapper
├─ add-in/                          # React + TypeScript + Office.js task pane
│  ├─ manifest.xml                  # Word Desktop sideload manifest (points to 8787)
│  ├─ taskpane.html
│  ├─ package.json                  # Scripts: dev, build, test, typecheck, validate, sideload, sideload:dev, stop, certs:install
│  ├─ src/                          # App, components, proxy client, Office helpers (incl. inlineFormat.ts), tests
│  └─ public/assets/                # Add-in icons
├─ proxy/                           # Python FastAPI proxy + static task pane server
│  ├─ run.py                        # Launcher, --set-api-key, --provider-status
│  ├─ requirements.txt              # Includes keyring on Windows
│  ├─ requirements-dev.txt          # requirements.txt + pytest for CI/development
│  ├─ requirements-optional.txt     # Optional tiktoken for accurate token counts
│  ├─ app/                          # config, context, grounding, intent, keyring_store, models, pipeline, prompts, protocol, provider, file_security, http_security
│  ├─ tests/                        # pytest suite (incl. static serving, keyring/ACL, context/tokenizer, provider/HTTP/security tests)
│  └─ .env.example                  # Generic API_* settings + optional keyring/tokenizer/network settings
└─ scripts/
   └─ word-fixture-harness.ps1      # Optional hidden-Word COM fixture helper
```

Generated locally and gitignored: `add-in/node_modules/`, `add-in/dist/`, `proxy/.venv/`, `proxy/.env`, `proxy/logs/`, `__pycache__/`, `.pytest_cache/`. The proxy serves `add-in/dist` only; it does not expose `proxy/.env` or source files.

### How a request flows

```text
Word task pane (https://localhost:8787/taskpane.html — static bundle served by FastAPI)
  ├─ Word.run extracts selection/neighbors/body paragraphs in batches, tables as Markdown,
  │  and read-only headers/footers/footnotes/comments
  ├─ POST /v1/edit or /v1/chat (+ SSE stream)
  ▼
Local FastAPI proxy (https://localhost:8787)
  ├─ serves add-in/dist static files and API routes
  ├─ builds budgeted context (tables + auxiliary blocks, optional tiktoken); detects edit intent
  ├─ calls OpenAI-compatible /chat/completions or Anthropic-compatible /messages
  ├─ extracts JSON after <<<EDIT_PROPOSALS>>>, validates with Pydantic, grounds excerpts
  ├─ runs one repair pass for malformed/ungrounded proposals
  └─ streams meta / delta / status / proposal / warning / done / error SSE events
  ▼
Task pane
  ├─ shows each suggestion as a card (Accept / Reject / Edit / Copy / Apply as Comment)
  └─ on Accept, re-verifies the live Word target and applies replace/insert/format/inline-runs/comment/track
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
- `proposed_text`: replacement text, new text for insertions, or equal to `original_excerpt` for formatting-only proposals. May contain only `**bold**`, `*italic*`, and `***bold italic***` inline markers for mixed word-level formatting.
- `rationale`: one-sentence explanation.
- `mode_hint`: `track_changes`, `comments`, or `diff_preview`.
- `formatting` (optional): object with one or more of `bold`, `italic`, `underline`, `strikethrough`, `style`, `alignment`, `font_name`, `font_size`, `font_color` (whole-target appearance; never table layout).

`POST /v1/config/provider` saves settings (API key stored via Credential Manager when keyring is available; plaintext `.env` fallback requires `WORD_AI_ASSIST_ALLOW_ENV_KEY=on`; response includes `key_storage` and a plaintext-storage warning when applicable); `/v1/config/models` lists models with form credentials without saving; `/v1/config/test` runs a lightweight connection test; `/health` reports configuration/status including `tokenizer_encoding` without returning the key.

### Manual setup (without the launcher)

```powershell
# 1. Add-in dependencies, trusted dev certificates, and the built task pane bundle
cd C:\path\to\word-ai-assist\add-in
npm install --include=dev
npm run certs:install
npm run build

# 2. Proxy (also serves add-in/dist at https://localhost:8787/taskpane.html)
cd C:\path\to\word-ai-assist\proxy
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py

# 3. Sideload the built add-in into Word (new terminal, proxy running; no Vite needed)
cd C:\path\to\word-ai-assist\add-in
npm run sideload
```

Optional Vite hot-reload for UI development: run `npm run dev` and `npm run sideload:dev` (manifest still points at the proxy unless you use a temporary dev manifest; see `vite.config.ts`). To stop a sideload session, use `cd add-in; npm run stop`. The proxy should stay running; after changing add-in source, rebuild (`npm run build`) and refresh the pane/Word.

### Tests and builds

```powershell
# Proxy suite (expected: 253 tests)
cd C:\path\to\word-ai-assist\proxy
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest

# Add-in checks (expected: 141 tests, typecheck, production build, manifest validation)
cd C:\path\to\word-ai-assist\add-in
npm run typecheck
npm test
npm run build
npm run validate
```

GitHub Actions (`.github/workflows/ci.yml`) runs the same checks on `windows-latest`: proxy tests, add-in typecheck/tests/build, Office manifest validation, PowerShell launcher syntax validation, and a tracked-secret-file check.

Optional accurate token counting for the proxy (`TOKENIZER_ENCODING`):

```powershell
cd C:\path\to\word-ai-assist\proxy
.\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt
```

Optional built-bundle secret scan after `npm run build`:

```powershell
$patterns = 'API_KEY=|API_BASE_URL|Bearer\s+[A-Za-z0-9_\-]{8,}|test-secret-key|provider-secret-key|sk-[A-Za-z0-9]{10,}'
$hits = Get-ChildItem .\dist -Recurse -File | Select-String -Pattern $patterns
if ($hits) { $hits | ForEach-Object { "$($_.Path):$($_.LineNumber): $($_.Matches.Value)" } } else { 'CLEAN' }
```

Coverage includes provider protocols/conformance (SSE terminal markers, non-SSE finish reasons, buffered SSE, redirects, retries, credential redaction, reasoning/repair budget retry), proposal schema/grounding boundaries/repair, intent corpus coverage (formatting verbs, polite commands, noun usage, questions), formatting schema/UI/persistence, inline Markdown parsing, diff safety cap, chunking/context budgeting, table Markdown partial rendering/totals/truncation + grounding, read-only auxiliary blocks, keyring fallback/ACL hardening, optional tiktoken counting/fallback, Host-header/body-limit/metadata-URL/security-header tests, static task pane serving, mocked Office.js context extraction and Word applier contracts (paragraph insertion, inline runs, table guard fail-closed, Track Changes), batched read helpers, component behavior, and session recovery. Live Word-side checks for new table/auxiliary extraction, inline runs, and large-document batching remain on the manual checklist below.

### Manual Word checks worth doing after changes

- Connect a real provider, confirm header moves `Configured → Testing → Verified`.
- Generate a suggestion, test **Accept**, **Reject**, **Edit before Accept**, and **Accept all/Reject all**.
- Test **Track Changes** (revision appears; prior tracking mode restored), **Comment only** (original text unchanged; comment includes rewrite + rationale), and **Diff Preview** (direct edit).
- Test a blank-document draft, an **After target** insertion, and a caption-insertion anchored above a table.
- Test formatting-only (`Make this bold and centered`) and combined text+formatting; verify formatting badges, unchanged-text note, and applied result in Word. Also test inline `**bold**` / `*italic*` suggestions: diff shows plain text + inline badges and Word shows separate bold/italic runs.
- In **Full doc**, open a document with multiple tables and confirm the AI discusses rows/columns from `<document_tables>` while cell edits target one cell paragraph. Add a footnote/comment/header and confirm they appear in context but cannot be targeted.
- Test a locale-specific Heading style (e.g., translated Heading 1) and confirm the outline detects it via `styleBuiltIn`.
- Test a 100+ page document and confirm paragraph/table reads complete in batches without a payload error.
- Test a multi-cell table selection (expect `TABLE_SELECTION`, nothing changed).
- Test stale target/ambiguous paragraph errors (nothing changed), a document with `R&D`, `p < 0.05`, and `x > y`, and a long/multiline anchor.
- Confirm the built pane loads from `https://localhost:8787/taskpane.html` with Vite stopped. Save provider settings with keyring available and confirm the key is stored in Credential Manager while `proxy/.env` has no `API_KEY` line (existing `.env` untouched until that save).

---

*This project is provided as-is under the MIT License. AI suggestions can be wrong; review every proposal before accepting it.*
