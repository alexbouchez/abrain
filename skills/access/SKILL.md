---
name: access
description: Open a card of the Notion brain to somebody, close it, or settle a departure. Load it when someone is to see a client or a project, is to see it no more, or leaves.
---

# Access

The pages of a card were written without the person who is about to read them in mind. Read them all as that person would, propose in one short table what opens, act on one yes, then say what only a click can do.

Load `abrain:memory` first, and its `references/colleagues.md`: the ready query, whose memory is whose, and what is closed without having to think of it.

An access is given for a work, and not to a person: what that work needs and no more, until it ends. In doubt, closed: a page kept closed by mistake is asked for, one opened by mistake has been read.

**The departure of somebody**, announced or past: [references/leaving.md](references/leaving.md), in place of what follows.

**Closing the brain by default**, once: [references/walls.md](references/walls.md).

## Open

1. **Who, which card, for which work, until when.** `notion-get-users` with their name as `query` gives the id, `notion-get-groups` that of a group. Somebody who is not found is not a member: inviting them is for the person to do. What the request does not say, ask in the message of step 4.
2. **Is the brain closed by default?** `notion-fetch` the Memory data source: the description of its field `Access` says so once the rules of Notion rest on it. Otherwise `Access` opens nothing and closes nothing: say it, and start with [references/walls.md](references/walls.md).
3. **Read all that they would read.** The first call below counts and lists every memory of the card, sub-memories included: each needs its own `Access`, since none follows its card or its parent. Then `notion-fetch` the card and every one of them, text and fields: the sentence that hurts sits in a page whose description says nothing of it, or in a file name, an `Origin`, a link. The cards linked to this one (its projects, its people) are read the same way when the work needs them, and named when it does not. Done when you have fetched as many memories as the call counts.
4. **Propose, in one message, and end your turn there.** A table in the person's language, each page named with its link, those that share a reason together:

   | What | Proposed | Why |
   |---|---|---|
   | … | opens as it is | what the work needs of it |
   | … | is split: « the sentence that leaves, word for word » | who it would hurt |
   | … | stays closed | the reason, without a detail that gives it away |

   First, the count: « 9 memories, 9 read ». A colleague's memory that would need a split stays closed: its author's agent alone changes its text, so it gets a comment. Under the table, in a few sentences: until when, what they will lack, what only the person can decide, with your advice. Then one question: is it right?
5. **On the yes, act, what is private first**, so that nothing can be read meanwhile that should not:
   1. each split: make the closed memory (`"Access": []`, `Parent` the one that opens), then take the sentence out of the open one, fields first, `Name` and `Description` included. Whoever can edit a page reads its past wording: for somebody who will do more than comment, the open part goes in a new page and the old one stays closed;
   2. `Access` on each memory that opens, then on the card: `update_properties` with that field alone, which passes on a colleague's memory too. It is replaced whole: send those it has and the new one, `["user://<id>"]`.
6. **Check** with the second call, on Entities, Memory and Tasks: what names them is what the table opens, page for page; and each sentence that left a page stands in a closed memory.
7. **Say** what is open, with the link of the card to send them, since nothing shows in their sidebar; what they can do there; and what you could not see: the level, or another way in. The person checks it with them: one link that must open, one that must not. When the end is known, offer to write it down as a task, « Close … to … », with its day.

```json
{"data": {"mode": "sql", "data_source_urls": ["collection://<Memory>"], "params": ["<card id, without dashes>"], "query": "SELECT count(*) n, group_concat(Name||' | '||ifnull(Access,'closed')||' | '||[Created by]||' | '||url, char(10)) pages FROM [collection://<Memory>] WHERE instr(Entity, ?1)"}}
{"data": {"mode": "sql", "data_source_urls": ["collection://<base>"], "params": ["<user id, with its dashes>"], "query": "SELECT count(*) n, group_concat(Name||' | '||Access||' | '||url, char(10)) pages FROM [collection://<base>] WHERE instr(Access, ?1)"}}
```

## Close

1. The second call, on Entities, Memory and Tasks, gives all that names them: keep the card of the request, those linked to it that were opened for the same work, and their memories and tasks. The request is the yes for these; ask about any other.
2. The cards first, then each memory and task: `Access` with those who remain, `[]` when nobody does.
3. The second call again, then say what this does not close: what they wrote themselves, which they go on reading; what a group they are in opens; what they have already read. A page thrown in the Trash still opens to those it names: `Access` is emptied first.
