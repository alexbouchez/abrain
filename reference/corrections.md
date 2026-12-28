# What proves wrong, and a bet that is settled

Read when a decision or a fact was recorded wrongly, when a day to come is corrected, when a bet is settled, or when a timeline row is mistaken. A value that was right and has changed, or will on a day to come, is step 4 of `ingest`, « A value that changes ».

- **A fact or a take found wrong** goes `Active` → `Retracted`, and a Timeline / Evidence row, Action `Correction`, says why. The right one is a new row, from the day it truly held, with no Supersedes, since the wrong one never held.
- **A decision recorded wrongly** (its reach, its words, who took it): a new row says what was decided, its Supersedes names the wrong one, which goes to `Superseded` (its Valid until set to today in the same call, when it has one), and its Why says that the earlier one was recorded wrongly on that day and never held.
- **A day to come that is corrected** (« from 1 March », then « no, 1 April »): the row that has not started goes out at once, a fact to `Retracted`, a decision to `Superseded`. The new row's Supersedes names the one in force today (for a decision, the wrong one too), whose last day moves to the eve of the new day.
- **A bet that resolves** takes Resolved on, the day it resolved, and Outcome (`Correct`, `Incorrect`, `Partial` or `Unresolvable`), and a Timeline / Evidence row with the source that settled it.
- **A wrong Timeline / Evidence row** is never edited: a new row, Action `Correction`, quotes it and links it.
