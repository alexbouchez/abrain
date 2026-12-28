# Where abrain runs

abrain is built for Claude Code. The same repository also installs in Codex, in Cowork and in the Claude app. They do not run the same parts of a plugin, so they do not protect your workspace equally.

| | Claude Code | Codex | Cowork | Claude app (chat) |
|---|---|---|---|---|
| Skills | Yes | Yes | [Yes](https://claude.com/docs/plugins/platform-support) | [Yes](https://claude.com/docs/plugins/platform-support), without the files they point to |
| Map at the start of a session | Yes | Yes | Only with a binding on that computer | No |
| **Guard on each Notion write** | **Yes** | **Yes, once you trust the hooks** | **Only with a binding on that computer** | **No** |
| Count check on the reply | Yes | Yes | Only with a binding on that computer | No |
| Second look at the reply, off by default | Yes, with `ABRAIN_VERIFY=on` | No | Not tested | No |
| abrain's two search tools | Yes | Yes | Only when the session runs on your computer | No |
| Tested | Yes | Yes, with Codex 0.166.0, a scripted model and a stand-in for Notion | No, from the documentation | No, from the documentation |

**Where the guard does not run, the rules are only instructions.** The skills still state them, and a model can miss one. After such a session, type `/abrain:doctor` in Claude Code, or `$abrain:doctor` in Codex: it lists the rows that miss a required field and the sensitive rows open to a group. It does not find everything the guard would have refused, such as an edited timeline row.

## Codex

You need macOS, python3 3.9 or later, and the `codex` command. Build the workspace from Claude Code if you can: the commands that build one were not tried in a real Codex session.

**1. Connect Notion.** In a terminal:

```bash
codex mcp add notion --url https://mcp.notion.com/mcp
codex mcp login notion
```

If this Mac already uses abrain in Claude Code, **give the server the same name as there** (`claude mcp list` shows it). Codex then shares the binding and the search sign-in, and step 4 is done. One workspace bound under two names makes the guard refuse its writes, in both apps.

Use this server, not the Notion app of ChatGPT: the guard does not know that app's tools.

**2. Install the plugin.**

```bash
codex plugin marketplace add alexbouchez/abrain
codex plugin add abrain@alexbouchez
```

**3. Trust its hooks.** Start `codex`, type `/hooks`, read abrain's hooks and trust them. **Until you do, Codex runs none of them: no map, no guard.** Codex [asks again](https://learn.chatgpt.com/docs/hooks) when an update changes them.

**4. Connect this machine.** Type `$abrain:connect`, then run the sign-in line it ends with. Start a new session.

What differs from Claude Code:

- A command is typed `$abrain:connect`, first in the message, where these pages write `/abrain:connect`.
- Codex has no way for a hook to ask you. What the guard asks in Claude Code (a decision found in a meeting or a mail, a colleague's decision, a decision for the whole company, a document made `Validated`, wider access to a sensitive row), it refuses in Codex. A decision then stays `Proposed`, and a document `To validate`, so it cannot be marked `Sent` from there. Make that change in Notion, or in Claude Code. The same goes for what an agent does [outside what it writes alone](guard.md#on-agents): an agent that writes nothing alone writes nothing from Codex.
- `$abrain:setup` cannot show its questions. Type your choices with it: `$abrain:setup --entity "<page>" --writes projects`. It shows the summary with a code, and writes when you type the same line again with `--confirm <code>`.
- The binding folder is `~/.config/abrain`. The option that changes it is Claude Code's.
- Codex shows its model about 10,000 tokens of a page. On a longer one, over 40,000 bytes (fewer characters when it has accents), the guard refuses to replace the whole text. Codex can still change a passage it saw.
- `$abrain:setup` writes the abrain lines in `AGENTS.md` when the repository has one and no `CLAUDE.md`. Create it first: Codex does not read `CLAUDE.md`.
- Two Notion servers whose names differ only by a dash or an underscore look the same in Codex. If they are two different workspaces, the guard refuses every write to them until you rename one.

## Cowork and the Claude app

Add the marketplace `alexbouchez/abrain` from [claude.ai/customize/plugins](https://claude.com/docs/plugins/overview), and connect Notion under Connectors.

- **Cowork** loads the skills and the hooks. The hooks need the binding file that `/abrain:connect` writes. A session that runs in the cloud does not have the one on your Mac: the guard then lets everything through.
- **The Claude app** loads the skills and ignores the hooks and the search server. Use it to read and to ask. Record from Claude Code or Codex.

## Other agents

abrain's skills follow the open [Agent Skills](https://agentskills.io/specification) format, which many agents read. Its guard runs only in the hosts above.
