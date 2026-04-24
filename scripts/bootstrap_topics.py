#!/usr/bin/env python3
"""One-off tool to propose and apply ``research`` / ``personal`` topics.

Heuristics classify existing repos by name/description keywords. Run with
``--dry-run`` first, review the table, then rerun without ``--dry-run`` (or
with ``--yes``) to apply via ``gh repo edit``.

Usage:
    uv run python scripts/bootstrap_topics.py --dry-run
    uv run python scripts/bootstrap_topics.py --yes
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

ORGS = ["jameskermode", "kermodegroup"]

RESEARCH_PATTERNS = [
    r"\bMLIP\b", r"\bACE\b", r"\bASE\b", r"\bLAMMPS\b", r"\bDFT\b",
    r"atomist", r"potential", r"interatomic", r"dislocation", r"dislocs",
    r"quantum", r"ab initio", r"molecular", r"materials",
    r"wrap", r"fortran", r"julia", r"marimo", r"notebook",
    r"finite element", r"FEM\b", r"solver", r"lennard.?jones", r"neighbour",
    r"polynomial", r"orthogonal", r"experiments", r"regression",
    r"aps", r"LaTeX", r"manuscript", r"grading", r"moderation",
]
PERSONAL_PATTERNS = [
    r"advent", r"advent.of.code", r"game", r"rocket", r"drill",
    r"lander", r"monster", r"fire", r"plotter", r"brachiograph",
    r"times.?table", r"solar", r"home.assistant",
]


def compile_patterns(patterns: list[str]) -> re.Pattern:
    return re.compile("|".join(patterns), re.IGNORECASE)


RESEARCH_RE = compile_patterns(RESEARCH_PATTERNS)
PERSONAL_RE = compile_patterns(PERSONAL_PATTERNS)


def gh_json(*args: str) -> object:
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)
    return json.loads(result.stdout)


def classify(text: str) -> tuple[str | None, str]:
    """Return (suggested_topic, reason) or (None, reason) if no match."""
    personal_hit = PERSONAL_RE.search(text)
    research_hit = RESEARCH_RE.search(text)
    if personal_hit and not research_hit:
        return "personal", f"matches /{personal_hit.group(0)}/"
    if research_hit and not personal_hit:
        return "research", f"matches /{research_hit.group(0)}/"
    if research_hit and personal_hit:
        # research keywords tend to be more specific; prefer research on tie
        return "research", (
            f"matches both /{research_hit.group(0)}/ and "
            f"/{personal_hit.group(0)}/ — preferring research"
        )
    return None, "no keyword match"


def fetch_repos(owner: str) -> list[dict]:
    data = gh_json(
        "repo", "list", owner,
        "--visibility", "public",
        "--no-archived",
        "--limit", "100",
        "--json", "name,description,isFork,repositoryTopics",
    )
    return [r for r in data if not r.get("isFork")]


def existing_topic_of_interest(topics_node: object) -> str | None:
    if not topics_node:
        return None
    names = {
        t.get("name", "").lower()
        for t in topics_node if isinstance(t, dict)
    }
    if "research" in names:
        return "research"
    if "personal" in names:
        return "personal"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print the suggestion table and exit without modifying repos.",
    )
    parser.add_argument(
        "--yes", action="store_true",
        help="Apply without interactive prompt (useful for scripts).",
    )
    parser.add_argument(
        "--only", choices=["research", "personal"],
        help="Limit application to one category (still prints full table).",
    )
    args = parser.parse_args()

    rows: list[tuple[str, str, str, str]] = []  # (full_name, current, suggested, reason)
    for owner in ORGS:
        for repo in fetch_repos(owner):
            full_name = f"{owner}/{repo['name']}"
            current = existing_topic_of_interest(repo.get("repositoryTopics")) or "—"
            text = f"{repo['name']} {repo.get('description') or ''}"
            suggested, reason = classify(text)
            rows.append((full_name, current, suggested or "—", reason))

    name_width = max(len(r[0]) for r in rows)
    header = (
        f"{'repo':<{name_width}}  {'current':<9}  {'suggested':<9}  reason"
    )
    print(header)
    print("-" * len(header))
    for full_name, current, suggested, reason in rows:
        print(f"{full_name:<{name_width}}  {current:<9}  {suggested:<9}  {reason}")

    to_apply = [
        (full, suggested) for (full, current, suggested, _) in rows
        if suggested in ("research", "personal")
        and current != suggested
        and (args.only is None or suggested == args.only)
    ]
    print()
    print(f"{len(to_apply)} repo(s) would be updated.")

    if args.dry_run:
        return 0

    if not to_apply:
        return 0

    if not args.yes:
        resp = input("Apply these changes? [y/N] ").strip().lower()
        if resp != "y":
            print("Aborted.")
            return 1

    for full_name, topic in to_apply:
        print(f"gh repo edit {full_name} --add-topic {topic}")
        subprocess.run(
            ["gh", "repo", "edit", full_name, "--add-topic", topic],
            check=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
