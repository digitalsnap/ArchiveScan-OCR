# Known limitations (v0.1.0)

## Reading text

- **Handwriting is not read.** Tesseract is trained on printed text. Handwritten entries,
  marginal notes and signatures come out as gibberish or are skipped; type them in during
  review.
- **Only tables with ruled lines are rebuilt as Word tables.** Tables without lines,
  merged or split cells, tables inside tables, rotated tables and tables that continue onto
  the next page come out as ordinary paragraphs, or as a simple grid that may need fixing.
- **Layout is simplified.** The Word file keeps headings, paragraphs, intentional line
  breaks (letterheads, signature blocks), ruled tables and page breaks. Fonts, exact
  positions, columns, seals, stamps, logos, photos and signatures are not copied into the
  Word file; the original scan is kept in the archive for that.
- **Multi-column pages** keep Tesseract's reading order, which is usually but not always
  column by column.
- **Accuracy figures come from synthetic samples.** The included accuracy report (about
  99.9–100% on clean, rotated, noisy, faded, bordered, two-column and table samples) uses
  computer-made scans. Real archive paper — yellowed, stained, carbon copies, typewriter
  text, dot-matrix print, very small fonts — will score lower. Measure with your own
  scans before relying on a number.
- **Filipino and Cebuano models** are the standard Tesseract ones; old spellings,
  abbreviations and mixed-language documents produce more highlighted words.
- **PDF resolution is assumed.** PDF pages are rendered at 300 DPI, so a low-resolution
  scan saved inside a PDF does not trigger the "below 250 DPI" warning.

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
- **The `.doc` format needs LibreOffice** installed on the PC; otherwise the option is
  greyed out with an explanation. `.docx` always works.
- **Importing copies files on the main window.** Large batches (hundreds of pages) show a
  busy cursor for a few seconds while the originals are copied and fingerprinted; reading
  itself always runs in the background.
- **No built-in backup.** Copy the archive folder (with the program closed) to back up.
- **Times are shown in the PC's time zone.** They are stored in UTC; set Windows to
  Philippine time.
- **Windows 10/11 64-bit only.** The code avoids Windows-only calls where possible, but only
  Windows is built and tested.
