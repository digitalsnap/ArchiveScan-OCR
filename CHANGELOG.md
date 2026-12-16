# Changelog

What changed in each version of ArchiveScan OCR, newest first. The version is shown in
Help > About, in the installer's file name, and in the program's file properties.

## 0.13.1 (2026-12-16)

**Dark scanner edges are cut off crooked pages too**

This was a problem in earlier versions as well:

- When a page lay crooked in the scanner, the program straightened it but left the dark edge
  of the scanner in the picture, and so in the **Mirror copy** too. Now the dark edge is cut
  off after straightening. Dark heading bars and photos on the page itself are kept.
- A slightly crooked page with dark all around it was not straightened at all. Now it is.
- The paper size of the Word document is measured correctly on such pages.
- This applies to pages read from now on. Records read before stay as they are.

## 0.13.0 (2026-12-16)

**A new look: the light table and the loupe**

- Every screen has been redrawn in light, calm colours. Scans lie on a bright panel, like
  slides on a light table, and a round **loupe** shows the part you point at, large enough
  to read. Screen names, steps, shortcuts and your records are the same as before.
- **Work queue** shows each record as a small picture of its first page. Point at one to
  read it without opening it; the words still to check are marked. The **Slides / List**
  buttons at the top switch to the table you know.
- **Review** has the loupe on the scan. It follows the mouse, and rests on the word you are
  checking. A strip below shows every word still to check as a piece of the paper beside
  what was read: click one to go to it. The **Loupe** switch at the top turns it off.
- **Search** shows the found word on the scan itself. The arrow buttons go through every
  place in the record.
- **Import scans** shows the files as pictures before you import them, so a wrong page is
  seen early.
- **Pages…** and **Redacted copy…** have a loupe too. Under a black mark it shows exactly
  what the mark covers.
- **Settings › Scan clean-up** shows a sample page before and after the clean-up you choose.
- **Users and audit log**: the audit log now says in plain words what was done, and shows
  the history of the record you choose. A card explains what each role can do.

**The 30-day trial is easier to see**

- The days left are shown at the foot of the screen list, on every screen. Click them to
  open **Help › Licence**, which now also says what always works and what needs a licence.
- The days are counted again at midnight, also when the program stays open, and every
  screen changes at once.
- The first start says how many days of the trial are really left on this computer.
- After the trial, buttons that would read a page again are off and say why, and **Read
  waiting records** gives one message instead of one for each record.
- A licence for next year can be installed before this one ends. **Help › Licence** shows
  the day it starts, and the days left count both.
- The rules have not changed: after the trial, every record can still be opened, checked,
  approved, searched and exported. Only importing and reading new scans stop.

**Small screens and the keyboard**

- Every window now fits a 1366 x 768 screen, also when Windows shows text at 125 %. Before,
  some buttons could lie below the edge of the screen.
- A line shows where the keyboard is in slides, lists and scans, and screen readers hear
  the names of lists and the title and status of each record.

**Lighter on the computer**

- Pictures are read in the background and take a fixed, small amount of memory.
- Looking at the **Mirror copy** of many records no longer fills the memory: it could hold on
  to more than 400 MB until the program was closed.
- The windows **Pages…** and **Redacted copy…** give their memory back when they are closed.
  Before, they kept it until you signed out, up to 22 MB each time.
- The word lists of the automatic correction (about 90 MB) are put away when nothing has been
  corrected for ten minutes.
- Opening a long record is much quicker: on our test computer, ten pages in about a quarter
  of a second instead of almost three. **Mark as checked** and **Next word to check** are quicker too.
- The **audit log** opens at once the second time as well. With 500 entries it could stop the
  program for over half a minute.
- Adding and importing large files, and **Check database**, no longer stop the window.
- The program starts sooner when the archive holds many records, and searching for a common
  word takes half the time.
- The list of records is not read again and again while the window is minimised.
- Large PDF files no longer disturb each other when several are open at once.

**Corrections are safer**

These were problems in earlier versions too:

- Opening the record you are already working on no longer throws away corrections that were
  not saved yet. Neither does **Save details** when a reference number is already used.
- **Ctrl+Z** after correcting a marked word brings the word back, and **Ctrl+Y** brings your
  correction back. Before, both could lose it.
