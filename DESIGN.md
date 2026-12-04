---
name: ArchiveScan OCR
description: An offline Windows records tool that looks like a records room kept in order, with manila folders, white bond paper, coloured file tabs and typed labels.
colors:
  ink-navy: "#1E3A5F"
  ink-navy-hover: "#2A4D7A"
  ink-navy-pressed: "#152B47"
  ink-navy-disabled: "#B9C3D0"
  ink-navy-focus: "#8FB0E6"
  manila: "#E3CF95"
  manila-hover: "#EADBAE"
  manila-edge: "#B99A55"
  manila-pale: "#F4EEDC"
  manila-rule: "#D8C89A"
  current-blue: "#2563C9"
  current-fill: "#EAF1FB"
  bond-white: "#FFFFFF"
  bond-hover: "#F7F3E8"
  bond-pressed: "#EFE8D6"
  bond-quiet: "#FBFAF6"
  kraft: "#3A2E1C"
  ink: "#2B2418"
  muted: "#6B6253"
  rail-muted: "#5A4A2A"
  status-bar-ink: "#4E4229"
  disabled-ink: "#A39B8B"
  rule: "#E6E0D2"
  control-edge: "#968D79"
  control-edge-hover: "#7E7562"
  label-edge: "#CFC6B2"
  scrollbar: "#D6CBB0"
  desk: "#E4E0D7"
  weak-word: "#FBE7A8"
  ai-change: "#DDCFF4"
  ai-change-line: "#6A4FA3"
  tab-imported: "#8A94A3"
  tab-processing: "#6F95C2"
  tab-needs-review: "#D9A021"
  tab-returned: "#C0432F"
  tab-approved: "#3D7A4E"
  tab-archived: "#2E7D7D"
  tab-failed: "#7A1F12"
  text-imported: "#5F6B7A"
  text-processing: "#2F5F8F"
  text-needs-review: "#8A5A00"
  text-returned: "#A8321F"
  text-approved: "#2F6A40"
  text-archived: "#0D6E6E"
  text-failed: "#9B1C1C"
  warning-fill: "#FCF3DC"
  warning-edge: "#E2C26E"
  warning-ink: "#5E3F00"
  note-fill: "#FBEAE6"
  note-edge: "#E3A89C"
  note-ink: "#7A2414"
typography:
  headline:
    fontFamily: "Segoe UI"
    fontSize: "17pt"
    fontWeight: 600
  brand:
    fontFamily: "Segoe UI"
    fontSize: "12pt"
    fontWeight: 700
  status:
    fontFamily: "Segoe UI"
    fontSize: "11pt"
    fontWeight: 600
  nav:
    fontFamily: "Segoe UI"
    fontSize: "10.5pt"
    fontWeight: 400
  nav-selected:
    fontFamily: "Segoe UI"
    fontSize: "10.5pt"
    fontWeight: 600
  body:
    fontFamily: "Segoe UI"
    fontSize: "10pt"
    fontWeight: 400
    fontFeature: "tnum"
  label:
    fontFamily: "Segoe UI"
    fontSize: "10pt"
    fontWeight: 600
  label-mono:
    fontFamily: "Consolas"
    fontSize: "10pt"
    fontWeight: 400
  document:
    fontFamily: "Segoe UI"
    fontSize: "11.5pt"
    fontWeight: 400
rounded:
  xs: "2px"
  sm: "3px"
  md: "4px"
  tab: "6px"
  pill: "9999px"
spacing:
  field-y: "4px"
  field-x: "6px"
  control-y: "6px"
  control-x: "14px"
  primary-x: "18px"
  banner-x: "10px"
  screen-x: "16px"
  screen-top: "10px"
  screen-bottom: "6px"
  row-height: "34px"
  rail-width: "220px"
  rail-edge: "4px"
  status-tab-width: "8px"
  tab-to-label: "10px"
  indicator: "14px"
