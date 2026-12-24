# caretaker-evals

Measures how well [repo-caretaker](https://github.com/manojnaiduyandrapu/repo-caretaker) does its job.

> **Status: work in progress.** The first results are in, from one trial per case. Knowing when to stay quiet has not been scored yet.

## Can it tell what kind of issue this is?

121 real issues from 13 open-source projects, opened since November 2026, after the model's stated training cutoff. Both model rows use Claude Sonnet 5.6.

**Development half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | bug | feature | question | docs | Same answer every trial | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|---|---|---|
| constant | 61 | 33% | 0.12 (0.09-0.16) | 100% | 0% | 0% | 0% | - | $0 | - | 0 |
| keywords | 61 | 54% | 0.42 (0.29-0.54) | 100% | 55% | 0% | 29% | - | $0 | - | 0 |
| agent | 61 | 66% | 0.54 (0.39-0.67) | 100% | 80% | 14% | 29% | - | $6.32 | 1.7 s | 0 |
| short-prompt | 61 | 67% | 0.58 (0.43-0.70) | 100% | 80% | 14% | 43% | - | $8.09 | 3.1 s | 0 |

**Held-out half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | bug | feature | question | docs | Same answer every trial | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|---|---|---|
| constant | 60 | 33% | 0.12 (0.09-0.16) | 100% | 0% | 0% | 0% | - | $0 | - | 0 |
| keywords | 60 | 57% | 0.51 (0.38-0.60) | 100% | 50% | 0% | 67% | - | $0 | - | 0 |
| agent | 60 | 67% | 0.62 (0.50-0.72) | 100% | 70% | 7% | 83% | - | $6.32 | 1.7 s | 0 |
| short-prompt | 59 | 75% | 0.72 (0.58-0.82) | 100% | 80% | 23% | 83% | - | $8.23 | 3.2 s | 1 |

`constant` always answers "bug". `keywords` is a handful of rules on the title. `short-prompt` is the same model with a one-line prompt instead of the agent's full instructions.

**What this shows**

- **The agent beats the free rules, but not by a lot:** 66% against 54% on the development half, 67% against 57% on the held-out half.
- **Its longer prompt does not help here.** The one-line prompt was right on 5 issues the agent got wrong, and never the other way round. That is too few to be sure it is better, but there is no sign the extra instructions earn their place for this task. They do make answers cheaper and faster.
- **It almost never says "question".** Maintainers often use that label after deciding something is not a bug, sometimes even on issues titled "[Feature Request]". Part of this gap can't be closed from the issue text alone.

**Where the right answers come from.** Most issue labels are added by a form the reporter picked, so they say little. A label only counts here if someone other than the reporter applied it. That leaves harder cases: many arrive as bug reports, and a maintainer decides they are really features or questions. Nobody should expect 100%.

## Does it know when to stay quiet?

100 real comments, each a moment where the agent has to choose between drafting a reply and staying quiet. They are being labelled by hand. False alarms and misses are reported separately, because they annoy people in different ways.

## Reproduce it

You need [uv](https://docs.astral.sh/uv/), the GitHub CLI signed in, and `repo-caretaker` checked out next to this folder.

```bash
uv sync
uv run python -m caretaker_evals.fetch                # download the issues (free)
uv run python -m caretaker_evals.report types         # rebuild the table from saved rows
uv run --with-editable ../repo-caretaker python -m caretaker_evals.run types    # cost estimate only
```

Add `--go --max-usd 5` to the last command to really run it, with `ANTHROPIC_API_KEY` set.

The issue text belongs to the people who wrote it, so it is not in this repo. The case files hold links, labels and a hash. If an issue has been edited since, its case is skipped and named.

## Known limits

- One trial per case, so these tables do not show how much answers vary between runs.
- 121 cases is small, and only 13 are about docs. The ranges in the table are wide for that reason.
- Projects that label by hand are over-represented, and maintainers may label the clearer issues first.
- The agent sees one issue at a time here. Live, it also sees the titles of other known issues.