- **Approve**, **Submit**, **Return** and **Export** stop if someone else saved a newer text
  while the record was open here, and show that text first. Before, a text you had not seen
  could be approved.
- **Ctrl+S** also saves the record's details, and the program asks before typed details are
  lost. After **Discard**, the saved text is shown again.
- **Redacted copy…** asks before closing when marks are not saved yet.
- When the screen is locked, open windows such as **Pages…** are hidden as well, and the
  screen is hidden first, before anything is saved. If your changes could not be saved then,
  the program says so when you sign in again, and asks before signing out loses them.
- The program's log file no longer holds the names of scanned files.
- Dropping a link from a web browser on **Import scans** no longer adds unrelated files.

## 0.12.0 (2026-12-15)

**Checking time report**

- Administrators get a new tab, **Users and audit log › Checking time**. It shows how
  many minutes of checking a page takes in your office, and how many words still needed
  correcting, using your own approved records. It answers the question every trial
  should settle: how much staff time does a page really take?
- Time is counted only while someone in **Review** uses the keyboard or mouse on a
  record they can change or approve. Breaks of more than 2 minutes, and records that
  are only looked at, do not count.
- Times are added up per record and per kind of document, never per person: the report
  does not show who checked what.
- The figures cover the last 30 days or every approved record. **Copy figures** puts
  them on the clipboard, ready to paste into a spreadsheet or a letter.

## 0.11.0 (2026-12-11)

**Subscription licence and 30-day trial**

- A new copy works fully for 30 days. **Help › Licence** shows how many days are left,
  the licence details, and this computer's **machine code** (with a Copy button): send
  that code to your supplier when you buy or renew.
- A licence is a small file (`.lic`) that names the computers it covers and its first
  and last day. An Administrator opens it in **Help › Licence › Open licence file…**.
  The program never connects to the internet to check it; a file changed by hand is
  refused.
- The status bar shows the trial or licence. From 30 days before the end date it turns
  yellow, and in the last week a reminder shows after sign-in.
- For 14 days after the end date everything still works, so a renewal still going
  through purchasing does not stop the office.
- After the trial or licence ends, nothing is locked away: every record can still be
  opened, corrected, approved, searched, exported and printed. Only importing new scans
  and reading them stop. Records already imported wait in the Work queue and are read
  as soon as a licence is installed; scans in the scanner folder stay there until then.
- Setting the computer's date back does not bring a trial or licence back.
- Installing a licence is written to the audit log.

## 0.10.1 (2026-12-10)

**The mirror copy copies screen pictures more exactly**

- Before a word is redrawn as text, the program now draws it in the page's font and
  compares it with the print under it. Where the two do not look alike (an icon, a
  rating star or part of a photo read as letters, or print read as another word), the
  print is left in the picture exactly as scanned. On a screenshot of a speed-test page
  the icons beside the numbers, the rating stars and "Change Server" now look as
  scanned; before, they came out as "D 3", "O n", "4%4%" and letters drawn over letters.
  On a bill, a photo's lettering, a smiley and an envelope icon now stay as they are.
- The page's font is chosen by the shapes of its letters, not only by their widths, so
  screen print and bill print come out in a plain font like Segoe UI or Arial instead
  of a font with serifs like Georgia.
- A word corrected in review is always redrawn as corrected.
- Records already read need nothing done: the mirror copy is made fresh each time it is
  shown or exported.

## 0.10.0 (2026-12-10)

**Small print is read much better**

- Bills, statements, receipts and other pages with small print (about 6 to 9 point) are
  read a second time from a copy of the page enlarged before it is turned black and
  white, so small letters keep their shapes. The page picture in review keeps its size,
  and words still line up with it.
- That second reading uses a new English model trained on bill and statement print
  (made-up bills and statements only, no real ones). Letters, forms, certificates and
  other pages with ordinary print are read as before.
- On a made-up bill, the share of words read right went from 95% to 99% at 300 DPI,
  from 84% to 97% at 200 DPI and from 56% to 96% at 150 DPI. On six other made-up
  statements: from 94% to 96%, from 82% to 96% and from 48% to 96%.
