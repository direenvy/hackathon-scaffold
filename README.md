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

Expect `24 passed`. **The tests need no API key and no network.**

---

## It works without an API key

With `ANTHROPIC_API_KEY` unset the app runs in **stub mode**: a deterministic
fake triage instead of a model call. Every screen, endpoint and test still
works. The header shows which mode you are in.

This is deliberate. On the day you may not have a key for the first hour, and
conference wifi fails. A demo that cannot run without the network is not a
demo.

To go live, copy `.env.example` to `.env` and fill in the key:

```
ANTHROPIC_API_KEY=sk-ant-...
```

---

## What's where

| Path | What it is |
|---|---|
| `app/main.py` | The five endpoints. Start here. |
| `app/llm.py` | The one AI step, plus the parsing of what it returns |
| `app/db.py` | SQLite connection handling |
| `app/schema.sql` | Two tables: `item` and `item_event` |
| `static/index.html` | The whole interface — one file, no build step |
| `tests/test_api.py` | The lifecycle, through HTTP |
| `tests/test_llm.py` | What happens when the model misbehaves |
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
fences, surrounding prose, missing keys, out-of-range numbers and a category
the model invented. If it cannot parse at all, the raw text becomes the draft
for a human to read — degrade, don't crash. There are eleven tests for this,
because it is where the real bugs are.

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
