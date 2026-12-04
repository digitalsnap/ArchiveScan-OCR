# ArchiveScan OCR

Offline Windows desktop app for Philippine LGU records offices. Staff scan paper records,
the app cleans each image, reads the text with Tesseract, shows the text beside the scan
for review, and saves an editable Word (.docx) file directly from the image.

> Status: under construction. Setup, running, testing and building steps are completed
> at the end of each milestone.

## Setup (development)

1. Install Python 3.12 and Tesseract 5:

   ```powershell
   winget install --id Python.Python.3.12 -e
   winget install --id UB-Mannheim.TesseractOCR -e
   ```

2. Create the virtual environment and install dependencies:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```

3. Copy Tesseract and the `eng`/`fil`/`ceb` language data into `vendor\`:

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\populate_vendor.ps1
   ```

4. (Optional) regenerate the synthetic test scans:

   ```powershell
   .\.venv\Scripts\python.exe tools\make_samples.py
   ```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```
