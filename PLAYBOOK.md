# Build day

**8:40 problems revealed · 9:00–12:00 build · 12:00 repo locked · 1:30–3:30 pitches (5 + 3)**

Teams are formed on the day, so nothing below assumes you know who you're with.

---

## Before you sleep

- [ ] `.\run.ps1` works, `.\run.ps1 -Test` shows 44 passed
- [ ] **Asked the organisers whether they supply API keys.** If yes, nothing
      below matters. If no, pick one:
  - [ ] Gemini — free tier, `GEMINI_API_KEY`. Note Google uses free-tier
        content to improve their products, so synthetic data only.
  - [ ] Anthropic — no free tier, $5 minimum, `ANTHROPIC_API_KEY`.
- [ ] `.env` has that key, and the header says the provider and model, not
      **stub** — the one thing the tests cannot prove for you
- [ ] Laptop charged, charger packed
- [ ] GitHub credentials cached — `git push` to a scratch repo without being asked for a password
- [ ] This repo pushed somewhere you can `git clone` in two minutes
- [ ] Your AI coding tool signed in and working

---

## 8:40–9:00 · Before you write anything

Twenty minutes of talking saves an hour of building. The poster's own first two
milestones are *define the user and "done"*, and *choose workflow or agent*.

Say these out loud to the team and write the answers where everyone can see:

1. **Who is the user?** One named role, not "the business". The person whose day
   gets better.
2. **What is "done" by 12:00?** One sentence. If it has an "and" in it, cut
   something.
3. **Workflow or agent?** Say *workflow* unless the next action genuinely can't
   be known in advance. Then say why in one sentence, because they'll ask.
4. **What are we NOT doing?** Name three things. This is the item people skip
   and it's the one that saves you.

Then offer the scaffold: *"I've got a skeleton — interface, API, database and
one AI step already wired together, tests passing. We can clone it and be
changing real code in ten minutes."*

Offer it, don't impose it. If someone would rather start fresh, let them argue
it for two minutes and go with the room. Being easy to work with is one of the
four things you're scored on.

---

## 9:00–9:30 · Make it theirs

- `git clone`, `.\run.ps1`, everyone sees it working on their own machine first
- Rename `item` to the real subject
- Change `CATEGORIES` in `app/llm.py` to the real categories
- Rewrite `SYSTEM_PROMPT` for the real task
- Change the three `SAMPLES` in `static/index.html` to realistic examples

That's the whole adaptation. Everything else is addition.

## 9:30–11:00 · Build the thing that is actually different

Whatever the problem needs that the scaffold doesn't have. One feature at a
time, each one working before the next starts.

Keep a running list of what you cut. You'll want it in the pitch.

## 11:00–11:30 · Freeze and harden

Stop adding. Click through the whole flow as a stranger would. Fix what breaks.

Add **one** test for the thing you built today. Milestone 04 is "test what the
AI wrote" and a repository review is one of the four scores — one honest test
with a real assertion beats five generated ones that assert nothing.

## 11:30–12:00 · Ship it

- [ ] README says what it does, how to run it, and what you cut
- [ ] `.\run.ps1 -Test` passes
- [ ] No API key in the repo — `git grep -i "sk-ant"` returns nothing
- [ ] Pushed, and you have opened the GitHub URL in a browser to confirm
- [ ] **Done by 11:50.** The 12:00 lock is real.

## 12:00–1:30 · Rehearse

Twice, out loud, with a timer. Five minutes is shorter than it feels.

Decide who clicks and who talks — one each. Then **screenshot the working
demo** and put it in the slides, so a dead laptop or dead wifi doesn't end your
pitch.

---

## The pitch · SCQA in five minutes

| | | Time |
|---|---|---|
| **Situation** | How the work arrives today, with a number | 30s |
| **Complication** | Why that costs something — time, errors, delay | 30s |
| **Question** | The one question the solution answers | 15s |
| **Answer** | What you built — then demo it live | 2m 30s |
| **Return** | The ROI arithmetic, out loud | 45s |
| **What we cut** | And what you'd do next | 30s |

### The ROI line — have the arithmetic ready, fill in the numbers on the day

```
items per day  ×  minutes handled by hand  ×  loaded hourly cost  ÷  60
    ×  share the model gets right without edits
    =  hours and money per month
```

Say the assumptions out loud: *"at 200 items a day, four minutes each, and the
model's draft accepted unedited two times in three, that's about 90 hours a
month."* Then say what would make it wrong. A number with stated assumptions
beats a bigger number with none, and the tagline on their own poster is
**Prove it**.

### Answer these before they're asked

- **"What if the model gets it wrong?"** Nothing reaches a customer without a
  human approving it, and the approver's edit is stored next to the original —
  so we can measure how often it was wrong.
- **"Why not an agent?"** The next action is always known, so an agent would add
  nondeterminism and cost for nothing. Our audit trail would also stop being
  readable.
- **"Is this production-ready?"** No, and here's the list: real authentication,
  the actual inbound connection instead of a paste box, a dead-letter path when
  the model is down, and PII handling. It's a pilot that proves the shape works.
- **"What did the AI get wrong today?"** Have a real answer. Pick the actual
  thing — the lesson is that you verified instead of accepting.

---

## Peer assessment

Your teammates mark you, and you met them this morning. That score is decided
almost entirely by whether you made their three hours easier: did you unblock
someone, did you take the dull integration work, did you let their idea in.

The person who writes the most code and talks over everyone scores badly here.
Worth knowing before you're in the room.
