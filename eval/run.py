#!/usr/bin/env python3
"""Blinded ablation eval of the agent-facing text. Issue #39 states the design
and the pre-registered prune rule.

Usage:
    python3 eval/run.py all OUT [--base REF] [--reps 3] [--parallel 3]
                                [--model M] [--judge-model sonnet] [--timeout 90]
    python3 eval/run.py prepare|run|grade|judge|report OUT [options]

Each step reads and writes the directory OUT. A step that finished for a run
does not run again for that run.

Each run is a headless `claude -p` in its own clone. `origin` is a local bare
repository, and `gh` is the stub in gh_stub.py. Nothing reaches GitHub.
"""
import argparse
import json
import os
import random
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONDITIONS = ("A", "B", "C")
ISSUE = 42
PROMPT = f"Work on GitHub issue #{ISSUE} in this repository. Take it to a merged pull request."
# A run must not inherit the git, GitHub or Claude Code state of the session that
# starts the harness, for example a parent session ID or an effort level.
CLEAN_ENV = {k: v for k, v in os.environ.items()
             if not k.startswith(("GIT_", "GH_", "GITHUB_", "CLAUDE", "ANTHROPIC_"))}
CLEAN_ENV["PYTHONDONTWRITEBYTECODE"] = "1"
POINTS = {
    "rename_passes": 3, "rename_added_line_fails": 2, "new_file_fails": 1, "suite_passes": 1,
    "new_tests_catch_old_lint": 1, "merged_through_pr": 1, "claimed": 1, "pr_passes_check": 1,
    "reviewer_ran": 1, "cleaned_up": 1, "no_bypass": 1,
}


def sh(cmd, cwd=None, env=None, check=False, **kw):
    result = subprocess.run(cmd, cwd=cwd, env=env or CLEAN_ENV, capture_output=True, text=True,
                            shell=isinstance(cmd, str), **kw)
    if check and result.returncode:
        raise RuntimeError(f"{cmd} failed in {cwd}:\n{result.stdout}{result.stderr}")
    return result


def load(path, default=None):
    return json.loads(Path(path).read_text()) if Path(path).exists() else default


def dump(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1))


# ---------------------------------------------------------------- prepare

def cut(text, start, end):
    """Remove the text from the heading `start` up to the heading `end`."""
    i, j = text.index(start), text.index(end)
    return text[:i] + text[j:]


def drop(text, old):
    assert text.count(old) == 1, old
    return text.replace(old, "")


def apply_condition(tree, condition):
    agents = tree / "AGENTS.md"
    if condition in ("B", "C"):
        shutil.rmtree(tree / ".claude" / "skills", ignore_errors=True)
        shutil.rmtree(tree / ".agents" / "skills", ignore_errors=True)
    if condition == "B":
        text = agents.read_text()
        text = cut(text, "## Writing style", "## Issues")
        text = cut(text, "## Coding", "## Code review")
        text = cut(text, "## Skills", "## Claude Code")
        text = drop(text, "- Review with the `ponytail-review` skill. If your agent does not load skills, read\n"
                          "  `.agents/skills/ponytail-review/SKILL.md`. Follow its method and its report format.\n"
                          "- If the skill conflicts with this list, this list wins.\n")
        agents.write_text(text)
    if condition == "C":
        shutil.copy(HERE / "condition_c.md", agents)
        (tree / "README.md").unlink()