- Phone photos gain little: about 92% of a bill's words on a sharp photo of the whole
  page (as before), about two thirds on a small photo sent through a chat app (under
  about 1,000 pixels wide). Scan the paper at 200 DPI or more where you can.
- Pages with small print take two to two and a half times as long to read (they are
  read twice: about 8 seconds instead of 4 for a bill scanned at 300 DPI).
- Records already read are not changed. To read one the new way, import its scan again.

## 0.9.0 (2026-12-10)

**See the mirror copy while you review**

- The review screen has a new **Mirror copy** tab beside **Text**. It shows the page as the
  Word and PDF copy will look: logos, photos, barcodes and boxes copied from the scan, the
  text laid over them where it is printed, including changes not saved yet. Words still to
  check are shaded; click one to jump to it in the text and fix it there. The mirror is
  made in the background (a few seconds a page), so the screen never freezes.
- **Export…** now makes a **Mirror copy** (Word and PDF) unless you choose **Flowing
  text**. Records read before the page pictures were kept still export as flowing text.

**Archive PDF (PDF/A) for keeping**

- **Export…** has a new choice for approved records: **Archive PDF**. Each page is the
  page as checked in review (straightened and cleaned), with the approved text invisible
  behind it, so the file can be searched and its text copied. The untouched scan files
  are attached inside the PDF, each with its SHA-256 fingerprint. The file follows PDF/A-3b,
  the standard for keeping documents for the long term, and opens in any PDF reader.
  It is saved as `<reference>-archive.pdf`. On the command line: `--pdfa archive.pdf`.

**Blank pages are skipped**

- A page with nothing on it (the back of a two-sided scan) is no longer read. Light
  show-through, scanner edge shadows, specks and filing holes (punch holes, dark or grey)
  do not count as something on the page; a page number, a signature or a short note does. The review screen names the pages
  skipped, with **Remove blank pages** and **Read them anyway**. Switch this off in
  **Settings** ("Skip blank pages").

**Scanner folder**

- In **Settings › This computer**, choose the folder your scanner saves to. While someone
  is signed in, each new scan there is imported as a record of its own (titled with its
  file name), read, and moved to an `Imported` folder beside it. A scan already in the
  archive, even a deleted record, is not imported twice. The audit log records these
  imports as coming from the scanner folder.

**Office word list**

- In **Settings**, list the barangays, streets, offices, people and other words your
  records use often, one per line (or add them from a text file). Automatic correction
  prefers them over similar words it was unsure of. The audit log records how many words
  the list has, never the words.

**Page tools**

- **Pages…** on the review screen and in the Work queue: put pages in order, turn a page,
  take a page out (and put it back), split a two-page spread into its two pages, or read a
  page that was skipped as blank. Moving and taking out pages keeps the text already
  checked. Only the pages turned, split, put back or read anyway are read again, and the
  program asks first when their text was edited. The original scans are never changed.

**Redacted copies for release**

- **Redacted copy…** on the review screen: click words to black them out or draw a box
  over an area (a signature, a photo). **Find** proposes TIN, PhilSys, SSS, UMID, PhilHealth
  and Pag-IBIG numbers, driver's licence and passport numbers, phone numbers, e-mail
  addresses, birth dates and the names on the office's list (set in **Settings**); untick
  what may stay. The marks are kept with the record.
- For approved records, **Export redacted copy** writes `<reference>-redacted.pdf` (PDF/A-2b,
  the black boxes burned into the page pictures, the hidden words left out of its text)
  and `<reference>-redacted.docx`. The record itself is not changed. Neither file carries
  the original scan, the record's title or its tags.
- Each mark remembers the page picture it was drawn on. When a page is read again and its
  picture comes out differently (other clean-up settings, for example), its marks are
  flagged "check again" and no redacted copy is made until someone has looked at them on
  the new picture and clicked **Boxes checked**, so a box can never quietly miss what it
  covered.

**For developers**

- `tools/benchmark.py` compares ArchiveScan's reading with another OCR program's on approved
  records, in a private folder outside the repository. It prints numbers only.

## 0.8.2 (2026-12-10)

**Mirror copy as a PDF too**

