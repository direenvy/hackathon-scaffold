# Triage pilot — hackathon scaffold

An end-to-end slice with **no domain in it**: interface, API, data, one AI step,
a human approval gate, and an audit trail. Built before the problem is revealed
so the build time goes on the problem instead of on project setup.

The shape it implements:

```
something arrives  →  model classifies + drafts  →  human approves  →  logged output
      NEW                      DRAFTED                 APPROVED / REJECTED
```

Rename `item` to whatever the real subject turns out to be. Nothing else needs
to move.

---

## Run it

```powershell
.\run.ps1
```

First run creates the venv and installs dependencies; after that it just starts.
Open **http://localhost:8000**.

Teammates on macOS or Linux use `./run.sh` and `./run.sh --test` instead.

Tests:

```powershell
.\run.ps1 -Test
```

Expect `44 passed`. **The tests need no API key and no network.**

---

## Three backends, one function

`classify_and_draft` is the only LLM entry point. Which backend it uses is an
environment variable, so whichever key you end up with on the day costs you no
code changes:

| `LLM_PROVIDER` | Needs | Default model |
|---|---|---|
| `stub` | nothing | — |
| `gemini` | `GEMINI_API_KEY` | `gemini-4-hydrogen` |
| `claude` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` |

`auto` is the default: Gemini if its key is present, then Claude, then the
stub. Set `LLM_PROVIDER` explicitly to force one, and `LLM_MODEL` to override
the model. A typo in `LLM_PROVIDER` raises rather than silently falling back —
demoing the stub while believing you are live is the failure worth preventing.

### Model fallback

The newest model is the one under load. The very first live call against
`gemini-4-hydrogen` came back `503 — currently experiencing high demand`, and
worked on a retry. So the Gemini path tries, in order:

    gemini-4-hydrogen → gemini-3.5-flash-lite → gemini-3.8-flash

Fastest first, because falling back should make a demo quicker, never slower.
Timed against a real key on the same item: flash-lite 4s, hydrogen 8–13s,
flash 48s — and all three returned `URGENT` at 0.95, so the slow one was
buying nothing. Override the list with `LLM_FALLBACK_MODELS` (comma-separated).

It falls back **only** on transient failures — 503, 429, timeouts. A bad model
name or a bad key raises immediately, because falling back there would hide a
typo and run on a model you did not choose. And if every model is overloaded
it raises rather than returning a stub: mid-demo, fake output presented as real
is worse than a visible error.

### Timeouts

Every model call is capped at `LLM_TIMEOUT_SECONDS` (default 15). This is not
theoretical: a triage click once sat on *Thinking…* for half an hour. The
server was healthy and the item was still `NEW` — the call had simply never
come back. Nothing capped it, and the fallback chain never fired, because a
hang is not an error.

With the cap, a hang becomes an ordinary transient failure and the chain
handles it. Worst case is the timeout times the length of the chain, 45s by
default. The page sets its own `fetch` timeout at 60s as a backstop, so it can
never sit on *Thinking…* indefinitely — whatever happens, you get an error you
can talk through rather than silence.

### It works with no key at all

**Stub mode** is the default: a deterministic fake triage instead of a model
call. Every screen, endpoint and test still works, with no network. The header
shows which mode and model you are on.

This is deliberate. On the day you may not have a key for the first hour, and
conference wifi fails. A demo that cannot run without the network is not a
demo.

### Which key to get

- **Gemini has a free tier**; Anthropic does not (no free credits, $5 minimum
  purchase). So Gemini is the zero-cost option.
- **But Google's docs say free-tier content is used to improve their
  products** — only the paid tier is excluded. Fine for synthetic hackathon
  data. Do not put anything real or personal through it.
- Ask the organisers first. An event built around AI coding tools usually
  supplies keys, and then this question answers itself.

Copy `.env.example` to `.env` and fill in whichever you have.

---

## What's where

| Path | What it is |
|---|---|
| `app/main.py` | The five endpoints. Start here. |
| `app/llm.py` | The one AI step: provider selection, both backends, and the parsing of what they return |
| `app/db.py` | SQLite connection handling |
| `app/schema.sql` | Two tables: `item` and `item_event` |
| `static/index.html` | The whole interface — one file, no build step |
| `tests/test_api.py` | The lifecycle, through HTTP |
| `tests/test_llm.py` | What happens when the model misbehaves |
| `tests/test_provider.py` | Which backend gets picked, and the Gemini call shape |
| `PLAYBOOK.md` | **The build-day plan. Read this on the morning.** |

## The API

| Method | Path | Does |
|---|---|---|
| `POST` | `/api/items` | Something arrives |
| `POST` | `/api/items/{id}/triage` | Classify and draft |
| `POST` | `/api/items/{id}/decide` | A human approves or rejects |
| `GET` | `/api/items` | The queue, with counts |
| `GET` | `/api/items/{id}` | One item plus its event history |
| `GET` | `/api/health` | Whether the LLM is live or stubbed |

---

## Three decisions already made, so you can defend them in the pitch

**It is a workflow, not an agent.** A fixed pipeline with one LLM step in the
middle. The model does not choose what to do next; the code does. For a pilot
with a human approval gate that is the right trade — deterministic, auditable,
cheap, and you can say exactly what it will and will not do. Reach for an agent
when the next action genuinely cannot be known in advance.

**Nothing reaches a customer without a human.** The model drafts; a person
approves, and can edit the draft first. The edit is stored *alongside* the
original, which is what makes the pilot measurable: compare the two and you
know how often the model was right.

**The model's output is parsed, never trusted.** `parse_response` handles code
fences, surrounding prose, missing keys, out-of-range numbers, a `None`, and a
category the model invented. If it cannot parse at all, the raw text becomes
the draft for a human to read — degrade, don't crash. One parser serves both
providers, so there is no second code path to get wrong, and it carries the
heaviest test coverage in the repo because it is where the real bugs are.

Neither provider uses its structured-output mode. Both offer one; both would
mean a provider-specific schema and a code path the parser's tests don't
cover. Asking for JSON in the prompt and parsing defensively is less code and
better tested. Worth revisiting with spare time on the day, not before.

---

## A bug worth knowing about

`with sqlite3.connect(...)` commits the transaction but does **not** close the
connection. On Windows the open handle holds a lock on the file, so anything
that tries to delete it gets a `PermissionError`. That is how it surfaced: the
tests could not clear their own database between runs. `db.session()` is the
fix — commit, roll back on error, close either way.

Found by running the tests, not by reading the code.

---

## Notes

- The venv's own pip cannot reach PyPI behind a TLS-inspecting proxy. Installs
  go through the system pip with `--python`, which uses the Windows certificate
  store. `run.ps1` already does this. On a normal network the plain
  `pip install -r requirements.txt` works too.
- `data.db` is gitignored. Delete it to start clean.
