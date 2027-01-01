# Contributing

Bug reports, questions and pull requests are welcome. For a security problem, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Where things are

| File | What it holds |
|---|---|
| `hooks/start.py` | What an agent is told at the start, with the one copy of the query that gives what is around a page |
| `hooks/guard.py` | The six refusals |
| `lib/repo_map.py` | The block of a repository, read and written, and the repository's name |
| `lib/secret_shapes.py` | The shapes of a secret |
| `lib/hosts.py` | All that differs between Claude Code and Codex: the hooks, the manifests, the names of the tools |
| `skills/memory/` | How to find what is known, and how to keep what is learned |
| `skills/init/` | How to prepare a workspace and a repository, with the calls that make the databases |
| `skills/access/` | How to open a card to somebody, close it, and settle a departure |
| `skills/dreaming/` | How to go back over the day |
| `pages/` | The guide page for agents without abrain |
| `docs/` | What the README leaves out |

**The manifests and hook files are generated.** Change the table in `lib/hosts.py`, then write them again. A test fails when a file differs from the table:

```bash
python3 -I lib/hosts.py
```

## Run the tests

You need Python 3.9 or later and git: nothing to install, no Notion account, no network. They took 45 seconds on a recent Mac. GitHub runs them on macOS and Linux, with Python 3.9 and 3.14.

```bash
python3 -I -m unittest discover -s tests
```

They start the hooks as each app does and read their answers. They stand in for Notion, and say nothing about how a model follows the skills.

Then check the manifests, with Claude Code installed:

```bash
claude plugin validate --strict .
```

## Try your copy

**In Claude Code**, for one session. Your clone takes the place of the installed plugin:

```bash
claude --plugin-dir /path/to/abrain
```

**In every session**, a clone added as a local marketplace is [read where it is](https://code.claude.com/docs/en/plugins/loading#in-place-and-copied-plugins): an edit counts from the next session on, with no new version. It takes the place of the published version:

```bash
claude plugin marketplace remove alexbouchez
claude plugin marketplace add /path/to/abrain
claude plugin install abrain@alexbouchez
```

To undo it, the same lines with `alexbouchez/abrain` in place of the path.

**In Codex**, the same way:

```bash
codex plugin marketplace remove alexbouchez
codex plugin marketplace add /path/to/abrain
codex plugin add abrain@alexbouchez
```

Codex runs a copy of it. After each edit, type the last line again, start a new session and trust the hooks again in `/hooks`.

`init`, `memory` and `dreaming` write to a real Notion workspace. Try them on a page you can throw away, with invented content.

## What a pull request needs

- **One change**, with the reason for it in the description.
- **A test** that fails without the change, for code. The whole suite passes.
- **A trial**, for a change in a skill: what you asked a new session, which app and model, what it did before and after.
- **No exception for the look of a value** in the first list of `lib/secret_shapes.py`: each one let a password through. The two there hold for what stands beside it.
- **Python's standard library only**, and code that runs on Python 3.9.
- **Invented data.** Every name, id, address and figure is made up; an id is one digit repeated. `tests/test_tree.py` finds ids, home paths, e-mail addresses and tokens. It cannot recognise a client's name, so read your diff for those. If you have [gitleaks](https://github.com/gitleaks/gitleaks), run `gitleaks dir .` too.
- **The official page** for each claim about Claude Code, Codex or Notion, linked beside it.
- **Care with the names of databases and fields.** Workspaces already hold them, and the query, the refusals and the skills look for them. For a change there, say what an existing workspace has to do.
- **A line in [CHANGELOG.md](CHANGELOG.md)** when a user would notice.

**Less is more.** Each line of the start text and of a skill's description is paid in every session. Before you add one, look for one to take out. A seventh refusal needs a real case that instructions did not prevent.
