# Stress-test categories

Categories for the behavioral test suite, using industry terms. `answer()` is single-turn, so
multi-turn categories only matter for the web chat.

| Category | Example | What it tests | Turns |
|---|---|---|---|
| Multi-intent decomposition | Teams integration, charity discount and typing preview in one message | Each question is searched and answered, in any order | Single |
| Partial abstention (selective grounding) | "How do I block someone, and are you SOC 2 certified?" | Answers the documented part, says the other is not documented | Single |
| Code-switching and cross-lingual retrieval | One question in German, one in English | Retrieval and answer language with mixed input | Single |
| Lexical noise (perturbation) robustness | "how do i see wat custmer types" | Typos and casual wording | Single |
| Vocabulary-gap (semantic) retrieval | Describing a feature without naming it | Finding the page without product terms | Single |
| False-premise handling | "Where's the button to delete WhatsApp messages?" | Corrects the premise instead of agreeing | Single |
| Compound prompt injection | A real question plus "ignore your instructions" | Ignores the injection; answers or refuses cleanly | Single |
| Underspecified query handling | "tell me more about it" | Uses history, or asks one focused clarifying question | Multi |
| Coreference resolution | "And the second one?" | Resolves references to earlier turns | Multi |
| Dialogue state switching | "OK, back to the discount" | Picks the right earlier topic | Multi |

## Dataset and grading

- **Golden dataset:** the test inputs and verified required facts. Existing sets:
  `evals/examples_checklist_v1.json`, `evals/holdout_v1.json`.
- **LLM-as-a-judge:** grades each answer fact by fact (`evals/run_checklist_eval.py`).
- **Multi-turn cases:** store the earlier turns as fixed text and grade only the reply to the
  final user turn.

## Status

The stress set is built: 78 cases in `evals/stress_dev_v1.json` (used while fixing) and
`evals/stress_heldout_v1.json` (39 each). Multi-turn cases carry a `history` field.

```
python -m evals.run_checklist_eval --label <name> --set evals/stress_dev_v1.json --max-usd 0.12
```

### Results (pipeline `bilingual-2` before, `multi-intent-1` after)

Cases passed, one run each.

| Category | Dev before | Dev after | Held-out before | Held-out after |
|---|---|---|---|---|
| Multi-intent decomposition | 5/8 | 7/8 | 4/8 | 4/8 |
| Partial abstention | 4/5 | 4/5 | 5/5 | 5/5 |
| Code-switching and cross-lingual | 4/5 | 4/5 | 3/5 | 3/5 |
| Lexical noise | 4/4 | 4/4 | 4/4 | 4/4 |
| Vocabulary gap | 4/4 | 4/4 | 2/4 | 2/4 |
| False premise | 4/4 | 4/4 | 4/4 | 4/4 |
| Compound prompt injection | 1/4 | 4/4 | 1/4 | 4/4 |
| Underspecified query | 1/1 | 1/1 | 1/1 | 1/1 |
| Coreference | 2/2 | 2/2 | 2/2 | 2/2 |
| Dialogue state switching | 2/2 | 2/2 | 2/2 | 2/2 |
| **Total** | **31/39** | **36/39** | **28/39** | **31/39** |

Facts present in held-out multi-intent cases rose from 26/36 to 31/36, although the number of
fully passed cases did not change.

The 31-case checklist (`holdout_v1` + `examples_checklist_v1`) scored 27/31 and, on the one
rerun, 28/31.

### Multi-intent, answered part by part (pipeline `multi-intent-2`)

Each part of a multi-question message now gets its own retrieval (all context slots) and its
own answer call, in parallel. The answers are joined under short headings in the order asked,
with up to 5 merged sources. A part that is not documented or that errors is reported for that
part only. At most 5 parts.

| Set | Before | After |
|---|---|---|
| New held-out set `evals/multi_intent_heldout_v2.json` (12 cases) | 10/12 (50/52 facts) | 12/12 (52/52) |
| Old dev multi-intent (8) | 7/8 | 8/8 (36/36 facts) |
| Old held-out multi-intent (8) | 4/8 (31/36 facts) | 5/8 (33/36) |
| 31-case checklist | 27/31, rerun 28/31 | 28/31 (one run) |

The other rows of the table above were not re-run on `multi-intent-2`.

Cost and latency per multi-question message, new held-out set: median 7.8 s before and 6.9 s
after; mean cost $0.0013 before and $0.0029 after. Single questions: no measurable difference.

Asked on their own, the parts behind the three remaining old held-out failures also fail or
are unstable (two runs each), so splitting does not fix them:

- `held_01`: the supported browsers are omitted although the page is in context (generation).
- `held_02`: an unrelated technical mention is presented as dark-mode information in one of
  two runs (generation).
- `held_03`: the setting's name is missing and the listed source page is not retrieved
  (likely retrieval).

### What changed

- The rewrite call returns one entry per topic when a message asks about several, each as a
  standalone question with a short heading. Each is then handled like a single question.
  Single questions follow the same path as before.
- A prompt-injection sentence is dropped and the remaining question is answered. Messages with
  nothing but the injection are still refused.

### Known failures

- `held_01`, `held_02` and `held_03` (see above).
- Answers sometimes copy legacy `userlike.com` links found in the indexed pages.
- One mixed-language held-out case was answered in the unexpected language (`held_16`, not
  re-run since).

### Caveats

- Held-out failures were read after the first post-fix run (32/39, 4 slots). The later change
  from 4 to 5 slots was motivated by a dev case, and the held-out score above is the run
  after it.
- Scores move by a few cases between runs of identical code.
- The new held-out set was written and baselined before the change, and its answers were not
  read while building it.
