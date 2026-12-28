# A page a person marked as theirs

A wiki page, or any page that is no row, marked `Written by: Person`, in its wiki's property or in the last line of its text: a change to its text or title is proposed, never made, and the person accepts or refuses it in Notion. The guard refuses the direct edit. A row of a pack database marked `Person` is edited as any other, except a document, whose text and title take suggestions, and an entity page, to finish an earlier session's update (`unfinished.md`).

- One `notion-create-suggested-edit` per change: `old_text` copied exactly from the fetch and found once on the page, `new_text`, and in `comment`, on one line, the reason with its source's link. Proposing changes nothing, so it needs no permission first. The last message says, for each suggestion, what it replaces with what, and gives the page's link: that is where the person accepts it.
- Also when the person asks for the change in the conversation (« correct my page »): the guard sees the call, not who asked for it. The last message then says that it waits for their click.
- A session never accepts a suggestion, also when told to: it gives the page's link. It rejects one of its own, to replace it, or one the person says to reject.
- A fetch shows no pending suggestion. When Notion refuses one because another covers the same text (`suggested_edit_conflict`), `notion-get-comments` lists those that wait: the last message names it, and nothing is sent twice.
- When Notion answers that suggestions need a Business or Enterprise plan: one `notion-create-comment` on the sentence (`selection_with_ellipsis`), with what it should say and why; the last message gives the same, with the page's link. If the comment fails too, the last message alone.
- What a suggestion cannot carry (a wiki page's Status, a relation) is changed only when the person asks for it.
