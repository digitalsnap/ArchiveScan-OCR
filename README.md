# ArchiveScan OCR

Offline Windows desktop app for Philippine LGU records offices. Staff scan paper records,
the app cleans each image, reads the text with Tesseract (English, Filipino, Cebuano), shows
the text beside the scan for checking, and saves an editable Word (.docx) file straight from
the image. No PDF step, and no internet: nothing ever leaves the computer.

- Import JPG, PNG, TIFF (multi-page), WebP or PDF scans, one file at a time or a whole
  folder.
- Automatic clean-up: turn sideways pages, straighten, cut scanner borders, remove specks,
  improve faded text.
- Phone photos: the page is found on its background (table, desk, rack), cut out and
  squared up, and its paper size is worked out from its shape. A page shrunk to a small
  image (as chat apps send it) is enlarged before reading.
- Blank forms: the Word file follows the printed form row by row, with labels on tab
  stops, dotted leaders for fill-in lines, white-on-dark section headings and the measured
  letter size and row spacing. Section rules, boxes and the dark bars are drawn as printed,
  and words cut off at the edge of a photo get their missing letters back where the word
  lists allow. Numbers written one character per box (a TIN, dates, ZIP codes) are read box
  by box, without the walls.
- Small print (bills, statements, receipts): print smaller than ordinary letters is read
  from a copy of the page enlarged before it is turned black and white, so 6-point notes
  and table labels keep their shapes, and with an English model trained on made-up bill
  and statement print (`eng_print`). The page picture keeps its size.
- IDs and passports: a page that reads as an ID is read with an English model trained on
  ID print, without the form clean-up; a passport's machine-readable lines are read again
  and checked by their check digits, and the printed number and dates are checked against
  them. Dates, license numbers and blood types are put right where a look-alike character
  slipped in, and impossible values (a year 7031) are highlighted.
- Review screen: scan on the left, text on the right. Words the reader was unsure of are
  highlighted; click a word on either side to find it on the other.
- Automatic correction: after reading, unsure words that the word lists can put right are
  corrected (for example `Departrnent` → `Department`, `2O16` → `2016`) and the record is
  sent for approval. With the optional AI correction pack, a small language model that runs
  on the PC picks the right word when more than one fits. Every change is shaded for the
  approver, who fixes anything still wrong and approves.
- Records are read and corrected strictly in the order they were imported (first in,
  first out); a record that keeps failing goes to the back of the line, never blocking it.
- Encoder → Reviewer workflow: save draft, submit, approve or return with a note.
- Export `.docx` (plus optional `.txt`, and `.doc` when Microsoft Word or LibreOffice is
  installed) with a
  `manifest.json` of SHA-256 fingerprints. Original scans are never changed.
- Logos, seals, banners and photos are copied into the Word file as pictures, with a
  letterhead kept as logo | centred lines | logo. Remove any you do not want in the review
  screen (right-click › **Remove picture**).
- The Word page follows the scan: paper size (A4, Letter, Folio or Legal), margins, the
  space between paragraphs, line spacing, indents, centred/right/justified text and ruled
  table column widths are measured on the page. Fonts come from the Word template.
- Mirror copy (the export default): a Word file that looks like the original page (a
  bill, a statement); the review screen's **Mirror copy** tab shows it before you export. Each page is the
  scan's own picture, logos, photos, barcodes and boxes included, with the text taken off
  and laid back on top as editable text at its printed place, size, weight and colour.
  The same copy is also saved as a PDF, with its text searchable and copyable.
- PDFs made by a computer (e-bills, e-statements) give their own text word for word, with
  its sizes and colours; scanned PDFs are read as before.
- Archive PDF (PDF/A-3b) for approved records: the checked pages with the approved text
  invisible behind them, searchable, with the untouched scans attached inside.
- Redacted copies for release (FOI requests, Data Privacy Act): black out words or areas
  by hand, or let the program find ID numbers, phone numbers, e-mail addresses, birth dates
  and the names on the office's list; export a PDF and a Word copy with them removed.
- Blank pages (backs of two-sided scans) are skipped; page tools put pages in order, turn
  them, take them out or split a two-page spread.
