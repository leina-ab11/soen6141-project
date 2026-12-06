#!/usr/bin/env python3
"""
Rebuild the patch/developer-fix pairs behind verification_passing_patches.md.

For every passing run of a SINGLE-CALL technique (baseline, context,
baseline+no-test-output) the saved file in patches/ is unambiguously the patch
that passed. This script collects those, dedupes them into distinct patches,
and writes a review document pairing each with the developer's own fix, taken
from the merge commit recorded in data/candidates/candidates_csharp_pass1.csv with the same command
the harness uses for localisation.

feedback and sample are excluded on purpose: they write one file per attempt or
per draw, and data/results/results_csharp.csv does not record which one won, so including
them would mean guessing which edit caused the pass.

    python src/analysis/verify_passing_patches.py                 # fetch fixes, write the review
    python src/analysis/verify_passing_patches.py --no-fetch      # reuse devfix/ if already fetched

The verdicts themselves live in verification_passing_patches.md. They were made
by reading the pairs this script produces, not by this script.
"""

import argparse
import collections
import csv
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = pathlib.Path(__file__).resolve().parents[2]


DEVFIX = ROOT / "data/devfix"
BARE = ROOT / "data/devfix" / ".bare"
OUT = ROOT / "docs/review_passing_patches.md"

SINGLE_CALL = {
    "baseline": "baseline",
    "context": "context",
    "baseline+no-test-output": "baseline_no-test-output",
}

truthy = lambda v: str(v).strip().lower() in ("1", "true", "yes")
safe = lambda s: re.sub(r"[^A-Za-z0-9._-]+", "-", s)
norm = lambda s: "\n".join(l.rstrip() for l in s.strip().splitlines())


def load_parser():
    spec = importlib.util.spec_from_file_location("rx", ROOT / "src/experiments/run_experiments.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def passing_patches(rx):
    """Distinct patches behind the passing single-call runs."""
    rows = [r for r in csv.DictReader((ROOT / "data/results/results_csharp.csv").open(encoding="utf-8"))
            if truthy(r["passed"]) and r["technique"] in SINGLE_CALL]
    edits = collections.defaultdict(lambda: {"runs": [], "file": None})
    for r in rows:
        stem = (f"csharp_{r['repo'].replace('/', '__')}_{r['pr_number']}"
                f"_{safe(r['model'])}_{safe(SINGLE_CALL[r['technique']])}")
        f = ROOT / "data/patches" / (stem + ".txt")
        if not f.exists():
            print(f"  missing patch file: {stem}.txt", file=sys.stderr)
            continue
        blocks, _ = rx.parse_blocks(f.read_text(encoding="utf-8", errors="replace"))
        sig = tuple((norm(s), norm(rep)) for s, rep in blocks)
        key = (r["repo"], r["pr_number"], sig)
        edits[key]["runs"].append(f"{r['model']}/{r['technique']}")
        edits[key]["file"] = f.name
    return rows, edits


def merge_commits(instances):
    """merge_commit sha per instance, from the mining output."""
    out = {}
    for name in (str(ROOT / "data/candidates/candidates_csharp_pass1.csv"), str(ROOT / "data/candidates/candidates_csharp_pass2.csv")):
        path = ROOT / name
        if not path.exists():
            continue
        for r in csv.DictReader(path.open(encoding="utf-8")):
            if (r["repo"], r["pr_number"]) in instances:
                out[(r["repo"], r["pr_number"])] = r["merge_commit"]
    return out


def fetch_fixes(shas):
    """Fetch just each merge commit and its parent, and save the source diff."""
    DEVFIX.mkdir(exist_ok=True)
    BARE.mkdir(parents=True, exist_ok=True)
    for (repo, pr), sha in sorted(shas.items()):
        slug = repo.replace("/", "_")
        work = BARE / slug
        if not (work / ".git").exists():
            subprocess.run(["git", "init", "-q", str(work)], check=True)
            subprocess.run(["git", "-C", str(work), "remote", "add", "origin",
                            f"https://github.com/{repo}"], check=True)
        r = subprocess.run(["git", "-C", str(work), "fetch", "-q", "--depth=2",
                            "origin", sha], capture_output=True, text=True)
        if r.returncode:
            print(f"  fetch failed {repo}#{pr}: {r.stderr.strip()[:120]}", file=sys.stderr)
            continue
        # First-parent diff: the same form run_experiments.changed_lines() uses.
        d = subprocess.run(["git", "-C", str(work), "diff", f"{sha}~1", sha],
                           capture_output=True, text=True)
        (DEVFIX / f"{slug}_{pr}.diff").write_text(d.stdout, encoding="utf-8")
        print(f"  {repo}#{pr}  {len(d.stdout.splitlines())} diff lines")


def source_only(diff_text):
    """Drop test-file hunks; the model never sees or edits them."""
    keep, lines = True, []
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            keep = "test" not in line.lower()
        if keep:
            lines.append(line)
    return "\n".join(lines)


def write_review(edits):
    groups = collections.defaultdict(list)
    for (repo, pr, sig), v in edits.items():
        groups[(repo, pr)].append((sig, v))
    with OUT.open("w", encoding="utf-8") as fh:
        fh.write("# Passing patches against the developer's fix\n\n")
        fh.write("Generated by src/analysis/verify_passing_patches.py. Verdicts are in "
                 "verification_passing_patches.md.\n")
        for (repo, pr), ps in sorted(groups.items()):
            fh.write(f"\n\n## {repo}#{pr} — {len(ps)} distinct passing patch(es)\n")
            f = DEVFIX / f"{repo.replace('/', '_')}_{pr}.diff"
            fh.write("\n### Developer fix\n\n```diff\n")
            fh.write(source_only(f.read_text(encoding="utf-8", errors="replace"))
                     if f.exists() else "(not fetched)")
            fh.write("\n```\n")
            for i, (sig, v) in enumerate(sorted(ps, key=lambda x: -len(x[1]["runs"])), 1):
                fh.write(f"\n### Model patch {i} — {len(v['runs'])} run(s): "
                         f"{', '.join(sorted(set(v['runs'])))}\n")
                for search, replace in sig:
                    fh.write(f"\n```\n--- SEARCH\n{search}\n--- REPLACE\n{replace}\n```\n")
    print(f"\nwrote {OUT.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true",
                    help="reuse devfix/ instead of fetching from GitHub")
    args = ap.parse_args()

    rx = load_parser()
    rows, edits = passing_patches(rx)
    instances = {(k[0], k[1]) for k in edits}
    print(f"passing single-call runs: {len(rows)}")
    print(f"distinct patches:         {len(edits)}")
    print(f"instances:                {len(instances)}")

    if not args.no_fetch:
        shas = merge_commits(instances)
        missing = instances - set(shas)
        if missing:
            print(f"  no merge_commit recorded for: {sorted(missing)}", file=sys.stderr)
        print("\nfetching developer fixes:")
        fetch_fixes(shas)

    write_review(edits)
    json.dump(
        [{"repo": k[0], "pr": k[1],
          "blocks": [{"search": s, "replace": r} for s, r in k[2]],
          "runs": sorted(set(v["runs"])), "file": v["file"]}
         for k, v in sorted(edits.items(), key=lambda x: (x[0][0], x[0][1]))],
        (ROOT / "data/analysis/passing_patches.json").open("w", encoding="utf-8"), indent=1)
    print("wrote data/analysis/passing_patches.json")


if __name__ == "__main__":
    main()
