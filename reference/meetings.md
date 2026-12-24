# Meetings

One row per meeting or call, written once: it is the evidence that the Timeline / Evidence rows of the entities it changed cite. A row written by a recorder's connector waits with Processed unticked until it is processed here.

## The row

Find it by date and title, or create it: Title; Date with its time; Kind and Source (where the notes come from), from the values the pack declares; Recording (the recorder's link; the audio stays there); Duration (min); Author and Written by as `writes.md` says. Attendees are People rows, resolved as `entities.md` says; Speakers (raw) keeps the recorder's labels. Link every entity present: each project, client and person it concerned or that took part, not only the one whose state it changed. A meeting known only from what the person reports in a conversation gets its row too: Source `Notes`, the day alone when no time is given, no transcript; the conversation's Sources row never stands in for it.

With several workspaces bound, the meeting follows its main entity; a part that belongs to another workspace is written there as its own row, with no link across.

## The page

In this order: our analysis; attendees; key decisions; action items; connections to projects and people; then the passages the page relies on, quoted exactly. The full transcript stays with the recorder, behind Recording; it goes on the page, inside a toggle, only when it has no link of its own. A recorder's summary is someone's account: check it against the transcript before relying on it.

## What came out of it

Each pointing back to the meeting:

- each entity whose state it changed: ingested, one Timeline / Evidence row citing this row and linked to every entity it changed (GBrain's timeline merge), however many points;
- each action: a task (`tasks.md`), with Raised in set to this meeting;
- documentation it settles for certain: the entity's wiki page (`knowledge.md`), with this row in the page's `Sources`.

## Access and the end

Company workspace: the company group by default; narrower only when the meeting is Sensitive or personal, or a client restricts it, then the people who need it. It is set by the person who held it, through their own session. Tick Processed once every entity it changed has its timeline row and every action has its task.
