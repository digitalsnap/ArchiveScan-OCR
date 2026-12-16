# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop

Windows 10/11 64-bit desktop application built with PySide6 (Qt Widgets, Fusion style plus
an application stylesheet in `app/ui/theme.py`). Not a web app: screens are native Qt
widgets; controls are standard Qt controls, plus a few drawn ones (slides, loupe, word
strip, switch, days ring) that work with the keyboard too.

## Users

Records staff in Philippine local government (LGU) offices: municipal and city records
offices, civil registrars, treasurers, barangay halls. Three roles share one PC or one
archive folder:

- **Encoder**: imports scanned pages, fills in record details, corrects the OCR text
  beside the scan, submits for review.
- **Reviewer**: checks the text against the scan, approves it or returns it with a note,
  exports the Word file.
- **Administrator**: manages user accounts, reads the audit log, sets reading and
  clean-up options.

Computer experience is mixed. Offices run a mix of older PCs with 1366×768 monitors and
newer full-HD (1920×1080) machines; every screen must work well on both.

## Product Purpose

Turn paper records into searchable, editable Word files without sending anything off the
PC: scan → clean the image → read the text (Tesseract, English, Filipino, Cebuano) →
check it beside the scan → export an editable .docx that follows the original page
(paper, margins, spacing, logos and seals). Success: records are digitised accurately,
every change is accountable, and the original scan stays the official copy.

## Positioning

Fully offline and built for LGU records work: plain-language screens in English and
Filipino, an encoder → reviewer workflow with an append-only audit log, original scans
never changed (SHA-256 fingerprinted), and Word output that keeps the office's
letterhead, seals and page layout.

## Operating Context

- Day-long use: the review screen (scan on the left, text on the right) is where staff
  spend most of their time; words the reader was unsure of are highlighted, F3 jumps to
  the next one, F4 marks it checked.
- Records move through statuses: imported, processing, needs review, returned (with a
  note), approved, archived, failed. Reading runs in the background while staff keep
  working.
- Output goes to department heads, auditors and the public as Word files; the app itself
  is shown to officials and procurement.

## Capabilities and Constraints

- No network code anywhere (no telemetry, update checks, cloud OCR or online accounts).
- Every user-facing string goes through Qt translation (`self.tr`); English and draft
  Filipino ship today. Wording is plain language.
- UI never blocks: reading runs in a background thread pool.
- Bundled with PyInstaller into an installer; fonts available are the Windows system fonts
  unless a font file is bundled.

## Brand Commitments

- Name: ArchiveScan OCR. One neutral product look, the same in every LGU office; no LGU
  seals or office branding in the app.
- Must stay exactly as they are: the review layout (scan left, text right, side by side),
  screen names and wording (and their Filipino translations), and the keyboard shortcuts
  (F3 next word to check, F4 mark as checked, and the rest).

## Evidence on Hand

- Synthetic sample scans with made-up names in `tests/fixtures/samples/` (letterheads with
  seals, a banner, tables, two-column pages). No real records, customers or testimonials;
  none may be invented.
- Screenshot tool: `python tools/screenshots.py` builds a throw-away archive from the
  samples and saves every screen.

## Product Principles

1. Official and trustworthy first: the app should look like a serious government records
   tool fit to show department heads, auditors and procurement.
2. The scan is the authority: the interface keeps the original page and the text side by
   side and never hides which words still need checking.
3. Plain language, no training required: every screen says what it is for and what to do
   next.
4. Works on the oldest PC in the office: readable and uncrowded at 1366×768, not wasteful
   at 1920×1080.

## Accessibility & Inclusion

Mixed computer experience and older monitors: readable text sizes, strong contrast, and
status never shown by colour alone. Full keyboard use on the review screen.
