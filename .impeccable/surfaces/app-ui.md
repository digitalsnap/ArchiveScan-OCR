---
version: 1
slug: "app-ui"
primary_target: "app/ui"
related_targets: []
---

## Scope

The whole desktop app shell and every screen in `app/ui/`: sign-in, work queue, import, search, review, users and audit log, settings, and the dialogs. Mode: Operate. Users are encoders, reviewers and admins in LGU records offices on mixed 1366x768 and full-HD PCs.

## Direction contract

THESIS: Every scan lies on a light table and a loupe shows it at reading size. Choosing, checking and comparing are one act: putting the glass over it. Refuses the category default of a slate rail, grey ground and status pills floating in white panels.

OWN-WORLD: "Silip" in daylight. Pale lilac room (#F0EDF5), lit panels from white to cool blue (#DCE9EF), dark plum ink (#231A2D). Magenta (#C40D58) only for what is under the glass and the action on it; plum (#4B3B5C) for the other main actions; amber for words to check. Status is always in words, beside a small ring or square.

STORY: Staff see their records as slides, look closer without opening them, check each doubtful word against the piece of paper it came from, and pass or return the record.

FIRST VIEWPORT: Work queue. 98 px rail of icon tiles with the days of the trial at its foot. One light table: slides at the left, the loupe with the record's title, status and Open at the right.

FORM: Light table and loupe, concept 13 of the 2026-12 redesign, chosen by the owner, in lighter colours.

FINISH: reviewed by five separate checks (defects twice, memory, speed, trial and accessibility) before the 0.13.0 test installer.

## Constraints

Keep the review layout, screen names, wording, translations and keyboard shortcuts. Standard Qt controls restyled; the slides, loupe, word strip, switch and days ring are drawn and must stay usable by keyboard. No network calls. Never colour alone: every status keeps its words.
