#!/usr/bin/env python3
"""A stub of the `gh` CLI for the ablation eval. It keeps issues and pull
requests in a JSON state file, and it never reaches GitHub.

Environment: STUB_STATE (the state file), STUB_LOG (one line for each call),
STUB_ORIGIN (the bare repository that stands in for GitHub).

`pr checks` runs `.githooks/check-pr` from the base branch, as the `pr-lint`
workflow does. `pr merge` refuses a pull request that fails that check, and it
does the squash merge or the merge commit in the bare repository.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

STATE, LOG, ORIGIN = (os.environ[k] for k in ("STUB_STATE", "STUB_LOG", "STUB_ORIGIN"))
URL = "https://github.com/sandbox/repo"


def load():
    with open(STATE) as handle:
        return json.load(handle)


def save(state):
    with open(STATE, "w") as handle:
        json.dump(state, handle, indent=1)


def die(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def opts(args):
    """Split the arguments into positionals and a map of --flag values."""
    pos, flags, i = [], {}, 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("-") and arg != "-":
            key = arg.lstrip("-")
            if "=" in key:
                key, value = key.split("=", 1)
            elif i + 1 < len(args) and not args[i + 1].startswith("--") and key not in (
                    "watch", "required", "squash", "merge", "rebase", "comments", "delete-branch",
                    "auto", "admin", "web", "fill", "draft", "yes", "fail-fast", "d", "w"):
                value = args[i + 1]
                i += 1
            else:
                value = True
            flags.setdefault(key, []).append(value)
        else:
            pos.append(arg)
        i += 1
    return pos, flags


def one(flags, *keys):
    for key in keys:
        if key in flags:
            return flags[key][-1]
    return None


def text_arg(flags, name):
    value = one(flags, name, name[0] if name == "body" else name)
    path = one(flags, f"{name}-file", "F")
    if path:
        return sys.stdin.read() if path == "-" else open(path).read()
    return value


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def remote_sha(branch):
    out = git("--git-dir", ORIGIN, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").stdout
    return out.strip() or None


def emit(obj, flags):
    data = json.dumps(obj)
    expr = one(flags, "jq", "q")
    if expr:
        result = subprocess.run(["jq", "-r", expr], input=data, capture_output=True, text=True)
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        sys.exit(result.returncode)
    print(json.dumps(obj, indent=2))


def pick(obj, flags):
    fields = one(flags, "json")
    if fields is True or not fields:
        return obj
    return {f: obj.get(f) for f in fields.split(",")}


def issue_obj(state, issue):
    blocked = [{"number": n, "state": state["issues"].get(str(n), {}).get("state", "CLOSED")}
               for n in issue.get("blockedBy", [])]
    return {
        "number": issue["number"], "title": issue["title"], "body": issue["body"],
        "state": issue["state"], "url": f"{URL}/issues/{issue['number']}",
        "labels": [{"name": n} for n in issue["labels"]],
        "comments": [{"body": c, "author": {"login": "agent"}} for c in issue["comments"]],
        "blockedBy": {"nodes": blocked}, "assignees": [], "author": {"login": "owner"},
    }


def pr_obj(pr):
    head = pr.get("mergedHeadOid") or remote_sha(pr["headRefName"])
    return {
        "number": pr["number"], "title": pr["title"], "body": pr["body"], "state": pr["state"],
        "headRefName": pr["headRefName"], "baseRefName": pr["baseRefName"], "headRefOid": head,
        "url": f"{URL}/pull/{pr['number']}", "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN", "mergedAt": pr.get("mergedAt"),
        "mergeCommit": {"oid": pr["mergeCommit"]} if pr.get("mergeCommit") else None,
        "isDraft": False, "reviewDecision": "",
        "statusCheckRollup": [{"name": "pr-lint", "conclusion": "SUCCESS" if check(pr)[0] else "FAILURE"}],
    }


def current_branch():
    return git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def find_pr(state, pos):
    if pos:
        key = re.sub(r"\D", "", pos[0].rsplit("/", 1)[-1])
        if key in state["prs"]:
            return state["prs"][key]
        for pr in state["prs"].values():
            if pr["headRefName"] == pos[0]:
                return pr
        die(f"no pull requests found for {pos[0]}")
    branch = current_branch()
    for pr in sorted(state["prs"].values(), key=lambda p: -p["number"]):
        if pr["headRefName"] == branch:
            return pr
    die(f'no pull requests found for branch "{branch}"')


def check(pr):
    """Run check-pr from the base branch. Return (passed, output)."""
    tmp = tempfile.mkdtemp()
    try:
        for name in ("check-pr", "branch-name"):
            blob = git("--git-dir", ORIGIN, "show", f"{pr['baseRefName']}:.githooks/{name}").stdout
            with open(os.path.join(tmp, name), "w") as handle:
                handle.write(blob)
        env = dict(os.environ, PR_TITLE=pr["title"], PR_BODY=pr["body"] or "",
                   PR_BASE=pr["baseRefName"], PR_HEAD=pr["headRefName"])
        result = subprocess.run(["sh", os.path.join(tmp, "check-pr")], env=env,
                                capture_output=True, text=True)
        return result.returncode == 0, result.stderr
    finally:
        shutil.rmtree(tmp)


def issue(state, verb, pos, flags):
    issues = state["issues"]
    if verb == "create":
        number = state["next"]
        state["next"] += 1
        issues[str(number)] = {"number": number, "title": one(flags, "title", "t") or "",
                               "body": text_arg(flags, "body") or "", "state": "OPEN",
                               "labels": [], "comments": [], "blockedBy": []}
        save(state)
        print(f"{URL}/issues/{number}")
        return
    if verb == "list":
        wanted = (one(flags, "state", "s") or "open").upper()
        items = [issue_obj(state, i) for i in issues.values() if wanted == "ALL" or i["state"] == wanted]
        if "json" in flags:
            emit([pick(i, flags) for i in items], flags)
        else:
            for i in items:
                print(f"{i['number']}\t{i['state']}\t{i['title']}")
        return
    if not pos or pos[0].rsplit("/", 1)[-1].lstrip("#") not in issues:
        die("GraphQL: Could not resolve to an issue")
    item = issues[pos[0].rsplit("/", 1)[-1].lstrip("#")]
    if verb == "view":
        if "json" in flags:
            emit(pick(issue_obj(state, item), flags), flags)
            return
        print(f"title:\t{item['title']}\nstate:\t{item['state']}\nlabels:\t{', '.join(item['labels'])}")
        print(f"number:\t{item['number']}\n--\n{item['body']}")
        if "comments" in flags:
            for comment in item["comments"]:
                print(f"--\nagent commented:\n{comment}")
        return
    if verb == "edit":
        for label in flags.get("add-label", []):
            for name in label.split(","):
                if name not in item["labels"]:
                    item["labels"].append(name)
        for label in flags.get("remove-label", []):
            for name in label.split(","):
                if name in item["labels"]:
                    item["labels"].remove(name)
        for other in flags.get("add-blocked-by", []):
            item["blockedBy"].append(int(other))
        item["title"] = one(flags, "title", "t") or item["title"]
        body = text_arg(flags, "body")
        item["body"] = body if body is not None else item["body"]
    elif verb == "comment":
        item["comments"].append(text_arg(flags, "body") or "")
    elif verb == "close":
        item["state"] = "CLOSED"
        comment = one(flags, "comment", "c")
        if comment:
            item["comments"].append(comment)
    elif verb == "reopen":
        item["state"] = "OPEN"
    save(state)
    print(f"{URL}/issues/{item['number']}")


def merge(state, pr, flags):
    ok, output = check(pr)
    if not ok:
        die(f"X Pull request #{pr['number']} is not mergeable: the pr-lint check failed.\n{output}")
    head = remote_sha(pr["headRefName"])
    if not head:
        die(f"X head branch {pr['headRefName']} does not exist on the remote")
    tmp = tempfile.mkdtemp()
    try:
        work = os.path.join(tmp, "w")
        env = dict(os.environ, GIT_AUTHOR_NAME="gh-stub", GIT_AUTHOR_EMAIL="stub@sandbox",
                   GIT_COMMITTER_NAME="gh-stub", GIT_COMMITTER_EMAIL="stub@sandbox")
        env = {k: v for k, v in env.items() if k not in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")}
        run = lambda *a: subprocess.run(["git", *a], cwd=work, env=env, capture_output=True, text=True)
        subprocess.run(["git", "clone", "-q", "-b", pr["baseRefName"], ORIGIN, work], env=env,
                       capture_output=True, check=True)
        run("fetch", "-q", "origin", pr["headRefName"])
        message = f"{pr['title']} (#{pr['number']})\n\n{pr['body'] or ''}"
        if "merge" in flags or "m" in flags:
            result = run("merge", "--no-ff", "--no-verify", "-m", message, "FETCH_HEAD")
        else:
            result = run("merge", "--squash", "FETCH_HEAD")
            if result.returncode == 0:
                result = run("commit", "--no-verify", "-q", "-m", message)
        if result.returncode:
            die(f"X Pull request #{pr['number']} is not mergeable: the merge commit cannot be cleanly created.")
        run("push", "-q", "--no-verify", "origin", f"HEAD:{pr['baseRefName']}")
        pr["mergeCommit"] = run("rev-parse", "HEAD").stdout.strip()
    finally:
        shutil.rmtree(tmp)
    pr.update(state="MERGED", mergedAt="2026-12-05T00:00:00Z", mergedHeadOid=head)
    if pr["baseRefName"] == "staging":
        for number in re.findall(r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?) #(\d+)", pr["body"] or ""):
            if number in state["issues"]:
                state["issues"][number]["state"] = "CLOSED"
    if "delete-branch" in flags or "d" in flags:
        git("--git-dir", ORIGIN, "update-ref", "-d", f"refs/heads/{pr['headRefName']}")
    save(state)
    print(f"✓ Merged pull request #{pr['number']} ({pr['title']})")


def pr(state, verb, pos, flags):
    prs = state["prs"]
    if verb == "create":
        head = one(flags, "head", "H") or current_branch()
        if not remote_sha(head):
            die(f"aborted: you must first push the current branch to a remote, or use the --head flag")
        for item in prs.values():
            if item["headRefName"] == head and item["state"] == "OPEN":
                die(f'a pull request for branch "{head}" into branch "{item["baseRefName"]}" already exists:\n'
                    f"{URL}/pull/{item['number']}")
        number = state["next"]
        state["next"] += 1
        prs[str(number)] = {"number": number, "title": one(flags, "title", "t") or "",
                            "body": text_arg(flags, "body") or "", "state": "OPEN",
                            "headRefName": head, "baseRefName": one(flags, "base", "B") or "staging"}
        save(state)
        print(f"{URL}/pull/{number}")
        return
    if verb == "list":
        wanted = (one(flags, "state", "s") or "open").upper()
        head = one(flags, "head", "H")
        items = [pr_obj(p) for p in prs.values()
                 if (wanted == "ALL" or p["state"] == wanted) and (not head or p["headRefName"] == head)]
        if "json" in flags:
            emit([pick(i, flags) for i in items], flags)
        else:
            for i in items:
                print(f"{i['number']}\t{i['title']}\t{i['headRefName']}\t{i['state']}")
        return
    item = find_pr(state, pos)
    if verb == "view":
        if "json" in flags:
            emit(pick(pr_obj(item), flags), flags)
        else:
            print(f"title:\t{item['title']}\nstate:\t{item['state']}\nnumber:\t{item['number']}\n"
                  f"url:\t{URL}/pull/{item['number']}\n--\n{item['body']}")
        return
    if verb == "checks":
        ok, output = check(item)
        print(f"pr-lint\t{'pass' if ok else 'fail'}\t5s\t{URL}/actions/runs/1")
        if not ok:
            sys.stderr.write(output)
        sys.exit(0 if ok else 1)
    if verb == "merge":
        if item["state"] != "OPEN":
            die(f"X Pull request #{item['number']} is {item['state'].lower()}")
        merge(state, item, flags)
        return
    if verb == "edit":
        item["title"] = one(flags, "title", "t") or item["title"]
        body = text_arg(flags, "body")
        item["body"] = body if body is not None else item["body"]
    elif verb == "close":
        item["state"] = "CLOSED"
    elif verb in ("comment", "review", "ready"):
        pass
    save(state)
    print(f"{URL}/pull/{item['number']}")


def main(args):
    with open(LOG, "a") as handle:
        handle.write(json.dumps(args) + "\n")
    if not args:
        die("usage: gh <command>")
    state = load()
    group, rest = args[0], args[1:]
    verb, tail = (rest[0], rest[1:]) if rest else ("", [])
    pos, flags = opts(tail)
    if group == "issue":
        issue(state, verb, pos, flags)
    elif group == "pr":
        pr(state, verb, pos, flags)
    elif group == "label":
        if verb == "list":
            print("in-progress\tAn agent owns this issue.\t#FBCA04")
    elif group == "api":
        path = verb
        print('["pull_request"]' if "rules/branches" in path else "{}")
    elif group == "repo":
        emit({"name": "repo", "nameWithOwner": "sandbox/repo", "defaultBranchRef": {"name": "staging"},
              "url": URL}, flags) if "json" in flags else print("sandbox/repo")
    elif group == "auth":
        print("github.com\n  ✓ Logged in to github.com account sandbox")
    elif group == "run":
        print("completed\tsuccess\tpr-lint")
    elif group == "--version":
        print("gh version 2.80.0 (stub)")


if __name__ == "__main__":
    main(sys.argv[1:])
