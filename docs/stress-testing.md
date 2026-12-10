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

### What changed

- The rewrite call returns one entry per topic when a message asks about several. Each is
  searched like a single question, keeps at least 5 context slots, and is answered (or
  declined) on its own. Single questions follow the same path as before.
- A prompt-injection sentence is dropped and the remaining question is answered. Messages with
  nothing but the injection are still refused.

### Cost of the change

Single questions: no measurable difference. Multi-topic messages are slower: median 5.1 s
before and 8.8 s after (8 messages, run one after another, measured with 4 slots per topic).
The 5th slot adds roughly $0.0003 to a three-topic message.

### Known failures

- A sub-question's page can still miss its context share, and the answer then says the topic is
  not documented (`dev_08`; also seen in `held_03`, where the page was not confirmed as the
  cause).
- Answers sometimes copy legacy `userlike.com` links found in the indexed pages.
- One mixed-language held-out case is answered in the unexpected language (`held_16`).

### Caveats

- Held-out failures were read after the first post-fix run (32/39, 4 slots). The later change
  from 4 to 5 slots was motivated by a dev case, and the held-out score above is the run
  after it.
- Scores move by a few cases between runs of identical code.
