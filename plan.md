# compliance-eval-gate

## Goal

Measure how well an AI checker finds mistakes in a health plan policy.

1. The checker compares a policy with state rules and quotes both as proof.
2. The test breaks the policy on purpose and counts how many mistakes the checker catches.
3. The release gate blocks a code change if the score drops.

Deadline: working by Saturday night, January 2, 2027. Sunday is for the README and practice.

## Documents

- Rulebook: APL 21-011 (California DHCS), 28 pages
- Policy: CGA024 (Partnership HealthPlan), 19 pages

Both are public. No patient data is used.

## Pipeline

PDFs -> chunks -> search -> checker -> score -> report

## Stages (one branch each)

### 1. split-sections
Clean the text and split it by section. Keep page numbers and footnotes.
Done when: tests pass and 3 sample chunks read correctly.

### 2. rules-and-search
- data/rules.json: 15 rules from the APL. Each has an id, the rule in plain words, an exact quote, the page, and the policy chunk that should match.
- Search: keyword plus meaning, using Postgres with pgvector and a free local embedding model.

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