components:
  button-default:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "6px 14px"
  button-default-hover:
    backgroundColor: "{colors.bond-hover}"
  button-default-pressed:
    backgroundColor: "{colors.bond-pressed}"
  button-default-disabled:
    backgroundColor: "{colors.bond-quiet}"
    textColor: "{colors.disabled-ink}"
  button-primary:
    backgroundColor: "{colors.ink-navy}"
    textColor: "{colors.bond-white}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "6px 18px"
  button-primary-hover:
    backgroundColor: "{colors.ink-navy-hover}"
  button-primary-pressed:
    backgroundColor: "{colors.ink-navy-pressed}"
  button-primary-disabled:
    backgroundColor: "{colors.ink-navy-disabled}"
  button-danger:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.text-returned}"
    rounded: "{rounded.sm}"
    padding: "6px 14px"
  input-field:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "4px 6px"
  input-field-read-only:
    backgroundColor: "{colors.bond-quiet}"
  tick-box:
    backgroundColor: "{colors.bond-white}"
    rounded: "{rounded.xs}"
    size: "{spacing.indicator}"
  radio-button:
    backgroundColor: "{colors.bond-white}"
    rounded: "{rounded.pill}"
    size: "{spacing.indicator}"
  nav-rail:
    backgroundColor: "{colors.manila}"
    textColor: "{colors.kraft}"
    width: "{spacing.rail-width}"
  nav-tab:
    backgroundColor: "{colors.manila}"
    textColor: "{colors.kraft}"
    typography: "{typography.nav}"
    rounded: "{rounded.tab}"
    padding: "9px 12px"
  nav-tab-hover:
    backgroundColor: "{colors.manila-hover}"
  nav-tab-selected:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    typography: "{typography.nav-selected}"
  review-count-pill:
    backgroundColor: "{colors.tab-needs-review}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
  folder-tab:
    backgroundColor: "{colors.manila}"
    textColor: "{colors.kraft}"
    rounded: "{rounded.tab}"
    padding: "7px 18px"
  folder-tab-selected:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
  table-header:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    padding: "7px 8px"
  table-row:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    height: "{spacing.row-height}"
    padding: "0 8px"
  table-row-selected:
    backgroundColor: "{colors.current-fill}"
    textColor: "{colors.ink}"
  status-tab:
    rounded: "{rounded.sm}"
    width: "{spacing.status-tab-width}"
  reference-label:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    typography: "{typography.label-mono}"
    padding: "0 8px"
  status-label:
    typography: "{typography.status}"
    padding: "2px 0 2px 18px"
  banner-warning:
    backgroundColor: "{colors.warning-fill}"
    textColor: "{colors.warning-ink}"
    rounded: "{rounded.sm}"
    padding: "6px 10px"
  banner-note:
    backgroundColor: "{colors.note-fill}"
    textColor: "{colors.note-ink}"
    rounded: "{rounded.sm}"
    padding: "6px 10px"
  group-box:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.kraft}"
    rounded: "{rounded.md}"
    padding: "10px 8px 8px 8px"
  group-box-flat:
    textColor: "{colors.kraft}"
    padding: "0"
  menu-bar:
    backgroundColor: "{colors.manila-pale}"
    padding: "2px 4px"
  status-bar:
    backgroundColor: "{colors.manila-pale}"
    textColor: "{colors.status-bar-ink}"
  tooltip:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.bond-white}"
    padding: "4px 8px"
  document-editor:
    backgroundColor: "{colors.bond-white}"
    textColor: "{colors.ink}"
    typography: "{typography.document}"
  scan-desk:
    backgroundColor: "{colors.desk}"
---

# Design System: ArchiveScan OCR

## Overview

**Creative North Star: "Manila Folder & Tab Label"**

ArchiveScan OCR is a Windows desktop app built with PySide6 (Qt Widgets, Fusion style, one application stylesheet in `app/ui/theme.py`). It should look like the office's own records room, kept in order. The screen list is a manila folder rail with a folder edge down its right side. The screen you are on is a white tab pulled out through a gap in that edge and joined to the work area. The work itself sits on white bond paper. Every record carries a coloured file tab followed by its status in words, and its reference number sits on a typed label strip. Staff should be able to see at a glance which folders need them.

