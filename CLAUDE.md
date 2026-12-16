# ArchiveScan OCR — conventions

Offline Windows desktop app for Philippine LGU records offices: scan → clean image →
OCR → human review beside the scan → editable Word (.docx) straight from the image.
Read this before any task.

## Scope

- Desktop app only, fully offline. **No network code anywhere**: no telemetry, update
  checks, cloud OCR, sync or server logins.
- SaaS later is kept cheap only: every data row has `uuid` + `version`, and services
  write an `outbox` row in the same transaction as every change. Nothing reads the
  outbox yet. Do not add a sync client.

## Non-negotiable rules

1. **Never modify an original scan.** `DocumentService` copies it into
   `ArchiveRoot/records/<year>/<ref>/original/`, marks it read-only and stores its
   SHA-256. All processing reads copies.
2. **Crash-safe.** SQLite in WAL mode with `synchronous=FULL`; files are written with
   `app.fsutil.atomic_path` (temp name, then `os.replace`); records left in
   `processing` are re-queued on start (`ProcessingService.recover_interrupted`).
3. **UI never blocks.** OCR runs in `JobManager`'s `QThreadPool` (2 workers, 1 in
   energy-saver mode), then automatic correction on one `JobManager` thread. Never call
   the engine or the language model from the GUI thread.
4. **One engine interface.** UI and services use `app.engine.ocr.base.OcrEngine`.
   Only `app/engine/ocr/tesseract_engine.py` imports `pytesseract`. Likewise only
   `app/engine/correct/llama_corrector.py` imports `llama_cpp`, and it runs only inside
   the helper process (`--ai-worker`), never in the program's own process.
5. **Audit everything.** Imports, edits, status changes, exports, deletions and user
   admin go through `app.services.audit.write_audit` in the same transaction. The
   `audit_log` table is append-only (triggers block UPDATE/DELETE).
6. Never log or put record text, names or passwords in log lines or exception text.
   Errors are logged through `app/logsafe.py` (kind of error and code lines, never its message,
   which can hold a file name).

## Git — the owner commits and pushes

- Never run `git commit` (including amend), `git push`, `git pull`, `git merge`,
  `git rebase`, `git reset`, `git tag`, or any `gh` command that writes. Do not stage
  files either; leave the working tree as edited. Read-only git (`status`, `diff`,
  `log`, `show`, `blame`) is fine.
- When a piece of work is ready, give the owner a commit **summary** (one line, under
  72 characters, imperative) and a **description** (what changed and why, plain
  language, wrapped at 72, test results at the end). Also save it as
  `tests/_output/COMMIT_MSG.txt` (git-ignored) so it can be used with
  `git commit -F tests/_output/COMMIT_MSG.txt`. The owner commits and pushes.

## Layout

