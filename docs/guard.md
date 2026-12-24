# The guard

The guard is a [`PreToolUse` hook](https://code.claude.com/docs/en/hooks#pretooluse-decision-control). It runs before each Notion write that Claude makes, in every connected workspace. It reads the call, the binding, the pack, and what the session has read so far. It never calls Notion.

It has three answers: let the call through, ask you, or refuse it with the reason and the fix. Claude reads the refusal and corrects its call. If the guard cannot run, [the call is blocked](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails).

Reading and searching are never restricted.

- [Before any write](#before-any-write)
- [On an entity page](#on-an-entity-page)
- [On evidence, decisions and facts](#on-evidence-decisions-and-facts)
- [On wiki pages](#on-wiki-pages)
- [On your own pages](#on-your-own-pages)
- [On access](#on-access)
- [On agents](#on-agents)
- [In any text](#in-any-text)
- [On the databases themselves](#on-the-databases-themselves)
- [When it asks you](#when-it-asks-you)
- [What it does not cover](#what-it-does-not-cover)

## Before any write

| Refused | The fix it gives |
|---|---|
| The session loaded neither `ingest` nor `remember`, and no abrain command that writes was typed | Load the skill, follow its steps, send the call again |
| It rewrites, moves or deletes a page this session never read, or adds a page under one | Fetch it first |
| The last fetch was cut because the page is too long | Claude saw only its first lines. The compiled truth of an entity page is the one exception: Claude can read it in the file the fetch was saved to, and rewrite it by quoting it whole |
| The row is in the Trash | A person restores it |
| The write goes to a database the binding does not know, or carries an id of the other workspace | Use the right connection |
| A page with no parent | Name where it goes |
| A required field is missing, or a row links to no entity | Fill it. The catch-all row takes what has no home |
| A value that is not in a closed list, or a property the pack does not declare | Use a declared one |
| A new row or entity page whose `Written by` is not `Agent` | Set `Agent`, also when the page reports your words. A registered agent names itself in `Agent` too. See [who wrote a page](workspace.md#who-wrote-a-page) |
| Writing `Written by: Person`, or changing `Written by` on a page that exists | Leave it. `Person` is your own mark: you set it, or correct a wrong one, in Notion |

A subagent writes with the skills its parent session loaded.

## On an entity page

| Refused | Why |
|---|---|
| Replacing the whole page | Its layout and views would go with it. Only the compiled truth is rewritten |
| A compiled truth over 2,048 bytes | It has to stay readable at a glance. The refusal says how many bytes to cut, and each read or edit of the section says how much room is left |
| Moving the page, or sending it to the Trash | Its history would be lost. A page is retired, not deleted |
| Restoring an old version, turning the page into a Notion skill | These change the text without passing through the guard |

## On evidence, decisions and facts

| Refused | Why |
|---|---|
| Editing a timeline row (its `Compiled?` box and its access excepted) | A record that can change proves nothing. A new row corrects it |
| A timeline row with no source | Nobody could check it |
| A timeline row that says "maybe", "probably", "I think", "to verify" | A doubt belongs in Facts & Beliefs, as a hunch. English and French words are known. In the row's text, words between quotes are not checked; the title always is |
| A second timeline row in one session for the same source and entity | One event, one row |
| A decision without `Scope` or `Why` | Someone would read it as a rule for every case |
| Rewriting an accepted decision. The session that created it may still fill its `Supersedes` or `Evidence`, while empty | A new decision replaces it |
| Moving or deleting one of these rows, or restoring an old version of it | The record would change without a trace |
| Marking a decision or a fact superseded before its replacement exists | The current value would be lost |
| Any other change to an active fact, except retracting it or settling a bet | The old value stays readable |
| An Agent Memory row that does not enter as `To validate`, or has no scope or agent | A person validates what other agents will follow |

## On wiki pages

| Refused | Why |
|---|---|
| Creating or rewriting a page without a `Sources` section that links something | Lasting knowledge has to be checkable |
| Creating or rewriting a page without the line `Written by: Agent` | It says who wrote the page, where a wiki page can say it |
| An edit that removes, changes or adds a `Written by` line, or writes `Written by: Person` | The line may be yours |
| Replacing the whole text of a page that has no `Written by` line | The page may be yours. Claude changes the sentence concerned |

This covers the company's main wiki, the wikis recorded in the binding, and pages under an entity page.

## On your own pages

A page of your own is a wiki page, or any page outside the databases, that says `Written by: Person` when Claude reads it. See [what is yours, what is Claude's](workspace.md#what-is-yours-what-is-claudes).

| Refused | The fix it gives |
|---|---|
| Changing its text or its title | Propose the change with `notion-create-suggested-edit`. You accept or refuse it in Notion |
| Restoring an old version, turning it into a Notion skill, adding a meeting note to it, sending it to the Trash | You do it in Notion |

On any page, whoever wrote it:

| Refused | Why |
|---|---|
| Accepting a suggested edit | You accept, in Notion. The guard sees the call, not your choice. In Claude Code's bypass mode, a question from the guard may not reach you either |
| A suggested edit that would be refused as a direct edit: a secret, a page this session never read, a timeline row, a `Written by` line | Once accepted, it would be the same edit |

## On access

In a company workspace:

| Refused | Why |
|---|---|
| A sensitive row whose `Access` holds the company group | See [who sees a row](workspace.md#who-sees-a-row) |
| A row marked `HR and pay`, unless the workspace owner's session writes it | Pay and reviews are the owner's to record |
| Changing `Access` on a row the session has not read | It could widen a private row by accident |
| A phone number in the text of a row that more than one person can read | It belongs in the person's contact fields |
| A row outside the Confidential register that links to it | The link alone would reveal that the record exists |
| A person or a group written in a form Notion does not accept | The refusal gives the right form |

## On agents

An agent is a repository registered with [`/abrain:setup`](commands.md#abrainsetup).

| Refused | Who can change it |
|---|---|
| Any write by an agent that is not `Enabled` | A person, on its row in the Agents registry |
| A write to a database outside its `May write` | The same |
| A row wider than its `Highest level` | The same |
| A row that others can read, written by an agent this Mac does not know yet | `/abrain:connect` |
| A registered agent changing its own rights | The same |

After a change in the registry, `/abrain:connect` brings it to this Mac.

## In any text

These shapes are refused wherever they appear in a write:

- private keys, API tokens, JSON web tokens, and anything written like `api_key: ...` or `password: ...`;
- card numbers, IBANs and account numbers;
- French and US social security numbers, tax reference numbers;
- door codes, and a number that follows `PIN code`, `code PIN` or `PIN` in capitals.

The refusal names the field and the word beside the match, with the value masked: `text, near « door code •••• »`. It never prints the value.

It recognises shapes, not meaning. A secret written in an unusual way gets through.

## On the databases themselves

| Refused | Instead |
|---|---|
| Creating a database of the pack, or changing its properties | Only `/abrain:build-workspace`, `/abrain:module` and `/abrain:add-entity-type` do that |
| Deleting one, or converting it to a Notion meetings database | A person does it in the app |
| Writing to a database whose module is off | The admin turns it on with `/abrain:module` |

## When it asks you

Two writes are put to you, with the reason:

- a decision whose scope is the whole company, or the whole workspace;
- adding someone to the `Access` of a sensitive row.

## What it does not cover

- **Edits made in the Notion app.** The guard is in Claude Code.
- **Other AI tools**, and Claude Code sessions where the plugin is off.
- **Notion's Custom Agents.** Claude can start one, and that agent then writes inside Notion with its own rights. The guard does not see it.
- **Who asked.** When you ask Claude to change your own page, the guard still has it proposed. Claude may reject a suggestion; it is told to reject only its own, or one you say to reject.
- **A page you have not marked**, or marked after Claude last read it in the session.
- **Comments, attachments, folders, favourites, calendar events.** They do not change a page's text, so they pass.
- **Who wrote a page outside this structure.** Claude is told to end it with the line `Written by: Agent`; nothing checks it.
- **Whether a sentence is true.** It checks shape, sources and access. The [second look](how-it-works.md#the-second-look) compares the reply with what was read, and can miss things too.
- **Who can really open a page.** It reads the `Access` property. Notion's sharing settings decide.

It is a safety net for an assistant that means well. It is not a security boundary against someone who wants to get around it. To report a hole, see [SECURITY.md](../SECURITY.md).