- A scanner folder can be watched: new scans saved there are imported, read and moved to
  an `Imported` folder.
- An office word list (barangays, streets, people) helps automatic correction.
- Full-text search, local user accounts with roles, an audit log that cannot be edited, and
  English or Filipino screens.

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for what it does not do yet.

---

## For records offices

### Install

1. Run `ArchiveScanOCR-Setup-<version>.exe` and follow the steps. With an administrator
   account it installs to Program Files for everyone; without one you can choose to install
   just for yourself. Either way **ArchiveScan OCR** is added to the Start menu.
2. IT staff can install silently on many PCs:

   ```powershell
   .\ArchiveScanOCR-Setup-0.6.0.exe /VERYSILENT /NORESTART
   ```

   Add `/TASKS="desktopicon"` for a desktop shortcut, or `/CURRENTUSER` to install without
   administrator rights. Choose the AI correction pack with `/COMPONENTS="program,ai"`, or
   leave it out with `/COMPONENTS="program"`.

The installer includes the text reader (Tesseract) and its English, Filipino and Cebuano
language files. Nothing else needs to be installed. The old `.doc` format is made by
Microsoft Word when the PC has it, otherwise by LibreOffice; neither is bundled.

**AI correction pack (optional, about 1.1 GB).** The installer offers it as a component,
ticked when the PC has 8 GB of memory or more. It runs fully offline. It needs a 64-bit
PC with at least 6 GB of memory (8 GB recommended) and works on old processors too, only
more slowly. Without it, automatic correction still fixes the words the word lists are sure
of; the rest stay highlighted for the approver. Administrators can switch it off, or limit
the processor cores it uses, in **Settings**; **Users and audit log › System** shows
whether this PC uses it and has a speed test.

### First start

The first time, ArchiveScan OCR asks you to create the **Administrator** account. Records are
stored in `C:\Users\Public\Documents\ArchiveScan` unless the Administrator chooses another
folder in **Settings**.

The Administrator then adds staff accounts in **Users and audit log**:

| Role | Can |
| --- | --- |
| Encoder | import scans, correct text, submit for review, export drafts |
| Reviewer | everything an Encoder can, plus approve, return with a note, reopen |
| Administrator | everything, plus users, settings, removing records and reading the audit log |

New users choose their own password at first sign-in. Five wrong passwords lock an account
for 15 minutes (an Administrator can unlock it). The screen locks itself after 15 minutes
without use; unsaved text is saved first.

### Daily work

1. **Import scans** — add files or a folder (or drag them in), fill in the reference number,
   title, type, office, date and language, then click **Import and start reading**. Scans
   below 250 DPI get a warning; re-scan at 300 DPI if you can.
2. **Work queue** — records lie on a light table as small pictures; point at one to read it
   under the loupe, double-click to open it. **Slides / List** switches to a table. Records
   are read in the background while you keep working, oldest first. Failed records show the reason; click **Retry** after fixing it (the record goes
   to the back of the line). After reading, automatic correction checks each record (the
   Progress column says *waiting for automatic correction*) and sends it for approval.
   Turn this off in **Settings** to keep the manual flow below.
3. **Review** — the scan is at the left, with a loupe that follows the mouse and rests on
   the word being checked (the **Loupe** switch turns it off); the text is at the right, and
   the strip below shows every word still to check as it stands on the paper. Words changed automatically are shaded purple with
   a dotted line; point at one to see what the scan was read as, and press **F6**
   (Shift+F6 for the previous one) to step through them. Press **F3** to jump to the next
   highlighted word,
   correct it or press **F4** to mark it as checked, then **Save draft** (Ctrl+S) and
   **Submit for review**. Pictures copied from the scan appear in the text; a signature or
   stamp you do not want in the Word file can be removed with right-click ›
   **Remove picture**.
4. The Reviewer opens it, checks it (including the automatic changes), fixes anything
   still wrong, and clicks **Approve** or **Return with note**.
