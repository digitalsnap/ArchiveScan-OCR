# Known limitations (v0.12.0)

## Reading text

- **Handwriting is not read.** Tesseract is trained on printed text. Handwritten entries,
  marginal notes and signatures come out as gibberish or are skipped; type them in during
  review.
- **Only tables with ruled lines are rebuilt as Word tables.** Tables without lines,
  merged or split cells, tables inside tables, rotated tables and tables that continue onto
  the next page come out as ordinary paragraphs, or as a simple grid that may need fixing.
- **Layout is close, not exact.** The Word file keeps headings, paragraphs, intentional
  line breaks (letterheads, signature blocks), ruled tables, page breaks and pictures (see
  below). Each page gets the scan's paper size and margins, and each paragraph its space
  above, line spacing, indents and alignment, measured from where the text sits on the
  scan. Not copied: fonts and font sizes (the Word template's are used, so lines can wrap
  at different words), bold and italic, and columns (two-column pages come out as one
  column). Signature blocks may sit a little left of where they were, so a wider font still
  fits on their lines. The paper size is a guess from the scan's size: a partly cropped page
  is matched to the nearest standard paper (for phone photos see below), and a page with
  little text gets its bottom margin from its top margin. The original scan is kept in the
  archive.
- **Records read before this version** keep the template's A4 page, margins and spacing
  when exported. To get the scan's layout, import the scan again as a new record.
- **Phone photos work, but a scanner is still better.** The page is found on what is
  around it (a table, desk or wire rack) and cut out. When its top and bottom edges, or all
  four, are in the photo, a page shot at an angle is squared up. Phones do not record the
  real size of the page, so it is worked out from the page's shape (A4, Letter, Folio or
  Legal). Not handled: a page no lighter than what is around it (white paper on a white
  desk) or one that fills the whole photo is left as it is; a curled or folded page is only
  squared up along its straight edges; text cut off in the photo itself cannot be read; and
  strong shadows or glare still cause misread words. This step only runs when the image
  has no real resolution stored (photos), never on scanner files; it can be turned off in
  **Settings** ("Phone photos: find the page and cut away what is around it").
- **IDs and other security-printed papers are not read perfectly.** Passports, driver's
  licenses, ID cards and certificates have a fine pattern printed behind the text, very
  small print, holograms and a photo of the holder, and a phone photo of one adds glare
  and blur. ID pages are read with a model trained on ID print, and a passport's
  machine-readable lines are checked by their check digits. On two test photos, a
  passport gave all 13 data values exactly and a driver's license 11 of 14 (92% of the
  letters and digits). The license photo was small and blurred: a year read with a wrong
  first digit is highlighted but not guessed, the decimal point of the height was lost,
  and an official's tiny printed name was not read. The small printed field labels are
  read less well (about 44% of the letters on the passport photo, 81% on the license).
  Only the machine-readable lines can prove a value right; names have no check digit. The
  language model works with words only and does not see the picture, so it cannot put
  right a misread name or number. The approver must check every value against the
  original. Where possible, scan the ID flat, or photograph it close up and sharp.
- **Small print (bills, statements, receipts).** Print smaller than ordinary letters is
  read a second time from an enlarged copy of the page, with an English model trained on
  made-up bill print. On made-up bills and statements, 96-99% of the words are read right
  from scans at 150 to 300 DPI. Phone photos gain little: about 92% of a bill's words on
  a sharp photo of the whole page, and about two thirds on a small photo sent through a
  chat app (under about 1,000 pixels wide), whose letters were lost before it was sent.
  Also not read well: white lettering on a coloured band with few words on it (a company
  name or hotline on a header band may be missed), and big letters printed over a photo
  inside a ruled box (they come out as a few unsure words for the reviewer to delete).
  At 300 DPI, print of about 10 point and larger is read once, as before, so ordinary
  letters are not slowed down; a page with smaller print takes two to two and a half
  times as long (8 s instead of 4 s for a 300 DPI bill on the development PC). The
  trained model replaces English only; Filipino and Cebuano are read as before.
- **Turning pages upright.** A page is turned only when it reads better turned, so a page
  with very little readable text may be left upside down or sideways. Rotate such an image
  before importing it.