| Path | What |
| --- | --- |
| `app/engine/` | Pure processing: `imageio` (load JPG/PNG/TIFF/WebP/PDF; `page_preview` for small copies), `pdfium` (the one lock for PDFium, which is not safe in threads), `preprocess`, `paper` (find the page in phone photos, guess its size), `forms` (fill-in lines, dark heading bars, form rows), `combs` (rows of boxes, one character each: walls erased, characters read side by side), `idcard` (which pages are IDs, the passport MRZ read and checked by its check digits), `drawing` (a form's rules, boxes and bars traced as shapes), `ocr/`, `layout`, `tables`, `figures` (logos/pictures to copy), `document` (editable document model), `pdftext` (a PDF page's own words and the page without them), `mirror_text` (the reviewed text matched back to the words read), `mirror` (mirror copy: text erased from the page picture and fitted as lines), `fontfit` (nearest Windows font, size, weight), `exporters/` (`mirror_docx`: the page picture behind, each line a text box; `mirror_pdf`: the same pages as a PDF with real text, written directly; `archive_pdf`: PDF/A pages (picture, invisible reviewed text, originals attached; redaction boxes burned in); `ttf`: Windows fonts read and cut down to the letters used), `blank` (blank-page check; filing holes are paper), `pageops` (turn/split a page, the gutter of a two-page spread, a document cut and joined at its page breaks), `redact` (ID numbers, phones, e-mails, birth dates and listed names found; text blacked out), `correct/` (automatic correction: word lists, dictionary rule, guard rails, `idfields` for ID dates and numbers, language-model helper), `pipeline` (+ CLI) |
| `app/licensing/` | Subscription licences, checked offline: `ed25519` (RFC 8032 signatures in plain Python), `machine` (this PC's machine code from Windows' MachineGuid), `licence` (signed `.lic` files), `keys` (trusted public keys only; the private key never enters the repo) |
| `app/data/` | `db.py` (connections, migrations), `models.py`, `migrations/NNNN_*.sql` |
| `app/services/` | Business rules; each takes a `Database`, opens its own connection per call. `page_service` (turn, move, take out, split pages; only changed pages are read again), `redaction_service` (marks kept with the record, as boxes, never text, each tied to the page picture it was drawn on), `folder_watch` (the scanner folder, polled on a background thread), `glance_service` (read-only: a page with its words to check, and where searched words stand, for the loupe), `checking_service` (time spent checking in Review, per record and never per person; the checking report), `licence_service` (30-day trial, licence per PC, 14 grace days, then read-only: no new imports or reading) |
| `app/ui/` | PySide6 widgets only; talk to services, never to SQL or pytesseract. Look in `theme.py` and `DESIGN.md` ("Silip": light table and loupe). Shared parts: `loupe` (the glass, the lit panel), `slides`, `glass_card` (loupe + record + action), `word_strip`, `controls` (segments, switch, days ring), `previews` (small pictures read on one background thread, at normal priority on purpose, kept within a fixed amount of memory; ask again on each paint, `ready` says when), `motion` (the only animation), `audit_words` (audit details in plain words), `wrap_row` (buttons that go on in another line; use it for every row of actions), and in `common` `show_dialog`/`fit_to_screen` (open every dialog with it) and `scrolling`. Every window must fit 1093 x 574 (1366 x 768 at 125 %) |
| `resources/` | icons, `i18n/` (`.ts` source + compiled `.qm`), `lgu_template.docx`, `tessdata/eng_id.traineddata` (English trained on ID print) and `eng_print.traineddata` (English trained on small print: bills, statements), copied into `vendor` by `populate_vendor.ps1` |
| `tools/` | `make_samples.py`, `populate_vendor.ps1`, `populate_ai.ps1` (optional AI pack into `vendor\ai`, pinned SHA-256), `make_template.py`, `make_icon.py`, `i18n.py` + `i18n_fil.py`, `id_training/` (`make_lines.py` + `train.py`: remake `eng_id` on a PC with Tesseract and the tessdata_best `eng` model), `print_training/` (`make_lines.py`: bill and statement print lines for `eng_print`, trained with `id_training/train.py --name eng_print`), `licence_tool.py` (owner only: signing key, signing and checking licence files; writes keys only outside the repo), `benchmark.py` (private accuracy comparison with another OCR program on approved records; writes only outside the repo) |
| `build/` | `archivescan.spec`, `installer.iss`, `build.ps1` |

## Conventions

- Python 3.12, type hints everywhere, docstrings on public functions, small functions.
- `ruff check .` must be clean. Line length 100.
- Schema changes: add a new numbered file in `app/data/migrations/`; never edit an
  applied one. Timestamps are UTC ISO-8601 strings.
- Record status values: `imported`, `processing`, `needs_review`, `returned`,
  `approved`, `archived`, `failed`. Change them only through `DocumentService` /
  `ProcessingService`, which also write audit + outbox rows.
- Roles: `encoder`, `reviewer`, `admin`; permission checks live in
  `app/services/auth_service.py` (`require`).
- User-facing strings: `self.tr(...)` in widgets, `QCoreApplication.translate(...)`
  elsewhere; no f-strings inside `tr()` — use `.format()`. Messages for staff must be
  plain language (see `app/ui/messages.py`). After changing strings run
  `python tools/i18n.py all` to refresh `resources/i18n/*.ts` and `.qm`; add the draft
  Filipino text to `tools/i18n_fil.py` (keep `{placeholders}` identical).
- Filipino strings are placeholders marked `unfinished` until a native speaker reviews them.
- **Versioning.** The version lives only in `app/__init__.py` (`__version__`, `X.Y.Z`);
  `pyproject.toml`, the .exe's version details and the installer name read it. Before
  building an installer that has user-visible changes since the last one, bump it (patch
  `Z` for fixes only, minor `Y` for new features or a new look, major `X` for changes that
  break existing archives) and add a dated entry at the top of `CHANGELOG.md` in plain
  language for office staff. `tests/unit/test_version.py` checks the two agree.

## Commands

```powershell
.\.venv\Scripts\Activate.ps1
python -m app.main                                   # run the app
python -m app.engine.pipeline scan.png --lang eng+fil --out out.docx
pytest                                               # all tests
pytest -m "not accuracy and not ui"                  # fast unit tests
pytest tests/accuracy -s                             # CER/WER report
ruff check .
powershell -ExecutionPolicy Bypass -File build\build.ps1   # installer
```

Test data is synthetic only (`tools/make_samples.py`); never commit real records.
