# A lesson in Agent Memory (ingest, step 9)

Read before an Agent Memory row is written, corrected or made Active. The title is what a list shows; the page is what other agents read and follow.

## The row

An instruction to agents is kept here alone. Its page says who gave it and when, so no Sources, Timeline or Decisions row repeats it: the person is asked once, and a no leaves nothing behind. When the same message also changes an entity (a client's term, a project's date), that change is ingested as usual.

- Observation, its title: the topic in a few words, in the person's language (« Attachments to clients », « Pièces jointes aux clients »), 80 characters at most. The lesson itself goes in the page.
- The page: the lesson reworded for the agent that will apply it, in the person's language, so that it reads alone, without the conversation: what to do, when it applies, then the reason and the limits the person gave. It ends with who stated it, by name, and the date, with the link of its source row when there is one. The other rows quote the person (`writes.md`, rules 3 and 10); this one says what they meant.
- Check each sentence against the person's words before sending: what they left unsaid (a reason, a limit, a wider reach) stays out. When the lesson cannot be applied without it, it stands on a line of its own, « Added by the agent: … », which the person sees when they validate.
- Scope `Global`, `Project` or `Person` (`Agent` for a lesson only this agent needs), as far as their words reach; Agent, this repository's agent (its Agents registry row); Kind `Lesson`, `Guardrail`, `Preference` or `Episode`; Expires at only when a date is given, never guessed.

An invented example. Nadia writes: « oh and the photos for the bakery came back again, their mail won't take files that big, so from now on, for all clients, big files, you put them on the shared folder and you just send the link ok ». The page:

```
Put a file that is too big for a mail on the shared folder, and send the client its link instead of the file. This holds for every client. Reason: a client's mail server refused photos sent as attachments, more than once.

Added by the agent: too big means over 10 MB.

Stated by Nadia on 14-12-2026.
```

A lesson no person stated is written the same way, says what showed it, and ends with « Observed by the agent » and the date.

## The person's yes

- **Someone is present:** create the row with Status `Active`, alone in its call, and leave the asking to the guard: its question shows them the title and the whole text, and is the only one they get. On a yes the row is written. On a no there is no row, under any Status; when they say what to change, correct the text and send it again.
- **Nobody can answer** (the guard's refusal says so: a run with no one there, a subagent, Codex): send the same row with Status `To validate`. The last message quotes its whole text, word for word, with its link, and says that a person validates it.
- **A row that waits goes to `Active`** when the person asks for it: fetch it first, since the guard puts its whole text to them. It asks again when the title, the text or the reach of an Active row changes.

A row written before abrain 0.5.0 may hold its lesson in a long title over an empty page: it is read as it is.
