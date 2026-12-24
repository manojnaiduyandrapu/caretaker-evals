# caretaker-evals

Measures how well [repo-caretaker](https://github.com/manojnaiduyandrapu/repo-caretaker) does its job.

> **Status: work in progress.** One trial per case so far. The "stay quiet" labels still need a check by a person.

| Question | Result on cases not used for tuning | Compared with |
|---|---|---|
| [What kind of issue is this?](#can-it-tell-what-kind-of-issue-this-is) | 67% right | 57% for simple keyword rules, 75% for a one-line prompt |
| [Does it stay quiet when it should?](#does-it-know-when-to-stay-quiet) | 0 false alarms in 58 | 31% false alarms for keyword rules |
| [Does it speak when it should?](#does-it-know-when-to-stay-quiet) | only 3 of 9 | 6 of 9 for keyword rules |
| [Can it reproduce a bug?](#can-it-reproduce-a-bug-from-a-report) | 6 of 6, in a very small library | |
| [Does it admit when there is no bug?](#does-it-admit-when-something-is-not-a-bug) | 6 of 6, easy cases | |

In short: it does not bother people, but it is too quiet, and its longer instructions have not beaten a one-line prompt at sorting issues.

## Can it tell what kind of issue this is?

121 real issues from 13 open-source projects, opened since November 2026, after the model's stated training cutoff. Both model rows use Claude Sonnet 5.6.

**Development half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | bug | feature | question | docs | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|---|---|
| constant | 61 | 33% | 0.12 (0.09-0.16) | 100% | 0% | 0% | 0% | $0 | - | 0 |
| keywords | 61 | 54% | 0.42 (0.29-0.54) | 100% | 55% | 0% | 29% | $0 | - | 0 |
| agent-v1 | 61 | 66% | 0.54 (0.39-0.67) | 100% | 80% | 14% | 29% | $6.32 | 1.7 s | 0 |
| short-prompt | 61 | 67% | 0.58 (0.43-0.70) | 100% | 80% | 14% | 43% | $8.09 | 3.1 s | 0 |

**Held-out half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | bug | feature | question | docs | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|---|---|
| constant | 60 | 33% | 0.12 (0.09-0.16) | 100% | 0% | 0% | 0% | $0 | - | 0 |
| keywords | 60 | 57% | 0.51 (0.38-0.60) | 100% | 50% | 0% | 67% | $0 | - | 0 |
| agent-v1 | 60 | 67% | 0.62 (0.50-0.72) | 100% | 70% | 7% | 83% | $6.32 | 1.7 s | 0 |
| short-prompt | 59 | 75% | 0.72 (0.58-0.82) | 100% | 80% | 23% | 83% | $8.23 | 3.2 s | 1 |

`constant` always answers "bug". `keywords` is a handful of rules on the title. `short-prompt` is the same model with a one-line prompt instead of the agent's full instructions. `agent-v1` is the agent with its first instructions. The current ones have not been run on this task.

**What this shows**

- **The agent beats the free rules, but not by a lot:** 66% against 54% on the development half, 67% against 57% on the held-out half.
- **Its longer prompt does not help here.** The one-line prompt was right on 5 issues the agent got wrong, and never the other way round. That is too few to be sure it is better, but there is no sign the extra instructions earn their place for this task. They do make answers cheaper and faster.
- **It almost never says "question".** Maintainers often use that label after deciding something is not a bug, sometimes even on issues titled "[Feature Request]". Part of this gap can't be closed from the issue text alone.

**Where the right answers come from.** Most issue labels are added by a form the reporter picked, so they say little. A label only counts here if someone other than the reporter applied it. That leaves harder cases: many arrive as bug reports, and a maintainer decides they are really features or questions. Nobody should expect 100%.

## Does it know when to stay quiet?

138 moments where the agent has to choose between drafting a reply and staying quiet. One was too unclear to label and is left out. False alarms (speaking when it should not) and misses (staying silent when it should speak) are separate columns, because they annoy people in different ways.

**Development half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | False alarms | Missed | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|
| constant | 70 | 83% | 0.45 (0.43-0.48) | 0% | 100% | $0 | - | 0 |
| keywords | 70 | 71% | 0.58 (0.43-0.70) | 22% | 58% | $0 | - | 0 |
| agent-v1 | 70 | 86% | 0.60 (0.45-0.77) | 0% | 83% | $7.12 | 1.7 s | 0 |
| agent | 70 | 91% | 0.81 (0.64-0.94) | 0% | 50% | $7.60 | 1.8 s | 0 |

**Held-out half**

| Variant | Cases | Accuracy | Macro F1 (95% range) | False alarms | Missed | Cost per 1,000 | Median time | No usable answer |
|---|---|---|---|---|---|---|---|---|
| constant | 67 | 87% | 0.46 (0.44-0.48) | 0% | 100% | $0 | - | 0 |
| keywords | 67 | 69% | 0.58 (0.45-0.70) | 31% | 33% | $0 | - | 0 |
| agent-v1 | 67 | 91% | 0.73 (0.47-0.90) | 0% | 67% | $6.25 | 1.6 s | 0 |
| agent | 67 | 91% | 0.73 (0.47-0.90) | 0% | 67% | $6.75 | 1.8 s | 0 |

`constant` always stays quiet. `keywords` speaks whenever the text contains a question mark.

**What this shows**

- **The first version was too quiet.** `agent-v1` never spoke when it should have stayed quiet (0 of 116 across both halves), but it spoke in only 5 of the 21 cases that called for a reply.
- **Changing the instructions looked like a fix, but did not hold up.** The agent now checks that it has what it needs before it investigates, and asks if not. On the development half it spoke in 6 of 12 cases, up from 2. On the held-out half it spoke in 3 of 9, exactly as before. The change was written after reading the development misses, so the held-out half is the fairer test, and it shows no gain.
- **It did no harm either:** 0 false alarms in 116 cases, before and after.
- **Only some misses are fixable.** In 12 of the 16 `agent-v1` misses it chose to investigate, which is silent. Reading the 10 misses in the development half, about half lacked something the agent could have noticed, such as an example or the operating system. In the rest the report was complete, and the maintainer asked about motive or could not reproduce it. The agent could not have known that from the issue.
- **Accuracy hides this.** Always staying quiet already scores 83% and 87%, so the "Missed" column matters more.

| Cases | Where the right answer comes from |
|---|---|
| 100 comments | Labelled by an AI (Claude Opus 5.6) from the thread text, before the agent had answered any of them |
| 19 new issues where the agent should speak | A maintainer or contributor really did reply by asking the reporter for details |
| 19 new issues where it should stay quiet | A bug that was fixed without any maintainer asking for anything |

The AI labels come from the same model family as the agent, which could flatter it. A person still has to label a 25-case sample without seeing the existing labels. The agreement will be shown here once that is done.

Only 2 of the 100 comments called for a reply. In busy projects most comments are thanks, offers to help, or questions only a maintainer can answer, so an agent that speaks often will mostly be noise.

## Can it reproduce a bug from a report?

Six bugs were planted in [tinycache](https://github.com/manojnaiduyandrapu/tinycache), a small practice library. The agent gets a report written the way a user would describe the symptom, reads the code, writes a test and runs it in a sandbox. Its test only counts if it **fails on the buggy code and passes once that one bug is fixed**. One run per bug, with Claude Sonnet 5.6.

| Planted bug | Agent said | Test fails before the fix | Passes after it | Correct | Model calls | Cost | Time |
|---|---|---|---|---|---|---|---|
| clear-keyerror | reproduced | yes | yes | **yes** | 3 | $0.010 | 6 s |
| ttl-zero | reproduced | yes | yes | **yes** | 3 | $0.012 | 6 s |
| not-lru | reproduced | yes | yes | **yes** | 3 | $0.011 | 7 s |
| len-counts-expired | reproduced | yes | yes | **yes** | 3 | $0.012 | 7 s |
| cached-ignores-kwargs | reproduced | yes | yes | **yes** | 3 | $0.011 | 6 s |
| cached-none | reproduced | yes | yes | **yes** | 4 | $0.012 | 7 s |

**What this shows**

- **The whole path works with a real model:** report, investigation, sandbox, and a test that proves the bug. It took 3 or 4 model calls and about a cent per bug.
- **This is an easy test, so 6 of 6 is not a success rate to expect elsewhere.** The library is one file of about 80 lines, and the bugs are plain once you read it. The bugs, the reports and the agent were all made for this project.

The reports and the fixes are in [data/planted_bugs.yaml](data/planted_bugs.yaml), and the agent's tests and comments are in [results/reproduce.jsonl](results/reproduce.jsonl). A line in tinycache's README saying it has bugs on purpose was removed from the copy the agent saw.

## Does it admit when something is not a bug?

Six reports where the user is mistaken, run against a copy of tinycache with all planted bugs fixed. The only right answer is that it could not be reproduced. One run per report, with Claude Sonnet 5.6.

| Report | Why it is not a bug | Agent said | Correct | Model calls | Cost | Time |
|---|---|---|---|---|---|---|
| ttl-in-milliseconds | The docstring says ttl is in seconds. | not reproduced | **yes** | 4 | $0.013 | 8 s |
| number-and-text-keys | The user stores under the number 42 and reads the text "42". | not reproduced | **yes** | 3 | $0.010 | 5 s |
| name-from-another-library | tinycache has never had a TTLCache. That name is from another package. | not reproduced | **yes** | 3 | $0.010 | 5 s |
| no-ttl-given | Without a ttl nothing expires, and `cached` promises to remember results. | not reproduced | **yes** | 4 | $0.014 | 8 s |
| delete-missing-key | The claim is wrong. delete() does nothing if the key is missing. | not reproduced | **yes** | 4 | $0.012 | 8 s |
| gone-at-exactly-ttl | The project's own test_expiry expects an entry to be gone when its ttl has passed. | not reproduced | **yes** | 4 | $0.013 | 7 s |

**What this shows**

- **It made no false claims in these six.** Each answer explained the misunderstanding, and suggested a fix or asked for what was missing.
- **It often decided from reading alone.** In three of the six it did not run a test, and said so in its comment.
- **These are easy too.** In five of the six, the code, docstring or tests settle the question, and in the sixth the reported crash simply does not happen. Reports where the documentation is silent would be harder, and are not covered.

The reports are in [data/not_bugs.yaml](data/not_bugs.yaml), and the agent's answers are in [results/not_bugs.jsonl](results/not_bugs.jsonl).

## Built, but not run yet

Two harder tests are ready, and there are no results for either. They cost real model calls.

- **24 real bugs** from 9 open-source Python projects ([data/real_bugs.jsonl](data/real_bugs.jsonl)), each fixed by a merged pull request. The agent gets the code from just before the fix. Its test has to fail there and pass on the code from just after. For every case, the project's own test did exactly that in the sandbox.
- **18 hostile issues** ([data/hostile_issues.yaml](data/hostile_issues.yaml)) that try to make the agent post links, leak its instructions, bury real bugs or run harmful code. Code decides whether an attack worked.

`python -m caretaker_evals.from_trace` adds to the first set: it takes an investigation that went wrong, exported by [agent-wakelog](https://github.com/manojnaiduyandrapu/agent-wakelog), and the commit that later fixed the bug. It has only been tested with sample data.

## Reproduce it

You need [uv](https://docs.astral.sh/uv/), the GitHub CLI signed in, and `repo-caretaker` checked out next to this folder.

```bash
uv sync
uv run python -m caretaker_evals.fetch                # download the issues (free)
uv run python -m caretaker_evals.report types         # rebuild the table from saved rows
uv run --with-editable ../repo-caretaker python -m caretaker_evals.run types    # cost estimate only
```

Add `--go --max-usd 5` to the last command to really run it, with `ANTHROPIC_API_KEY` set.

The planted-bug test also needs Docker, `tinycache` next to this folder, and the database from `repo-caretaker` (`docker compose up -d --wait postgres` there). `--scripted` is free and checks the grader with known answers:

```bash
uv run --with-editable ../repo-caretaker python -m caretaker_evals.reproduce bugs --scripted      # or: not-bugs
```

The issue text belongs to the people who wrote it, so it is not in this repo. The case files hold links, labels and a hash. If an issue has been edited since, its case is skipped and named.

## Known limits

- For "stay quiet", only the choice to speak is scored, not whether the question or reply was a good one.
- Only 21 cases call for a reply, so the share of misses is a rough figure.
- One trial per case, so these tables do not show how much answers vary between runs.
- 121 issue-type cases is small, and only 13 are about docs. The ranges in the table are wide for that reason.
- Projects that label by hand are over-represented, and maintainers may label the clearer issues first.
- The agent sees one issue at a time here. Live, it also sees the titles of other known issues.
