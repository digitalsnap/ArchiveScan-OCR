---
name: ArchiveScan OCR
description: An offline Windows records tool that works like a light table in daylight, with scans lying on lit panels and a round loupe that shows the words under it at reading size.
colors:
  room: "#F0EDF5"
  rail: "#E7E2EF"
  rail-line: "#D6CFE1"
  paper: "#FFFFFF"
  lit-mid: "#F2F8FA"
  lit-edge: "#DCE9EF"
  lit-line: "#C2D2DA"
  ink: "#231A2D"
  muted: "#5D5269"
  rule: "#D9DEE8"
  control-edge: "#83789A"
  control-edge-hover: "#62577A"
  hover: "#F7F4FB"
  pressed: "#E6E0F0"
  plum: "#4B3B5C"
  plum-hover: "#5D4B71"
  plum-pressed: "#392C47"
  glass: "#C40D58"
  glass-hover: "#A90B4B"
  glass-pressed: "#8C083D"
  glass-pale: "#FCE3EE"
  disabled-ink: "#8F879A"
  disabled-edge: "#D4CEDF"
  disabled-fill: "#F3F1F7"
  weak-word: "#FFE39A"
  ai-change: "#DDCFF4"
  ai-change-line: "#6A4FA3"
  mount: "#CFC7DC"
  bar: "#3F7C9E"
  text-imported: "#5A5168"
  text-processing: "#14568C"
  text-needs-review: "#7F4E00"
  text-returned: "#A3271B"
  text-approved: "#17613A"
  text-archived: "#0C5F6B"
  text-failed: "#8E1B1B"
  warning-fill: "#FFF1CC"
  warning-edge: "#E0B64A"
  warning-ink: "#5E3F00"
  note-fill: "#FCE6E1"
  note-edge: "#E0A193"
  note-ink: "#7A1F12"
typography:
  figure-large: { fontFamily: "Segoe UI", fontSize: "46pt", fontWeight: 600 }
  headline: { fontFamily: "Segoe UI", fontSize: "18pt", fontWeight: 600 }
  glass-title: { fontFamily: "Segoe UI", fontSize: "13pt", fontWeight: 600 }
  section: { fontFamily: "Segoe UI", fontSize: "11.5pt", fontWeight: 600 }
  status: { fontFamily: "Segoe UI", fontSize: "11pt", fontWeight: 600 }
  body: { fontFamily: "Segoe UI", fontSize: "10pt", fontWeight: 400, fontFeature: "tnum" }
  document: { fontFamily: "Segoe UI", fontSize: "11.5pt", fontWeight: 400 }
rounded:
  indicator: "4px"
  control: "8px"
  section: "10px"
  panel: "14px"
  pill: "17px"
spacing:
  control-y: "6px"
  control-x: "16px"
  primary-x: "20px"
  dialog-edge: "18px"
  rail-width: "98px"
---

# Design System: ArchiveScan OCR

## Overview

The look is called **Silip** ("to peek"). Scans lie on lit panels, as slides lie on a light
table, and a round loupe shows what is under it at reading size. It is the daylight version:
a pale room, white-to-cool panels and dark plum ink, because offices are bright and staff
look at white paper all day.

The idea carries the work. Choosing a record, checking a word, looking under a redaction
mark and comparing a clean-up setting are all the same act: putting the glass over it.

The one source of truth for colours and control styles is `app/ui/theme.py`. This file
explains them.

## Colors

Each strong colour has one job.

- **Glass** (magenta): what is under the loupe now, the one action on it, and the keyboard
  focus. Never used for a status.
- **Plum**: the main action of a screen that is not about the loupe (Import, Approve, Save).
- **Amber** (weak-word, text-needs-review): words still to check.
- **Lavender with a dotted line** (ai-change): words changed automatically.
- **Status colours**: only beside the status in words, with a small mark (a ring while there
  is something left to do, a filled square when it is done).
- **Bar**: the bars in the checking report. One blue for all, since the length is compared.

Surfaces: **room** behind everything, **rail** at the left, **lit-mid to lit-edge** on light
tables, **paper** on cards, fields and the text being checked.

### Rules

- Text has at least 4.5:1 against its surface; control edges and focus marks at least 3:1.
- A colour never says anything alone. There is always a word, an underline or a shape.
- The scan's own colours are never tinted: the panel behind it is cool and quiet so paper
  can be judged.

## Typography

Windows' own Segoe UI everywhere; nothing is downloaded. Figures line up in tables (`tnum`).
One large figure is allowed per screen: the minutes per page, or the days of the trial.

## Layout

- **Rail**, 98 px: the emblem, one tile per screen (icon above its name, with the number of
  records to review on Work queue), and at the foot the days left of the trial or licence.
- **Screen**: title and a line of help, its controls at the top right, then one light table
  or card that takes the space, then one row of actions. The main action is at the right.
- Everything fits 1366 x 768, also with Windows at 125 % (1093 x 574 left for a window).
  Panels take extra room on larger screens; controls do not grow.
- On a small screen buttons go on in another line, side panels and long forms scroll, and
  headings end in "…" with the whole text as the tooltip. Nothing is cut or out of reach.
- Windows with a form keep 18 px at the sides.

## Components

- **Slides** (`slides.py`): a small picture of the top of the page with its number, name and
  status. An approved record lies in a card mount. The slide under the glass carries a ring
  where the glass is looking. Arrow keys move, Enter opens.
- **Loupe** (`loupe.py`): a round glass with a pale rim and a magenta ring. It shows words to
  check in amber and outlines the word in question.
- **Glass card** (`glass_card.py`): the loupe with the record's title, details, status and
  its one action.
- **Word strip** (`word_strip.py`): the words to check on a page, each as a piece of the scan
  above the text that was read.
- **Segments, switch** (`controls.py`): a choice of two or three views; an on/off setting
  that works at once.
- **Days tile and dial** (`controls.py`): the days of the trial or licence as a ring that
  empties. Plum, amber from the last week, red when ended, always with the words.
- **Buttons**: pills. White by default, plum for the main action, magenta for the action on
  what is under the glass, red text for removing.
- **Fields**: white, 8 px corners, a 2 px magenta edge when focused.
- **Tables**: no frame on a light table, one rule under the heading, hairlines between rows.
- **Notes**: amber for something to know, pink-red for something that stops the work.

## Motion

One thing moves: the glass glides to another record in a quarter of a second (`motion.py`).
It does not move for actions repeated from the keyboard, and not at all when Windows is set
to show no animations.

## Speed

The look must not cost an old PC anything.

- Small pictures are read on one background thread and kept within a fixed amount of
  memory (`previews.py`). A screen never waits for a picture.
- Lit panels and the loupe's rim are drawn once for each size and then copied.
- A hidden screen keeps no panel picture, runs no timer of its own and asks for no pictures.

## Do's and Don'ts

- Do put the action on a record beside the glass, not in a toolbar.
- Do keep the words of a status, a warning or a shortcut on screen; tooltips only add.
- Do keep keyboard use equal: whatever the pointer can look at, the arrow keys can too.
- Don't let the loupe cover a status, a message or the word being typed.
- Don't add a second moving thing, a gradient on a control, or a new strong colour.
- Don't fetch fonts, pictures or anything else: the program never uses the network.
