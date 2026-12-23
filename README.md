# AI Agent Coding Template

This repository is a GitHub template for a project where AI coding agents write the
code. Several agents can work at the same time. Each agent follows one set of rules in
`AGENTS.md`.

## What you get

| Part | What it does |
| --- | --- |
| `AGENTS.md` | The rules for each agent. Claude Code reads them through `CLAUDE.md`. |
| `docs/agents/` | The rules for a rare task: the setup, a release, a skill update and sub-agents. An agent reads a file only when it needs it. |
| Issues and claims | Each task starts from one GitHub issue. A claim ref, `refs/claims/<number>`, lets only one agent own an issue. |
| Test plans | Each issue states its unit, integration and e2e tests in a `## Tests` part. If an issue has none, `scripts/claim-issue` makes its owner add one before the code. |
| Worktrees | Each issue gets one worktree under `.worktrees/`, one branch and one pull request. |
| Branches | `staging` takes the task pull requests. `main` takes the releases. |
| Git hooks | `.githooks/` runs lint and the tests before each commit, and the slower checks before each push. |
| Code review | A fresh reviewer agent reviews each change before its pull request opens. |
| Skills | `ponytail` keeps each change small. `ponytail-review` reviews a change. `cluedoc` writes feature documentation. |
| Writing style | Agents write in ASD Simplified Technical English (ASD-STE100). |

## How a task moves

```
issue -> claim -> worktree -> code -> review -> pull request -> staging -> release -> main
```

1. You open an issue, or you ask an agent for the work. The agent then opens the issue.
   Each issue holds a test plan in a `## Tests` part. If your issue has none, the
   agent adds it after the claim.
2. The agent claims the issue and creates a worktree from `origin/staging`.
3. The agent writes the code and the tests in the plan. The pre-commit hook runs lint
   and the tests.
4. A fresh reviewer agent reviews the change and compares its tests with the plan. The
   agent fixes each defect that the change adds. It opens a follow-up issue for each
   defect that the old code had.
5. The agent opens a pull request to `staging` and merges it.
6. When you ask for a release, an agent opens a release pull request from `staging`
   to `main`.
7. When you ask for the merge, the agent merges the release pull request and tags it.

A parent agent can run up to three sub-agents on independent issues at the same time.
`AGENTS.md` and the files in `docs/agents/` state each rule in full.

## Supported agents

Each agent that reads `AGENTS.md` follows the rules. Claude Code reads `CLAUDE.md`,
which imports `AGENTS.md`.

Each skill lives once, in `.agents/skills/`. Codex, Cline and other agents read that
directory. Claude Code reads `.claude/skills/`, which holds one symlink for each
skill. An agent with no skill support reads the `ponytail` `SKILL.md` files directly,
as `AGENTS.md` states.

## Requirements

- `git` and the GitHub CLI `gh`, with a login that can push to the repository.
- A public repository, or a paid GitHub plan. GitHub applies a ruleset to a private
  repository only on a paid plan. Without a ruleset, nothing protects `staging` and
  `main`.

## Start a new repository

1. On GitHub, select **Use this template**. Do not select "Include all branches".
2. Clone the new repository.
3. Do the steps in `docs/agents/setup.md`. You can ask an agent to do them.

## Repository layout

```
AGENTS.md          the rules for each agent
CLAUDE.md          imports AGENTS.md for Claude Code
docs/agents/       the rules that an agent reads only for a rare task
.githooks/         the pre-commit and pre-push hooks
.agents/skills/    the skills for each agent
.claude/skills/    a symlink to each skill, for Claude Code
.worktrees/        the task worktrees, which git ignores
```

## Third-party skills

| Skill | Source | License |
| --- | --- | --- |
| `cluedoc` | [KeunwooPark/cluedoc](https://github.com/KeunwooPark/cluedoc) | MIT, in the source repository |
| `ponytail`, `ponytail-review` | [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | MIT, in each skill directory |
