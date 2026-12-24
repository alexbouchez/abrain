# A decision that waits (ingest, step 4)

Read when a decision was found elsewhere than in what the person says in this conversation, or when an entity page says that one waits.

A Proposed decision waits for a person's yes. Nothing else is asked: evidence, facts and compiled truths are written directly. When its source does not say how far it holds, its Scope is `This question` and its Why says that the reach was not stated.

- **Asked once, together.** At the end of the turn that found them, all of them in one `AskUserQuestion` question, in the person's language. A line for each: its Title word for word, who took it, its Scope word for word, the link of its source, the link of its row. The options: `Yes, accept them` (or `Oui, les accepter`), and one that leaves them waiting.
- **On that yes**, one `update_properties` a row: Status `Accepted`, and Why with « Accepted by [name] on DD-MM-YYYY. » added at its end. The guard finds each row's Title, Scope and link in the question, so it does not ask again. Then what it replaces goes to Superseded, the compiled truth is rewritten and Compiled? ticked.
- **On any other answer, or none, or with nobody there** (a scheduled run, `claude -p`, a subagent, an app without that tool, such as Codex), they stay Proposed. The compiled truth keeps what is in force, and ends with a line « Waits for your yes: [the decision, as a link to its row] ». A later session reads that line with the entity page, says that it waits, and asks then.
