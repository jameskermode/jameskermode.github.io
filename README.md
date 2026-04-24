# jameskermode.github.io

Personal landing page at <https://jameskermode.github.io/>, built with
[Zensical](https://zensical.org/) and deployed via GitHub Pages.

The Research, Personal projects, and Hosted demos sections on the site are
**generated automatically** from the public repos under
[`jameskermode/`](https://github.com/jameskermode) and
[`kermodegroup/`](https://github.com/kermodegroup).

## How categorisation works

Each repo is sorted into one of two lists using GitHub repository topics:

- topic `research` → Research section
- topic `personal` → Personal projects section

If a repo has neither, `scripts/category_overrides.yml` provides a fallback
mapping. Repos under `kermodegroup/` default to Research. Anything still
unclassified appears under *"Recently added — not yet categorised"* and the
build surfaces a GitHub Actions warning with the repo name.

To classify a new repo, run:

```sh
gh repo edit <owner>/<repo> --add-topic research   # or --add-topic personal
```

The daily scheduled rebuild will pick it up on the next run.

## Local development

```sh
uv sync                               # install zensical + deps from uv.lock
uv run python scripts/fetch_github.py # generate docs/index.md + docs/data/*.json
uv run zensical serve                 # preview at http://localhost:8000
```

`docs/index.md` is a build artefact and is gitignored — it is re-rendered
from `templates/index.md.j2` every time `fetch_github.py` runs.

## One-off topic bootstrap

`scripts/bootstrap_topics.py` suggests topics for existing repos from
keyword heuristics and applies them via `gh repo edit`:

```sh
uv run python scripts/bootstrap_topics.py --dry-run   # review the table
uv run python scripts/bootstrap_topics.py             # apply with prompt
```

## Deployment

`.github/workflows/deploy.yml` rebuilds and deploys on:

- push to `main`
- daily cron at 06:00 UTC
- manual `workflow_dispatch`

GitHub Pages → Source must be set to **GitHub Actions** (one-time setting
in the repo's `Settings → Pages`).
