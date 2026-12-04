# ArchiveScan OCR

Offline Windows desktop app for Philippine LGU records offices. Staff scan paper records,
the app cleans each image, reads the text with Tesseract (English, Filipino, Cebuano), shows
the text beside the scan for checking, and saves an editable Word (.docx) file straight from
the image. No PDF step, and no internet: nothing ever leaves the computer.

- Import JPG, PNG, TIFF (multi-page) or PDF scans, one file at a time or a whole folder.
- Automatic clean-up: turn sideways pages, straighten, cut scanner borders, remove specks,
  improve faded text.
- Review screen: scan on the left, text on the right. Words the reader was unsure of are
  highlighted; click a word on either side to find it on the other.
- Encoder → Reviewer workflow: save draft, submit, approve or return with a note.
- Export `.docx` (plus optional `.txt`, and `.doc` when LibreOffice is installed) with a
  `manifest.json` of SHA-256 fingerprints. Original scans are never changed.
- Logos, seals, banners and photos are copied into the Word file as pictures, with a
  letterhead kept as logo | centred lines | logo. Remove any you do not want in the review
  screen (right-click › **Remove picture**).
- The Word page follows the scan: paper size (A4, Letter, Folio or Legal), margins, the
  space between paragraphs, line spacing, indents, centred/right/justified text and ruled
  table column widths are measured on the page. Fonts come from the Word template.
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
   .\ArchiveScanOCR-Setup-0.2.0.exe /VERYSILENT /NORESTART
   ```

   Add `/TASKS="desktopicon"` for a desktop shortcut, or `/CURRENTUSER` to install without
   administrator rights.

The installer includes the text reader (Tesseract) and its English, Filipino and Cebuano
language files. Nothing else needs to be installed. LibreOffice is optional and only needed
for the old `.doc` format.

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
2. **Work queue** — records are read in the background while you keep working. Failed
   records show the reason; click **Retry** after fixing it.
3. **Review** — double-click a record. Press **F3** to jump to the next highlighted word,
   correct it or press **F4** to mark it as checked, then **Save draft** (Ctrl+S) and
   **Submit for review**. Pictures copied from the scan appear in the text; a signature or
   stamp you do not want in the Word file can be removed with right-click ›
   **Remove picture**.
4. The Reviewer opens it, checks it, and clicks **Approve** or **Return with note**.
5. **Export…** writes the Word file into the record's `output` folder. Until a record is
   approved, unsure words stay highlighted in yellow in the Word file; after approval the
   file is clean and the record is filed as *Archived*.
6. **Search** finds records by reference number, title, office, tags or any word in the text.

### Where files are kept

```text
ArchiveScan\                      (the archive folder)
├── archivescan.db                database: records, users, audit log, settings
└── records\<year>\<reference>\
    ├── original\                 exact copies of the scans (read-only, never changed)
    ├── processed\                cleaned page images, and pictures cut from them
    └── output\                   <reference>.docx / .doc / .txt and manifest.json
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

### Run

```powershell
.\.venv\Scripts\python.exe -m app.main                        # the desktop app
.\.venv\Scripts\python.exe -m app.main --archive D:\TestArchive   # use another archive folder
.\.venv\Scripts\python.exe -m app.main --self-test            # check Qt, database, Tesseract
```

Command-line OCR of a single scan, without the database:

```powershell
.\.venv\Scripts\python.exe -m app.engine.pipeline input.png --lang eng+fil --out out.docx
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

### Translations

Screens use Qt Linguist files in `resources/i18n`. After changing any user-facing text:

```powershell
.\.venv\Scripts\python.exe tools\i18n.py all
```

This collects the strings, fills draft Filipino text from `tools/i18n_fil.py` (marked
*unfinished* so a reviewer can find it in Qt Linguist: `.venv\Scripts\pyside6-linguist.exe
resources\i18n\archivescan_fil.ts`), and compiles the `.qm` files the app loads.

### Build the installer

```powershell
powershell -ExecutionPolicy Bypass -File build\build.ps1
```

The script checks `vendor\tesseract`, compiles translations, runs ruff and the tests, builds
the one-folder program with PyInstaller (`build\archivescan.spec`), runs the built program's
`--self-test`, and compiles the Inno Setup installer (`build\installer.iss`):

- `dist\ArchiveScanOCR\ArchiveScanOCR.exe` — the program folder (also usable portably)
- `dist\installer\ArchiveScanOCR-Setup-<version>.exe` — the installer

Use `-SkipTests` to build faster, or `-SkipInstaller` to stop after the program folder.
