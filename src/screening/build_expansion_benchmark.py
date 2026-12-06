#!/usr/bin/env python3
"""
Build the expanded C# benchmark for the replication run.

The selection rule is fixed BEFORE any model is run, and it does not look
at any outcome. That is the only property that matters: an instance set
chosen after seeing which instances pass is not a benchmark, it is a
result dressed up as one.

Rule, in order:

  1. Drop release PRs. A PR titled with a version number bundles many
     changes; there is no single defect for a model to repair.
  2. Drop reverts. The "bug" a revert fixes is the previous PR, not a
     defect in released code, so the fail-to-pass oracle is measuring
     something else.
  3. Drop signature-duplicates - same test files, same source files and
     same changed-line count. These are a PR and its backport to a
     maintenance branch; keeping both counts one bug twice.
  4. Cap every project at 6 instances, most recently merged first, so no
     single project dominates the arm.
  5. Carry the frozen data/screening/benchmark_frozen.csv instances through unchanged.

Output: data/screening/benchmark_expansion_draft.csv, in data/screening/benchmark_frozen.csv's schema.
"""
import csv, re, collections
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


CAP = 6
RELEASE = re.compile(r"^\s*[\w.]*\s*v?\d+\.\d+(\.\d+)?\s*$", re.I)
REVERT = re.compile(r"^\s*revert\b", re.I)

SCHEMA = ["lang", "repo", "pr_number", "title", "body", "closes_issue",
          "issue_title", "source_files", "lines_changed", "url", "verdict",
          "why", "checked", "merge_commit", "test_files",
          "source_lines_changed", "merged_at"]

new = [r for r in csv.DictReader(open(str(ROOT / "data/validation/validated_csharp_pass2.csv"), newline="", encoding="utf-8"))
       if (r.get("repo") or "").strip()]
print(f"input: {len(new)} validated instances")

dropped = []

# 1 + 2 - release PRs and reverts
keep = []
for r in new:
    t = r["title"]
    if RELEASE.match(t):
        dropped.append((r, "release PR - bundles many changes, no single defect"))
    elif REVERT.match(t):
        dropped.append((r, "revert - the oracle's 'bug' is the previous PR, "
                           "not a defect in released code"))
    else:
        keep.append(r)

# 3 - signature duplicates, keep the lower PR number (the original, not the backport)
sig = collections.defaultdict(list)
for r in keep:
    sig[(r["test_files"], r["source_files"], r["source_lines_changed"])].append(r)
deduped = []
for group in sig.values():
    if len(group) == 1:
        deduped.append(group[0])
        continue
    group.sort(key=lambda r: int(r["pr_number"]))
    deduped.append(group[0])
    for r in group[1:]:
        dropped.append((r, f"identical change set to #{group[0]['pr_number']} "
                           "(backport) - would count one bug twice"))

# 4 - cap per project, most recent first
by_repo = collections.defaultdict(list)
for r in deduped:
    by_repo[r["repo"]].append(r)
selected = []
for repo, rs in by_repo.items():
    rs.sort(key=lambda r: r["merged_at"], reverse=True)
    selected += rs[:CAP]
    for r in rs[CAP:]:
        dropped.append((r, f"over the {CAP}-per-project cap "
                           "(kept the most recently merged)"))

print(f"\ndropped {len(dropped)}:")
for r, why in sorted(dropped, key=lambda x: x[0]["repo"]):
    print(f"  {r['repo'].split('/')[-1]}#{r['pr_number']:>5}  {why}")

# 5 - carry the frozen benchmark through
frozen = list(csv.DictReader(open(str(ROOT / "data/screening/benchmark_frozen.csv"), newline="", encoding="utf-8")))
out = [r for r in frozen]

for r in selected:
    out.append({
        "lang": "csharp", "repo": r["repo"], "pr_number": r["pr_number"],
        "title": r["title"], "body": "", "closes_issue": "", "issue_title": "",
        "source_files": r["source_files"],
        "lines_changed": r["source_lines_changed"],
        "url": r["url"], "verdict": "pending-screen",
        "why": "validated fail-to-pass; bug-vs-feature screen outstanding",
        "checked": "", "merge_commit": r["merge_commit"],
        "test_files": r["test_files"],
        "source_lines_changed": r["source_lines_changed"],
        "merged_at": r["merged_at"]})

with open(str(ROOT / "data/screening/benchmark_expansion_draft.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=SCHEMA, extrasaction="ignore")
    w.writeheader()
    w.writerows(out)

cs = [r for r in out if r["lang"] == "csharp"]
py = [r for r in out if r["lang"] == "python"]
print(f"\n-> data/screening/benchmark_expansion_draft.csv: {len(cs)} C# + {len(py)} Python")
print("\nC# arm by project:")
for repo, n in collections.Counter(r["repo"] for r in cs).most_common():
    print(f"  {n:3d} ({100*n/len(cs):4.1f}%)  {repo}")
post = sum(1 for r in cs if r["merged_at"][:7] >= "2026-06")
print(f"\npost-cutoff (merged 2026-06+): {post}/{len(cs)}  "
      f"-> gives a pre/post contamination check within the arm")