The look is calm, warm and dense enough for day-long work at 1366×768. Colours have fixed jobs and are never used for decoration. Ink-navy marks the one main action on a screen or dialog. One blue marks "where you are now". Status hues appear only in file tabs and status words, and never without the words. Everything is flat: depth comes from tabs, edges and rules, never from shadows. Nothing animates, so states change instantly. The one exception is the wait window's moving bar, which shows that slow background work is still going.

This world replaces an older, undocumented slate-and-navy look. The direction refused a slate rail, a grey background, and status pills floating in white panels. Do not drift back to them.

All values are Qt values: colours in hex, type in points (1 pt ≈ 1.33 px at 96 DPI), and spacing in pixels. There are no CSS variables. The palette lives as Python constants in `theme.py`, and the status colours live in `app/ui/messages.py`.

**Key Characteristics:**
- Manila rail (220 px) with a 4 px folder edge down its right side. The edge is broken where the open screen's white tab comes out onto the page.
- White bond work area, kraft-ink headings, and warm ruled tables with no grid and no outer frame.
- Status is always an 8 px coloured file tab followed by the status in words: in table rows, and in the Review header.
- Reference numbers sit on Consolas label strips.
- One ink-navy main action per screen and per dialog; one selection blue.
- Standard Qt controls, restyled. Arrow, tick and dot images are drawn by `tools/ui_icons.py`.
- Flat, with no shadows and no motion.

**Where the build differs from the direction contract (the build is the record):**
- The rail is 220 px, not 232.
- The status tab is 8 px, not 10.
- The page title is 17 pt (about 23 px), not 24 px.
- The rail's edge and the selected tab's outline are Folder Edge, not kraft or ink-navy.
- The label strip has a plain Label Edge outline, with no ink left edge.
- The signed-in user is shown in the status bar, not at the foot of the rail.
- Spacing uses a 2 px step, not a strict 4 px grid.

## Colors

The palette is warm paper and folder stock, with one navy ink for pressing and one blue for focus.

### Primary
- **Ink Navy** (ink-navy): used only on the main pressable action of a screen or dialog. Examples: Open, Approve, Save settings, Sign in, Add user, Import, and every dialog's OK. It is also the colour of links. Hover, pressed, disabled and focus-ring shades are separate tokens.

### Secondary
- **Manila Folder** (manila): the navigation rail, unselected nav tabs and unselected tab-widget tabs.
- **Manila Hover** (manila-hover): a manila tab under the mouse.
- **Folder Edge** (manila-edge): the 4 px rail edge, tab outlines, the tab-widget pane border, and the scrollbar handle on hover.
- **Pale Manila** (manila-pale): the menu bar and the status bar. Their dividing lines use **Manila Rule** (manila-rule).

### Tertiary
- **Current Blue** (current-blue): "where you are now". It marks keyboard focus borders, text selection (with white text), and the box around the word being checked on the scan.
- **Current Fill** (current-fill): the selected table row, the highlighted menu item and the highlighted drop-down item, all with ink text.

### Neutral
- **Bond White** (bond-white): windows, dialogs, the work area, tables, fields, tick boxes and default buttons.
- **Kraft Ink** (kraft): page titles, group-box titles, the brand name, rail text, the 2 px rule under table headings, the arrow, tick and dot images, and the moving segment of the wait bar.
- **Body Ink** (ink): all body and cell text, and tooltip backgrounds.
- **Muted Ink** (muted): hint lines, table column headings and placeholder text in fields (6:1 contrast on white).
- **Rail Muted** (rail-muted): disabled text on manila (5:1).
- **Status Bar Ink** (status-bar-ink): text in the status bar.
- **Row Rule** (rule): row dividers, framed table and panel borders, the closed Record details rule, menu separators, and the grey box shown in place of a missing picture.
- **Control Edge** (control-edge): outlines of buttons, fields, menus, tick boxes and radio buttons (3.3:1 on white). **Control Edge Hover** (control-edge-hover) is used under the mouse.
- **Label Edge** (label-edge): the lighter outline of a reference-number label strip.
- **Bond Hover / Bond Pressed / Bond Quiet** (bond-hover, bond-pressed, bond-quiet): default button hover and pressed states; disabled buttons and read-only fields.
- **Disabled Ink** (disabled-ink): disabled button text and disabled arrows, ticks and dots.
- **Scan Desk** (desk): the background behind the scan. It is warm, but neutral enough to judge the paper colour.
- **Scrollbar** (scrollbar): scrollbar handles.

