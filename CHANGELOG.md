# Changelog

What changed in each version of ArchiveScan OCR, newest first. The version is shown in
Help > About, in the installer's file name, and in the program's file properties.

## 0.7.0 (2026-12-08)

**Forms look like the paper**

- A form's Word file and Review screen now follow the printed page row by row: each label
  sits where it is printed, using tab stops, and the dotted fill-in lines come out as
  dotted leaders (`NAME ............ AGE ......`), not as blank space.
- Rows of nothing but fill-in lines (answer lines, the numbered job lines) are kept as
  blank dotted rows, and a gap between two columns of lines stays blank.
- Headings on dark bars (`EDUCATION`, `EMPLOYMENT HISTORY`) are white on a dark band, at
  the size they are printed. All section bars on a page share one size; a large title on
  a bar (`BIO-DATA`) keeps its own.
- The letter size and the space from one row to the next are measured from the page, so
  the form fills its paper the way the original does (on the test photo, every row within
  about 1.5 points of the paper). Rows wider than the paper's text area are squeezed in,
  keeping their columns.
- Bar headings read in pieces are joined again (`EM PLOYM E NT H | STORY` →
  `EMPLOYMENT HISTORY`), including the letters at the very edge of a photo.
- Fewer leftovers on forms: lone brackets and dashes, frame edges read as letters (`wn`),
  and underscores at the ends of words are dropped. Dashes and peso signs next to a word
  are kept, and an `I` read as `|` (`| hereby certify`) is put back.
- The form's lines are drawn too: section rules, double borders, the box for an ID photo
  and frame lines are traced from the page and drawn in the Word file and the Review
  screen where they are printed. The dark heading bars are drawn in their printed shape
  and size (slanted or curved ends included), with the heading white on top.
- Small print the reader passed over beside a bar or a box (`(NOT RELATED TO YOU)`) is
  looked at again and added when it reads clearly.
- Text that follows a dark bar or comes after the end of a fill-in line (`PHOTO` beside
  `POSITION DESIRED ......`) starts at its own printed place instead of running on.

**Automatic correction**

- Words joined by a hyphen are kept when each part is a real word: `BIO-DATA` is no longer
  "corrected" to `BLO-DATA`.
- Words cut off at the edge of a photo get their missing letters back when the word lists
  allow only one word: `HARACTER REFERENCES` becomes `CHARACTER REFERENCES`, and `JMBER`
  becomes `NUMBER` when the page says `NUMBER` elsewhere. Up to two letters are put back,
  only on the cut side, and the change is marked like every automatic change, with the
  reading shown. When several words fit, the language model (if installed) picks one or
  keeps the reading. A word the photo cut through that still reads as a real word (`ORT`
  of `PASSPORT`), or that nothing fits, is highlighted for the approver instead.

**Photos of IDs and certificates**

- A photo is no longer turned upside down or sideways by mistake. The reader's guess of
  which way is up is often wrong on photos, so the page is now read both ways and only
  turned when the turned page reads better. This adds a few seconds, and only on pages
  the reader thinks are turned.
- The fine pattern printed behind the text of IDs, passports and certificates is no
  longer taken for rows of dotted fill-in lines, which wiped out the text on it. The dots
  of a printed fill-in line are evenly spaced; the specks of a pattern are not.
- The contrast step is skipped when it would bring out the pattern behind the text and
  make the text harder to read. Faded pages and grainy scans still get it.

**ID mode**

- A page that reads as a passport, driver's license or ID card (its title, its field
  labels, or a passport's machine-readable lines) is handled as an ID: the form clean-up
  is left out, and the step list shows `id:passport`, `id:license` or `id:card`.
- **A reading model trained on ID print.** ID pages are read with `eng_id`, Tesseract's
  English model trained further on 10,000 made-up ID text lines (names, addresses, dates,
  ID numbers, machine-readable lines and the usual printed labels, on security patterns,
  blurred and compressed like phone photos). No real person's ID was used. On 1,000
  held-out lines its character error is 5.7% instead of 18.7%. Other pages are read as
  before. The model (5 MB, Apache 2.0, derived from tessdata_best) ships with the program;
  `tools/id_training` makes it again.
- **The passport's machine-readable lines** (the two rows of `P<...<<<`) are read again row
  by row with only the characters they may hold, and repaired with their check digits:
  look-alikes (`O`/`0`, `B`/`8`), lost or extra `<` filler and junk after the names are put
  right only when every check digit then agrees. When they do, the rows are marked sure
  (`mrz:ok`); when they cannot be settled, they stay highlighted (`mrz:unsure`).
- The printed passport number and dates follow the machine-readable lines when they
  differ only by look-alikes or by one digit; a printed name one letter off is
  highlighted, not changed (names carry no check digit).
