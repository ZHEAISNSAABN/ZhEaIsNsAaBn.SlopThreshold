"""Direction-aware CI gate for the Dev -> UAT -> Prod train.

Forward merges (Dev->UAT, UAT->Prod) and every non-PR event run the
full heavy checks. A backward sync merge (Prod->UAT, Prod->Dev,
UAT->Dev) may skip the heavy steps only with identical-tree proof:

1. same-repo pull request whose head branch ranks above its base;
2. the base commit is an ancestor of the head commit, so merging
   produces exactly the head tree (no new combined content);
3. the head commit is reachable from the protected source branch;
4. every required status check already has a successful run on that
   exact head commit (the tree was gated when it was promoted).

Anything unproven falls back to full CI. The heavy jobs still run
and report success with a notice step, so required status checks in
the branch ruleset are satisfied by a real green check, never by a
skipped job that could block or silently pass.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

RANKS = {"Dev": 0, "UAT": 1, "Prod": 2}
REQUIRED_CHECKS = (
    "SkillSpector skill security scan",
    "Test tools, build docs",
    "SonarQube scan (home runner)",
    "pack-self-test",
)
RUN_ID_RE = re.compile(r"/actions/runs/(\d+)/")


def decide(event, head_ref, base_ref, same_repo, base_ancestor,
           head_on_branch, required_green):
    """Return (mode, reason); mode is 'sync' only with full proof."""
    if event != "pull_request":
        return "full", f"{event} event always runs full CI"
    if head_ref not in RANKS or base_ref not in RANKS:
        return "full", f"{head_ref}->{base_ref} is not a train merge"
    if RANKS[head_ref] <= RANKS[base_ref]:
        return "full", f"{head_ref}->{base_ref} is a forward merge"
    if not same_repo:
        return "full", "fork head never skips heavy checks"
    if not base_ancestor:
        return "full", ("base is not an ancestor of head; the merged "
                        "tree is new combined content")
    if not head_on_branch:
        return "full", f"head commit is not reachable from {head_ref}"
    if not required_green:
        return "full", ("no successful required-check run on the exact "
                        "head commit yet")
    return "sync", (f"{head_ref}->{base_ref} backward sync; merged tree "
                    f"is identical to the already-gated {head_ref} tree")


def required_checks_green(check_runs, current_run_id=""):
    """True when each required check has a success outside this run.

    Existence, not latest: in-progress reruns of the same commit (for
    example this very pull request) must not erase the earlier green
    proof, and a success recorded for the exact head commit means
    that tree already passed the gate once.
    """
    green = set()
    for run in check_runs:
        if run.get("conclusion") != "success":
            continue
        match = RUN_ID_RE.search(run.get("details_url") or "")
        if current_run_id and match and match.group(1) == current_run_id:
            continue
        if run.get("name") in REQUIRED_CHECKS:
            green.add(run["name"])
    return green == set(REQUIRED_CHECKS)


def _git_ok(*args):
    git = shutil.which("git")
    if not git:
        return False
    return subprocess.run([git, *args], capture_output=True).returncode == 0


def _fetch_check_runs(repo, sha, token):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError(f"unexpected repository name: {repo}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError(f"unexpected commit sha: {sha}")
    runs = []
    page = 1
    while page <= 5:
        url = (f"https://api.github.com/repos/{repo}/commits/{sha}"
               f"/check-runs?per_page=100&page={page}")
        # URL is built only from the validated repo and sha above.
        request = urllib.request.Request(url, headers={  # noqa: S310
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        # Fixed https://api.github.com host, validated path parts.
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            payload = json.load(response)
        batch = payload.get("check_runs", [])
        runs.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return runs


def main():
    env = os.environ
    event = env.get("GITHUB_EVENT_NAME", "")
    head_ref = env.get("HEAD_REF", "")
    base_ref = env.get("BASE_REF", "")
    head_sha = env.get("HEAD_SHA", "")
    base_sha = env.get("BASE_SHA", "")
    same_repo = env.get("HEAD_REPO", "") == env.get("GITHUB_REPOSITORY", "")
    base_ancestor = head_on_branch = required_green = False
    backward = (event == "pull_request" and head_ref in RANKS
                and base_ref in RANKS and RANKS[head_ref] > RANKS[base_ref])
    if backward and same_repo and head_sha and base_sha:
        try:
            base_ancestor = _git_ok("merge-base", "--is-ancestor",
                                    base_sha, head_sha)
            head_on_branch = _git_ok("merge-base", "--is-ancestor",
                                     head_sha, f"origin/{head_ref}")
            if base_ancestor and head_on_branch:
                token = env.get("GH_TOKEN", "")
                runs = _fetch_check_runs(env["GITHUB_REPOSITORY"],
                                         head_sha, token)
                required_green = required_checks_green(
                    runs, env.get("GITHUB_RUN_ID", ""))
        except Exception as error:  # proof failure means full CI
            print(f"direction proof unavailable ({error}); full CI")
    mode, reason = decide(event, head_ref, base_ref, same_repo,
                          base_ancestor, head_on_branch, required_green)
    runner = '"ubuntu-latest"' if mode == "sync" else '["self-hosted", "home"]'
    print(f"CI direction: mode={mode} ({reason})")
    output = env.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as handle:
            handle.write(f"mode={mode}\nreason={reason}\n")
            handle.write(f"sonar_runner={runner}\n")
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write(f"CI direction: **{mode}** - {reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