### Status
Each status has two colours. The **tab** colour fills the file tab. The **text** colour is darker and meets at least 4.5:1 on white. It is used for the status words, which are always semibold. On a selected table row, the words turn Body Ink, and the tab keeps its colour.

| Status | Tab | Words |
|---|---|---|
| Imported (waiting) | tab-imported, slate | text-imported |
| Processing | tab-processing, pale blue | text-processing |
| Needs review | tab-needs-review, amber | text-needs-review |
| Returned | tab-returned, brick red | text-returned |
| Approved | tab-approved, ledger green | text-approved |
| Archived | tab-archived, teal | text-archived |
| Failed | tab-failed, oxblood | text-failed |

Needs-review amber also marks words still to check, and the review count on the rail:
- On the scan, unsure words get a see-through amber box (the tab amber at alpha 80/255).
- In the text, unsure words get the **Weak Word** (weak-word) background.

Words that automatic correction changed get their own mark, so the approver can tell them
from words still to check:
- **AI Change** (ai-change) lavender background with a dotted **AI Change Line**
  (ai-change-line) underline in the text. The underline is the mark that does not rely on
  colour. Body Ink on AI Change is 10:1; the line is 4.4:1 against the lavender.
- The tooltip says what the scan was read as. Editing the word takes the mark off.
- Exports before approval shade the same words with the same pair; approved exports have
  no marks.
- Not used anywhere else, and never on the scan (clicking the word outlines it there in
  Current Blue, as for any word).

The "Remove from list" danger button uses text-returned.

Banners use their own soft pairs:
- Warning: warning-fill, warning-edge and warning-ink.
- Reviewer's note and errors: note-fill, note-edge and note-ink.

### Named Rules
**The One Press Rule.** Ink-navy is only for the main action you press on this screen or dialog. Never use it for headings, selection, decoration or a second button.

**The Where-You-Are Rule.** Current Blue and Current Fill mean only "this is where you are now": the selected row, focus, selected text and the word being checked.

**The Tab-and-Word Rule.** Status colour lives only in a file tab, the status words beside it, and the needs-review marks. Never show status by colour alone, and never as a filled pill.

## Typography

**UI Font:** Segoe UI, the Windows system UI font. The app does not set a family; it inherits the system font and raises it to at least 10 pt.
**Label Font:** Consolas, used only for reference numbers on label strips.

**Character:** These are plain, familiar Windows letterforms, so nothing needs learning. The one typewriter face is kept for filing labels, where it reads like a typed folder label.

### Hierarchy
- **Headline** (600, 17 pt, Kraft Ink): the screen title at the top of each screen, and the record title on Review.
- **Brand** (700, 12 pt, Kraft Ink): "ArchiveScan OCR" at the top of the rail.
- **Status** (600, 11 pt, status text colour): the record's status in the Review header, after its file tab.
- **Nav** (400, 10.5 pt; 600 on the selected tab): rail tabs.
- **Body** (400, 10 pt): fields, cells, buttons and hints. Tables turn on tabular figures (`tnum`) so dates, pages and counts line up.
- **Label** (600, 10 pt): table column headings (Muted Ink), group-box titles (Kraft Ink), primary button text, and status words in tables (status text colour).
- **Label Mono** (Consolas, same size as the row font): reference numbers on label strips.
- **Document** (11.5 pt): the editable text on Review. Its own headings are bold at 16 / 13.5 / 12.5 pt, and level 1 is centred.
- **Count** (bold, 1.5 pt under the nav size, minimum 8 pt): the review-count pill.

### Named Rules
**The Typed Label Rule.** Reference numbers are always shown in Consolas on a white label strip. Nothing else uses the mono face.

**The Even Digits Rule.** Every table uses tabular figures. Figure columns (pages, last changed) are right-aligned along with their headings, and all other headings are left-aligned.

