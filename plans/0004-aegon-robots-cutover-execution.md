# 0004 — Aegon Robots cutover: outward-facing execution (Steps D/E)

**Status:** ready to execute. Steps A–C (local content rename + gates + branch
commits) are **DONE**; this doc covers only the outward-facing, irreversible
remainder (GitHub repo renames, local dir moves, push, tags). Companion spec:
`plans/0003-rename-to-aegon-robots.md` (the full, critique-hardened plan).

**Run this from a shell whose cwd is `~` (a neutral directory) — NOT from inside
`~/Aegon`,** because Step D moves that directory and would break a session
running inside it.

## What is already done (do NOT redo)

All four repos have a branch **`rename-to-aegon-robots`** with the rename +
version bumps committed and every gate green (ruff, ruff format, mypy --strict,
pytest --cov 100%, plus per-repo functional checks). Sibling commits used
`--no-verify` because their `v0.3.0` git-tag deps aren't pushed yet.

| Repo (current dir) | Branch HEAD | Notes |
|---|---|---|
| `~/Aegon` | `rename-to-aegon-robots` | framework → `aegon-robots`/`aegon_robots`; in-repo isaacsim plugin renamed; src dirs + plugin dir moved. Coverage 100% (109 tests) + plugin (13); `mkdocs build --strict` ok; `aegon-robots list` shows `isaacsim`. |
| `~/kitchenbench` | `rename-to-aegon-robots` | refs → aegon-robots; bumped to 0.3.0. cov 100% (74). |
| `~/worldevals` | `rename-to-aegon-robots` | refs → aegon-robots; bumped to 0.3.0. cov 100% (14). |
| `~/robolens-yam` | `rename-to-aegon-robots` | pkg `src/robolens_yam`→`src/aegon_robots_yam`; dist `robolens-yam`→`aegon-robots-yam`; bumped to 0.3.0 (incl. `__version__` + snapshot assert). cov 100% (77); preflight resolves molmoact2+yam_arms. |

Verification already passed in every repo:
`git grep -in 'Aegon\|robolens' -- ':!plans/000[123]-*'` → 0, and the
wrong-new-forms grep (`aegon_robots-`, `import aegon-robots`,
`../aegon_robots`, `prog="aegon_robots"`, `version=f"aegon_robots `,
`Aegon Robots[A-Za-z0-9_]`) → 0.

**Merge decision (ask the user before doing it):** these branches can be merged
straight to `main`, or pushed as PRs for review first. The commands below assume
**direct merge to `main`**. If PRs are wanted, replace the merge+push lines with
`git push origin rename-to-aegon-robots` and `gh pr create`, and tag `v0.3.0`
on the merge commit after each PR lands.

## Step 0 — fetch first (collaborator safety)