5. **Export…** writes the Word file into the record's `output` folder. Until a record is
   approved, unsure words stay highlighted in yellow and automatic changes shaded purple in
   the Word file; after approval the file is clean and the record is filed as *Archived*.
   Under **Page layout**, **Mirror copy** (the default) gives pages that look like the
   original, for proof of billing and the like; **Flowing text** gives paragraphs to edit
   freely. The **Mirror copy** tab beside the text in review shows how it will look. Either way the scan in the archive stays the official copy. For approved records,
   **Archive PDF** adds a PDF/A file for keeping, with the scans attached.
6. **Pages…** turns, moves, takes out or splits pages; **Redacted copy…** blacks out names
   and ID numbers and exports a copy to release (approved records).
7. **Search** finds records by reference number, title, office, tags or any word in the text,
   and shows the found words on the scan.
8. **Users and audit log › Checking time** (Administrators) shows the minutes of checking
   per page and the words corrected per 100 read, from approved records, by kind of
   document. Only time spent working in Review counts, and never per person. During the
   trial it shows what a page really costs in staff time on your own records.

### Licence and trial

A new copy works fully for 30 days; the days left are shown at the foot of the screen list.
To keep importing and reading scans after that, the office needs a licence:

1. Open **Help › Licence** on each computer and click **Copy** beside **This computer's
   machine code**. Send the codes to your supplier.
2. The supplier sends back a licence file (`.lic`) that names those computers.
3. An Administrator opens **Help › Licence › Open licence file…** and chooses it.

The status bar shows the days left and turns yellow 30 days before the end date. For 14
days after it everything still works while the renewal goes through. After that, records
can still be opened, corrected, approved, searched and exported; only importing and
reading new scans stop until the renewed licence is installed. The licence is checked on
the computer itself, with no internet.

### Where files are kept

```text
ArchiveScan\                      (the archive folder)
├── archivescan.db                database: records, users, audit log, settings
└── records\<year>\<reference>\
    ├── original\                 exact copies of the scans (read-only, never changed)
    ├── processed\                cleaned page images, and pictures cut from them
    └── output\                   <reference>.docx / .doc / .txt, -archive.pdf,
                                  -redacted.pdf / .docx and manifest.json
```

**Back up** by copying the whole archive folder while ArchiveScan OCR is closed. Only one
computer at a time should open the same archive folder; the program warns if another copy
has it open.

Log files (no record text, names or passwords are written to them) are in
`%LOCALAPPDATA%\ArchiveScan\logs` — **Help › Open log folder**.

### Uninstall

Use *Settings › Apps* in Windows. Uninstalling removes only the program; the archive folder
and its records are kept.

---

## For developers

Conventions and architecture: [CLAUDE.md](CLAUDE.md).

### Setup

1. Install Python 3.12, Tesseract 5 and (for the installer) Inno Setup 6:

   ```powershell
   winget install --id Python.Python.3.12 -e
   winget install --id UB-Mannheim.TesseractOCR -e
   winget install --id JRSoftware.InnoSetup -e
   ```

2. Create the virtual environment and install the app with its development tools:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```

   `requirements-lock.txt` pins the exact versions this release was tested with.

3. Copy Tesseract and the `eng`/`fil`/`ceb`/`osd` language data into `vendor\tesseract`
   (details in [vendor/README.md](vendor/README.md)):

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\populate_vendor.ps1
   ```