## Layout

The window opens at 1360×860 and must work at 1366×768 and 1920×1080.

- **Rail:** a fixed 220 px manila rail sits on the left, with the brand (padding 18 / 16 / 16 / 20 px) above the folder tabs. A 4 px Folder Edge runs down its right side.
- **Screens:** the screens stack to the right, with margins of 16 px at the sides, 10 px at the top and 6 px at the bottom.
- **Menu bar and status bar:** a pale-manila menu bar runs across the top, and a pale-manila status bar runs across the bottom. The status bar shows the review count, the text-reading state and the signed-in user.

Each screen reads top to bottom:
1. Headline.
2. A one-line hint.
3. A filter or toolbar row.
4. The main table or form, stretching to fill the space.
5. An action row at the foot.

The single ink-navy action sits in the action row. "Remove from list" and Refresh are pushed to the far right, away from the main action. In dialogs, the OK button is the ink-navy one.

Review keeps its fixed layout:
- The header shows the record title, with its status (tab and words) at the right.
- The scan sits on the left over the desk grey, with zoom controls above it.
- The text sits on the right, with the F3/F4 word-check buttons above it.
- The scan and text sit side by side in a splitter.
- Record details sits under the text.

Table rows are 34 px, and cells have 8 px side padding. Group boxes sit 14 px below the previous block. Dialogs are white, with a minimum width of 380 px (sign-in) or 460 px (first run).

## Elevation & Depth

The system is flat. Qt stylesheets draw no shadows, and none are added in code. Depth comes from paper and tabs.

- **The rail's folder edge.** The 4 px Folder Edge stops above and below the selected tab. That tab is white and outlined in Folder Edge on three sides, so it reads as pulled out of the folder onto the bond work area.
- **Tab-widget tabs.** Unselected tabs sit 3 px lower than the selected one, and the selected tab joins its pane.
- **Tables.** Record and admin tables have no outer frame and lie directly on the page or tab pane. A 2 px Kraft Ink rule closes the heading, and 1 px Row Rules separate rows. The import table keeps a 1 px Row Rule frame.
- **The scan.** The scan page rests on the warm desk grey.

### Named Rules
**The Paper-Stack Rule.** Lift things with overlap, edges and rules, never with shadows or gradients.

## Shapes

- **Controls:** buttons, fields, menus, menu items and banners have slightly softened corners (3 px).
- **Tick boxes:** 14 px squares with 2 px corners.
- **Radio buttons:** 14 px circles.
- **Group boxes and scrollbar handles:** 4 px corners.
- **Folder tabs:** rounded 6 px only on the side that pulls away from the folder.
  - Rail tabs round their left corners and stay open on the right.
  - Tab-widget tabs round their top corners.
- **Status tabs:** square where they meet the row or label edge, and rounded 3 px on their open right side.
- **Label strips:** square-cornered, like a typed paper label.
- **The review-count pill:** fully rounded. It is the only pill shape.
- **Images from `tools/ui_icons.py`:** each comes in Kraft Ink, or Disabled Ink when disabled, at 1× and 2×.
  - Chevrons for drop-downs and number boxes: two strokes, 10×6 logical px, round caps.
  - Tick: 10×8 px, 1.8 px round stroke.
  - Radio dot: 8×8 px.

**The Folder-Tab Corner Rule.** A 6 px corner means "this is a tab". Do not use it on anything else.

## Components

### Buttons
Plain and paper-like, with one inked button per screen or dialog.
- **Default:** Bond White, Body Ink text, a 1 px Control Edge outline, 3 px corners, padding 6 × 14 px. Hover uses Bond Hover with Control Edge Hover. Pressed uses Bond Pressed.
- **Primary (`make_primary`):** an Ink Navy fill and outline, white semibold text, padding 6 × 18 px. Hover and pressed use their own shades, and the cursor becomes a pointing hand. Every dialog's OK button and the Sign in button are primary.
- **Danger:** a default button with text-returned text.
- **Focus:** a 2 px Current Blue border, with padding reduced by 1 px so the button does not grow. On the primary button the focus border is the ink-navy-focus blue.
- **Disabled:** Disabled Ink text on Bond Quiet. A disabled primary button is a pale grey-blue fill with near-white text.

