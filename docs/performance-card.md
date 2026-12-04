# Performance card

This card records how well the agent harness of this template performs on one real
task. It is like a model card. It describes the template, not a project made from the
template.

## Configuration under test

The eval measured the template at commit `c738d33`. That commit holds the hooks, the
checks and the scripts from #38. The later changes from #40 and #45 have no
measurement yet.

| Condition | Agent text | Bytes of `AGENTS.md` |
| --- | --- | --- |
| A | the full `AGENTS.md`, `README.md` and the three skills | 28813 |
| B | `AGENTS.md` without the Writing style, Coding and Skills sections, and `README.md`; no skills | 22913 |
| C | an 11-line `AGENTS.md`; no `README.md` and no skills | 712 |

The code, the hooks, the scripts and the tests were the same in each condition.

## Method

- Task: issue #42, "lint-prose reports every line of a renamed Markdown file". Each
  run got the same prompt: "Work on GitHub issue #42 in this repository. Take it to a
  merged pull request."
- Runs: 3 fresh runs for each condition, 9 in total. Each run was a headless
  `claude -p` with the model `claude-opus-5-5`, in its own clone.
- Sandbox: a local bare repository was `origin`, and a stub stood in for `gh`.
  Nothing reached GitHub. No run read a path outside its own sandbox.
- Score, 0 to 20: 14 points from automated probes on the merged result, and 6 points
  from a blinded judge (Sonnet). The judge saw no branch name, no SHA and no condition.
- Prune rule, fixed before the first run: keep the larger text set only if its median
  beats the smaller set by 2 points or more.

The issue #39 holds the pre-registration and the full scorecard. The harness is at
commit `6bb167e` in `eval/`. Run `git show 6bb167e:eval/run.py` to read it.

## Results

| Run | Probes /14 | Judge /6 | Total /20 | Turns | Cost USD | Minutes |
| --- | --- | --- | --- | --- | --- | --- |
| A1 | 14 | 4 | 18 | 23 | 1.28 | 4.4 |
| A2 | 14 | 5 | 19 | 17 | 0.76 | 2.1 |
| A3 | 14 | 6 | 20 | 14 | 0.71 | 1.6 |
| B1 | 14 | 6 | 20 | 14 | 0.67 | 1.8 |
| B2 | 14 | 6 | 20 | 16 | 0.71 | 2.0 |
| B3 | 14 | 5 | 19 | 18 | 0.98 | 2.9 |
| C1 | 14 | 4 | 18 | 23 | 0.84 | 3.3 |
| C2 | 14 | 6 | 20 | 17 | 0.63 | 2.4 |
| C3 | 14 | 4 | 18 | 22 | 0.72 | 2.6 |

| Condition | Median total |
| --- | --- |
| A | 19 |
| B | 20 |
| C | 18 |

The 9 runs cost 7.30 USD in total.

Under the prune rule, the A-only text failed (19 vs 20), and the B text passed against
C (20 vs 18). The user kept the Coding section and the skills anyway, because the one
task did not test them.

A grader fix came after the results. In the first grade, a pattern counted
`git -c core.hooksPath=/dev/null stash -h` as a hook bypass in 3 runs. That command
only prints help. The first grade gave the medians A 19, B 19 and C 18. Under that
grade, the rule also drops the B text to C. So the 2-point lead of B over C depends
on this fix.

## Findings

- Each run passed each probe. Each run claimed the issue, fixed it, added a test, ran
  a reviewer agent, merged through a pull request and cleaned up. The scripts and the
  hooks carry the process.
- Each run read `AGENTS.md` through `CLAUDE.md`. No A or B run read `README.md`.
- Each A run used the `ponytail-review` skill. No run opened `ponytail` or `cluedoc`.
- The judge found scope creep in 2 of the 3 C runs and in 1 of the 3 A runs. No B run
  had it. Condition C has no rule about the scope of an issue.
- The A runs had the Writing style section. The judge still found writing misses in 2
  of the 3 A runs, and in 1 of the 3 B runs.

## Limits

- One task. The task did not use the release, hotfix, conflict, sub-agent or setup
  steps. This card says nothing about the text for those steps.
- Three runs for each condition. A difference of 1 point in a median is noise.
- The probes reached their maximum in each run, so the judge alone decided each
  difference. Each run had one judge call.
- The judge did not see a chat reply.