4. Optional, for the AI correction pack: install the model bindings from the CPU wheel
   index (no compiler needed) and fill `vendor\ai` with the llama.cpp CPU runtime and the
   Qwen2.5 1.5B model (both checked against pinned SHA-256 values; about 1.1 GB):

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -e ".[ai]" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
   powershell -ExecutionPolicy Bypass -File tools\populate_ai.ps1 -Download
   ```

   Without it everything works; automatic correction uses the word lists only.

### Run

```powershell
.\.venv\Scripts\python.exe -m app.main                        # the desktop app
.\.venv\Scripts\python.exe -m app.main --archive D:\TestArchive   # use another archive folder
.\.venv\Scripts\python.exe -m app.main --self-test            # check Qt, database, Tesseract
.\.venv\Scripts\python.exe -m app.main --self-test --ai-probe # ... and start the language model once
```

Command-line OCR of a single scan, without the database:

```powershell
.\.venv\Scripts\python.exe -m app.engine.pipeline input.png --lang eng+fil --out out.docx
```

Add `--mirror` for a mirror copy (the page's picture with the text laid back on top), and
`--pdf copy.pdf` to write it as a PDF as well. `--pdfa archive.pdf` writes an archive PDF
(PDF/A-3b, the input file attached).

Private accuracy comparison with another OCR program, on approved records (the copies go to
a folder outside the repository; only numbers are printed):

```powershell
.\.venv\Scripts\python.exe tools\benchmark.py prepare --archive D:\Archive --out E:\private\bench
.\.venv\Scripts\python.exe tools\benchmark.py read E:\private\bench --ai
.\.venv\Scripts\python.exe tools\benchmark.py score E:\private\bench
```

### Test

```powershell
.\.venv\Scripts\python.exe -m pytest                  # everything; prints the OCR accuracy report
.\.venv\Scripts\python.exe -m pytest -m "not accuracy and not ui"   # quick unit tests
.\.venv\Scripts\python.exe -m ruff check .
```

The tests use only synthetic scans (`tools/make_samples.py` generates 22 of them, with ground
truth and the number of pictures each should yield, into `tests/fixtures/samples`). The accuracy report (character accuracy, CER and WER
per scan type) is printed at the end of the run and saved to
`tests/_output/accuracy_report.txt`. UI tests run without a screen (Qt offscreen).
`tests/unit/test_correct_model.py` asks the real language model a few questions; it is
skipped when `vendor\ai` is empty. The archive and redacted PDFs are checked with veraPDF
when it is installed (`ARCHIVESCAN_VERAPDF`, or `%USERPROFILE%\tools\verapdf`, with Java
from `ARCHIVESCAN_JAVA` or `%USERPROFILE%\tools\jre21`); otherwise that check is skipped.

### Translations

Screens use Qt Linguist files in `resources/i18n`. After changing any user-facing text:

```powershell
.\.venv\Scripts\python.exe tools\i18n.py all
```

This collects the strings, fills draft Filipino text from `tools/i18n_fil.py` (marked
*unfinished* so a reviewer can find it in Qt Linguist: `.venv\Scripts\pyside6-linguist.exe
resources\i18n\archivescan_fil.ts`), and compiles the `.qm` files the app loads.

### Licence files (owner only)

Licences are signed with an Ed25519 key that only the owner holds. Once, on the owner's
PC, make the key outside this repository and add the printed public key to
`app/licensing/keys.py`:

```powershell
.\.venv\Scripts\python.exe tools\licence_tool.py keygen --out E:\keys\archivescan-key-1.json --key-id 1
```

Keep the key file secret and backed up (an encrypted USB drive); anyone with it can make
licences. Until `TRUSTED_KEYS` has a key, every copy runs on its trial. For each order:

```powershell
.\.venv\Scripts\python.exe tools\licence_tool.py sign --key E:\keys\archivescan-key-1.json --customer "Municipality of Sample" --plan Office --pcs 3 --machine XXXX-XXXX-XXXX-XXXX --starts 2027-01-01 --months 12 --out E:\licences\sample-2027.lic
```

`verify FILE` shows what a licence file says. To renew, sign a new file with new dates
(a new licence id). To add a computer mid-year, sign again with `--licence-id` of the
current licence and the extra `--machine`.

### Build the installer

```powershell
powershell -ExecutionPolicy Bypass -File build\build.ps1
```

The script checks `vendor\tesseract`, compiles translations, runs ruff and the tests, builds
the one-folder program with PyInstaller (`build\archivescan.spec`), runs the built program's
`--self-test`, and compiles the Inno Setup installer (`build\installer.iss`):

- `dist\ArchiveScanOCR\ArchiveScanOCR.exe` — the program folder (also usable portably)
- `dist\installer\ArchiveScanOCR-Setup-<version>.exe` — the installer

When `vendor\ai` is filled, the program folder includes the AI correction pack, the
self-test also starts the language model through the built program, and the installer
offers the pack as the "AI correction" component. When it is empty, the build leaves the
component out.

Use `-SkipTests` to build faster, or `-SkipInstaller` to stop after the program folder.
