# Changelog

What changed in each version of ArchiveScan OCR, newest first. The version is shown in
Help > About, in the installer's file name, and in the program's file properties.

## 0.5.0 (2026-12-05)

**Import**

- A PDF that cannot be opened (damaged, not really a PDF, or protected with a password) is
  no longer skipped without a word: the Import screen names the file and says what to do.
  Any other problem while adding a file is shown too, instead of nothing happening.

**Automatic correction**

- A record no longer stays "correcting automatically" until the program is restarted when
  the archive is busy (for example on a shared network folder) just as its turn comes. It
  is tried again later, and after a second failure sent for approval as it was read.
- A power cut during correction no longer uses up one of the record's two attempts.

## 0.4.0 (2026-12-04)

**Automatic correction**

- After a record is read, words the reader was unsure of are corrected automatically
  when the word lists are sure of the right word (for example `Departrnent` →
  `Department`, `Philippiues` → `Philippines`, `2O16` → `2016`). Then the record is sent
  for approval, so people only need to check and approve.
- Only unsure words are touched, one word at a time, and only to a word that looks
  almost the same; numbers only get look-alike digits fixed. Anything else stays
  highlighted in yellow for the approver.
- In the Review screen, changed words are shaded purple with a dotted line. Point at one to
  see what the scan was read as; **F6** and **Shift+F6** step through them. Changing the
  word takes the mark off. Word files made before approval shade them too.
- Optional **AI correction pack** (about 1.1 GB, offered by the installer on PCs with 8 GB
  of memory or more): a small language model that runs on the PC, offline, picks the
  right word when more than one fits. It runs in the background at low priority, uses at
  most 4 processor cores and closes after 5 idle minutes. It switches itself off on PCs
  that are too slow or short of memory.
- Settings: switch automatic correction or the language model off, and choose how many
  processor cores it may use. The System tab shows whether this PC uses the language
  model, the memory, and a speed test.
- The audit log shows each automatic correction (counts only, never the text).

**First in, first out**

- Records are read and corrected strictly in the order they were imported. **Retry** puts
  a failed record at the back of the line, so a record that keeps failing never blocks the
  others. After a power cut, records resume in their old place.

## 0.3.0 (2026-12-04)

**Old Word format (.doc) with Microsoft Word**

- Export > Old Word format (.doc) now works on any computer that has Microsoft Word.
  LibreOffice is no longer needed. It is still used when Word is not installed, or when
  Word cannot make the file.
- Word does the work hidden in the background, on a copy of the file, and closes when it
  is done. Documents you have open in Word are not touched.
- A small window says the .doc file is being made. The first time takes about 10 seconds
  while Word starts.
- The System tab (Administrators) shows which program makes .doc files on the computer.

**Fixed**

- Importing PDF scans failed in the installed program (0.1.0 and 0.2.0) because a small
  part Python needs was left out of the installer. It is included again, and every new
  version is now checked by opening a PDF before the installer is made.

## 0.2.0 (2026-12-04)

**New look**

- The left menu is now a manila folder rail. The screen you are on is a white tab pulled
  out onto the page, and Work queue shows how many records need review.
- In the Work queue and Search, every record starts with a coloured tab for its status:
  amber needs review, red returned, green approved, grey waiting. The status is always
  written in words too. Reference numbers sit on a typed label.
- The Review screen shows the record's status the same way. The word being checked on
  the scan is outlined in blue. "Record details" folds to one line when closed.
- The main button of every screen and window is navy; blue always marks where you are.
  Outlines, tick boxes and hint text are darker, so they are easier to see on older
  monitors.
- Screen names, wording, translations and keyboard shortcuts (F3, F4) are unchanged.

**Word files closer to the scan**

- Logos, seals, banners and photos on a page are copied into the Word file.
- Paper size, margins, paragraph spacing, line spacing, indents, alignment and table
  column widths follow the scan.

## 0.1.0 (2026-12-04)

First version.

- Import scans (JPG, PNG, TIFF, PDF); the originals are copied into the archive and never
  changed.
- Pages are cleaned up and read offline in English, Filipino and Cebuano.
- Check the text beside the scan, with unsure words highlighted; submit, approve or return
  with a note.
- Export to Word (.docx), plain text, and old Word (.doc) when LibreOffice is installed.
- Users with Encoder, Reviewer and Administrator roles, and an audit log that cannot be
  changed.
- English and Filipino screens. Windows installer.
