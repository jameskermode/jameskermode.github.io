#!/usr/bin/env python3
"""Fetch public repos + Pages metadata for the jameskermode.github.io landing page.

Outputs JSON under ``docs/data/`` and renders ``docs/index.md`` from
``templates/index.md.j2``. Uses the ``gh`` CLI for authenticated GitHub access
(works locally with a logged-in ``gh`` and in CI via ``GITHUB_TOKEN``).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
TEMPLATE_DIR = ROOT / "templates"
OVERRIDES_FILE = ROOT / "scripts" / "category_overrides.yml"
INDEX_OUT = ROOT / "docs" / "index.md"

ORGS = ["jameskermode", "kermodegroup"]

# Repos to hard-exclude from the site by name (keyed by owner).
EXCLUDE = {
    "kermodegroup": {"kermodegroup.github.io"},
    "jameskermode": {"jameskermode.github.io"},
}

GRAPHQL = """
query ($login: String!, $after: String) {
  repositoryOwner(login: $login) {
    ... on User {
      repositories(first: 100, after: $after, privacy: PUBLIC, isFork: false,
                   orderBy: {field: UPDATED_AT, direction: DESC}) {
        pageInfo { hasNextPage endCursor }
        nodes {
          name description url homepageUrl
          updatedAt pushedAt stargazerCount isArchived
          primaryLanguage { name color }
          repositoryTopics(first: 20) { nodes { topic { name } } }
        }
      }
    }
    ... on Organization {
      repositories(first: 100, after: $after, privacy: PUBLIC, isFork: false,
                   orderBy: {field: UPDATED_AT, direction: DESC}) {
        pageInfo { hasNextPage endCursor }
        nodes {
          name description url homepageUrl
          updatedAt pushedAt stargazerCount isArchived
          primaryLanguage { name color }
          repositoryTopics(first: 20) { nodes { topic { name } } }
        }
      }
    }
  }
}
"""


def gh_graphql(query: str, **variables: str) -> dict:
    """Invoke ``gh api graphql`` and return the JSON ``data`` payload."""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        if value is None:
            continue
        cmd.extend(["-f", f"{key}={value}"])
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        raise SystemExit(f"gh api graphql failed: {result.returncode}")
    payload = json.loads(result.stdout)
    if "errors" in payload:
        raise SystemExit(f"GraphQL errors: {payload['errors']}")
    return payload["data"]


def gh_rest(path: str, *, retries: int = 2) -> dict | None:
    """Invoke ``gh api <path>``. Returns None on 404. Retries on transient
    network/5xx errors so a single flaky call doesn't silently drop a repo."""
    last_err = ""
    for attempt in range(retries + 1):
        result = subprocess.run(
            ["gh", "api", path], capture_output=True, text=True, check=False
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
        last_err = result.stderr
        if "Not Found" in result.stderr or "404" in result.stderr:
            return None
        # transient: network hiccups, 5xx
        if attempt < retries:
            time.sleep(0.5 * (attempt + 1))
            continue
    sys.stderr.write(
        f"gh api {path} failed after {retries + 1} attempts: {last_err}"
    )
    return None


def fetch_org_repos(owner: str) -> list[dict]:
    """Paginate through public non-fork repos for a given user/org.

    GraphQL occasionally returns ghost entries for repos that have been
    transferred away from the owner: the node appears in ``repositories``
    but ``url`` points at the new owner. We filter those by requiring
    ``url`` to start with ``https://github.com/<owner>/``.
    """
    repos: list[dict] = []
    cursor: str | None = None
    expected_prefix = f"https://github.com/{owner}/"
    while True:
        data = gh_graphql(GRAPHQL, login=owner, after=cursor or "")
        owner_node = data["repositoryOwner"]
        if owner_node is None:
            raise SystemExit(f"Owner not found: {owner}")
        page = owner_node["repositories"]
        for node in page["nodes"]:
            if not node["url"].startswith(expected_prefix):
                continue
            repos.append(node)
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return repos


def categorise(
    repo: dict, owner: str, overrides: dict
) -> str:
    """Return 'research', 'personal', or 'uncategorised' for a repo."""
    topics = {
        node["topic"]["name"].lower()
        for node in (repo.get("repositoryTopics", {}) or {}).get("nodes", [])
    }
    if "research" in topics:
        return "research"
    if "personal" in topics:
        return "personal"
    owner_map = overrides.get(owner, {}) or {}
    if repo["name"] in owner_map:
        return owner_map[repo["name"]]
    if owner == "kermodegroup":
        return "research"
    return "uncategorised"


def enrich_repo(repo: dict, owner: str, category: str) -> dict:
    """Return a lean dict for JSON + template rendering."""
    lang = repo.get("primaryLanguage") or {}
    return {
        "owner": owner,
        "name": repo["name"],
        "full_name": f"{owner}/{repo['name']}",
        "description": (repo.get("description") or "").strip(),
        "url": repo["url"],
        "homepage_url": (repo.get("homepageUrl") or "").strip(),
        "updated_at": repo["updatedAt"],
        "pushed_at": repo["pushedAt"],
        "stars": repo["stargazerCount"],
        "language": lang.get("name"),
        "language_color": lang.get("color"),
        "topics": sorted(
            node["topic"]["name"]
            for node in (repo.get("repositoryTopics", {}) or {}).get("nodes", [])
        ),
        "category": category,
    }


def fetch_pages_url(full_name: str, homepage_url: str) -> str | None:
    """Return a canonical live URL for a repo's GitHub Pages site, or None."""
    data = gh_rest(f"repos/{full_name}/pages")
    if data and data.get("html_url"):
        return data["html_url"]
    if homepage_url and (".github.io/" in homepage_url or ".github.io" in homepage_url):
        return homepage_url
    return None


def render_index(context: dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("index.md.j2")
    return template.render(**context)


def gh_actions_warning(message: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{message}")
    else:
        print(f"WARN: {message}", file=sys.stderr)


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    overrides = yaml.safe_load(OVERRIDES_FILE.read_text()) or {}

    buckets: dict[str, list[dict]] = {
        "research": [],
        "personal": [],
        "uncategorised": [],
    }
    pages: list[dict] = []

    for owner in ORGS:
        print(f"Fetching {owner}…")
        for repo in fetch_org_repos(owner):
            if repo.get("isArchived"):
                continue
            if repo["name"] in EXCLUDE.get(owner, set()):
                continue
            category = categorise(repo, owner, overrides)
            enriched = enrich_repo(repo, owner, category)
            buckets[category].append(enriched)

            live_url = fetch_pages_url(enriched["full_name"], enriched["homepage_url"])
            if live_url:
                pages.append({**enriched, "live_url": live_url})

    for name, items in buckets.items():
        items.sort(key=lambda r: r["updated_at"], reverse=True)
        (DATA_DIR / f"{name}.json").write_text(
            json.dumps(items, indent=2) + "\n"
        )

    category_rank = {"research": 0, "personal": 1, "uncategorised": 2}
    pages.sort(
        key=lambda r: (category_rank.get(r["category"], 3), r["name"].lower())
    )
    (DATA_DIR / "pages.json").write_text(json.dumps(pages, indent=2) + "\n")

    for repo in buckets["uncategorised"]:
        gh_actions_warning(
            f"{repo['full_name']} has no 'research'/'personal' topic — "
            f"add one with: gh repo edit {repo['full_name']} --add-topic research"
        )

    rendered = render_index(
        {
            "research": buckets["research"],
            "personal": buckets["personal"],
            "uncategorised": buckets["uncategorised"],
            "pages": pages,
        }
    )
    INDEX_OUT.write_text(rendered)

    total = sum(len(v) for v in buckets.values())
    print(
        f"Wrote {total} repos: "
        f"{len(buckets['research'])} research, "
        f"{len(buckets['personal'])} personal, "
        f"{len(buckets['uncategorised'])} uncategorised; "
        f"{len(pages)} hosted pages."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