### Inputs / Fields
- **Style:** line edits, drop-downs, number boxes, date boxes and plain text boxes share one look: Bond White, Body Ink, a 1 px Control Edge outline, 3 px corners and padding of 4 × 6 px. Placeholder text is Muted Ink.
- **Focus:** the border turns Current Blue. Selected text is Current Blue with white text.
- **Read-only:** Bond Quiet background.
- **Disabled:** #F7F5EF background with #8A8273 text.
- **Drop-downs and date boxes:** reserve 26 px on the right for the chevron (a 24 px borderless drop area). Their lists use Current Fill for the highlighted item.
- **Number boxes:** stacked up and down buttons, 22 px wide, separated by Row Rule lines, with Bond Hover on hover.

### Tick boxes and radio buttons
- **Indicators:** 14 px, Bond White, with a 1 px Control Edge outline. Tick boxes have 2 px corners; radio buttons are round. There are 7 px between the indicator and its label.
- **Hover:** Control Edge Hover. **Focus:** a Current Blue outline.
- **Checked:** the Kraft Ink tick or dot image.
- **Disabled:** a #DDD6C6 outline on #F7F5EF, with the Disabled Ink tick or dot. The label turns #8A8273, so a disabled choice does not read as available.
- **Checkable group boxes:** these use the same tick-box indicator.

### Navigation
- **Rail:** Manila, 220 px. A 4 px Folder Edge runs down its right side, drawn by `Rail` and `NavList`, and breaks around the selected tab. Rail text is Kraft Ink at 10.5 pt.
- **Tabs:** padding 9 × 12 px, set 10 px in from the left edge, with 1 px between tabs. Hover uses Manila Hover. The selected tab is white, with Body Ink semibold text and a Folder Edge outline on its top, left and bottom, open on the right. Disabled tabs use Rail Muted.
- **Review-count pill:** on the Work queue tab, an amber pill with Body Ink bold digits shows how many records need review. It sits 12 px from the tab's right edge, and its tooltip says the same in words.

### Folder tabs (tab widget)
- Tabs are Manila with Kraft Ink text, a Folder Edge outline and 6 px top corners. They have padding of 7 × 18 px and 3 px between them.
- Unselected tabs drop 3 px.
- The selected tab is white and opens into a white pane outlined in Folder Edge.

### Tables
Every table goes through `ruled_table`:
- No grid, and no alternating row fills.
- Rows are 34 px, with a 1 px Row Rule under each row.
- Headings use Muted Ink semibold on white, with padding of 7 × 8 px, closed by the 2 px Kraft Ink rule.
- The selected row is Current Fill with Body Ink text, and it stays the same when the table loses focus. Status words keep their status colour on the selected row (`KeepColourDelegate`); every status text colour passes 4.5:1 on Current Fill.
- The last column stretches.
- Status words are semibold in their status text colour.

Tables that sit on the page or inside a tab pane are frameless (`ruled_table(table, framed=False)`): the Work queue, Search, and the Users and Audit log tables. The import file list keeps its 1 px Row Rule frame.

### Record row: status tab and label strip (signature)
Column 0 of the Work queue and Search tables is drawn by `ReferenceDelegate`:
- **Status tab:** an 8 px tab in the record's tab colour, inset 4 px from the top and bottom of the row. It is painted by the shared `paint_status_tab`.
- **Label strip:** 10 px further right, a white rectangle with a 1 px Label Edge outline. It holds the reference number in Consolas, inset 8 px, cut short with "…" if it does not fit. The strip is 8 px taller than the text, but never taller than the row minus 8 px.
- **Status words:** the Status column writes the status in words.

### Status label (Review header)
`StatusLabel` shows the record's status at the top right of Review:
- An 8 px file tab, painted by `paint_status_tab`, inset 3 px from the top and bottom.
- The status words after it, in the status text colour, semibold at 11 pt, with an 18 px left inset that holds the tab.

It is not a filled badge.