- **Blank forms.** Dotted and thin fill-in lines are skipped when reading (they used to come
  out as rows of letters such as `aaaasaaa`) and are not copied into the Word file. A page
  with five or more fill-in lines counts as a form: it is read row by row
  (`GIVEN NAME   SURNAME`) instead of column by column, and its white headings on dark bars
  are read as text and shown white on a dark band. Labels are placed with tab stops and
  the fill-in lines become dotted leaders, at the letter size and row spacing measured on
  the page; the bar headings use the template's font, not the printed one. Numbers or
  letters the reader cannot make out (small row numbers such as `2.` to `6.`, an `M.I.`
  read as `MU.`) are left out or shown unsure. Words cut off by the edge of the photo get
  back at most two missing letters, and only when the word lists leave one choice (or the
  language model picks one): `HARACTER` becomes `CHARACTER`, but `ERT.` (`CERT.`) or `ORT`
  (`PASSPORT`) cannot be guessed and are highlighted for the approver; text the photo left
  out entirely cannot be brought back. Rules, boxes and the dark bars are traced from the
  page and drawn as shapes; they follow the paper as photographed, so a photo taken at a
  slight angle or of curled paper gives slightly wavy lines, and a very faint line may be
  missed. Lines are only drawn on form pages. The language model works with words only:
  it does not see the page and does not draw anything. On other pages a dark banner is
  still copied as a picture.
  Handwritten answers on the lines are still not read. A dark bar with very small or faint
  lettering may still be copied as a picture. It can be turned off in **Settings** ("Forms:
  skip dotted fill-in lines and read headings on dark bars"). Records read before this
  change are not updated: import the photo or scan again.
- **Pictures are copied as cut-outs of the scan.** Logos, seals, banners and photos are cut
  from the cleaned page and placed in the Word file: a logo beside the letterhead lines
  becomes a borderless table (logo | lines | logo), other pictures get a line of their own,
  aligned left, centre or right as on the page. They are images, not editable drawings, and
  their quality is that of the scan. Words inside a picture (a seal's lettering, a banner's
  title) are not read as text, so they are not searchable.
- **Anything the reader cannot read may be copied as a picture.** Handwritten signatures,
  initials, rubber stamps, handwritten notes and smudges are not text to Tesseract, so they
  can come out as pictures. In the review screen, right-click a picture (or select it and
  press Delete) to remove it. Administrators can turn picture copying off in **Settings**
  ("Copy logos, seals and pictures into the Word file"); it applies to records read after
  the change. Very faint or very small marks (under about 0.3 inch) are not copied, and
  logos printed on strongly coloured paper may not be found.
- **Multi-column pages** keep Tesseract's reading order, which is usually but not always
  column by column.
- **Accuracy figures come from synthetic samples.** The included accuracy report (about
  99.9–100% on clean, rotated, noisy, faded, bordered, two-column, table, letterhead-logo and
  banner samples) uses computer-made scans. Real archive paper — yellowed, stained, carbon copies, typewriter
  text, dot-matrix print, very small fonts — will score lower. Measure with your own
  scans before relying on a number.
- **Filipino and Cebuano models** are the standard Tesseract ones; old spellings,
  abbreviations and mixed-language documents produce more highlighted words.
- **PDF resolution is assumed.** PDF pages are rendered at 300 DPI, so a low-resolution
  scan saved inside a PDF does not trigger the "below 250 DPI" warning.
- **Small images are enlarged, not sharpened.** A page shrunk to a small image (a copy sent
  through a chat app) is enlarged to 300 DPI before reading, which brings back most of the
  text, but detail lost in shrinking cannot come back: expect more unsure words than from
  a scan, and use the original file (often a PDF) when there is one. Only a page whose tall
  letters are under 12 pixels is treated this way; a page shrunk less (letters 12 pixels
  or more, about 110 DPI and over) that records no resolution is read as it is and taken
  to be 300 DPI.
- **Rows of boxes are read box by box only when the boxes are closed.** A TIN, date or ZIP
  code written one character per box is read without the walls when its boxes have a top
  and a bottom edge and evenly spaced walls or ticks. Not handled, and read as before
  (walls as `|`, `1`, `l` or `)`): boxes drawn as ticks on a line with no top edge, and
  boxes bent by a curled or folded page. A character written over a wall loses the part on
  the wall. The dash printed between groups of boxes is not kept, so a TIN comes out as
  `123 456 789 00000`.
  Handwritten entries in boxes are not read. A number with more or fewer characters than
  the boxes filled is highlighted; check every boxed number against the original.
- **PDFs protected with a password cannot be imported.** The Import screen names the file
  and says so; save a copy of the PDF without the password, or scan the pages again.
- **A PDF's own text is used only when it can be trusted.** A PDF made by a computer (an
  e-bill, a saved form) carries its text, and that text is used word for word instead of
  reading the page. The page is read as a picture, as before, when its text is invisible
  (a scanner's own reading laid under the scan), when it has fewer than 20 letters, when
  a picture covers most of it and it has fewer than 200 letters (a scan with a few typed
  words on it), when more than 2 in 100 of its letters have no known meaning in the file,
  and when the page is turned (`/Rotate`).

## Mirror copy

- **Words are fixed in the text, not on the mirror.** The review screen's **Mirror copy**
  tab shows the copy as it will be exported; clicking a word there opens it in the text,
  where it is changed. The tab shows one page at a time, made fresh after each change (a
  few seconds a page), and the last few pages shown are kept while the record is open.

- **The text is redrawn in the nearest Windows font.** In a mirror copy everything that is
  not text (logos, banners, photos, barcodes, boxes, shading) is the scan's own picture, so
  it looks exactly as scanned. The text is laid over it, editable, at its printed place,
  size, weight and colour, in the closest of the fonts that come with Windows (Arial,
  Calibri, Segoe UI, Tahoma, Verdana, Trebuchet MS, Times New Roman, Georgia, Courier New).
  A bill printed in another font looks slightly different letter by letter. Print of a
  weight between regular and bold (common on web pages and screenshots) is drawn in the
  nearer of the two, often bold. A PDF with its own text keeps the file's words, sizes and
  colours, and its own font when that font is installed.
- **The words are the record's words.** The mirror copy shows the reviewed text, so it is
  only as right as the review. On a small or blurred image (a screenshot of an e-bill, a
  copy sent through a chat app) the small print is often misread: unsure words are
  highlighted until the record is approved, so fix them in review first. A screenshot of a
  bill measured about 96.6% of its pixels the same as the original after Word drew the
  copy, with all of its pictures exact; most of the difference is the redrawn letters.
  A word can also be read wrongly yet surely, and then it is not highlighted. White
  lettering on a banner is turned black on white before reading (from 0.8.1), but on a
  photo, or on a banner that is mostly empty of letters, it is read as printed and is
  more often wrong: check banner titles in review. Reading the banner can also change how
  the reader takes the lines next to it: on a made-up test bill the banner's name and
  address came out exactly, but the tax number on the strip below it came out unsure.
- **Some print stays as picture, not text.** Text written up or down the page, words
  inside a photo, words read too unsurely, a lone mark read beside them, and words deleted
  in review are left in the picture as they are. So are words whose reading, drawn in the
  page's font, does not look like the print (from 0.10.1): icons, stars and photos read as
  letters, print read as another word, and sometimes a word read right in very blurred or
  unusual print. They look right but cannot be edited or searched in the mirror copy (the
  flowing copy has the reviewed text); correct a misread word in review and it is
  redrawn. A ruled box around
  a line or two of text is read as text from 0.8.1; records read before keep it as a
  picture until the scan is imported again.
- **Text typed in review where nothing was read** goes on a line of its own under the line
  before it, in that line's style; on a page with no text it starts at the top left.
- **The note at the bottom of the page.** "The scanned original remains the official copy"
  is printed small at the bottom edge of every page, so a copy that looks like the original
  is not taken for it. It can overlap print that runs to the very bottom of the page.
- **Records read before 0.8.0** can be exported as mirror copies; their tables match the
  page a little less surely. A record whose page pictures are missing from the archive
  folder can only be exported as flowing text.
- **The PDF copy** (from 0.8.2) is drawn from the same pages as the Word file, but by the
  PDF reader instead of Word, so the two can differ very slightly letter by letter; on a
  made-up test bill the PDF matched the original a little more closely than Word's
  drawing of the Word file. Its text cannot be edited in a PDF reader: edit the record in
  review and export again. Only a mirror copy is written as a PDF, not flowing text. A
  file open in another program (a PDF reader, Word) cannot be replaced: close it before
  exporting again.

## Archive PDF, page tools and redacted copies

- **The archive PDF carries each page twice.** Each page is the cleaned picture, and the
  original scan is attached as well, so the file is about twice the size of the scans.
  It is made for approved records only. A record read before 0.9.0 whose page pictures
  are missing must be read again first.
- **A turned or split PDF page is read by OCR.** A PDF made by a computer gives its own
  text word for word, but once one of its pages is turned or split, that page is read from
  its picture like a scan.
- **Splitting a two-page spread** cuts at the gutter found near the middle of the page. A
  spread that is not centred on the scan, or a book scanned at an angle, may need turning
  first.
- **Blank pages.** A page with only a faint mark (a small pencil tick, a light stamp) can
  be taken for blank; the review screen lists every page skipped, and **Read them anyway**
  reads it. Filing holes count as blank paper only when they are round and filled (dark or
  grey); a hole that shows only as a thin shadow, a reinforcement ring or a staple keeps
  the page, which is then read as usual.
- **Redaction is as good as the marks.** Find proposes numbers and names it recognises;
  it does not know which other words are personal. Someone must look at every page
  before a copy is released. In the redacted Word file, pictures cut from the scan are
  left out of every page that has a mark, because where they sat on the page is not
  stored. Words typed in review that have no place on the page are checked against the
  list and the number patterns only. When a marked page is read again and its picture
  changes, its boxes are flagged to check again before a copy can be made: the program
  cannot tell by itself where a box should move.
- **The scanner folder is watched by one computer.** Set it on the computer the scanner
  saves to. Files are looked at every few seconds, and a scan is taken once it has stopped
  growing; files in subfolders are not imported.

## Automatic correction

- **The approver is responsible for the text.** Automatic correction only changes words the
  reader was unsure of, one word at a time, to a word in its word lists that looks almost
  the same (for numbers, only look-alike digits such as O→0 or l→1). It never adds or
  removes words, never changes layout and never looks at the scan. It can still pick the
  wrong word, so every change is shaded for the approver.
- **Most unsure words are left for a person.** On real scans most highlighted words are
  already right, or are punctuation, names, or text too damaged to guess. On synthetic
  misreadings the word lists fixed about 6 in 10 (130 of 215) and broke none. On the real
  reader's output for the test scans, 1 of 34 wrong words was fixed and none of the 46
  unsure-but-right words was changed. Names of people and places that are not in the word
  lists are only fixed when the same name appears correctly elsewhere in the record or in
  approved records.
- **The language model often keeps what was read.** When several words fit, the small
  model (Qwen2.5 1.5B, 4-bit) frequently answers with the OCR reading. That is safe (the
  word stays highlighted) but means fewer fixes. Larger models were too slow for the
  target PCs.
- **Speed depends on the processor.** Measured per question: about 0.6 s on processors
  with AVX2, about 1.4 s with AVX only, and about 5 s on processors without AVX. Starting
  the model reads about 1 GB from disk, so the first record after a while takes longer.
  The model uses about 1.1–1.4 GB of memory while it runs and is closed after 5 idle
  minutes. It is switched off for the session if it averages over 8 s per question, and it
  is never used on PCs with under 6 GB of memory, in energy-saver mode, or when less than
  1.5 GB is free.
- **Settings apply to new records.** Switching automatic correction off applies to records
  read after that; records already waiting in line are still corrected. A record someone
  saves before its turn is skipped and stays as that person saved it.
- **Records read before 0.4.0** are not corrected automatically.

## Program

- **Licences are per computer, checked offline.** A licence names the machine codes of the
  computers it covers. The code comes from Windows' own installation id, so it changes
  when Windows is reinstalled (ask the supplier for a replacement licence). Records stay
  usable without a licence; only importing and reading new scans stop. The licence is
  kept in the archive folder: an archive opened on a computer the licence does not name
  runs on that computer's own trial. The check guards against honest mistakes and casual
  copying; someone who changes the program itself can get around it.
- **No sync, web portal or online accounts (SaaS).** Out of scope for this version. The
  database is ready for it (every row has a `uuid` and `version`, and every change writes
  an `outbox` row), but nothing reads the outbox yet.
- **One computer at a time per archive folder.** A lock file prevents two copies from using
  the same archive. Sharing one archive folder over the network between offices is not
  supported or tested.
- **No direct scanner control.** Scan with the scanner's own software, then import the
  files, or set **Settings › Scanner folder** to the folder the scanner saves to.
- **Filipino screens are a draft.** Every screen text has a Filipino translation, but all of
  them are marked *unfinished* until a native speaker reviews them in Qt Linguist. Qt's own
  standard buttons (for example Yes/No/Cancel) stay in English. Cebuano, Hiligaynon and other
  languages are not offered for the screens (Cebuano is supported for reading text).
- **The `.doc` format needs Microsoft Word or LibreOffice** installed on the PC; otherwise
  the option is greyed out with an explanation. `.docx` always works. Making a `.doc` with
  Word takes about 10 seconds because Word starts hidden each time. If Word is stuck on a
  hidden message (for example an unactivated copy of Office), the export gives up after
  3 minutes and that hidden Word stays open until the PC restarts or it is ended in Task
  Manager.
- **Importing copies files on the main window.** Large batches (hundreds of pages) show a
  busy cursor for a few seconds while the originals are copied and fingerprinted; reading
  itself always runs in the background.
- **No built-in backup.** Copy the archive folder (with the program closed) to back up.
- **Checking time is an estimate.** Reading a page for more than 2 minutes without
  touching the keyboard or mouse is not counted, nor is time in other programs. Only
  records checked with version 0.12.0 or later have times. Corrected words count changes
  since the last reading, so a page read again starts that count afresh.
- **Times are shown in the PC's time zone.** They are stored in UTC; set Windows to
  Philippine time.
- **Windows 10/11 64-bit only.** The code avoids Windows-only calls where possible, but only
  Windows is built and tested.
