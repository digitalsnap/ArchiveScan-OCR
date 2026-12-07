"""Draft Filipino UI text (DRAFT - needs review by a native speaker in Qt Linguist).

``tools/i18n.py fill`` copies these into resources/i18n/archivescan_fil.ts marked
``unfinished``. Keep every ``{placeholder}`` exactly as in the English text; entries whose
placeholders differ are skipped. Product names (ArchiveScan OCR, Microsoft Word, LibreOffice,
Tesseract) and office names that are already Filipino stay as they are.
"""

TRANSLATIONS: dict[str, str] = {
    # --- navigation, titles, common words
    "Users and audit log": "Mga user at audit log",
    "Users": "Mga user",
    "Audit log": "Audit log",
    "System": "Sistema",
    "Import scans": "Mag-import ng scan",
    "Work queue": "Pila ng trabaho",
    "Search": "Maghanap",
    "Review": "Suriin",
    "Settings": "Mga setting",
    "&File": "&Talaksan",
    "&Help": "&Tulong",
    "Exit": "Lumabas",
    "Refresh": "I-refresh",
    "Open": "Buksan",
    "Open folder": "Buksan ang folder",
    "OK": "OK",
    "Quit": "Isara ang programa",
    "Try again": "Subukang muli",
    "Details": "Detalye",
    "Time": "Oras",
    "User": "User",
    "Action": "Aksyon",
    "Action:": "Aksyon:",
    "Item": "Item",
    "(system)": "(sistema)",
    "unknown": "hindi alam",
    "waiting": "naghihintay",
    "Show:": "Ipakita:",
    "Note": "Tala",
    "Type": "Uri",
    "Status": "Katayuan",
    "Progress": "Progreso",
    "Last changed": "Huling binago",
    "File": "File",
    "Pages": "Pahina",
    "DPI": "DPI",
    "Check": "Suri",
    "Low resolution": "Mababang resolusyon",
    "Program": "Programa",
    "Database": "Database",
    "Languages": "Mga wika",
    "Log folder": "Folder ng log",
    "Role": "Tungkulin",
    "Account": "Account",
    "Active": "Aktibo",
    # --- statuses and roles
    "Imported": "Na-import",
    "Processing": "Binabasa",
    "Needs review": "Kailangang suriin",
    "Returned": "Ibinalik",
    "Approved": "Aprubado",
    "Archived": "Naka-archive",
    "Failed": "Hindi nabasa",
    "Encoder": "Encoder",
    "Reviewer": "Tagasuri",
    "Administrator": "Administrator",
    # --- audit actions
    "Text read": "Nabasa ang teksto",
    "Reading failed": "Hindi nabasa",
    "Retry": "Ulitin",
    "Resumed after restart": "Itinuloy pagkatapos mag-restart",
    "Details changed": "Binago ang detalye",
    "Text saved": "Na-save ang teksto",
    "Submitted": "Ipinasa",
    "Reopened": "Muling binuksan",
    "Exported": "Na-export",
    "Removed": "Inalis",
    "Signed in": "Nag-sign in",
    "Sign-in failed": "Hindi naka-sign in",
    "Account locked": "Na-lock ang account",
    "Signed out": "Nag-sign out",
    "Locked (no activity)": "Na-lock (walang galaw)",
    "User added": "Nadagdag ang user",
    "User changed": "Binago ang user",
    "Password changed": "Napalitan ang password",
    "Password reset": "Na-reset ang password",
    "Settings changed": "Binago ang mga setting",
    "All actions": "Lahat ng aksyon",
    "The audit log cannot be changed or deleted. It shows the latest 500 entries for the "
    "chosen filter.": "Hindi mababago o mabubura ang audit log. Ipinapakita nito ang "
    "pinakahuling 500 tala para sa napiling filter.",
    # --- sign-in and passwords
    "Sign in - {app}": "Mag-sign in - {app}",
    "Session locked after 15 minutes without activity.":
        "Na-lock ang session dahil 15 minutong walang galaw.",
    "Sign in to ArchiveScan OCR": "Mag-sign in sa ArchiveScan OCR",
    "Sign in": "Mag-sign in",
    "Sign out": "Mag-sign out",
    "Username": "Username",
    "Password": "Password",
    "Repeat password": "Ulitin ang password",
    "Full name": "Buong pangalan",
    "Change password": "Palitan ang password",
    "Change my password…": "Palitan ang aking password…",
    "Please choose your own password before continuing.":
        "Pumili muna ng sarili mong password bago magpatuloy.",
    "Current password": "Kasalukuyang password",
    "New password": "Bagong password",
    "Repeat new password": "Ulitin ang bagong password",
    "Password changed.": "Napalitan na ang password.",
    "Welcome to {app}": "Maligayang pagdating sa {app}",
    "Create the Administrator account": "Gumawa ng account ng Administrator",
    "This is the first time ArchiveScan OCR is used with this archive. The Administrator "
    "manages user accounts and settings.\n\nRecords will be stored in:\n{path}\n(You can change "
    "this later in Settings.)":
        "Ito ang unang beses na ginamit ang ArchiveScan OCR sa archive na ito. Ang "
        "Administrator ang namamahala sa mga account at setting.\n\nDito itatago ang mga "
        "rekord:\n{path}\n(Mababago ito mamaya sa Mga setting.)",
    "Create account": "Gumawa ng account",
    # --- main window
    "Signed in: {name} ({role})": "Naka-sign in: {name} ({role})",
    "Text reading ready": "Handa ang pagbasa ng teksto",
    "Text reading not available": "Hindi magamit ang pagbasa ng teksto",
    "A record could not be read. See the Work queue.":
        "May rekord na hindi nabasa. Tingnan ang Pila ng trabaho.",
    "Reading {n} record(s)…": "Binabasa ang {n} rekord…",
    "{n} record(s) need review": "{n} rekord ang kailangang suriin",
    "Open log folder": "Buksan ang folder ng log",
    "About ArchiveScan OCR": "Tungkol sa ArchiveScan OCR",
    "{app} {version}\n\nReads scanned records and turns them into editable Word documents. "
    "Works fully offline: nothing is sent over the internet.\n\nText reading: {engine}\n"
    "Archive: {archive}":
        "{app} {version}\n\nBinabasa ang mga na-scan na rekord at ginagawang Word document na "
        "maaaring i-edit. Gumagana nang offline: walang ipinapadala sa internet.\n\n"
        "Pagbasa ng teksto: {engine}\nArchive: {archive}",
    "Records are being read": "May binabasang rekord",
    "Some records are still being read. Quit anyway? They will continue the next time "
    "ArchiveScan OCR starts.":
        "May mga rekord pang binabasa. Isara pa rin? Itutuloy ang mga ito sa susunod na "
        "pagbukas ng ArchiveScan OCR.",
    # --- start-up
    "Choose another folder…": "Pumili ng ibang folder…",
    "ArchiveScan OCR is already open with this archive folder, on this computer or on another "
    "one. Close the other copy first.\n\nIf you are sure no other copy is running (for example "
    "after a power cut on another computer), you can open the archive anyway.":
        "Bukas na ang ArchiveScan OCR gamit ang archive folder na ito, sa computer na ito o "
        "sa iba. Isara muna ang isa pang kopya.\n\nKung sigurado kang walang ibang kopyang "
        "tumatakbo (halimbawa, pagkatapos mag-brownout sa ibang computer), maaari mo pa ring "
        "buksan ang archive.",
    "Open anyway": "Buksan pa rin",
    # --- import
    "Add scanned pages (JPG, PNG, TIFF, WebP or PDF), or drag them here. The original "
    "files are copied into the archive and are never changed.":
        "Magdagdag ng mga na-scan na pahina (JPG, PNG, TIFF, WebP o PDF), o i-drag dito. Kinokopya "
        "sa archive ang mga orihinal na file at hindi kailanman binabago.",
    "Add files…": "Magdagdag ng file…",
    "Add folder…": "Magdagdag ng folder…",
    "Add folder": "Magdagdag ng folder",
    "Add scans": "Magdagdag ng scan",
    "Add a folder of scans": "Magdagdag ng folder ng mga scan",
    "Remove selected": "Alisin ang napili",
    "Clear list": "Linisin ang listahan",
    "There are no scans in that folder.": "Walang scan sa folder na iyon.",
    "Some files were not added": "May mga file na hindi naidagdag",
    "Some scans are below 250 DPI. Text on them may be read less accurately. If you can, scan "
    "those pages again at 300 DPI.":
        "May mga scan na mas mababa sa 250 DPI. Maaaring hindi gaanong tama ang pagbasa sa "
        "mga ito. Kung kaya, i-scan muli ang mga pahinang iyon sa 300 DPI.",
    "How should the files be filed?": "Paano ihahanay ang mga file?",
    "All files are pages of one record": "Iisang rekord ang lahat ng file",
    "Each file is a separate record": "Hiwalay na rekord ang bawat file",
    "Record details": "Detalye ng rekord",
    "Import and start reading": "I-import at simulang basahin",
    "{files} file(s), {pages} page(s)": "{files} file, {pages} pahina",
    "Import": "I-import",
    "Imported {refs}. Reading has started.": "Na-import ang {refs}. Sinimulan na ang pagbasa.",
    # --- record details
    "Reference no.": "Numero ng sanggunian",
    "Leave blank to number automatically": "Iwanang blangko para awtomatikong lagyan ng numero",
    "Title": "Pamagat",
    "Document type": "Uri ng dokumento",
    "Office": "Tanggapan",
    "Document date": "Petsa ng dokumento",
    "Known": "Alam",
    "Tags": "Mga tag",
    "Separate tags with commas": "Paghiwalayin ng kuwit ang mga tag",
    "Language of the text": "Wika ng teksto",
    "Ordinance": "Ordinansa",
    "Resolution": "Resolusyon",
    "Executive order": "Kautusang tagapagpaganap",
    "Memorandum": "Memorandum",
    "Certificate": "Katibayan",
    "Letter": "Liham",
    "Minutes of meeting": "Katitikan ng pulong",
    "Contract or agreement": "Kontrata o kasunduan",
    "Permit or clearance": "Permit o clearance",
    "Report": "Ulat",
    "Office of the Mayor": "Tanggapan ng Punong Bayan",
    "Sangguniang Bayan": "Sangguniang Bayan",
    "Civil Registrar": "Tanggapan ng Tagapagtala Sibil",
    "Treasurer's Office": "Tanggapan ng Ingat-yaman",
    "Assessor's Office": "Tanggapan ng Tagatasa",
    "Engineering Office": "Tanggapan ng Inhinyero",
    "Health Office": "Tanggapang Pangkalusugan",
    "Social Welfare Office": "Tanggapan ng Kagalingang Panlipunan",
    "Records Office": "Tanggapan ng mga Rekord",
    "English and Filipino": "Ingles at Filipino",
    "Filipino and English": "Filipino at Ingles",
    "Cebuano and English": "Cebuano at Ingles",
    "English only": "Ingles lamang",
    "Filipino only": "Filipino lamang",
    "Cebuano only": "Cebuano lamang",
    # --- queue
    "Double-click a record to check its text. Records are read in the background; you can "
    "keep working.":
        "I-double-click ang rekord para suriin ang teksto. Binabasa ang mga rekord sa "
        "likuran; maaari kang magpatuloy sa trabaho.",
    "Read the selected failed records again": "Basahin muli ang napiling hindi nabasang rekord",
    "Read waiting records": "Basahin ang naghihintay na rekord",
    "Remove from list": "Alisin sa listahan",
    "All records ({n})": "Lahat ng rekord ({n})",
    "Reading {n} record(s) again.": "Binabasa muli ang {n} rekord.",
    "Started reading {n} record(s).": "Sinimulang basahin ang {n} rekord.",
    "No records are waiting to be read.": "Walang rekord na naghihintay basahin.",
    "Remove {n} record(s) from the list? Their files stay in the archive folder and the action "
    "is recorded in the audit log.":
        "Alisin ang {n} rekord sa listahan? Mananatili ang mga file nila sa archive folder at "
        "itatala ang aksyong ito sa audit log.",
    "reading page {n} of {total}": "binabasa ang pahina {n} ng {total}",
    # --- review
    "Open a record from the Queue or from Search to check its text here.":
        "Magbukas ng rekord mula sa Pila o sa Paghahanap para suriin dito ang teksto nito.",
    "Zoom out (Ctrl + mouse wheel)": "Paliitin (Ctrl + gulong ng mouse)",
    "Zoom in (Ctrl + mouse wheel)": "Palakihin (Ctrl + gulong ng mouse)",
    "Fit": "Ikasya",
    "Show the whole page": "Ipakita ang buong pahina",
    "Actual size": "Tunay na laki",
    "Next word to check (F3)": "Susunod na salitang susuriin (F3)",
    "Mark as checked (F4)": "Markahang nasuri (F4)",
    "Save details": "I-save ang detalye",
    "Save draft": "I-save ang draft",
    "Submit for review": "Ipasa para suriin",
    "Approve": "Aprubahan",
    "Return with note": "Ibalik nang may tala",
    "Reopen": "Buksang muli",
    "Export…": "I-export…",
    "Page {n} of {total}": "Pahina {n} ng {total}",
    "The text could not be read. Use Retry in the Queue.":
        "Hindi nabasa ang teksto. Gamitin ang Ulitin sa Pila.",
    "The text appears here when reading is finished.":
        "Lalabas dito ang teksto kapag tapos na ang pagbasa.",
    "This page has not been read yet.": "Hindi pa nababasa ang pahinang ito.",
    "{pages} page(s) · text version {version} · last changed {when}":
        "{pages} pahina · bersyon ng teksto {version} · huling binago {when}",
    "{n} word(s) to check": "{n} salitang susuriin",
    "No words left to check": "Wala nang salitang susuriin",
    "No words left to check.": "Wala nang salitang susuriin.",
    "Returned by the reviewer: {note}": "Ibinalik ng tagasuri: {note}",
    "This record is approved, so the text is locked. A Reviewer can reopen it to make "
    "changes.":
        "Aprubado na ang rekord kaya naka-lock ang teksto. Maaari itong buksang muli ng "
        "Tagasuri para baguhin.",
    "Submitted for review on {when}.": "Ipinasa para suriin noong {when}.",
    "Some pages were scanned below 250 DPI, so more words may be wrong.":
        "May mga pahinang na-scan nang mas mababa sa 250 DPI, kaya maaaring mas maraming mali "
        "ang salita.",
    "That word is no longer in the text.": "Wala na sa teksto ang salitang iyon.",
    "Saved.": "Na-save.",
    "Unsaved changes": "Hindi pa naka-save na pagbabago",
    "Save your changes to {ref} first?": "I-save muna ang mga pagbabago sa {ref}?",
    "Sent to a reviewer.": "Naipasa sa tagasuri.",
    "{n} word(s) are still marked for checking. Approve anyway?":
        "May {n} salita pang nakamarkang susuriin. Aprubahan pa rin?",
    "Approved.": "Naaprubahan.",
    "Returned to the encoder.": "Naibalik sa encoder.",
    "Reopen this record so its text can be changed? It will need to be approved again.":
        "Buksang muli ang rekord para mabago ang teksto? Kailangan itong aprubahan muli.",
    "Reopened for review.": "Binuksang muli para suriin.",
    "Details saved.": "Na-save ang detalye.",
    "The .docx file was saved, but it could not be converted to .doc. Try again, or use the "
    ".docx file.":
        "Na-save ang .docx, pero hindi ito na-convert sa .doc. Subukang muli, o gamitin ang "
        ".docx.",
    "Making the old Word (.doc) file. This can take a minute.":
        "Ginagawa ang lumang Word (.doc) file. Maaaring abutin ito ng isang minuto.",
    "Export finished": "Tapos na ang pag-export",
    "Saved in the record's output folder:\n\n{files}":
        "Na-save sa output folder ng rekord:\n\n{files}",
    "The scan image is not available.": "Hindi makita ang larawan ng scan.",
    # --- dialogs
    "Return to encoder": "Ibalik sa encoder",
    "What should the encoder fix?": "Ano ang dapat ayusin ng encoder?",
    "For example: the date in paragraph 2 is wrong.":
        "Halimbawa: mali ang petsa sa ikalawang talata.",
    "Return": "Ibalik",
    "Export": "I-export",
    "Word document (.docx)": "Word document (.docx)",
    "Plain text (.txt)": "Payak na teksto (.txt)",
    "Old Word format (.doc)": "Lumang Word format (.doc)",
    "The .doc option needs Microsoft Word or LibreOffice, and neither is installed on this "
    "computer.":
        "Kailangan ng Microsoft Word o LibreOffice para sa .doc, at wala ang alinman sa "
        "computer na ito.",
    "This record is approved: the file is final and has no highlights.":
        "Aprubado ang rekord: pinal na ang file at walang highlight.",
    "This record is not approved yet: words that still need checking are highlighted in "
    "yellow.":
        "Hindi pa aprubado ang rekord: naka-highlight sa dilaw ang mga salitang kailangan "
        "pang suriin.",
    "Edit user": "I-edit ang user",
    "Add user": "Magdagdag ng user",
    "Add user…": "Magdagdag ng user…",
    "Edit…": "I-edit…",
    "Temporary password": "Pansamantalang password",
    "Temporary password for {user}:": "Pansamantalang password para kay {user}:",
    "The user must choose a new password at first sign-in.":
        "Kailangang pumili ang user ng bagong password sa unang pag-sign in.",
    "Reset password": "I-reset ang password",
    "Reset password…": "I-reset ang password…",
    # --- search
    "Found in text": "Nakita sa teksto",
    "Search the reference number, title, office, tags and the text of every record. Word "
    "beginnings are enough: \"ordin\" finds \"ordinance\".":
        "Hanapin ang numero ng sanggunian, pamagat, tanggapan, tag at teksto ng bawat rekord. "
        "Sapat na ang simula ng salita: ang \"ordin\" ay makakakita ng \"ordinansa\".",
    "Words to find": "Mga salitang hahanapin",
    "Any status": "Anumang katayuan",
    "{n} record(s) found": "{n} rekord ang nakita",
    "Nothing found. Try fewer or shorter words.":
        "Walang nakita. Subukan ang mas kaunti o mas maiikling salita.",
    # --- settings
    "Reading text (all computers using this archive)":
        "Pagbasa ng teksto (lahat ng computer na gumagamit ng archive na ito)",
    "Default language of documents": "Karaniwang wika ng mga dokumento",
    "Words read with less confidence than this are highlighted for checking.":
        "Naka-highlight para suriin ang mga salitang mas mababa rito ang kumpiyansa.",
    "Highlight words below": "I-highlight ang mga salitang mas mababa sa",
    "Records read at the same time": "Sabay-sabay na binabasang rekord",
    "Energy saver: read one record at a time (for older or battery-powered computers)":
        "Pagtitipid ng enerhiya: isang rekord lang ang binabasa (para sa lumang computer o "
        "naka-baterya)",
    "Scan clean-up before reading": "Paglilinis ng scan bago basahin",
    "Turn pages that are sideways or upside down": "Iikot ang pahinang patagilid o baligtad",
    "Straighten slightly tilted pages": "Ituwid ang bahagyang tagilid na pahina",
    "Cut off dark scanner borders": "Tanggalin ang madilim na gilid mula sa scanner",
    "Phone photos: find the page and cut away what is around it":
        "Litrato mula sa telepono: hanapin ang pahina at alisin ang nasa paligid nito",
    "Remove small specks": "Alisin ang maliliit na batik",
    "Improve faded text": "Pagandahin ang kupas na teksto",
    "Convert to black and white for reading": "Gawing itim at puti para basahin",
    "Find tables with ruled lines": "Hanapin ang mga talahanayang may linya",
    "Forms: skip dotted fill-in lines and read headings on dark bars":
        "Mga form: laktawan ang may tuldok na linya para sa sagot at basahin ang mga "
        "pamagat sa madilim na guhit",
    "Copy logos, seals and pictures into the Word file":
        "Kopyahin ang mga logo, selyo at larawan sa Word file",
    "Picture copied from the scan. Right-click it to remove it from the Word file.":
        "Larawang kinopya mula sa scan. I-right-click ito para alisin sa Word file.",
    "Remove picture": "Alisin ang larawan",
    "This computer": "Ang computer na ito",
    "Browse…": "Mag-browse…",
    "Archive folder": "Archive folder",
    "Display language": "Wika ng screen",
    "Changes to the archive folder or display language take effect after ArchiveScan OCR is "
    "restarted.":
        "Magkakabisa ang pagbabago sa archive folder o wika ng screen pagkatapos i-restart "
        "ang ArchiveScan OCR.",
    "Undo changes": "Bawiin ang mga pagbabago",
    "Save settings": "I-save ang mga setting",
    "Choose the archive folder": "Piliin ang archive folder",
    "Settings saved. Restart ArchiveScan OCR to use the new archive folder or display "
    "language.":
        "Na-save ang mga setting. I-restart ang ArchiveScan OCR para gamitin ang bagong "
        "archive folder o wika ng screen.",
    "Settings saved.": "Na-save ang mga setting.",
    # --- system tab
    "Text reading": "Pagbasa ng teksto",
    ".doc export": "Pag-export sa .doc",
    "Open archive folder": "Buksan ang archive folder",
    "Check database": "Suriin ang database",
    "schema version {v}, journal {mode}": "bersyon ng schema {v}, journal {mode}",
    "Not working: {problem}": "Hindi gumagana: {problem}",
    "Microsoft Word: {path}": "Microsoft Word: {path}",
    "LibreOffice, if Word fails: {path}": "LibreOffice, kung pumalya ang Word: {path}",
    "LibreOffice: {path}": "LibreOffice: {path}",
    "Neither Microsoft Word nor LibreOffice is installed, so .doc export is switched off.":
        "Walang Microsoft Word o LibreOffice, kaya naka-off ang pag-export sa .doc.",
    "check passed": "pumasa ang pagsusuri",
    "The database check found a problem. Close ArchiveScan OCR, make a copy of the whole "
    "archive folder, and ask your IT support for help.":
        "May nakitang problema sa database. Isara ang ArchiveScan OCR, kopyahin ang buong "
        "archive folder, at humingi ng tulong sa IT support.",
    # --- users tab
    "Last sign-in": "Huling pag-sign in",
    "Switch off": "I-off",
    "Switch on": "I-on",
    "Unlock": "I-unlock",
    "Switched off": "Naka-off",
    "Locked until {time}": "Naka-lock hanggang {time}",
    "Must change password": "Kailangang palitan ang password",
    "Switch off the account {user}? They will not be able to sign in.":
        "I-off ang account ni {user}? Hindi na siya makakapag-sign in.",
    # --- plain-language error messages
    "This record could not be found. It may have been deleted. Refresh the list and try again.":
        "Hindi makita ang rekord. Maaaring nabura ito. I-refresh ang listahan at subukang "
        "muli.",
    "Your account is not allowed to do this. Ask a Reviewer or an Administrator.":
        "Hindi ito pinapayagan sa iyong account. Magtanong sa Tagasuri o Administrator.",
    "This record cannot be changed right now because of its status. Refresh and try again.":
        "Hindi mababago ngayon ang rekord dahil sa katayuan nito. I-refresh at subukang muli.",
    "Someone else saved a newer version of this record while you were working, so your "
    "changes were not saved. Copy any text you need, then open the record again.":
        "May ibang nag-save ng mas bagong bersyon habang nagtatrabaho ka, kaya hindi na-save "
        "ang iyong pagbabago. Kopyahin ang tekstong kailangan mo, saka buksang muli ang "
        "rekord.",
    "Wrong username or password.": "Mali ang username o password.",
    "{remaining} more wrong attempt(s) will lock this account for 15 minutes.":
        "Kapag {remaining} pang maling subok, mala-lock ang account nang 15 minuto.",
    "This account is locked after too many wrong passwords. Try again after {time}, or ask an "
    "Administrator to unlock it.":
        "Naka-lock ang account dahil sa sobrang maling password. Subukang muli pagkalipas ng "
        "{time}, o hilingin sa Administrator na i-unlock ito.",
    "This account has been switched off. Ask an Administrator.":
        "Naka-off ang account na ito. Magtanong sa Administrator.",
    "Passwords must have at least {minimum} characters.":
        "Dapat may hindi bababa sa {minimum} karakter ang password.",
    "A password cannot be only numbers. Add some letters.":
        "Hindi puwedeng puro numero ang password. Magdagdag ng mga titik.",
    "Choose a password that is different from the current one.":
        "Pumili ng password na iba sa kasalukuyan.",
    "The two passwords do not match. Type them again.":
        "Hindi magkapareho ang dalawang password. I-type muli.",
    "Usernames use 3 to 32 letters, numbers, dots, dashes or underscores, with no spaces.":
        "Ang username ay 3 hanggang 32 titik, numero, tuldok, gitling o underscore, at "
        "walang espasyo.",
    "That username is already used.": "May gumagamit na ng username na iyan.",
    "There must always be at least one active Administrator.":
        "Dapat laging may kahit isang aktibong Administrator.",
    "The Administrator account has already been created.":
        "Nagawa na ang account ng Administrator.",
    "Reference number {ref_no} is already used by another record.":
        "Ginagamit na ng ibang rekord ang numero ng sangguniang {ref_no}.",
    "Enter a reference number.": "Ilagay ang numero ng sanggunian.",
    "The document date is not a valid date.": "Hindi tamang petsa ang petsa ng dokumento.",
    "Choose at least one language.": "Pumili ng kahit isang wika.",
    "The reference number or title is too long.":
        "Masyadong mahaba ang numero ng sanggunian o pamagat.",
    "Add at least one scan to import.": "Magdagdag ng kahit isang scan na i-import.",
    "The file {name} cannot be found. Was it moved, or is the USB drive unplugged?":
        "Hindi makita ang file na {name}. Nailipat ba ito, o natanggal ang USB drive?",
    "{name} is not a supported scan. Use JPG, PNG, TIFF, WebP or PDF files.":
        "Hindi suportadong scan ang {name}. Gumamit ng JPG, PNG, TIFF, WebP o PDF.",
    "A scan could not be opened. The file may be damaged; scan the page again.":
        "Hindi mabuksan ang isang scan. Maaaring sira ang file; i-scan muli ang pahina.",
    "{name} could not be opened. The file may be damaged, or it is a PDF protected with a "
    "password. Scan the pages again, or save the PDF without a password.":
        "Hindi mabuksan ang {name}. Maaaring sira ang file, o PDF ito na may password. "
        "I-scan muli ang mga pahina, o i-save ang PDF nang walang password.",
    "Write a short note so the encoder knows what to fix.":
        "Sumulat ng maikling tala para malaman ng encoder ang aayusin.",
    "Saving as .doc needs Microsoft Word or LibreOffice, and neither is installed on this "
    "computer. Use .docx instead.":
        "Kailangan ng Microsoft Word o LibreOffice para mag-save bilang .doc, at wala ang "
        "alinman sa computer na ito. Gamitin na lang ang .docx.",
    "The confidence threshold must be between 0 and 100.":
        "Dapat nasa pagitan ng 0 at 100 ang threshold ng kumpiyansa.",
    "The number of workers must be between 1 and {maximum}.":
        "Dapat nasa pagitan ng 1 at {maximum} ang bilang ng sabay na pagbasa.",
    "The archived copy of the original scan has changed since it was imported. Do not use this "
    "record, and tell your Administrator.":
        "Nagbago ang naka-archive na kopya ng orihinal na scan mula nang i-import. Huwag "
        "gamitin ang rekord na ito, at sabihan ang Administrator.",
    "The text-reading component (Tesseract) or its language files are missing. Ask your "
    "Administrator to reinstall ArchiveScan OCR.":
        "Nawawala ang bahaging bumabasa ng teksto (Tesseract) o ang mga file ng wika nito. "
        "Hilingin sa Administrator na i-install muli ang ArchiveScan OCR.",
    "The computer ran out of memory reading this scan. Close other programs or turn on Energy "
    "saver, then click Retry.":
        "Naubusan ng memory ang computer habang binabasa ang scan. Isara ang ibang programa o "
        "i-on ang Pagtitipid ng enerhiya, saka i-click ang Ulitin.",
    "The archive folder could not be written. Check that the drive is connected and not full, "
    "then try again.":
        "Hindi masulatan ang archive folder. Tiyaking nakakabit ang drive at hindi puno, saka "
        "subukang muli.",
    "The text could not be read from this scan. Check the scan quality, then click Retry.":
        "Hindi nabasa ang teksto sa scan na ito. Suriin ang kalidad ng scan, saka i-click ang "
        "Ulitin.",
    "The archive folder could not be opened: {path}. Check that the drive is connected, or "
    "choose another folder.":
        "Hindi mabuksan ang archive folder: {path}. Tiyaking nakakabit ang drive, o pumili ng "
        "ibang folder.",
    "Something went wrong. Try again. If it happens again, send the log file to your "
    "Administrator (Help > Open log folder).":
        "May nangyaring mali. Subukang muli. Kung maulit, ipadala ang log file sa "
        "Administrator (Tulong > Buksan ang folder ng log).",

    # --- automatic correction (0.4.0)
    "Corrected automatically": "Awtomatikong itinama",
    "Changed automatically. The scan was read as: {reading}":
        "Awtomatikong binago. Ganito ang pagkabasa sa scan: {reading}",
    "Correcting {n} record(s) automatically…": "Awtomatikong itinatama ang {n} rekord…",
    "Processor cores for the language model must be between 0 (automatic) and {maximum}.":
        "Ang bilang ng processor core para sa language model ay dapat mula 0 (awtomatiko) "
        "hanggang {maximum}.",
    "The language model is switched off in Settings.":
        "Naka-off ang language model sa Mga setting.",
    "Energy saver is on, so the language model is not used.":
        "Naka-on ang Energy saver, kaya hindi ginagamit ang language model.",
    "The AI correction pack is not installed on this computer.":
        "Hindi naka-install sa computer na ito ang AI correction pack.",
    "This computer has less than 6 GB of memory, so the language model is not used.":
        "Wala pang 6 GB ang memory ng computer na ito, kaya hindi ginagamit ang language "
        "model.",
    "Less than 1.5 GB of memory is free, so the language model is not started. Close other "
    "programs to free memory.":
        "Wala pang 1.5 GB na bakanteng memory, kaya hindi pinapatakbo ang language model. "
        "Isara ang ibang programa para lumuwag ang memory.",
    "The language model was too slow on this computer, so it is off until ArchiveScan OCR "
    "is restarted.":
        "Masyadong mabagal ang language model sa computer na ito, kaya naka-off ito hanggang "
        "muling buksan ang ArchiveScan OCR.",
    "The language model could not be started on this computer. Ask your Administrator to "
    "reinstall ArchiveScan OCR with the AI correction pack.":
        "Hindi mapatakbo ang language model sa computer na ito. Hilingin sa Administrator na "
        "i-install muli ang ArchiveScan OCR kasama ang AI correction pack.",
    "The language model stopped working several times, so it is off until ArchiveScan OCR "
    "is restarted.":
        "Ilang beses nang huminto ang language model, kaya naka-off ito hanggang muling "
        "buksan ang ArchiveScan OCR.",
    "correcting automatically": "awtomatikong itinatama",
    "waiting for automatic correction": "naghihintay ng awtomatikong pagtatama",
    "Words automatic correction changed are shaded purple with a dotted line. Point at one "
    "to see what the scan was read as. Change any word that is still wrong before you "
    "approve.":
        "Kulay-lila na may tuldok-tuldok na guhit ang mga salitang binago ng awtomatikong "
        "pagtatama. Ituro ang isa para makita kung paano ito nabasa sa scan. Palitan ang "
        "anumang salitang mali pa bago mag-apruba.",
    "Previous change": "Naunang pagbabago",
    "Next change (F6)": "Susunod na pagbabago (F6)",
    "{n} word(s) changed automatically": "{n} salitang awtomatikong binago",
    "Automatic correction will check this record soon. If you save changes first, it is "
    "left as you saved it.":
        "Susuriin ng awtomatikong pagtatama ang rekord na ito sa lalong madaling panahon. "
        "Kung mauna kang mag-save ng pagbabago, iiwan ito ayon sa iyong pagkaka-save.",
    "Checked by automatic correction and sent for approval on {when}. Look over the shaded "
    "changes and any words still marked, fix what is wrong, then approve.":
        "Sinuri ng awtomatikong pagtatama at ipinasa para aprubahan noong {when}. Tingnan "
        "ang mga may kulay na pagbabago at ang mga salitang may marka pa, itama ang mali, "
        "saka aprubahan.",
    "Automatic correction could not finish, so this record was sent for approval as it was "
    "read on {when}. Check the marked words, then approve.":
        "Hindi natapos ang awtomatikong pagtatama, kaya ipinasa ang rekord na ito para "
        "aprubahan ayon sa pagkabasa noong {when}. Suriin ang mga salitang may marka, saka "
        "aprubahan.",
    "No automatic changes in this text.": "Walang awtomatikong pagbabago sa tekstong ito.",
    "Automatic correction (all computers using this archive)":
        "Awtomatikong pagtatama (lahat ng computer na gumagamit ng archive na ito)",
    "Correct unsure words automatically after reading, then send records for approval":
        "Awtomatikong itama ang mga di-tiyak na salita pagkatapos basahin, saka ipasa ang "
        "rekord para aprubahan",
    "Use the language model when more than one word fits":
        "Gamitin ang language model kapag higit sa isang salita ang puwede",
    "Automatic": "Awtomatiko",
    "Automatic uses all processor cores but one, at most 4. Fewer cores leave the computer "
    "quicker for other work, but correction takes longer.":
        "Ang Awtomatiko ay gumagamit ng lahat ng processor core maliban sa isa, hanggang 4. "
        "Kapag mas kaunti, mas mabilis ang computer sa ibang gawain pero mas matagal ang "
        "pagtatama.",
    "Processor cores for the language model": "Processor core para sa language model",
    "The language model needs the AI correction pack and is not used on computers with less "
    "than 6 GB of memory. Switching automatic correction off applies to records read after "
    "that. The approver sees every automatic change before approving.":
        "Kailangan ng language model ang AI correction pack at hindi ito ginagamit sa mga "
        "computer na wala pang 6 GB ang memory. Kapag ini-off ang awtomatikong pagtatama, "
        "sa mga rekord na babasahin pagkatapos lamang ito epektibo. Nakikita ng mag-aapruba "
        "ang bawat awtomatikong pagbabago bago mag-apruba.",
    "Automatic correction": "Awtomatikong pagtatama",
    "Memory": "Memory",
    "Test language model speed": "Subukan ang bilis ng language model",
    "{total} GB in total, {free} GB free now": "{total} GB lahat, {free} GB ang bakante ngayon",
    "Switched off in Settings. Records are sent for review as they were read.":
        "Naka-off sa Mga setting. Ipinapasa ang mga rekord para suriin ayon sa pagkabasa.",
    "On, using the word lists only. {reason}":
        "Naka-on, gamit lamang ang mga listahan ng salita. {reason}",
    "On. Language model {name}, using {n} processor core(s).":
        "Naka-on. Language model {name}, gamit ang {n} processor core.",
    "About {seconds} seconds per word.": "Mga {seconds} segundo bawat salita.",
    "Records are being corrected right now. Try again when the Work queue has finished.":
        "May mga rekord na itinatama ngayon. Subukang muli kapag tapos na ang Pila ng "
        "trabaho.",
    "Starting the language model and asking it a few questions. On older computers this "
    "takes a minute…":
        "Pinapatakbo ang language model at tinatanong ito ng ilang tanong. Sa mas lumang "
        "computer, mga isang minuto ito…",
    "The language model took longer than 30 seconds to answer, which is too slow for this "
    "computer.":
        "Mahigit 30 segundo bago sumagot ang language model, kaya masyado itong mabagal "
        "para sa computer na ito.",
    "Started in {load} seconds, then about {seconds} seconds per word, using {n} processor "
    "core(s).":
        "Tumakbo sa loob ng {load} segundo, saka mga {seconds} segundo bawat salita, gamit "
        "ang {n} processor core.",
    "That is too slow: on this computer the language model switches itself off and leaves "
    "those words for the approver.":
        "Masyadong mabagal iyan: sa computer na ito, kusang mag-o-off ang language model at "
        "iiwan ang mga salitang iyon sa mag-aapruba.",
}