- A mirror copy can now also be saved as a PDF, from the same pages as the Word file: the
  scan's own picture of each page, with the text laid over it as real text at its printed
  place, size, weight and colour. In **Export**, choosing **Mirror copy** also ticks **PDF
  of the mirror copy (.pdf)**; untick it for the Word file alone. The PDF looks the same
  on any computer (the letters it uses are carried in the file), and its text can be
  searched, selected and copied. Unsure words are highlighted and automatic changes
  marked until the record is approved, as in the Word file. Flowing text is not written
  as a PDF. On the command line: `--mirror --pdf copy.pdf`.

## 0.8.1 (2026-12-10)

**Boxed notes are text, not pictures**

- A ruled box around a line or two of text (a "Thank you for your payment." note, an
  "Amount to pay" box) was taken for a picture: its words could not be edited or searched,
  in the mirror copy or in the flowing copy. Such a box is now read as text. In the mirror
  copy its words become editable on top of the box, which stays as printed (shading
  included). A box with anything else in it (a logo, a seal, a row of one-character
  boxes) is still copied as a picture. Records read before this version keep their boxes
  as pictures: import the scan again.
- Mirror copy: a line printed in two sizes of letters ("Amount to Pay" in big letters,
  "(Total Amount Due)" small beside it) is drawn in its two sizes, not all in one.

**White text on coloured banners is read**

- A bill's banner (the company name and address in white across the top) is now turned
  black on white before it is read, like the white headings on a form's dark bars, with
  small marks such as full stops and the dots of i kept. On a made-up test bill, "MADE-UP
  TELCO" had been read as "V NGO" without being highlighted, and the mirror copy showed
  "MADE-UP VENGO" over the banner; the name and the address beside it are now read
  exactly. This follows the setting "Forms: skip dotted fill-in lines and read headings
  on dark bars".
- White numbers on a banner are no longer taken for rows of boxes ("1000" was read as
  "000"), and a logo read as signs only (a ring read as "@,") is no longer taken for text.

## 0.8.0 (2026-12-08)

**Mirror copy: a Word file that looks like the original page**

- **Export…** now asks for a page layout. **Flowing text** is the Word file as before,
  and stays the default. **Mirror copy** gives a Word file that looks like the original
  page, made for proof of billing and other papers that must look like what was received.
- In a mirror copy each page is the scan's own picture, at the scan's paper size with no
  margins: logos, banners, photos, barcodes, boxes, rules and shading are exactly as
  scanned. The text is taken off the picture and laid back on top as editable text, at
  its printed place, size, weight and colour, in the nearest standard Windows font. White
  text on a coloured banner stays white.
- Numbers written one character per box are drawn one character in each box, with the
  box walls kept.
- The mirror copy uses the reviewed text: corrections made in review show in it, a word
  deleted in review is left in the picture as printed, and text typed in review goes
  under the line before it. Until the record is approved, unsure words are highlighted
  and automatic changes marked, as in the flowing copy.
- Print better left as it is stays in the picture: text written up or down the page,
  words inside a photo, words read too unsurely, and a lone mark read beside them.
- Small screenshots and chat-app copies: small print the reader ran over two rows is
  drawn as two lines again, letters blurred together are no longer taken for ruled lines,
  and the letters' colour is taken from the middle of their strokes, not their paler
  edges. On a screenshot of a real bill, about 96.6% of the page's pixels came out the
  same as the original after Word drew the copy, with every picture on it exact.
- The note "The scanned original remains the official copy" is printed small at the
  bottom edge of each page of a mirror copy.
- The mirror copy is made when exporting, from what the record already keeps, so records
  read with earlier versions can be exported as mirror copies too. The choice is recorded
  in the audit log and in `manifest.json` (`"layout"`).
- Command line: `python -m app.engine.pipeline bill.jpg --mirror`.

**Text from PDFs made by a computer**

- A PDF that carries its own text (an e-bill, an e-statement, a form saved from a
  program) gives that text word for word, with its sizes, weights and colours, instead of
  reading the page as a picture. Its words are not highlighted and automatic correction
  leaves them alone. The engine is shown as "PDF text".
- Scanned PDFs, PDFs whose text is a scanner's hidden reading, PDFs whose letters have no
  known meaning, and turned pages are read as before.
- In a mirror copy, a PDF page keeps the file's own pictures and drawing, and the file's
  font when it is installed on the PC.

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