- **Dates and numbers on IDs** are put right where a look-alike slipped in: `O7 OCT 1991`
  → `07 OCT 1991`, `2O31/O5/17` → `2031/05/17`, `NO3-12-345678` → `N03-12-345678`, a
  license number read in two pieces is joined, `0+` → `O+`, and `87 L15 P2` →
  `B7 L15 P2` (block and lot). A value that cannot be right (the year `7031`, month 13) is
  highlighted for the approver, not guessed. Every change is shaded and keeps the reading,
  like all automatic changes.
- On two test photos of IDs, the passport now gives all 13 of its data values exactly
  (version 0.6.0: none, the photo was turned upside down) and the driver's license 11 of
  14 (92% of the letters and digits; 0.6.0: no words at all). The small printed labels are
  read less well (about 44% on the passport photo, 81% on the license). On made-up test
  photos, every data value is read exactly. See Known limitations.

**Small images and WebP**

- **WebP images can be imported**, as sent by chat apps and saved from web pages.
- **A page shrunk to a small image is read at the right size.** A copy of a whole page
  sent through a chat app is often only 700 to 1,300 pixels across, about 70 to 100 DPI,
  with letters a few pixels tall: almost nothing was read. Such a page is now recognised
  by its tiny print, its resolution is worked out from its shape like a phone photo's,
  and it is enlarged to 300 DPI before reading (step list: `dpi:90`, `enlarge:3.3`). A
  scan or photo whose resolution is below 150 DPI is enlarged the same way, at most four
  times. Small items with ordinary print, such as an ID card scanned at 300 DPI, are left
  as they are.
- On a test image of a tax certificate (BIR Form 2316) sent as a 769-pixel-wide WebP,
  6 of 17 filled-in values are now read exactly, with 85% of their letters and digits
  right (before: none; the file could not even be imported), and 89% of the letters of
  the printed labels (before: 38%, which is what unreadable text scores). A synthetic page
  shrunk to 90 DPI reads at 99.5% (78.7% without enlarging).

**Digits in boxes**

- Numbers written one character per box, as on tax and government forms (a TIN, the
  year, a date of birth, a ZIP code), are read box by box. A row of boxes is recognised
  by its walls and the short ticks between its cells. The walls are taken out before
  reading, so they are no longer read as `|`, `1`, `l` or `)`, and the characters are read
  together as one number (`2024`, `07141990`). Groups of boxes with a dash between them
  (a TIN) come out as separate numbers: `123 456 789 00000`.
- Empty rows of boxes (an unused contact number or ZIP code) no longer turn into junk
  letters.
- A number with more or fewer characters than the boxes filled is highlighted for the
  approver.
- Single tick boxes, ruled tables, small grids with a number in each cell and names written
  on a line are not taken for rows of boxes. The step belongs to the forms setting
  ("Forms: skip dotted fill-in lines and read headings on dark bars"); the step list shows
  `boxes:N`.
- On the BIR Form 2316 test image every boxed value is now read exactly, and 14 of the 17
  filled-in values (95% of their letters and digits; before: 6 of 17, 85%). On made-up
  forms every boxed value is read exactly from a scan, a 90-DPI chat copy and a phone
  photo.

Records read earlier are not changed: import the photo or scan again to get the new
layout, the ID reading and the boxes read one by one.

## 0.6.0 (2026-12-05)

**Phone photos**

- A photo of a page taken with a phone is now cut out of its background (a table, desk or
  wire rack) before reading, and squared up when it was taken at an angle. The rack or
  table is no longer read as rows of junk letters.
- Phones store a made-up resolution (usually 72 DPI), which made the page look 32 by 57
  inches and the Word page huge. That number is now ignored, and the paper size (A4,
  Letter, Folio or Legal) is worked out from the page's shape.
- Settings: "Phone photos: find the page and cut away what is around it" (on by default).
  It only runs on images without a real resolution, never on scanner files.

**Forms**

- Dotted and thin fill-in lines are skipped when reading, instead of being read as
  `aaaasaaa` or `sesese`, and are not copied into the Word file.
- On a form, white headings on dark bars (`PERSONAL DATA`, `EDUCATION`) are read as text
  instead of being lost or copied as a picture. On other pages a dark banner is still
  copied as a picture, as before.
- On a form, each row of labels stays together on one line (`GIVEN NAME   SURNAME`) instead
  of the left column being read first and then the right.
- Settings: "Forms: skip dotted fill-in lines and read headings on dark bars" (on by
  default).
- On the blank bio-data form photo that showed the problem, the share of unsure words went
  from 84% to about 22%, and the average confidence from 23 to 82.

Records read earlier are not changed: import the photo again to get the better reading.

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