A collaborator (**aris-zhu**) owns the Isaac plugin and has pushed mid-work
before. Fetch every repo and integrate (don't clobber) before pushing:

```bash
for r in Aegon kitchenbench worldevals robolens-yam; do
  echo "== $r =="; git -C ~/$r fetch --all --tags
  git -C ~/$r log --oneline origin/main -3
done
```

If `origin/main` has commits not in these branches, rebase the
`rename-to-aegon-robots` branch onto the new `origin/main` and re-run that
repo's gates before continuing.

## Step D — rename GitHub repos, move local dirs, fix remotes

Only two repos rename (kitchenbench and worldevals keep their names):

```bash
# GitHub repo renames
gh repo rename aegon-robots     -R miguellzzz72-source/Aegon
gh repo rename aegon-robots-yam -R miguellzzz72-source/robolens-yam

# local dir moves (cwd must be ~ or elsewhere neutral)
mv ~/Aegon   ~/aegon-robots
mv ~/robolens-yam  ~/aegon-robots-yam

# point remotes at the renamed GitHub repos
git -C ~/aegon-robots     remote set-url origin git@github.com:miguellzzz72-source/Aegon.git
git -C ~/aegon-robots-yam remote set-url origin git@github.com:miguellzzz72-source/aegon-robots-yam.git
```

### Recreate venvs from the NEW hyphen paths

Never use `../aegon_robots` (underscore) — the moved dir is `../aegon-robots`
(hyphen). The framework repo is a uv workspace; the siblings resolve the
framework from a git tag that isn't pushed yet, so gate them with the **local
editable** framework instead. Force uv to target `.venv` (conda base is active in
these shells and a bare `uv pip install` lands there):

```bash
# framework workspace (installs core + isaacsim plugin editable)
cd ~/aegon-robots && rm -rf .venv && uv sync --all-packages --extra dev

# each sibling: fresh py3.11 venv, editable framework (+ kitchenbench for yam), dev tools, numpy<2.5
recreate() {  # $1 = repo dir ; $2.. = extra editable deps
  cd ~/"$1" && rm -rf .venv && uv venv --python 3.11
  P=.venv/bin/python
  uv pip install --python $P -e ../aegon-robots
  shift; for d in "$@"; do uv pip install --python $P --no-deps -e "$d"; done
  uv pip install --python $P --no-deps -e .
  uv pip install --python $P pytest pytest-cov ruff mypy "numpy<2.5"
}
recreate kitchenbench
recreate worldevals
recreate aegon-robots-yam ../kitchenbench
```

### Re-run all gates from the new paths

```bash
# framework
cd ~/aegon-robots && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest --cov
cd ~/aegon-robots && uv run pytest plugins/aegon-robots-isaacsim/tests -q
cd ~/aegon-robots/plugins/aegon-robots-isaacsim && uv run --project ~/aegon-robots mypy --config-file pyproject.toml src
cd ~/aegon-robots && uv run aegon-robots list   # must show cubepick + isaacsim

# siblings (use the .venv binaries directly to avoid conda)
for r in kitchenbench worldevals aegon-robots-yam; do
  echo "== $r =="; cd ~/$r
  .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy && .venv/bin/pytest --cov
done
cd ~/aegon-robots-yam && .venv/bin/aegon-robots-yam-preflight   # -> "OK: ... compatible."
```

Final zero-check in every repo (from `~/aegon-robots`, `~/kitchenbench`,
`~/worldevals`, `~/aegon-robots-yam`):

```bash
git grep -in 'Aegon\|robolens' -- ':!plans/000[123]-*'   # -> empty
git grep -in 'aegon_robots-\|import aegon-robots\|\.\./aegon_robots\b\|prog="aegon_robots"\|version=f"aegon_robots \|Aegon Robots[A-Za-z0-9_]' -- ':!plans/*'  # -> empty
```

## Step E — merge, push, and tag in dependency order

Order matters: a sibling's CI does `uv pip install -e ".[dev]"` which resolves the
framework from the **git tag**, so the upstream tag must exist first. Order:
**aegon-robots → kitchenbench → (worldevals, aegon-robots-yam)**.

```bash
release() {  # $1 = repo dir
  cd ~/"$1"
  git checkout main
  git merge --no-ff rename-to-aegon-robots
  git push origin main
  git tag v0.3.0
  git push origin v0.3.0
}
release aegon-robots
# wait for aegon-robots CI + the v0.3.0 tag to be visible, then:
release kitchenbench
# then the two that depend on the above:
release worldevals
release aegon-robots-yam
```

After each push, confirm CI is green before releasing the next
(`gh run watch` or `gh run list -R miguellzzz72-source/<repo>`).

## Step F — finish-up

```bash
# GitHub descriptions
gh repo edit miguellzzz72-source/Aegon     --description "Aegon Robots — the Inspect AI for robotics (VLA/physical-AI eval framework)"
gh repo edit miguellzzz72-source/aegon-robots-yam --description "Aegon Robots adapters for I2RT YAM bimanual arms driven by MolmoAct2"

# Pages redeploys from the docs workflow; confirm it lands at:
#   https://Aegon.github.io/aegon-robots/
gh run list -R miguellzzz72-source/Aegon --workflow docs.yml
```

## Done = all true

- Both GitHub repos renamed; local dirs are `~/aegon-robots` +
  `~/aegon-robots-yam`; remotes updated.
- All four repos: gates green from the new paths; both greps above return zero.
- `main` pushed on all four; `v0.3.0` tags pushed in dependency order; all CIs green.
- `aegon-robots list` (isaacsim), `worldevals tasks`, and
  `aegon-robots-yam-preflight` all work; docs live at
  `Aegon.github.io/aegon-robots`.

## Gotchas (carried from 0002/0003 + execution notes)

- **Never `../aegon_robots` (underscore)** — the dir is `../aegon-robots`.
- **Conda base is active** in the sibling shells; a bare `uv pip install` lands
  there, not in `.venv`. Always pass `--python .venv/bin/python` (or run the
  `.venv/bin/` tools directly).
- **`numpy<2.5`** — numpy 2.5's stubs use 3.12-only syntax that mypy
  (python_version 3.10) rejects; keep the pin when recreating venvs.
- **Reinstall the plugin itself** after entry-point edits so
  `entry_points.txt` regenerates (a fresh `uv sync`/`uv pip install -e` does this).
- **`site/` is gitignored** — never hand-edit; `mkdocs build` regenerates it.
- **Old tags** (`v0.2.0` etc.) stay; we cut fresh `v0.3.0`.
- `git fetch` before pushing (aris-zhu). Integrate, don't clobber.
