# AGENTS.md

- Work from one GitHub issue. Read it with `gh issue view <number> --comments`.
- Claim the issue and create its worktree: `scripts/claim-issue <number> <type> <slug>`.
- Work only in that worktree. Commit through the hooks. Do not use `--no-verify`.
- Before the pull request, start a fresh reviewer agent on `git diff origin/staging...HEAD`.
- Fix each real finding from the reviewer.
- Open the pull request against `staging`. Use the title `<type>: <summary> (#<number>)`.
- In the body, state what changed, why and how you tested it. Add `## Review` and `Closes #<number>`.
- Wait for `gh pr checks <pr> --watch`. Then run `gh pr merge <pr> --squash`.
- Clean up with `scripts/finish-pr <pr>`.
