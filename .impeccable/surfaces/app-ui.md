---
version: 1
slug: "app-ui"
primary_target: "app/ui"
related_targets: []
---

## Scope

The whole desktop app shell and every screen in `app/ui/`: sign-in, work queue, import, search, review, users and audit log, settings, and the dialogs. Mode: Operate. Users are encoders, reviewers and admins in LGU records offices on mixed 1366x768 and full-HD PCs.

## Direction contract

THESIS: Every record is a filed folder and its coloured tab says where it stands. Refuses the category default of a slate rail, grey ground and status pills floating in white panels.

OWN-WORLD: Manila card rail (#E3CF95) with a kraft edge; the current screen is a white folder tab pulled out of the rail with an ink-navy (#1E3A5F) edge. Work area is white bond. Kraft ink (#3A2E1C) for headings and table rules. Status colours live only in tabs and status text: amber #D9A021 needs review, red #C0432F returned, green #3D7A4E approved, slate #8A94A3 waiting. Reference numbers are typed label strips (Consolas, ink left edge). Ink-navy only on pressable primary actions. One reserved selection blue (#2563C9 edge, #EAF1FB fill) for "where you are now". 4 px grid.

STORY: Staff see at a glance which folders need them, open one, check text beside the scan, and pass or return it. They trust it because it looks like their own records room, kept in order.

FIRST VIEWPORT: Work queue. 232 px manila rail at left with ArchiveScan name, screen tabs and the signed-in user at the foot. Right: 24 px title "Work queue", hint line, then the queue table: each row opens with a 10 px status tab, then the reference label strip, title, type, right-aligned tabular pages and date. Primary "Open" sits bottom-left in ink-navy; Remove from list right. Status bar in pale manila.

FORM: Manila Folder & Tab Label, position 1 (the roll), seed:05200a5451cf2402

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Constraints

Keep the review layout, screen names, wording, translations and keyboard shortcuts. Standard Qt controls only, restyled. No network calls. Never colour alone: every status keeps its words.
