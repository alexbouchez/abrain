# Security

## Report a problem

Please do not open a public issue. Use GitHub's private reporting: on the repository's **Security** tab, choose [**Report a vulnerability**](https://github.com/alexbouchez/abrain/security/advisories/new). Only the maintainers see the report.

Say what you did, what happened, and which version of abrain and Claude Code you run. Use invented data: leave out real page contents, ids and tokens.

Fixes go into the latest version. Earlier versions are not patched.

## What the plugin can reach

**Notion, as you.** Claude reads and writes through your own Notion connection in Claude Code. The plugin's search server signs in separately, with your consent, in the browser. It talks to `mcp.notion.com` and to the sign-in addresses Notion gives it. It offers two search tools and forwards nothing else to Notion on Claude's behalf; at sign-in it also reads who you are and one page, to check that you chose the right account and workspace. The sign-in itself asks Notion for no narrower right than any MCP client gets, so treat its token as one that opens your workspace.

**The macOS Keychain.** The search sign-in is one item per workspace, under the service name `abrain-notion-search`. It holds the refresh token and the current access token. They are not written to a file. `logout` deletes the item. It does not revoke the access at Notion.

**Files on your Mac.**

- The binding files, in `~/.config/abrain`: ids, names and rights. Only your account can read them.
- The state folder, `abrain-<your user id>` in the system's temporary folder: entity names, and the text the guard needs. Keep it in a folder that is yours alone: if you point `TMPDIR` or `ABRAIN_STATE_DIR` at one other accounts can open, they may be able to read some of these files.
- Empty lock files, in `~/Library/Caches/abrain`, so that two sessions do not renew the same sign-in at once.
- In a repository where you run `/abrain:setup`: a block of lines in its instruction file, and settings in `.claude/settings.json`.

**Your `claude` command.** The plugin does not run it, unless you set `ABRAIN_VERIFY=on`. Then, after a turn that touched Notion, the second look sends the reply, your recent messages and what the session read or wrote in Notion to Claude, through your own sign-in, in a call that has no tools.

There is no telemetry and no server of the plugin's own. The full list is in [docs/privacy.md](docs/privacy.md).

## What it trusts

- **Your environment.** `ABRAIN_VERIFY_COMMAND` names a command that receives the second look's text, and `ABRAIN_SEARCH_UPSTREAM` changes the address that receives the search token. Both are there for the tests. Whoever can set your environment variables can already run code as you.
- **The guard is not an access control.** It stops an assistant's mistakes in Claude Code sessions that run this plugin. Who can open a page is decided by Notion's permissions alone. A way past the guard is a bug worth an ordinary issue, unless it exposes data.
