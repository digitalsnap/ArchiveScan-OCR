# vendor/

Third-party binaries that are bundled into the installer. Not committed to git.

## vendor/tesseract

Tesseract 5 runtime plus language data. ArchiveScan looks here first when it runs
from source, and `build/archivescan.spec` copies this folder into the app bundle.

Populate it on a Windows PC:

1. Install Tesseract 5 (UB Mannheim build):

   ```powershell
   winget install --id UB-Mannheim.TesseractOCR -e
   ```

2. From the repository root:

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\populate_vendor.ps1
   ```

   This copies `tesseract.exe`, its DLLs and `doc\` (licences) from
   `C:\Program Files\Tesseract-OCR`, and downloads any missing `eng`, `fil`, `ceb`
   and `osd` `.traineddata` files from the official
   [tesseract-ocr/tessdata](https://github.com/tesseract-ocr/tessdata) repository
   (tag 4.1.0). It also copies `eng_id.traineddata` (English trained on ID print,
   kept in `resources/tessdata`, made with `tools/id_training`) and its notice.

Expected layout:

```text
vendor/tesseract/
├── tesseract.exe
├── *.dll
├── doc/
└── tessdata/
    ├── configs/  tessconfigs/  pdf.ttf
    ├── eng.traineddata
    ├── eng_id.traineddata
    ├── fil.traineddata
    ├── ceb.traineddata
    └── osd.traineddata
```

Tesseract is licensed under Apache 2.0; the language data under Apache 2.0 as well.
`eng_id` is derived from tessdata_best's `eng` and stays under Apache 2.0
(`doc/NOTICE-eng_id.txt`).
