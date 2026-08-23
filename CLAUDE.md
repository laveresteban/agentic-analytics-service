# Working agreements

## GitHub

- GitHub account / repo owner: **laveresteban** — remotes live under
  `github.com/laveresteban/…`.

## Commits & PRs

Commit work in **small, self-contained chunks that are manageable to review**.

- One logical change per commit — a feature, fix, or refactor that stands on its
  own. Don't bundle unrelated changes.
- Keep each commit (and PR) small enough to review in one sitting. Prefer a
  series of focused commits over one large one.
- Each commit should leave the suite green (`pytest -q`). Land tests with the
  code they cover, in the same commit.
- Write clear messages: a concise imperative subject, and a body explaining
  *why* when it isn't obvious.
- Split large efforts into a stack of reviewable PRs (e.g. engine op → agent
  wiring → API endpoint → docs) rather than one sweeping PR.