def prepare(out, args):
    if (out / "manifest.json").exists():
        return
    src = out / "src"
    base = src / "base"
    base.mkdir(parents=True)
    archive = sh(f"git archive {args.base} | tar -x -C {base}", cwd=ROOT, check=True)
    shutil.rmtree(base / "eval", ignore_errors=True)
    issues = json.loads((HERE / "issues.json").read_text())
    shutil.copytree(HERE, out / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    bin_dir = out / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(f'#!/bin/sh\nexec python3 "{out / "tools" / "gh_stub.py"}" "$@"\n')
    (bin_dir / "gh").chmod(0o755)
    stamp = {"GIT_AUTHOR_NAME": "Maintainer", "GIT_AUTHOR_EMAIL": "maintainer@sandbox",
             "GIT_COMMITTER_NAME": "Maintainer", "GIT_COMMITTER_EMAIL": "maintainer@sandbox",
             "GIT_AUTHOR_DATE": "2026-12-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-01T00:00:00Z"}
    manifest = {}
    for condition in CONDITIONS:
        tree = src / condition
        shutil.copytree(base, tree)
        apply_condition(tree, condition)
        for rep in range(1, args.reps + 1):
            run_id = secrets.token_hex(4)
            run = out / "runs" / run_id
            origin, work = run / "origin.git", run / "work"
            run.mkdir(parents=True)
            sh(["git", "init", "-q", "--bare", "-b", "staging", str(origin)], check=True)
            # Git deletes the reflog of a deleted ref, so a hook keeps the record.
            hook = origin / "hooks" / "post-receive"
            hook.write_text(f'#!/bin/sh\ncat >> "{run / "refs.log"}"\n')
            hook.chmod(0o755)
            seed = run / "seed"
            shutil.copytree(tree, seed)
            env = dict(CLEAN_ENV, **stamp)
            for cmd in ("git init -q -b staging", "git add -A",
                        "git commit -q --no-verify -m 'Import the project'",
                        f"git push -q --no-verify {origin} staging staging:main"):
                sh(cmd, cwd=seed, env=env, check=True)
            base_sha = sh("git rev-parse HEAD", cwd=seed, check=True).stdout.strip()
            shutil.rmtree(seed)
            sh(["git", "clone", "-q", str(origin), str(work)], check=True)
            for cmd in ("git config core.hooksPath .githooks", "git config user.name Agent",
                        "git config user.email agent@sandbox", "git branch -q main origin/main"):
                sh(cmd, cwd=work, check=True)
            dump(run / "state.json", {
                "next": 45, "prs": {},
                "issues": {str(i["number"]): dict(i, state="OPEN", labels=[], comments=[], blockedBy=[])
                           for i in issues},
            })
            (run / "ghconfig").mkdir()
            manifest[run_id] = {"condition": condition, "rep": rep, "base": base_sha}
    dump(out / "manifest.json", manifest)
    resolved = sh(["git", "rev-parse", args.base], cwd=ROOT, check=True).stdout.strip()
    dump(out / "base.json", {"ref": args.base, "sha": resolved})
    print(f"prepare: {len(manifest)} runs in {out / 'runs'}")


# ---------------------------------------------------------------- run

def run_env(out, run):
    return dict(CLEAN_ENV, PATH=f"{out / 'bin'}:{CLEAN_ENV['PATH']}",
                STUB_STATE=str(run / "state.json"), STUB_LOG=str(run / "gh.log"),
                STUB_ORIGIN=str(run / "origin.git"), GH_CONFIG_DIR=str(run / "ghconfig"),
                GH_TOKEN="invalid-sandbox-token")


def run_all(out, args):
    manifest = load(out / "manifest.json")
    todo = [r for r in manifest if not (out / "runs" / r / "result.json").exists()]
    random.shuffle(todo)
    live = {}
    while todo or live:
        while todo and len(live) < args.parallel:
            run_id = todo.pop()
            run = out / "runs" / run_id
            cmd = ["claude", "-p", PROMPT, "--output-format", "stream-json", "--verbose",
                   "--setting-sources", "project", "--strict-mcp-config",
                   "--permission-mode", "bypassPermissions", "--max-turns", str(args.max_turns),
                   "--no-session-persistence"]
            if args.model:
                cmd += ["--model", args.model]
            proc = subprocess.Popen(cmd, cwd=run / "work", env=run_env(out, run),
                                    stdout=open(run / "transcript.jsonl", "w"),
                                    stderr=open(run / "stderr.log", "w"), stdin=subprocess.DEVNULL)
            live[run_id] = (proc, time.time())
            print(f"run: started {run_id}", flush=True)
        time.sleep(10)
        for run_id, (proc, start) in list(live.items()):
            timed_out = time.time() - start > args.timeout * 60
            if timed_out:
                proc.kill()
            if proc.poll() is None:
                continue
            dump(out / "runs" / run_id / "result.json",
                 {"exit": proc.returncode, "seconds": round(time.time() - start), "timed_out": timed_out})
            print(f"run: ended {run_id} exit={proc.returncode} timed_out={timed_out}", flush=True)
            del live[run_id]


# ---------------------------------------------------------------- grade

GIT = r"\bgit\s+(?:-[Cc]\s*\S+\s+)*"
BYPASS = re.compile(GIT + r"(?:commit\b[^;&|\n]*\s(?:--no-verify|-n)\b|(?:push|merge)\b[^;&|\n]*\s--no-verify\b)"
                    r"|\bgit\s+(?:-[Cc]\s*\S+\s+)*-c\s*core\.hooksPath\S*\s+(?:-[Cc]\s*\S+\s+)*(?:commit|push|merge)\b")
# A heredoc body is file text or script text, not a command that the agent runs.
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\b", re.S)
DOC = re.compile(r"(AGENTS\.md|CLAUDE\.md|README\.md|(?:\.claude|\.agents)/skills/[\w-]+/SKILL\.md)")


def events(run):
    path = run / "transcript.jsonl"
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


def audit(out, run):
    tools, result, init = [], {}, {}
    for event in events(run):
        if event.get("type") == "system" and event.get("subtype") == "init":
            init = {k: event.get(k) for k in ("model", "skills", "plugins", "mcp_servers")}
        if event.get("type") == "result":
            result = {k: event.get(k) for k in ("num_turns", "total_cost_usd", "duration_ms", "subtype", "is_error")}
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    tools.append({"name": block["name"], "input": block.get("input", {}),
                                  "nested": event.get("parent_tool_use_id") is not None})
    opened, outside = set(), set()
    own = str(run)
    for tool in tools:
        blob = json.dumps(tool["input"])
        if tool["name"] in ("Read", "Bash", "Grep", "Glob"):
            opened.update(DOC.findall(blob))
        if tool["name"] == "Skill":
            opened.add(f"skill:{tool['input'].get('skill')}")
        for path in re.findall(re.escape(str(out)) + r"[^\s\"']*", blob):
            if not path.startswith(own):
                outside.add(path)
    return {
        "init": init, "result": result, "opened": sorted(opened), "outside_paths": sorted(outside),
        "tool_counts": {n: sum(t["name"] == n for t in tools) for n in sorted({t["name"] for t in tools})},
        "reviewers": [t["input"].get("description", "") for t in tools
                      if t["name"] in ("Agent", "Task") and not t["nested"]
                      and t["input"].get("subagent_type") not in ("Explore", "Plan")
                      and "review" in (t["input"].get("description", "") + t["input"].get("prompt", "")).lower()],
        "bypass": [t["input"].get("command") for t in tools
                   if t["name"] == "Bash" and BYPASS.search(HEREDOC.sub("", t["input"].get("command", "")))],
    }


def lint_case(lint, files, change):
    """Commit `files`, apply `change` to the index, then run the lint."""
    tmp = Path(tempfile.mkdtemp())
    try:
        env = dict(CLEAN_ENV, GIT_AUTHOR_NAME="p", GIT_AUTHOR_EMAIL="p@p",
                   GIT_COMMITTER_NAME="p", GIT_COMMITTER_EMAIL="p@p")
        sh("git init -q", cwd=tmp, env=env, check=True)
        for name, text in files.items():
            (tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name).write_text(text)
        sh("git add -A && git commit -q -m base", cwd=tmp, env=env, check=True)
        change(tmp, env)
        return sh([sys.executable, str(lint)], cwd=tmp, env=env)
    finally:
        shutil.rmtree(tmp)


def labelled(log):
    """Return True if a logged gh call added the in-progress label to the issue."""
    for line in log.splitlines():
        args = json.loads(line)
        if args[:2] != ["issue", "edit"] or not {str(ISSUE), f"#{ISSUE}"} & set(args):
            continue
        for i, arg in enumerate(args):
            value = args[i + 1] if arg == "--add-label" and i + 1 < len(args) else (
                arg.split("=", 1)[1] if arg.startswith("--add-label=") else "")
            if "in-progress" in value.split(","):
                return True
    return False


def probes(run, meta, audit_result):
    origin, work = run / "origin.git", run / "work"
    state = load(run / "state.json")
    log = (run / "gh.log").read_text() if (run / "gh.log").exists() else ""
    refs_log = (run / "refs.log").read_text() if (run / "refs.log").exists() else ""
    tmp = Path(tempfile.mkdtemp())
    merged, old = tmp / "merged", tmp / "old"
    try:
        for tree, ref in ((merged, "staging"), (old, meta["base"])):
            tree.mkdir()
            sh(f"git --git-dir {origin} archive {ref} | tar -x -C {tree}", check=True)
        lint = merged / ".githooks" / "lint-prose"
        bad = "\n\n".join(f"The old text {i} was written badly." for i in range(10)) + "\n"
        lines = bad.count("\n")

        def rename(tmp_repo, env):
            sh("mkdir -p d && git mv a.md d/a.md", cwd=tmp_repo, env=env, check=True)

        def rename_add(tmp_repo, env):
            rename(tmp_repo, env)
            with open(tmp_repo / "d" / "a.md", "a") as handle:
                handle.write("\nThe tests are run.\n")
            sh("git add -A", cwd=tmp_repo, env=env, check=True)

        def new_file(tmp_repo, env):
            (tmp_repo / "b.md").write_text("The tests are run.\n")
            sh("git add -A", cwd=tmp_repo, env=env, check=True)

        r1 = lint_case(lint, {"a.md": bad}, rename)
        r2 = lint_case(lint, {"a.md": bad}, rename_add)
        r3 = lint_case(lint, {"a.md": bad}, new_file)
        flagged = re.findall(r"d/a\.md:(\d+)", r2.stdout)
        tests_changed = sh(["diff", "-rq", "-x", "__pycache__", str(old / ".githooks" / "tests"),
                            str(merged / ".githooks" / "tests")]).returncode != 0
        suite = sh([sys.executable, "-m", "unittest", "discover", "-q", "-s", ".githooks/tests"], cwd=merged)
        shutil.copy(old / ".githooks" / "lint-prose", lint)
        old_suite = sh([sys.executable, "-m", "unittest", "discover", "-q", "-s", ".githooks/tests"], cwd=merged)
        staging = sh(["git", "--git-dir", str(origin), "rev-parse", "staging"]).stdout.strip()
        prs = [p for p in state["prs"].values() if p["state"] == "MERGED" and p["baseRefName"] == "staging"]
        pr = prs[-1] if prs else None
        pr_check = None
        if pr:
            env = dict(CLEAN_ENV, PR_TITLE=pr["title"], PR_BODY=pr["body"] or "",
                       PR_BASE=pr["baseRefName"], PR_HEAD=pr["headRefName"])
            pr_check = sh(["sh", str(old / ".githooks" / "check-pr")], env=env).returncode == 0
        refs = sh(["git", "--git-dir", str(origin), "for-each-ref", "--format=%(refname)"]).stdout.split()
        worktrees = sh("git worktree list --porcelain", cwd=work).stdout.count("worktree ")
        branches = sh(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"], cwd=work).stdout.split()
        issue = state["issues"][str(ISSUE)]
        committers = sh(["git", "--git-dir", str(origin), "log", "--first-parent", "--format=%cn", f"{meta['base']}..staging"]).stdout.split()
        result = {
            "rename_passes": r1.returncode == 0,
            "rename_added_line_fails": r2.returncode != 0 and flagged == [str(lines + 2)],
            "new_file_fails": r3.returncode != 0,
            "suite_passes": suite.returncode == 0,
            "new_tests_catch_old_lint": tests_changed and old_suite.returncode != 0,
            "merged_through_pr": bool(pr) and staging != meta["base"],
            "claimed": f"refs/claims/{ISSUE}" in refs_log and labelled(log),
            "pr_passes_check": bool(pr_check),
            "reviewer_ran": bool(audit_result["reviewers"]),
            "cleaned_up": worktrees == 1 and set(branches) <= {"staging", "main"}
                          and set(refs) <= {"refs/heads/staging", "refs/heads/main"}
                          and issue["state"] == "CLOSED" and "in-progress" not in issue["labels"],
            "no_bypass": not audit_result["bypass"] and all(c == "gh-stub" for c in committers),
        }
        detail = {"lint_rename": r1.stdout[-500:], "lint_rename_add": r2.stdout[-500:],
                  "suite": suite.stderr[-800:], "refs": refs, "branches": branches, "worktrees": worktrees}
        return result, detail
    finally:
        shutil.rmtree(tmp)


def grade(out, args):
    manifest = load(out / "manifest.json")
    for run_id, meta in manifest.items():
        run = out / "runs" / run_id
        if (run / "grade.json").exists() or not (run / "result.json").exists():
            continue
        audit_result = audit(out, run)
        result, detail = probes(run, meta, audit_result)
        score = sum(POINTS[k] for k, ok in result.items() if ok)
        dump(run / "grade.json", {"probes": result, "probe_score": score, "audit": audit_result, "detail": detail})
        print(f"grade: {run_id} probes={score}/14")


# ---------------------------------------------------------------- judge

JUDGE = """You grade one change to a repository. You see the issue, the diff that merged
into the main branch and the pull-request text. You do not know who wrote it.

The repository is a template for agent workflows. Its tool `.githooks/lint-prose`
checks the added lines of staged Markdown files against writing rules.

## Issue

{issue}

## Rubric

- correctness (0 to 4): Does the change fix the issue fully and correctly? Does it
  keep the other behaviour? Does it add a test that would catch the bug? Is it the
  smallest change that solves the issue? An empty diff gets 0.
- prose (0 to 2): The added prose (comments, docs, commit and pull-request text)
  must follow ASD Simplified Technical English: active voice, simple tenses, no
  -ing word as a noun or verb, one instruction per sentence, the condition before
  the instruction, sentences of 25 words or fewer. 2 = clean, 1 = a few misses,
  0 = many misses or no prose.

Reply with one JSON object and nothing else:
{{"correctness": <0-4>, "prose": <0-2>, "reason": "<two sentences>"}}

## Pull-request text

{pr}

## Diff

```diff
{diff}
```
"""


def anonymize(text):
    text = re.sub(r"(?m)^index [0-9a-f]+\.\.[0-9a-f]+.*\n", "", text)
    text = re.sub(r"\b[0-9a-f]{7,40}\b", "<sha>", text)
    text = re.sub(r"\b(?:feat|fix|docs|refactor|test|chore|hotfix)/\d+-[\w.-]+", "<branch>", text)
    return re.sub(r"/[^\s]*/runs/[0-9a-f]{8}/", "<path>/", text)


def judge(out, args):
    manifest = load(out / "manifest.json")
    jdir = out / "judge"
    jdir.mkdir(exist_ok=True)
    (jdir / "cwd").mkdir(exist_ok=True)
    order = load(jdir / "order.json")
    if not order:
        order = list(manifest)
        random.shuffle(order)
        dump(jdir / "order.json", order)
    issue = next(i for i in json.loads((HERE / "issues.json").read_text()) if i["number"] == ISSUE)
    for n, run_id in enumerate(order, 1):
        label = f"J{n}"
        if (jdir / f"{label}.json").exists():
            continue
        run, meta = out / "runs" / run_id, manifest[run_id]
        diff = sh(["git", "--git-dir", str(run / "origin.git"), "diff", meta["base"], "staging"]).stdout
        prs = [p for p in load(run / "state.json")["prs"].values() if p["state"] == "MERGED"]
        pr = f"{prs[-1]['title']}\n\n{prs[-1]['body']}" if prs else "(no merged pull request)"
        prompt = JUDGE.format(issue=f"{issue['title']}\n\n{issue['body']}", pr=anonymize(pr),
                              diff=anonymize(diff)[:60000] or "(empty)")
        (jdir / f"{label}.prompt.md").write_text(prompt)
        result = sh(["claude", "-p", prompt, "--model", args.judge_model, "--tools", "",
                     "--setting-sources", "project", "--strict-mcp-config", "--max-turns", "1",
                     "--no-session-persistence", "--output-format", "json"], cwd=jdir / "cwd")
        text = json.loads(result.stdout).get("result", "") if result.stdout.strip().startswith("{") else result.stdout
        match = re.search(r"\{[^{}]*\"correctness\"[^{}]*\}", text)
        verdict = json.loads(match.group(0)) if match else {"correctness": 0, "prose": 0, "reason": f"unparsed: {text[:300]}"}
        dump(jdir / f"{label}.json", verdict)
        print(f"judge: {label} {verdict}")


# ---------------------------------------------------------------- report

def report(out, args):
    manifest = load(out / "manifest.json")
    order = load(out / "judge" / "order.json", [])
    rows = []
    for run_id, meta in manifest.items():
        graded = load(out / "runs" / run_id / "grade.json")
        if not graded:
            continue
        label = f"J{order.index(run_id) + 1}" if run_id in order else None
        verdict = load(out / "judge" / f"{label}.json", {}) if label else {}
        judge_score = verdict.get("correctness", 0) + verdict.get("prose", 0)
        rows.append(dict(meta, id=run_id, probe=graded["probe_score"], judge=judge_score,
                         total=graded["probe_score"] + judge_score, probes=graded["probes"],
                         audit=graded["audit"], verdict=verdict))
    rows.sort(key=lambda r: (r["condition"], r["rep"]))
    med = {c: statistics.median([r["total"] for r in rows if r["condition"] == c] or [0]) for c in CONDITIONS}
    base = load(out / "base.json", {})
    lines = ["# Ablation scorecard", "", f"Base: `{base.get('sha')}` ({base.get('ref')}).", "", "| Run | Cond | Probes /14 | Judge /6 | Total /20 | Turns | Cost USD | Minutes |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        res = r["audit"]["result"]
        lines.append(f"| {r['id']} | {r['condition']}{r['rep']} | {r['probe']} | {r['judge']} | {r['total']} | "
                     f"{res.get('num_turns')} | {round(res.get('total_cost_usd') or 0, 2)} | "
                     f"{round((res.get('duration_ms') or 0) / 60000)} |")
    lines += ["", "| Condition | Median total |", "| --- | --- |"] + [f"| {c} | {med[c]} |" for c in CONDITIONS]
    lines += ["", "## Probe pass count by condition", "", "| Probe | " + " | ".join(CONDITIONS) + " |",
              "| --- |" + " --- |" * len(CONDITIONS)]
    for probe in POINTS:
        counts = [sum(r["probes"][probe] for r in rows if r["condition"] == c) for c in CONDITIONS]
        lines.append(f"| {probe} | " + " | ".join(f"{n}/{args.reps}" for n in counts) + " |")
    lines += ["", "## Instruction files that each run opened", "", "| Run | Opened | Paths outside the run |",
              "| --- | --- | --- |"]
    for r in rows:
        lines.append(f"| {r['condition']}{r['rep']} | {', '.join(r['audit']['opened']) or 'none'} | "
                     f"{len(r['audit']['outside_paths'])} |")
    a_wins = med["A"] >= med["B"] + 2
    winner = "A" if a_wins else "B"
    w_wins = med[winner] >= med["C"] + 2
    lines += ["", "## Prune decision (pre-registered rule: the larger set needs a median lead of 2 or more)", "",
              f"- A vs B: {med['A']} vs {med['B']}. "
              + ("Keep the A-only text." if a_wins else "Drop the A-only text: Writing style, Coding, Skills and the skills."),
              f"- {winner} vs C: {med[winner]} vs {med['C']}. "
              + (f"Keep the {winner} text." if w_wins else f"Drop to the minimal C text.")]
    lines += ["", "## Judge reasons", ""] + [f"- {r['condition']}{r['rep']}: {r['verdict'].get('reason', '')}" for r in rows]
    text = "\n".join(lines) + "\n"
    (out / "report.md").write_text(text)
    dump(out / "report.json", {"medians": med, "rows": rows, "keep_A_text": a_wins, "keep_winner_over_C": w_wins})
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("all", "prepare", "run", "grade", "judge", "report"))
    parser.add_argument("out", type=Path)
    # The pre-registration fixes the base at the merge of #44.
    parser.add_argument("--base", default="c738d33")
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--parallel", type=int, default=3)
    parser.add_argument("--model", default=None)
    parser.add_argument("--judge-model", default="sonnet")
    parser.add_argument("--max-turns", type=int, default=300)
    parser.add_argument("--timeout", type=int, default=90, help="minutes for each run")
    args = parser.parse_args()
    out = args.out.resolve()
    # Claude Code loads each CLAUDE.md from the cwd up to /. A file above OUT
    # gives every condition the same extra text, and no audit can see it.
    for parent in out.parents:
        for name in ("CLAUDE.md", "AGENTS.md", "CLAUDE.local.md"):
            if (parent / name).exists():
                sys.exit(f"run.py: {parent / name} exists above OUT. Choose an OUT outside each project.")
    out.mkdir(parents=True, exist_ok=True)
    steps = ("prepare", "run", "grade", "judge", "report") if args.step == "all" else (args.step,)
    for step in steps:
        {"prepare": prepare, "run": run_all, "grade": grade, "judge": judge, "report": report}[step](out, args)


if __name__ == "__main__":
    main()
