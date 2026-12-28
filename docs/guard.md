# The guard

The guard is a [`PreToolUse` hook](https://code.claude.com/docs/en/hooks#pretooluse-decision-control). It runs before each Notion write that Claude makes, in every connected workspace. It reads the call, the binding, the pack, and what the session has read so far. It never calls Notion.

It has three answers: let the call through, ask you, or refuse it with the reason and the fix. Claude reads the refusal and corrects its call. If the guard cannot run, [the call is blocked](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails).

Reading and searching are never restricted.

The guard is on unless you [turn it off](troubleshooting.md#switches) with `ABRAIN_GUARD=off`. Every rule of this page is then only an instruction, which Claude can miss.

- [Before any write](#before-any-write)
- [On an entity page](#on-an-entity-page)
- [On evidence, decisions and facts](#on-evidence-decisions-and-facts)
- [On documents](#on-documents)
- [On the Inbox](#on-the-inbox)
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
| It replaces the whole text of a page whose last fetch was cut because the page is too long | Read the rest in the file the fetch was saved to, then change the passages. Any other edit of a long page passes |
| The row is in the Trash | A person restores it |
| The write goes to a database the binding does not know, or carries an id of the other workspace | Use the right connection |
| A page with no parent | Name where it goes |
| A list or an object sent as text (`pages`, `content_updates`, `properties`, `parent`) | Send the same call with that argument as JSON |
| A required field is missing, or a row links to no entity | Fill it. The catch-all row takes what has no home |
| A value that is not in a closed list, or a property the pack does not declare | Use a declared one |
| The line `Written by: ...` in the text of a row | The row has the property |
| A new row or entity page whose `Written by` is not `Agent` | Set `Agent`, also when the page reports your words. A registered agent names itself in `Agent` too. See [who wrote a page](workspace.md#who-wrote-a-page) |
| Writing `Written by: Person`, or changing `Written by` on a page that exists | Leave it. `Person` is your own mark: you set it, or correct a wrong one, in Notion |

A subagent writes with the skills its parent session loaded.

## On an entity page

| Refused | Why |
|---|---|
| Replacing the whole page | Its layout and views would go with it. Only the compiled truth is rewritten |
| A compiled truth over 2,048 bytes. A link counts for its words, not for its address | It has to stay readable at a glance. The refusal says how many bytes to cut, and each read or edit of the section says how much room is left. A rewrite aims at about 1,700 bytes, so that it passes the first time; that is a target, and no exception or condition is cut to reach it |
| Moving the page, or sending it to the Trash | Its history would be lost. A page is retired, not deleted |
| Restoring an old version, turning the page into a Notion skill | These change the text without passing through the guard |
| On an entity page marked `Written by: Person`, [finishing an earlier session's update](how-it-works.md#an-update-left-unfinished) when this session records nothing new about it, whether a decision, a fact or a timeline row was left open | Nobody asked for that change. Claude proposes it with a suggested edit |

## On evidence, decisions and facts

| Refused | Why |
|---|---|
| Editing a timeline row (its `Compiled?` box and its access excepted) | A record that can change proves nothing. A new row corrects it |
| A timeline row, a fact or a belief with no source | Nobody could check it |
| A Sources row that does not say where its original is: its `Original link`, or a line `Original: ...` with the file's path or the message's id. A conversation with Claude needs none | Someone must be able to go back to it |
| A second timeline row in one session for the same source and the same entity, a conversation with Claude excepted | All that one source tells of an entity is one row. What is found later in it is a new row that replaces the first |
| A timeline row that repeats a decision, in a workspace built with 0.7.0 or later: any row whose `Action` is Decision, or a row whose title is [the sentence of a decision the session knows](#what-it-does-not-cover) about the same entity, alone or with "decided that" | [A decision is written once](workspace.md#one-thing-one-row), in Decisions |
| A new decision whose `Status` is empty, `Superseded` or `Rejected` | It is in force (`Accepted`) or it waits for someone (`Proposed`). With no `Status`, nobody would be asked to settle it |
| A decision without `Scope` or `Why`, or accepting one that lacks them | Someone would read it as a rule for every case |
| An accepted decision without `Decided by`, or without its source (`Evidence sources`, `Evidence meeting` or `Evidence`) | Nobody could trace it. It can wait as `Proposed`. When a board or a council took it, `Decided by` is the person who said yes |
| Creating as `Accepted` a decision whose evidence is a meeting, a mail, a file or a page | [It waits for your yes](workspace.md#the-rows-that-hold-evidence) |
| A decision with an end (`Valid until`) that replaces one with no end, or one Claude has not read | It only sets the rule aside: after that day, the rule must be there still. One that has an end too can be replaced, for instance when its day was recorded wrongly |
| Marking a decision superseded while the one that replaces it is still `Proposed` | The old one stays in force until then |
| Rewriting an accepted decision. The session that created it may still fill its `Supersedes` or its source, while empty | A new decision replaces it. One that starts later gives it its last day, in `Valid until`, and nothing else |
| Marking a fact superseded before the value that replaces it starts, or a row that says it still holds | [Both stand until that day](workspace.md#what-deserves-a-decision), each with its dates |
| Moving or deleting one of these rows, or restoring an old version of it, except a decision that still waits | The record would change without a trace |
| Marking a decision or a fact superseded before its replacement exists. A fact may be replaced by an accepted decision whose `Why` links it | The current value would be lost |
| Giving an active fact a last day (`Valid to`), or an earlier one, when nothing read or written in the session replaces it. A fact the session has just made may take the day it left out | Past that day it no longer counts as in force, with nothing in its place |
| Any other change to an active fact, except retracting it or settling a bet | The old value stays readable |
| Any row written in Agent Memory, and one of its rows sent to the Trash, moved or put back to an older version | [That base is closed](workspace.md#one-thing-one-row). Its rows stay readable, and you remove them yourself, in Notion |

## On documents

| Refused | Why |
|---|---|
| A new document that is `Validated`, `Sent` or `Archived` | Nobody has agreed to it yet. It enters as `Draft` or `To validate` |
| Changing the text of a document that is `Validated` or `Sent`, or the file it links to | You agreed to it, or it went out as it stands. Claude sets it back to `To validate` first, then changes it. Adding a line to the table "Versions sent" at the end of the page is not refused |
| Changing the text or the title of a document marked `Written by: Person` | It is yours. Claude [proposes the change](workspace.md#what-is-yours-what-is-claudes) |
| Setting to `Sent` a document that is not `Validated` | Nobody has agreed to its text. Claude sets it to `Validated` first, which you are [asked to confirm](#when-it-asks-you), also when you sent it yourself |
| Restoring an old version of a document that is `Validated` or `Sent`, moving it or sending it to the Trash | What you agreed to, or what went out, would change without a question |

## On the Inbox

| Refused | Why |
|---|---|
| Creating a drop | People and tools drop texts. Claude ingests what it knows |
| Changing a drop's title, link, text, files or `Answer` | It stays as it was dropped, and the answer is yours |
| Taking a drop already `Digested` or `Nothing to keep` | Each is digested once |
| Closing a drop without saying what it became, or setting it aside without a question | You could not follow it up |
| In a session that ran the digest or read a drop: a new decision that is not `Proposed` | [A dropped text decides nothing](feed-the-inbox.md#what-the-digest-does) |

The last rule covers the whole session: the guard cannot see which sentence a decision comes from.

## On wiki pages

| Refused | Why |
|---|---|
| Creating or rewriting a page without a `Sources` section that links something | Lasting knowledge has to be checkable |
| Making a plain page under a project's, a client's or any other entity's page, a draft too | Nothing there could say who wrote it or whether it is finished. The refusal names [the wiki that takes it](workspace.md#wikis) |
| A new page in a wiki whose `Status` is `Active` or `Archived` | [Nobody has agreed to it yet](workspace.md#is-a-page-finished). It enters as `Draft` or `To validate` |
| A new page at the top of a wiki without its `Status`, `Written by`, `Author`, or `Agent` for a registered agent | These say who wrote it, for whom, and how finished it is |
| A line `Written by: ...` in the text of a page | The page has the property `Written by`. Claude sets it to `Agent` right after making the page. A new page outside the wikis takes no such line either |
| Editing the text or the title of a page, or sending it to the Trash, before the session knows who wrote it | It may be yours, and reading the page does not show its `Written by`. A session that writes is given the exact query that does, and the refusal repeats it |
| Setting `Written by` to `Person`, or changing it on a page Claude did not make | It is your mark |
| Removing an old line `Written by: Agent` before the property says the same | Who wrote the page would be lost. Removing `Written by: Person` is always refused |
| Replacing the whole text of a page that is not marked `Agent` | The page may be yours. Claude changes the sentence concerned |

Notion does not take these properties when a page is made under another wiki page. Claude is then told at once which ones to set, and once more before the turn ends if one is missing. This is a reminder, not a refusal.

This covers the company's main wiki and the wikis recorded in the binding. A page outside the databases counts as in one of them until something proves the contrary: the list of the pages above it, the entity page that lists it, or the wikis' own answer. An ordinary page two levels deep or more therefore costs one short query for each recorded wiki before its first edit.

An older page under an entity page has no such property. Its old line `Written by: Agent` still says who wrote it: an edit neither adds, changes nor removes it. No new page goes under it.

A workspace [built with an older pack](install.md#update) keeps the rules of that pack until it is rebuilt: before 0.6.0, pages under an entity page and new `Active` pages pass; before 0.5.0, every page ends with the line.

## On your own pages

A page of your own is a wiki page, or any page outside the databases, that says `Written by: Person` when Claude looks: in its properties, or in its last line. See [what is yours, what is Claude's](workspace.md#what-is-yours-what-is-claudes).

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
| Changing `Access` or `Sensitive` on a row the session has not read | It could widen a private row by accident |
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
| A registered agent changing its own rights, or another agent's | A person, by typing `/abrain:setup` in the repository, or on the row in Notion |
| Any write by an agent whose rights changed since this Mac last read them | `/abrain:connect` |

These hold for every agent. Beside them, a person chooses in `/abrain:setup` what the agent **writes alone**. The rest is not refused: it is [put to you](#when-it-asks-you), and the work goes on.

| Choice | What goes through without a question |
|---|---|
| Nothing | Nothing |
| The memory of its projects | The pages you named and the pages under them; the timeline, decisions, facts, tasks and wiki pages linked to them; comments and suggested edits on these |
| A whole field | The same for every page of the field: projects, sales or content in a company workspace, dossiers or content in a personal one |

With the last two:

- **An event about two projects**, one of them not the agent's: its timeline, meeting or source row goes through. The other project's page is put to you. So is a decision, a fact or a task that also names the other project.
- **A new person** is created. A person or an organization that already exists, and that the agent does not work on, is put to you.
- **A new project** is put to you, unless the agent writes the whole field.
- **A decision for the whole company** is put to you, as for everyone.
- **A page the session has not read** is refused, with the page to read first: the guard cannot tell whose it is.

The agent's links to its projects say what it works on. They never give a right: Claude can add a link, and nothing more goes through. An agent that a person set up before this choice existed writes as it did, until someone types `/abrain:setup` in its repository.

Only a person changes these rights. In a session that is no registered agent, a write to `Writes alone`, `Rights over`, `Enabled`, `May write`, `Highest level` or `Agent id` in the registry is put to you, and so is a registry row created, moved, copied, deleted or restored.

After a change in the registry, `/abrain:connect` brings it to this Mac. When you type `/abrain:setup` again, it dates the choice in the repository's abrain lines: another Mac that has pulled them and holds an older copy refuses the agent's writes until `/abrain:connect`.

## In any text

These shapes are refused in the title, the properties and the text of a page or a row that Claude creates or edits, and in a suggested edit. A comment, an attachment and a page copied as it is are not checked. Refused:

- private keys, JSON web tokens, and API tokens whose first letters say what they are (`ghp_`, `sk_live_`, `npm_`...);
- a key or a token after its name: `OPENAI_API_KEY=...`, `Authorization: Bearer ...`, "the API key is ...";
- a password after its name: `MYSQL_PASSWORD: ...`, "the wifi password is ...", « le mot de passe est … », in the table cell beside "Password", or after a login (`login paul / ...`);
- a user and a password inside an address: `postgres://user:...@host`;
- card numbers, IBANs and account numbers;
- French and US social security numbers, tax reference numbers;
- door codes, and a number that follows `PIN code`, `code PIN` or `PIN` in capitals.

The refusal names the field and the word beside the match, with the value masked: `text, near « door code •••• »`. It never prints the value.

**When it refuses a note that holds no secret, say it in a sentence**, with no `:` nor `=` after the name: "the password is in 1Password". After a sign, begin with a short word: `Password: see 1Password, entry Shop`, `Password: ask it-support@example.com`, `token: see 2026-12-24-release-notes`. A first word of six letters or more with a capital is refused (`Password: Available in 1Password`). Straight after a plain name (`Password:`, `mdp :`, `token=`, `api_key:`), a date, a version, a path or a phrase is refused like the password that could be made of it: `Password: 1Password/Shop`, `Password: 2026-12-24`, `password: config.get('db.password')`. So is the bare name of a vault (`Password: Bitwarden`) or what a form says (`Password: Unchanged`), since the password may come right after it: `Password: see Bitwarden` passes.

Beside any other wording, a value that only says where the secret is, or when it changed, passes: `DB_PASSWORD=${DB_PASSWORD}`, `**Password**: 1Password/Shop`, "the password is in the vault", a date, a length.

It recognises shapes, not meaning, and not every shape: of fifty sentences that held a secret, written by someone who had not seen the code, nine passed. What gets through: a password with no word beside it that says so, one in a table whose column alone is named "Password", one made of words alone, with no digit (after a plain `Password:`, only when its letters are all small or all capitals), an option of a command (`mysql -p...`), the combination of a safe. Claude is told never to write one.

## On the databases themselves

| Refused | Instead |
|---|---|
| Creating a database of the pack, or changing its properties | Only `/abrain:build-workspace`, `/abrain:module` and `/abrain:add-entity-type` do that |
| Deleting one, or converting it to a Notion meetings database | A person does it in the app |
| Writing to a database whose module is off | The admin turns it on with `/abrain:module` |

## When it asks you

These writes are put to you, with the reason:

- what an agent does [outside what it writes alone](#on-agents), and any change of an agent's rights;
- accepting a decision that was `Proposed`. When Claude has just asked you about several at once with its question tool, that yes counts for each decision the question held, and you are not asked again. The question says which colleague's decision it replaces, if any, and Claude reads that one first. When the replaced row shows a colleague but not their name, the guard asks you itself;
- an accepted decision whose scope is the whole company, or the whole workspace;
- a colleague's decision, in a workspace of several people: recording one as `Accepted` in their name, or replacing, rejecting, rewording, moving or deleting one of theirs, or giving it a last day. The question names them. Your own decisions are never asked about, nor what a client or a supplier decided and you report. When Claude cannot tell whose it is, it is sent to read what says so, and you are not asked: the page of the person, or the decision itself when a query showed it in part;
- adding someone to the `Access` of a sensitive row;
- clearing the `Sensitive` mark of a row, or replacing it by one that more people may see. The row is judged as it was before the write, so clearing the mark and sharing the row in one go is asked too;
- creating or sharing a row, or linking one to a new source, when a record it cites is marked `Sensitive` and some of the row's readers cannot open that record. The question names both;
- in a session that digests the Inbox, rejecting or superseding a decision, superseding or retracting a fact, and giving either its last day. Accepting one is asked in every session, above;
- setting a document to `Validated`: it says that you agreed to its text. When Claude has just asked you about its documents with its question tool, naming each with its link, that yes counts and you are not asked again, unless its text changes in between;
- setting a wiki page to `Active`: it says that a person agreed. When Claude has just asked you about its pages with its question tool, naming each with its link, that yes counts and you are not asked again. The question does not show the page's text: open the link.

How the question reaches you depends on Claude Code's permission mode:

| Mode | What happens |
|---|---|
| Manual, accept edits, auto | Claude Code [shows you the call and the reason](https://code.claude.com/docs/en/hooks#pretooluse-decision-control), and waits. In auto mode its documentation says "normally" |
| Bypass permissions, plan | Claude Code's documentation does not say that a hook's question still shows in bypass mode, and [plan mode can run without prompts too](https://code.claude.com/docs/en/permission-modes#actions-no-mode-auto-approves). So the guard refuses the write and gives Claude a question to put to you with its question tool, which does wait for you. If you choose `Yes, write it`, that exact write goes through, once |
| Don't ask, or a run with nobody there | The write is not made. A decision stays `Proposed`, a document or a page `To validate`, and Claude gives you its link |

This rests on Claude Code's documentation and on tests of the hooks. It has not been tried on every surface where Claude Code runs. It does not hold for a row changed in the Notion app or from a session without the plugin, nor if you installed something that answers Claude Code's questions for you.

## What it does not cover

- **Edits made in the Notion app.** The guard is in Claude Code.
- **Other AI tools**, and Claude Code sessions where the plugin is off.
- **The same workspace through a second Notion connection** that `/abrain:connect` has not bound: the guard takes it for a workspace that is not abrain's, and lets the write pass.
- **Notion's Custom Agents.** Claude can start one, and that agent then writes inside Notion with its own rights. The guard does not see it.
- **Who asked.** When you ask Claude to change your own page, the guard still has it proposed. Claude may reject a suggestion; it is told to reject only its own, or one you say to reject.
- **An unfinished update it did not see.** It knows the open timeline rows the session has read. A session that rewrites your entity page without reading them is not stopped.
- **A page you have not marked**, or marked after Claude last read it in the session.
- **Comments, attachments, folders, favourites, calendar events.** They do not change a page's text, so they pass. An agent whose rights you chose is held further: a comment follows its page. A folder, a calendar event, a comment changed or deleted, and a message to another agent name no page the guard can judge, so they are always put to you. A file sent to Notion as an attachment names no page and is not asked: it is judged when a page or a comment takes it, and Notion deletes it if none does.
- **What an agent reads.** Its rights limit what it writes. It reads everything your Notion account can read.
- **An agent's rights, changed outside.** A session that edits the binding file or the repository's abrain lines with another tool is not seen by the guard. Rights changed by hand in Notion reach a Mac at its next `/abrain:connect`, and nothing tells it before.
- **Who wrote a page outside this structure.** In a database that has `Written by`, Claude is told to set it, and nothing checks that it did. A page in no wiki and no database has no property, and says nothing.
- **A page moved under an entity page.** The guard refuses to make one there. It does not refuse moving an existing page there.
- **Whether a page is really finished.** Claude chooses between `Draft` and `To validate`.
- **A wiki nobody recorded.** The guard knows a wiki by the binding. In another one, or in a page not turned into a wiki, only the typed line marks a page as yours.
- **A private source repeated elsewhere, in most cases.** The guard asks only when the row links the source, the source is marked `Sensitive`, and Claude read it in the session. It says nothing of a sentence retyped with no link, of a source Claude did not read, or of one cited by a row that this row cites. A link in a row's text counts when the row is created, not when the text changes or the row is shared later. It also says nothing of a source that only you can open but that is not marked: the row of a conversation is always private to you, so it would ask at almost every write.
- **A new client, person, deal or concept with no `Access`.** It passes, though Claude is told to fill it. In [a closed database](workspace.md#hide-the-private-rows), only the person who made it and the workspace owner then see it.
- **A sensitive matter nobody marked.** The guard judges the `Sensitive` mark, not the words. A salary, a sick leave, a client's price or an opinion of a client passes in a row the whole company reads, when its mark says `None`. Claude is told to set the mark.
- **A doubt written as an event.** Claude is told that a guess goes to Facts & Beliefs, as a hunch. No code checks it: a list of words refused true events ("The Might Agency signed") and missed real doubts ("likely to leave").
- **A decision told again in other words.** The guard compares the title of a new timeline row with the decisions the session wrote before it, opened, or queried in Decisions alone. It misses a rewording, a decision written after the row, and a repetition in the row's text. It also misses a decision seen only in [the one read of an entity](how-it-works.md#looking-something-up), which is how most earlier decisions are read. A row whose `Action` is Correction may quote a decision.
- **The day a decision starts.** "From 1 January, 700 EUR" is said in the decision's title, which the guard does not read. Claude is told to leave the present one in force until then; no code stops it from retiring that one at once.
- **Whose decision it is, when nothing says so.** The guard reads `Owner`, then the People page that `Decided by` names: its `Notion user`, its `Relationship` (an `Employee` is a colleague, with or without a `Notion user`), else its name. In a company, Claude is sent to read that page first when it has not, in the owner's session too. In that session, a decision that shows none of these is taken for theirs.
- **Whether you may settle it.** The guard asks whoever is present, and knows no list of who decides for the company.
- **Whether you really said it.** To tell a decision you state from one found elsewhere, the guard looks at what the row cites: this conversation, or a meeting, a mail, a page. It cannot check that Claude cited the right one. When a row names its source in its text alone, the guard cannot tell, and lets it pass.
- **Whether a sentence is true.** It checks shape, sources and access. The [second look](how-it-works.md#the-second-look), off unless you turn it on, compares the reply with what was read, and can miss things too.
- **Who can really open a page.** It reads the `Access` property. Notion's sharing settings decide: [what hides a row](workspace.md#hide-the-private-rows).

It is a safety net for an assistant that means well. It is not a security boundary against someone who wants to get around it. To report a hole, see [SECURITY.md](../SECURITY.md).
