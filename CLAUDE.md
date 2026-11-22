@AGENTS.md

<!--
This file exists so that Claude Code loads AGENTS.md. Claude Code reads CLAUDE.md
and does not read AGENTS.md. Without the import above, none of the agent
instructions reach Claude Code. Keep the rules themselves in AGENTS.md, because
every other agent reads that file.

Add Claude-specific instructions below the import, not in AGENTS.md.
-->

## Claude Code

- Create a task worktree with `git worktree add .worktrees/<task>`. Enter it by path.
- The `EnterWorktree` tool defaults to `.claude/worktrees/`, and the worktree policy
  forbids that directory. Use the tool only with an explicit `path` argument that
  points at a worktree under `.worktrees/`.
- The pre-commit hook runs lint and the full test suite, and it can take several
  minutes. Allow for that time. Do not time the commit out.
- A commit that returns in seconds possibly did not run the hook. Git skips a missing
  or non-executable hook silently, and exits 0.
- Before you trust a fast commit, check that `.githooks/pre-commit` exists and is
  executable. Check that `git config core.hooksPath` prints `.githooks`.
- If the hook did not run, run its commands by hand.
- The same rules apply to the pre-push hook. A push that returns at once possibly did
  not run it.
