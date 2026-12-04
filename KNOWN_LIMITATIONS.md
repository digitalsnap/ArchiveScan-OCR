# Known limitations (v0.5.0)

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
  fits on their lines. The paper size is a guess from the scan's size: a phone photo or a
  partly cropped page is matched to the nearest standard paper, and a page with little text
  gets its bottom margin from its top margin. The original scan is kept in the archive.
- **Records read before this version** keep the template's A4 page, margins and spacing
  when exported. To get the scan's layout, import the scan again as a new record.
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
- **PDFs protected with a password cannot be imported.** The Import screen names the file
  and says so; save a copy of the PDF without the password, or scan the pages again.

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

- **No sync, web portal or online accounts (SaaS).** Out of scope for this version. The
  database is ready for it (every row has a `uuid` and `version`, and every change writes
  an `outbox` row), but nothing reads the outbox yet.
- **One computer at a time per archive folder.** A lock file prevents two copies from using
  the same archive. Sharing one archive folder over the network between offices is not
  supported or tested.
- **No direct scanner control.** Scan with the scanner's own software, then import the
  files.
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
- **Times are shown in the PC's time zone.** They are stored in UTC; set Windows to
  Philippine time.
- **Windows 10/11 64-bit only.** The code avoids Windows-only calls where possible, but only
  Windows is built and tested.
