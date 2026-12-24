# Contributing

Bug reports, questions and pull requests are welcome. For a security problem, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Run the tests

You need Python 3.9 or later and nothing else: no package to install, no Notion account, no network.

```bash
python3 -m unittest discover -s lib/tests
```

The same tests in parallel, in about 20 seconds on a recent Mac. GitHub runs them this way:

```bash
python3 lib/tests/run_parallel.py
```

The tests run hundreds of hooks. Each one is a process of its own, forked from one interpreter to save its start (`lib/tests/hookrun.py`). One test starts each hook of `hooks.json` as Claude Code does; `ABRAIN_TEST_REAL_HOOKS=1` does so for all of them.

One test is marked as an expected failure. The tests stand in for Notion and for the macOS Keychain: they never reach yours.

## Try your copy in Claude Code

Start a session with your clone in place of the installed plugin. It is loaded for that session only:

```bash
claude --plugin-dir /path/to/abrain
```

After an edit, type `/reload-plugins`, or start a new session. Then check the manifests:

```bash
claude plugin validate .
```

## Codex

Codex reads `.codex-plugin/plugin.json` and `hooks/codex.json`. `hooks/codex.py` holds no rule: it puts Codex's input in Claude Code's form and calls the same hooks. When you change a matcher in `hooks/hooks.json`, the version or the description in `.claude-plugin/plugin.json`, change the Codex file too: `test_codex.py` fails until they agree. Where the `codex` command is installed, that file also runs real sessions, in a home folder of their own, with a scripted model and no account.

## Commands that write

Commands such as `/abrain:build-workspace` write to a real Notion workspace. Try them on one you can throw away, and add `--dry-run` first.

## Where things are

| Folder | What it holds |
|---|---|
| `packs/` | The shape of a workspace: databases, properties, views, wikis. The comments at the top of each file explain its keys |
| `skills/`, `reference/` | What Claude reads: the commands and skills, and the detail they point to |
| `hooks/` | The entry points Claude Code runs: the start text, the pointer line, the guard, the checks on a reply. `codex.json` and `codex.py` are Codex's |
| `lib/` | The code behind the hooks and the commands |
| `servers/` | The search server |
| `evals/` | The evaluation and its invented workspace |

## What a pull request needs

- **One change**, with the reason for it in the description.
- **A test** that fails without the change. The whole suite passes.
- **Python's standard library only**, and code that runs on Python 3.9.
- **No private data.** Every name, id, address and figure in a test, a fixture or an example is made up. Never paste a real Notion export, a real row or a real transcript, even shortened. `test_agnostic.py` catches ids, home paths, e-mail addresses and tokens; it cannot recognise a client's name, so read your diff for those.
- **Care with the packs.** Workspaces already hold the names in them. Renaming or removing a database, a property or an option breaks a live workspace: say in the description what its admin has to do. A changed pack gets a new `version`.
- **A line in [CHANGELOG.md](CHANGELOG.md)** when a user would notice the change.

What Claude reads at the start of every session has a size limit, and tests hold it. If your change adds a sentence there, look for one to remove.
