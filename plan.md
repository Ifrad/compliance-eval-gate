# compliance-eval-gate

## Goal

Measure how well an AI checker finds mistakes in a health plan policy.

1. The checker compares a policy with state rules and quotes both as proof.
2. The test breaks the policy on purpose and counts how many mistakes the checker catches.
3. The release gate blocks a code change if the score drops.

Deadline: working by Saturday night, January 2, 2027. Sunday is for the README and practice.

## Status (December 31, 2026)

Stages 1 and 2 are done, on branch rules-and-search. Next is stage 3, gap-checker.
main does not have stages 1 and 2 yet. Merge them first, or start the gap-checker branch from rules-and-search.

### Frozen, do not change
- How documents are split, and the chunk ids
- The 15 rules and their accepted policy chunks: R01-R08 in data/rules.json (field expected_policy_chunk_id, one id) and P09-P15 in data/rules_proposed.json (field accepted_policy_chunk_ids, a list). All 15 are in use; only the file name says "proposed".
- The default search, setup E: exact APL quote, keyword search over single sentences and list items, return full parent chunks, top 5

### Search results

| Right chunk in the top 5 | First 8 rules | Fair test (7 rules) | All 15 |
|---|---|---|---|
| Setup E | 8 | 7 | 15 |
| Baseline combined (keyword + meaning, whole chunks) | 6 | 7 | 13 |

- Why E won: the APL quote uses the same words as the policy, and single sentences bring out details buried in long chunks.
- Limits: the test is small, E was chosen using the first 8 rules, and it only tied the baseline on the fair test. This policy reuses the APL's wording, so a policy in its own words would be harder to search.
- The fair test was run once. Don't repeat it or tune on it.

### Warnings
- The APL has two sections numbered VI. Use the number and the title.
- APL page 7 has a wording slip: the expedited section says "standard authorization requests". Don't write rules from it.
- P10, P11 and P14 may be real gaps in the policy. A person must review them, and they are not automatically false alarms.
- Keep the top 5. Cutting to the top 3 could cause a false gap on P14, because the chunk that says "free of charge" is 5th.
- Chunk CGA024_077_VIII.E says "willupload" (a lost space from splitting). Known and left as is.

### Planted mistakes (stage 4)
- Change every place a rule appears in the policy, or the checker can still find the correct text. P09, P13 and P15 appear in more than one place. Check the other rules for repeats too.
- search.py reads the original policy file. Stage 4 must load each changed copy instead.

### Commands
Run from the project folder. Docker must be running.

```
docker compose up -d --wait                # start the database
.venv/bin/python src/search.py             # top 5 chunks for R01-R08
for t in tests/test_*.py; do .venv/bin/python $t || echo "FAILED $t"; done
docker compose down                        # stop the database
```

test_search.py also needs Ollama running with the free local model: `ollama pull nomic-embed-text`. The default search doesn't.
New setup: `uv venv .venv && uv pip install -r requirements.txt`, and a .env file with ANTHROPIC_API_KEY (needed from stage 3).

### Files

| File | What it is for |
|---|---|
| src/config.py | Loads the API key from .env. Never print it. |
| src/extract.py | PDFs to page-by-page text |
| src/chunk.py | Cleans and splits both documents into chunks |
| src/search.py | The default search: load_pieces(), then search() |
| src/experiments.py | Compares the baseline and setups A-E on the first 8 rules |
| src/fair_test.py | The one-time test. Stops if its results file exists. |
| data/raw/ | The two PDFs |
| data/processed/APL21-011.json, CGA024.json | Text by page |
| data/processed/*_chunks.json | The chunks: 68 APL, 90 policy |
| data/rules.json | R01-R08 |
| data/rules_proposed.json | P09-P15, checked by hand |
| data/search_experiments.json | Ranks for the baseline and setups A-E |
| data/fair_test_results.json | Fair test results |

## Documents

- Rulebook: APL 21-011 (California DHCS), 28 pages
- Policy: CGA024 (Partnership HealthPlan), 19 pages

Both are public. No patient data is used.

## Pipeline

PDFs -> chunks -> search -> checker -> score -> report

## Stages (one branch each)

### 1. split-sections (done)
Clean the text and split it by section. Keep page numbers and footnotes.
Done when: tests pass and 3 sample chunks read correctly.

### 2. rules-and-search (done)
- 15 rules from the APL, in data/rules.json and data/rules_proposed.json. Each has an id, the rule in plain words, an exact quote, the page, and the policy chunks that should match.
- Search: keyword and meaning were compared, using Postgres with pgvector and a free local embedding model. Keyword search (setup E) won.

Done when: we know how often the right policy chunk is in the top 5.

### 3. gap-checker
Input: one rule and the top policy chunks.
Output as JSON: met, partly met, missing or unsure, a short reason, and quotes from both documents.
Code checks that every quote really appears in the source.
Done when: all 15 rules run on the original policy and a person has reviewed the results.

### 4. planted-errors
data/errors.json: 15 planned mistakes. Each has the rule it breaks, the original text, the new text and the type.
Each mistake goes in its own copy of the policy, so results don't mix.

Types:
- changed number (30 days becomes 45)
- deleted requirement
- weakened wording ("must" becomes "may")
- wrong condition (calendar days becomes business days)

Start with 5, then grow to 15.
Done when: we have a first score.

### 5. scoring-and-report
Measure:
- errors caught out of 15
- false alarms on the original policy
- search misses vs AI misses
- cost and time per run
- top 3 chunks vs top 5 vs full policy

Done when: one command creates the report.

### 6. release-gate
GitHub Actions runs the test on pull requests and fails if the score drops below the saved baseline.
Set the baseline from real results, not a guess.
Done when: a deliberately worse prompt gets blocked.

## Output

- Terminal: short summary for daily work
- report.html: one page with the score, a table of every planted error, and the quotes behind each result
- GitHub pull request: pass or fail

No web app, login or chat screen.

## Rules for Claude Code

- Work on one stage at a time, then stop.
- Never print, log or commit the API key.
- Use Claude Haiku 5.5 by default. Budget for the whole project: $2.
- Save every AI answer to disk and reuse it when the model, prompt and input are the same.
- Use 3 rules while building. Run all 15 only when the stage works.
- Print the cost after each run.
- Don't tune the checker's prompt on the same errors used for the final score. Tune on 5, report on the other 10.
- Never make up or round up a result.
- Keep the code simple and explain choices in plain words.

## If time runs out

Cut in this order: release gate, top 3 vs top 5 comparison, HTML report.
Never cut: planted errors, the score, the false alarm check.

## Known limits

- One rulebook and one policy
- Planted errors are simpler than some real ones
- Rules were chosen by a student, not a compliance expert
- The original policy may have real gaps, so false alarms are reviewed by hand