### Banners
Banners are one-line or wrapped labels with a 1 px edge, 3 px corners and padding of 6 × 10 px. A **warning** (amber) is used for low-DPI scans, unapproved exports and text reading being unavailable. A **note** (brick) carries the reviewer's return note and sign-in and dialog errors.

### Group boxes
- **Boxes:** each has a Row Rule outline, 4 px corners, and padding of 10 / 8 / 8 / 8 px. The title is Kraft Ink semibold, inset 10 px from the left.
- **Flat:** a flat group box is only a 1 px Row Rule along the top, with no padding.
- **Record details on Review:** a checkable group box. While closed it is the flat rule with its tick box. While open it is a full box with the details form and Save details.

### Menus, status bar and tooltips
- **Menu bar:** Pale Manila with a Manila Rule underline. Items have padding of 4 × 10 px and turn Manila when highlighted.
- **Menus:** white with a Control Edge outline. Items have padding of 6 / 28 / 6 / 12 px and turn Current Fill when highlighted.
- **Status bar:** Pale Manila with a Manila Rule top line. Labels use Status Bar Ink with padding of 2 × 10 px.
- **Tooltips:** Body Ink background with white text and padding of 4 × 8 px.

### Wait window
- Shown only while slow work runs in the background, today the old Word (.doc) export, which waits for Microsoft Word to start.
- A white dialog, at least 380 px wide, with one wrapped sentence saying what is being made, and a moving bar below it. It has no buttons and cannot be closed; it closes itself when the work is done. Other windows take no clicks meanwhile.
- **Bar:** 8 px tall, Pale Manila track with a Manila Rule edge and 4 px corners. A Kraft Ink segment with 3 px corners slides along it. Never Ink Navy (that is the One Press colour) and never Current Blue (that means "where you are").
- Quick work (.docx and .txt export, saving) keeps the hourglass cursor instead, so the window never flashes up for a moment.

### Review pair: scan view and text editor
- **Scan:**
  - The scan sits on Scan Desk.
  - Words the reader was unsure of get a see-through amber box with no outline.
  - The word being checked gets a 3 px Current Blue outline, drawn 3 px outside the word.
  - Ctrl + mouse wheel zooms in steps of 1.25.
- **Text:**
  - The editor is white with a Row Rule border, at 11.5 pt.
  - Words still to check have the Weak Word background, and text selection is Current Blue.
  - A picture whose file is missing shows as a Row Rule grey box of the same size.

### Scrollbars
- Scrollbars are 12 px thick and have no arrow buttons.
- Handles use the Scrollbar colour, with 4 px corners, a 2 px inset and a 28 px minimum length. They turn Folder Edge on hover.
- Splitter handles are invisible until hovered, then show a Row Rule.

## Do's and Don'ts

### Do:
- **Do** write the status in words wherever its colour appears, as a file tab (`paint_status_tab`) followed by the words.
- **Do** build every table with `ruled_table`, and use `make_record_table` for any list of records so it gets the status tab and label strip. Pass `framed=False` when the table already sits on the page or in a pane.
- **Do** give each screen and each dialog exactly one ink-navy main action (`make_primary`), and keep destructive actions away from it.
- **Do** use the theme constants and `STATUS_COLORS` / `STATUS_TAB_COLORS`. Do not type new hex values into screens.
- **Do** keep sizes in Qt points, with a base of at least 10 pt, and turn on tabular figures for numbers in columns.
- **Do** draw new arrow, tick or dot images with `tools/ui_icons.py`, in Kraft Ink and Disabled Ink, at 1× and 2×.
- **Do** check every screen at 1366×768 as well as 1920×1080.

### Don't:
- **Don't** return to the old slate look: no slate rail, no grey background, and no filled status pills floating in white panels.
- **Don't** use ink-navy or Current Blue for decoration, headings or a second emphasis.
- **Don't** put status colours on row backgrounds, alternating rows, panels or badge fills.
- **Don't** add shadows, gradients or animation.
- **Don't** replace standard Qt controls with custom-drawn widgets. Restyle them through the stylesheet.
- **Don't** put LGU seals, office logos or office branding in the app chrome.
