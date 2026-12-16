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
    "&Yes": "&Oo",
    "&No": "&Hindi",
    "Discard": "Huwag i-save",
    "Quit": "Isara ang programa",
    "Try again": "Subukang muli",
    "Details": "Detalye",
    "Time": "Oras",
    "User": "User",
    "Action": "Aksyon",
    "Action:": "Aksyon:",
    "Item": "Item",
    "(system)": "(sistema)",
    "waiting": "naghihintay",
    "Note": "Tala",
    "Type": "Uri",
    "Status": "Katayuan",
    "Progress": "Progreso",
    "Last changed": "Huling binago",
    "Pages": "Pahina",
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
    "Open a record from the Work queue or from Search to check its text here.":
        "Magbukas ng rekord mula sa Pila ng trabaho o sa Paghahanap para suriin dito ang teksto "
        "nito.",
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
    "The text could not be read. Use Retry in the Work queue.":
        "Hindi nabasa ang teksto. Gamitin ang Ulitin sa Pila ng trabaho.",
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
    "Making the mirror copy, page by page.":
        "Ginagawa ang mirror copy, pahina por pahina.",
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
    "Flowing text (paragraphs you can edit freely)":
        "Tuloy-tuloy na teksto (mga talatang malayang mae-edit)",
    "Mirror copy (looks like the original page)":
        "Mirror copy (kamukha ng orihinal na pahina)",
    "A mirror copy keeps logos, photos, boxes and shading exactly as scanned and lays the "
    "text over them, editable, where it was printed, as a Word file and a PDF. It takes a "
    "few seconds a page.":
        "Pinananatili ng mirror copy ang mga logo, larawan, kahon at lilim nang eksakto gaya "
        "ng sa scan, at inilalapat ang teksto sa ibabaw nito, mae-edit, kung saan ito "
        "nakalimbag, bilang Word file at PDF. Ilang segundo ito bawat pahina.",
    "PDF of the mirror copy (.pdf)": "PDF ng mirror copy (.pdf)",
    "A mirror copy needs the page pictures saved when the record was read. Read the "
    "record again to make one.":
        "Kailangan ng mirror copy ang mga larawan ng pahina na na-save nang basahin ang "
        "rekord. Basahin muli ang rekord para makagawa nito.",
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
    "Default language of documents": "Karaniwang wika ng mga dokumento",
    "Words read with less confidence than this are highlighted for checking.":
        "Naka-highlight para suriin ang mga salitang mas mababa rito ang kumpiyansa.",
    "Highlight words below": "I-highlight ang mga salitang mas mababa sa",
    "Records read at the same time": "Sabay-sabay na binabasang rekord",
    "Energy saver: read one record at a time (for older or battery-powered computers)":
        "Pagtitipid ng enerhiya: isang rekord lang ang binabasa (para sa lumang computer o "
        "naka-baterya)",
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
        "Mga form: laktawan ang linyang tuldok-tuldok, basahin ang pamagat sa madilim na bar",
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
    "A mirror copy is made from the page pictures saved when the record was read, and "
    "some of them are missing. Read the record again, or export the flowing text.":
        "Ginagawa ang mirror copy mula sa mga larawan ng pahina na na-save nang basahin ang "
        "rekord, at may ilang nawawala. Basahin muli ang rekord, o i-export ang tuloy-tuloy "
        "na teksto.",
    "A PDF is written of a mirror copy only. Choose Mirror copy, or untick PDF.":
        "Mirror copy lamang ang naisusulat bilang PDF. Piliin ang Mirror copy, o alisin ang "
        "tsek sa PDF.",
    "Choose a page layout for the Word file: flowing text or mirror copy.":
        "Pumili ng ayos ng pahina para sa Word file: tuloy-tuloy na teksto o mirror copy.",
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
    # --- 0.9.0: archive PDF, blank pages, scanner folder, word lists, pages, redaction
    "Pages changed": "Binago ang mga pahina",
    "Redaction marks changed": "Binago ang mga marka ng pagtatakip",
    "Archive PDF (PDF/A: page pictures with searchable text, original scan inside)":
        "Archive PDF (PDF/A: mga pahina, teksto at orihinal na scan sa iisang file)",
    "For keeping: the pages as checked in review, the approved text behind them, and the "
    "untouched scan file attached.":
        "Para itago: ang mga pahina ayon sa pagsuri, ang aprubadong teksto sa likod nila, at "
        "nakalakip ang orihinal na file ng scan na hindi ginalaw.",
    "Available once the record is approved.": "Magagamit kapag naaprubahan na ang rekord.",
    "Watching the scanner folder {folder}: new scans there are imported and read, then moved "
    "to its Imported folder.":
        "Binabantayan ang scanner folder na {folder}: ang mga bagong scan doon ay ini-import "
        "at binabasa, saka inililipat sa Imported folder nito.",
    "{n} scan(s) imported from the scanner folder. Reading has started.":
        "{n} scan ang na-import mula sa scanner folder. Nagsimula na ang pagbasa.",
    "Scanner folder: {problem}": "Scanner folder: {problem}",
    "The archive PDF is made of approved records only. Approve the record first, or untick "
    "Archive PDF.":
        "Ginagawa lamang ang archive PDF para sa mga aprubadong rekord. Aprubahan muna ang "
        "rekord, o alisin ang tsek sa Archive PDF.",
    "The archive PDF is made from the page pictures saved when the record was read, and some "
    "of them are missing. Read the record again.":
        "Ginagawa ang archive PDF mula sa mga larawan ng pahina na na-save nang basahin ang "
        "rekord, at may nawawala sa mga ito. Basahin muli ang rekord.",
    "Nothing is marked to black out yet. Mark words or areas, or use Find, then save the "
    "marks.":
        "Wala pang namarkahang tatakpan. Markahan ang mga salita o bahagi, o gamitin ang "
        "Hanapin, saka i-save ang mga marka.",
    "The pages or marks of this record were changed meanwhile. Close this window and open it "
    "again.":
        "Nabago ang mga pahina o marka ng rekord na ito habang bukas ito. Isara ang window na "
        "ito at buksan muli.",
    "A redacted copy is made of approved records only. Approve the record first.":
        "Ginagawa lamang ang kopyang may takip para sa mga aprubadong rekord. Aprubahan muna "
        "ang rekord.",
    "A list can hold at most {maximum} lines.":
        "Hanggang {maximum} linya lamang ang kaya ng isang listahan.",
    "Each line of a list can be at most {maximum} characters long.":
        "Hanggang {maximum} titik lamang ang bawat linya ng listahan.",
    "The pages you turned or split are read again, and their text is replaced by the new "
    "reading. Changes made to that text stay in the record's history. The other pages keep "
    "their text. Read these pages again?":
        "Babasahin muli ang mga pahinang inikot o hinati mo, at papalitan ang teksto nila ng "
        "bagong pagbasa. Mananatili sa kasaysayan ng rekord ang mga binago sa tekstong iyon. "
        "Mananatili ang teksto ng ibang pahina. Basahin muli ang mga pahinang ito?",
    "The pages of this record were changed on another computer. Close this window and open "
    "the pages again.":
        "Nabago ang mga pahina ng rekord na ito sa ibang computer. Isara ang window na ito at "
        "buksan muli ang mga pahina.",
    "A record needs at least one page. Put a page back, or delete the record instead.":
        "Kailangan ng rekord ng kahit isang pahina. Ibalik ang isang pahina, o burahin na "
        "lang ang rekord.",
    "The scanner folder was not found. Choose a folder that exists, or clear the setting.":
        "Hindi nakita ang scanner folder. Pumili ng folder na mayroon, o burahin ang setting.",
    "The scanner folder cannot be inside the archive folder. Choose the folder the scanner "
    "saves to.":
        "Hindi puwedeng nasa loob ng archive folder ang scanner folder. Piliin ang folder na "
        "pinagse-save-an ng scanner.",
    "Pages of {ref}": "Mga pahina ng {ref}",
    "Drag pages to put them in order. Moving and taking out pages keeps the text already "
    "checked. Pages that are turned, split, put back or read anyway are read again, and only "
    "they. The original scans are never changed.":
        "I-drag ang mga pahina para ayusin ang pagkakasunod. Ang paglipat at pag-alis ng "
        "pahina ay hindi gumagalaw sa tekstong nasuri na. Ang mga pahinang inikot, hinati, "
        "ibinalik o ipinabasa pa rin ay babasahin muli, at sila lamang. Hindi kailanman "
        "binabago ang mga orihinal na scan.",
    "Move earlier": "Iusog pauna",
    "Move later": "Iusog pahuli",
    "Turn left": "Ikot pakaliwa",
    "Turn right": "Ikot pakanan",
    "Take out": "Alisin",
    "Split two-page spread": "Hatiin ang magkatabing dalawang pahina",
    "Join halves": "Pagsamahin ang mga kalahati",
    "Read anyway": "Basahin pa rin",
    "Read a page that was skipped because it looked blank.":
        "Basahin ang pahinang nilaktawan dahil mukhang blangko.",
    "Save": "I-save",
    "Getting the pages ready…": "Inihahanda ang mga pahina…",
    "taken out": "inalis",
    "left half": "kaliwang kalahati",
    "right half": "kanang kalahati",
    "blank, not read": "blangko, hindi binasa",
    "to be read": "babasahin",
    "Page {n}": "Pahina {n}",
    "Put back": "Ibalik",
    "Do not read": "Huwag basahin",
    "Pages…": "Mga pahina…",
    "Turn, move, take out or split the pages of the selected record (a failed record too, "
    "before reading it again)":
        "Ikutin, ilipat, alisin o hatiin ang mga pahina ng napiling rekord (pati rekord na "
        "hindi nabasa, bago ito basahin muli)",
    "Redacted copy of {ref}": "Kopyang may takip ng {ref}",
    "Click a word to black it out, or turn on Draw a box and drag over an area. Find proposes "
    "ID and contact numbers, birth dates and the names on the office's list: untick what may "
    "stay. Everything blacked out is left out of the copy's text and burned into its page "
    "pictures; the record itself is not changed.":
        "I-click ang salita para takpan ito ng itim, o i-on ang Gumuhit ng kahon at i-drag sa "
        "isang bahagi. Nagmumungkahi ang Hanapin ng mga ID number at contact number, petsa ng "
        "kapanganakan at mga pangalan sa listahan ng opisina: alisin ang tsek sa puwedeng "
        "manatili. Ang lahat ng tinakpan ay wala sa teksto ng kopya at nakasunog sa mga "
        "larawan ng pahina nito; hindi binabago ang rekord mismo.",
    "Draw a box": "Gumuhit ng kahon",
    "Find ID numbers and listed names": "Hanapin ang mga ID number at nakalistang pangalan",
    "Remove mark": "Alisin ang marka",
    "Save marks": "I-save ang mga marka",
    "Export redacted copy": "I-export ang kopyang may takip",
    "A redacted copy is made of approved records only.":
        "Ginagawa lamang ang kopyang may takip para sa mga aprubadong rekord.",
    "Marked by hand": "Minarkahan ng kamay",
    "Name on the list": "Pangalan sa listahan",
    "E-mail address": "E-mail address",
    "Phone number": "Numero ng telepono",
    "Birth date": "Petsa ng kapanganakan",
    "Long number": "Mahabang numero",
    "Passport number": "Numero ng pasaporte",
    "Driver's licence number": "Numero ng lisensya sa pagmamaneho",
    "ID number": "ID number",
    "page {n}": "pahina {n}",
    "Find again ({n} found)": "Hanaping muli ({n} ang nakita)",
    "Boxes checked": "Nasuri na ang mga kahon",
    "Text": "Teksto",
    "Mirror copy": "Mirror copy",
    "How the Word and PDF copy will look: logos, photos and boxes copied from the scan, the "
    "text laid over them where it is printed. Words still to check are shaded; click a word "
    "to fix it in the text.":
        "Ganito ang magiging hitsura ng kopyang Word at PDF: ang mga logo, larawan at kahon ay "
        "kinopya mula sa scan, at nakapatong ang teksto kung saan ito nakalimbag. May lilim "
        "ang mga salitang susuriin pa; i-click ang isang salita para itama ito sa teksto.",
    "Making the mirror copy of page {n}…": "Ginagawa ang mirror copy ng pahina {n}…",
    "The mirror copy of this page could not be made. The scan and the text are not affected.":
        "Hindi nagawa ang mirror copy ng pahinang ito. Hindi naapektuhan ang scan at ang "
        "teksto.",
    "{mark} (check again)": "{mark} (suriin muli)",
    "Page(s) {pages} were read again after they were marked, and their pictures changed: "
    "the boxes may no longer cover what they were drawn over. Look at every box there, take "
    "off any that is out of place and mark that spot again, then click Boxes checked.":
        "Ang pahina {pages} ay binasa muli matapos markahan, at nagbago ang larawan nila: "
        "maaaring hindi na natatakpan ng mga kahon ang dating tinakpan. Tingnan ang bawat "
        "kahon doon, alisin ang anumang wala sa lugar at markahan muli ang bahaging iyon, "
        "saka i-click ang Nasuri na ang mga kahon.",
    "Show each of these pages first.": "Ipakita muna ang bawat isa sa mga pahinang ito.",
    "Check the boxes on the pages read again first.":
        "Suriin muna ang mga kahon sa mga pahinang binasa muli.",
    "Page(s) {pages} were read again after they were marked, and their pictures changed: the "
    "black boxes may no longer cover what they were drawn over. Open Redacted copy, look at "
    "the boxes on those pages, then click Boxes checked.":
        "Ang pahina {pages} ay binasa muli matapos markahan, at nagbago ang larawan nila: "
        "maaaring hindi na natatakpan ng mga itim na kahon ang dating tinakpan. Buksan ang "
        "Kopyang may takip, tingnan ang mga kahon sa mga pahinang iyon, saka i-click ang "
        "Nasuri na ang mga kahon.",
    "Making the redacted copy…": "Ginagawa ang kopyang may takip…",
    "Remove blank pages": "Alisin ang mga blangkong pahina",
    "Read them anyway": "Basahin pa rin ang mga ito",
    "Turn, move, take out or split pages": "Ikutin, ilipat, alisin o hatiin ang mga pahina",
    "Redacted copy…": "Kopyang may takip…",
    "Black out names, ID numbers and other details, then export a copy to release":
        "Takpan ng itim ang mga pangalan, ID number at iba pang detalye, saka i-export ang "
        "kopyang ilalabas",
    "(blank)": "(blangko)",
    "Page(s) {pages} look blank and were not read.":
        "Mukhang blangko ang pahina {pages} at hindi binasa.",
    "Read pages again": "Basahin muli ang mga pahina",
    "Pages saved. The changed pages are being read.":
        "Na-save ang mga pahina. Binabasa ang mga binagong pahina.",
    "Pages saved.": "Na-save ang mga pahina.",
    "Making the archive PDF.": "Ginagawa ang archive PDF.",
    "Skip blank pages (backs of two-sided scans)":
        "Laktawan ang mga blangkong pahina (likod ng mga scan na dalawang panig)",
    "Names of barangays, streets, offices and people, and other words your records use often: "
    "one per line. Automatic correction then prefers them over similar words it was unsure "
    "of.":
        "Mga pangalan ng barangay, kalye, opisina at tao, at iba pang salitang madalas sa mga "
        "rekord ninyo: isa bawat linya. Mas pipiliin ito ng awtomatikong pagtatama kaysa sa "
        "magkakahawig na salitang hindi ito sigurado.",
    "Names and other words to black out when a redacted copy is made: one per line. ID "
    "numbers, phone numbers and e-mail addresses are found without a list.":
        "Mga pangalan at iba pang salitang tatakpan kapag gumawa ng kopyang may takip: isa "
        "bawat linya. Nahahanap ang mga ID number, numero ng telepono at e-mail address kahit "
        "walang listahan.",
    "Not watching a folder": "Walang binabantayang folder",
    "Clear": "Burahin",
    "Scanner folder": "Scanner folder",
    "New scans saved to this folder are imported one record per file while someone is signed "
    "in, then moved to its Imported folder.":
        "Ang mga bagong scan na na-save sa folder na ito ay ini-import, isang rekord bawat "
        "file, habang may naka-sign in, saka inililipat sa Imported folder nito.",
    "{n} entries": "{n} entry",
    "Add from a text file…": "Idagdag mula sa text file…",
    "Add from a text file": "Idagdag mula sa text file",
    "Text files (*.txt *.csv)": "Mga text file (*.txt *.csv)",
    "Choose the scanner folder": "Piliin ang scanner folder",
    # --- licence and trial (0.11.0)
    "Licence": "Lisensya",
    "Licence…": "Lisensya…",
    "Licence installed": "Na-install ang lisensya",
    "Licensed to:": "Lisensyado kay:",
    "Plan:": "Plano:",
    "Computers:": "Mga computer:",
    "Covers:": "Saklaw:",
    "Copy": "Kopyahin",
    "Copied": "Nakopya na",
    "Hide": "Itago",
    "This computer's machine code:": "Machine code ng computer na ito:",
    "When you buy or renew, send this code to your supplier. The licence file you get back "
    "names the computers it covers. ArchiveScan OCR never connects to the internet to check it.":
        "Kapag bumili o nag-renew, ipadala ang code na ito sa inyong supplier. Nakasulat sa "
        "licence file na matatanggap ninyo ang mga computer na saklaw nito. Hindi kumokonekta "
        "sa internet ang ArchiveScan OCR para suriin ito.",
    "Open licence file…": "Buksan ang licence file…",
    "Open licence file": "Buksan ang licence file",
    "Licence files (*.lic);;All files (*)": "Mga licence file (*.lic);;Lahat ng file (*)",
    "An Administrator installs licence files.":
        "Administrator ang nag-i-install ng mga licence file.",
    "{n} (this computer is one of them)": "{n} (kasama ang computer na ito)",
    "{start} to {end}": "{start} hanggang {end}",
    "The licence is installed. This computer is licensed until {end}.":
        "Na-install na ang lisensya. Lisensyado ang computer na ito hanggang {end}.",
    "The licence is installed. It covers this computer from {start} to {end}.":
        "Na-install na ang lisensya. Saklaw nito ang computer na ito mula {start} hanggang {end}.",
    "A licence that starts on {date} is installed.":
        "May naka-install na lisensyang magsisimula sa {date}.",
    "Licence details and this computer's machine code":
        "Detalye ng lisensya at machine code ng computer na ito",
    "Reading {n} waiting record(s).": "Binabasa ang {n} naghihintay na rekord.",
    "Trial: {n} day(s) left": "Trial: {n} araw pa",
    "Trial ended: no new scans": "Tapos na ang trial: walang bagong scan",
    "Licence ends in {n} day(s)": "Matatapos ang lisensya sa loob ng {n} araw",
    "Licensed until {date}": "Lisensyado hanggang {date}",
    "Licence ended: {n} day(s) to renew": "Tapos na ang lisensya: {n} araw para mag-renew",
    "Licence ended: no new scans": "Tapos na ang lisensya: walang bagong scan",
    "This computer is on the 30-day trial. Everything works until {date} ({n} day(s) left). "
    "To keep importing and reading scans after that, install a licence.":
        "Naka-30 araw na trial ang computer na ito. Gumagana ang lahat hanggang {date} ({n} "
        "araw pa). Para patuloy na makapag-import at makabasa ng scan pagkatapos nito, "
        "mag-install ng lisensya.",
    "This computer is licensed until {date} ({n} day(s) left).":
        "Lisensyado ang computer na ito hanggang {date} ({n} araw pa).",
    "Renew before then, so new scans can still be read.":
        "Mag-renew bago noon, para mabasa pa rin ang mga bagong scan.",
    "The licence ended on {end}. Everything still works until {grace} while the renewal goes "
    "through ({n} day(s) left). Install the renewed licence before then.":
        "Natapos ang lisensya noong {end}. Gumagana pa rin ang lahat hanggang {grace} habang "
        "inaasikaso ang renewal ({n} araw pa). I-install ang na-renew na lisensya bago noon.",
    "The licence installed in this archive is for other computers.":
        "Para sa ibang computer ang lisensyang naka-install sa archive na ito.",
    "This computer's date looks wrong: it is earlier than a date ArchiveScan OCR has already "
    "seen. Set the correct date and time in Windows.":
        "Mukhang mali ang petsa ng computer na ito: mas maaga ito sa petsang nakita na ng "
        "ArchiveScan OCR. Itama ang petsa at oras sa Windows.",
    "The 30-day trial has ended, so new scans cannot be imported or read. Every record "
    "already here can still be opened, checked, approved and exported. To continue, install "
    "a licence (Help > Licence).":
        "Tapos na ang 30 araw na trial, kaya hindi na makapag-import o makabasa ng bagong "
        "scan. Mabubuksan, masusuri, maaaprubahan at mai-e-export pa rin ang bawat rekord na "
        "narito na. Para magpatuloy, mag-install ng lisensya (Tulong > Lisensya).",
    "The licence for this computer has ended, so new scans cannot be imported or read. Every "
    "record already here can still be opened, checked, approved and exported. Install the "
    "renewed licence (Help > Licence).":
        "Tapos na ang lisensya ng computer na ito, kaya hindi na makapag-import o makabasa ng "
        "bagong scan. Mabubuksan, masusuri, maaaprubahan at mai-e-export pa rin ang bawat "
        "rekord na narito na. I-install ang na-renew na lisensya (Tulong > Lisensya).",
    "This file is not an ArchiveScan licence, or it was changed after it was made. Use the "
    "licence file exactly as you received it.":
        "Hindi ito lisensya ng ArchiveScan, o binago ito pagkatapos gawin. Gamitin ang licence "
        "file nang eksakto kung paano ninyo ito natanggap.",
    "This licence file was changed after it was made, so it cannot be used. Use the licence "
    "file exactly as you received it.":
        "Binago ang licence file na ito pagkatapos gawin, kaya hindi ito magagamit. Gamitin "
        "ang licence file nang eksakto kung paano ninyo ito natanggap.",
    "This licence was not made for this version of ArchiveScan OCR. Ask your supplier for a "
    "new licence file, or install the latest version.":
        "Hindi ginawa ang lisensyang ito para sa bersyong ito ng ArchiveScan OCR. Humingi ng "
        "bagong licence file sa inyong supplier, o i-install ang pinakabagong bersyon.",
    "This licence was made for a newer version of ArchiveScan OCR. Install the latest "
    "version, then open the licence again.":
        "Ginawa ang lisensyang ito para sa mas bagong bersyon ng ArchiveScan OCR. I-install "
        "ang pinakabagong bersyon, saka buksan muli ang lisensya.",
    "This licence is for other computers. Send this computer's machine code, {machine}, to "
    "your supplier and ask for a licence that includes it.":
        "Para sa ibang computer ang lisensyang ito. Ipadala ang machine code ng computer na "
        "ito, {machine}, sa inyong supplier at humingi ng lisensyang kasama ito.",
    "The file {name} could not be opened. Check that it is a licence file and that the USB "
    "drive is still plugged in.":
        "Hindi mabuksan ang file na {name}. Tiyaking licence file ito at nakasaksak pa ang "
        "USB drive.",
    "New scans cannot be imported or read until a licence is installed (Help > Licence).":
        "Hindi makakapag-import o makababasa ng bagong scan hangga't walang naka-install na "
        "lisensya (Tulong > Lisensya).",
    # --- checking report (0.12.0)
    "Checking time": "Oras ng pagsusuri",
    "Approved in the last 30 days": "Inaprubahan sa nakaraang 30 araw",
    "All approved records": "Lahat ng inaprubahang rekord",
    "Copy figures": "Kopyahin ang mga bilang",
    "Put the figures on the clipboard, to paste into a spreadsheet or a letter":
        "Ilagay ang mga bilang sa clipboard, para i-paste sa spreadsheet o sulat",
    "Records:": "Mga rekord:",
    "Records": "Mga rekord",
    "Records approved": "Mga inaprubahang rekord",
    "Pages checked": "Mga pahinang nasuri",
    "Minutes per page": "Minuto bawat pahina",
    "Minutes per page, middle record": "Minuto bawat pahina, gitnang rekord",
    "Pages per hour of checking": "Pahina bawat oras ng pagsusuri",
    "Words changed by automatic correction, per 100 read":
        "Mga salitang binago ng awtomatikong pagwawasto, bawat 100 nabasa",
    "Words corrected by people, per 100 read":
        "Mga salitang itinama ng tao, bawat 100 nabasa",
    "Records still being checked": "Mga rekord na sinusuri pa",
    "Kind of document": "Uri ng dokumento",
    "Corrected by people, per 100 words": "Itinama ng tao, bawat 100 salita",
    "{hours} h {minutes} min": "{hours} oras {minutes} min",
    "{minutes} min": "{minutes} min",
    "(kind not given)": "(walang nakasaad na uri)",
    "Adding up the checking time…": "Binibilang ang oras ng pagsusuri…",
    "Checking time is counted in Review while someone uses the keyboard or mouse on a record "
    "they can change or approve; pauses over 2 minutes are left out. Times are added up per "
    "record, never per person. Only approved records are counted, and blank pages are left "
    "out. Corrected words compare the text as read with the approved text.":
        "Binibilang ang oras ng pagsusuri sa Suriin habang may gumagamit ng keyboard o mouse "
        "sa rekord na maaari niyang baguhin o aprubahan; hindi kasama ang mga hinto na higit "
        "sa 2 minuto. Pinagsasama ang oras bawat rekord, hindi kailanman bawat tao. Mga "
        "inaprubahang rekord lamang ang binibilang, at hindi kasama ang mga blangkong pahina. "
        "Inihahambing ng itinamang salita ang tekstong nabasa sa inaprubahang teksto.",
    # --- new look (0.13.0)
    "reference number": "reference number",
    "title": "pamagat",
    "document type": "uri ng dokumento",
    "office": "tanggapan",
    "document date": "petsa ng dokumento",
    "tags": "mga tag",
    "language": "wika",
    "no such username": "walang ganitong username",
    "the account is switched off": "nakapatay ang account",
    "the account is locked": "naka-lock ang account",
    "wrong password": "maling password",
    "default language": "karaniwang wika",
    "words to highlight": "mga salitang iha-highlight",
    "records read at the same time": "sabay-sabay na binabasang rekord",
    "energy saver": "pagtitipid sa kuryente",
    "automatic correction": "awtomatikong pagtatama",
    "language model": "language model",
    "processor cores": "mga processor core",
    "office word list": "listahan ng salita ng tanggapan",
    "names to black out": "mga pangalang tatakpan",
    "{n} file(s)": "{n} file",
    "{n} page(s)": "{n} pahina",
    "{n} page(s) of low resolution": "{n} pahinang mababa ang resolution",
    "{n} page(s) read again": "{n} pahinang binasa muli",
    "{n} blank page(s)": "{n} pahinang blangko",
    "version {n}": "bersyon {n}",
    "{n} word(s) still to check": "{n} salitang susuriin pa",
    "{n} page(s) moved": "{n} pahinang inilipat",
    "{n} page(s) turned": "{n} pahinang inikot",
    "{n} page(s) split": "{n} pahinang hinati",
    "{n} page(s) joined": "{n} pahinang pinagdugtong",
    "{n} page(s) taken out": "{n} pahinang inalis",
    "{n} page(s) put back": "{n} pahinang ibinalik",
    "{n} mark(s) added": "{n} markang idinagdag",
    "{n} mark(s) taken off": "{n} markang inalis",
    "{n} mark(s) in all": "{n} marka lahat",
    "for {n} computer(s)": "para sa {n} computer",
    "redacted copy": "kopyang may takip",
    "draft": "burador",
    "{n} word(s) changed": "{n} salitang binago",
    "until {time}": "hanggang {time}",
    "switched on": "binuksan",
    "switched off": "pinatay",
    "unlocked": "in-unlock",
    "scan clean-up": "paglilinis ng scan",
    "from the scanner folder": "mula sa folder ng scanner",
    "Choose an entry about a record to see everything that was done with it.":
        "Pumili ng entry tungkol sa isang rekord para makita ang lahat ng ginawa rito.",
    "What happened to this record": "Ano ang nangyari sa rekord na ito",
    "No approved records with checking time yet. Check and approve a few records, then look here "
    "again.":
        "Wala pang inaprubahang rekord na may oras ng pagsusuri. Suriin at aprubahan ang ilang "
        "rekord, saka tumingin muli rito.",
    "{n} DPI": "{n} DPI",
    "DPI unknown": "Hindi alam ang DPI",
    "No picture of this file.": "Walang larawan ang file na ito.",
    "The {n}-day trial starts today. Everything works during the trial and no licence is needed "
    "yet.":
        "Nagsisimula ngayon ang {n} araw na trial. Gumagana ang lahat habang nasa trial at hindi "
        "pa kailangan ng lisensya.",
    "Nothing here yet.": "Wala pang laman.",
    "Drag scans here, or add files.": "I-drag dito ang mga scan, o magdagdag ng file.",
    "trial day left": "araw na lang ng trial",
    "trial days left": "araw pa ng trial",
    "trial ended": "tapos na ang trial",
    "day to renew": "araw para mag-renew",
    "days to renew": "araw para mag-renew",
    "licence ended": "tapos na ang lisensya",
    "Always works, with or without a licence": "Laging gumagana, may lisensya man o wala",
    "Opening, checking, approving, searching and exporting the records already here.":
        "Pagbubukas, pagsusuri, pag-apruba, paghahanap at pag-export ng mga rekord na narito na.",
    "Needs the trial or a licence": "Kailangan ng trial o lisensya",
    "Importing new scans and reading them.": "Pag-import ng bagong scan at pagbasa nito.",
    "Works without the internet": "Gumagana nang walang internet",
    "Cancel": "Kanselahin",
    "Move the pointer over a record to look closer. Double-click it to check its text.":
        "Itapat ang pointer sa isang rekord para makita nang malapitan. I-double-click para "
        "suriin ang teksto.",
    "Slides": "Mga slide",
    "List": "Listahan",
    "Show": "Ipakita",
    "No records have this status.": "Walang rekord na may ganitong status.",
    "No records yet. Import scans to start.":
        "Wala pang rekord. Mag-import ng scan para magsimula.",
    "{n} older record(s) are not listed here. Choose a status, or use Search.":
        "{n} mas lumang rekord ang wala sa listahang ito. Pumili ng status, o gamitin ang "
        "Maghanap.",
    "Ctrl and the mouse wheel make the page larger or smaller.":
        "Pinalalaki o pinaliliit ng Ctrl at gulong ng mouse ang pahina.",
    "Under this box. Check that it covers the whole name or number, and nothing else.":
        "Nasa ilalim ng kahong ito. Tiyaking natatakpan ang buong pangalan o numero, at wala nang "
        "iba.",
    "Close": "Isara",
    "{n} place(s) blacked out": "{n} lugar na tinakpan",
    "Choose a mark to look under it.": "Pumili ng marka para makita ang nasa ilalim nito.",
    "No record is open.": "Walang nakabukas na rekord.",
    "Loupe": "Lente",
    "Show the scan enlarged under the pointer and on the word being checked":
        "Ipakita nang malaki ang scan sa tapat ng pointer at sa salitang sinusuri",
    "Page": "Pahina",
    "No words to check on this page.": "Walang salitang susuriin sa pahinang ito.",
    "import scans": "mag-import ng scan",
    "check and correct the text": "suriin at itama ang teksto",
    "submit records for approval": "magsumite ng rekord para sa pag-apruba",
    "approve or return records": "mag-apruba o magbalik ng rekord",
    "reopen approved records": "buksan muli ang inaprubahang rekord",
    "export": "mag-export",
    "remove records": "mag-alis ng rekord",
    "manage users": "mamahala ng mga user",
    "change settings": "magbago ng mga setting",
    "see the audit log": "makita ang audit log",
    "Found in the title or details": "Nakita sa pamagat o mga detalye",
    "Previous place in this record": "Naunang lugar sa rekord na ito",
    "Next place in this record": "Susunod na lugar sa rekord na ito",
    "Place {n} of {total}, page {page}": "Lugar {n} sa {total}, pahina {page}",
    "Reading text": "Pagbasa ng teksto",
    "Scan clean-up": "Paglilinis ng scan",
    "Office word list": "Listahan ng mga salita",
    "Redacted copies": "Mga kopyang may takip",
    "For every computer that uses this archive.":
        "Para sa lahat ng computer na gumagamit ng archive na ito.",
    "Before the text is read. For every computer that uses this archive.":
        "Bago basahin ang teksto. Para sa lahat ng computer na gumagamit ng archive na ito.",
    "As scanned": "Ayon sa scan",
    "As it is read": "Ayon sa pagbasa",
    "A sample page, to show straightening, specks, faded text and black and white.":
        "Halimbawang pahina, para ipakita ang pagtutuwid, mga tuldok, kupas na teksto at black "
        "and white.",
    "Ready": "Handa",
    "Look here": "Tingnan ito",
    "What each role can do": "Ano ang magagawa ng bawat tungkulin",
    "{n} redaction mark(s) dropped": "{n} marka ng pagtatakip ang inalis",
    "{n} mark(s) checked again": "{n} marka ang sinuring muli",
    "on": "naka-on",
    "off": "naka-off",
    "Someone else saved a newer text of this record while it was open here. The newer text is "
    "shown now. Check it, then try again.":
        "May ibang nag-save ng mas bagong teksto ng rekord na ito habang nakabukas ito dito. "
        "Ang mas bagong teksto na ang ipinapakita. Suriin ito, pagkatapos ay subukang muli.",
    "Marks not saved": "Hindi pa naka-save ang mga marka",
    "Save the marks on this record first?": "I-save muna ang mga marka sa rekord na ito?",
    "In the text. Its place on the scan is not known.":
        "Nasa teksto. Hindi alam kung saan ito sa scan.",
    "Scans ({kinds})": "Mga scan ({kinds})",
    "Screens": "Mga screen",
    "Looking at the files. Please wait.": "Tinitingnan ang mga file. Pakihintay.",
    "Copying the scans into the archive and checking each copy. Please wait.":
        "Kinokopya ang mga scan sa archive at sinusuri ang bawat kopya. Pakihintay.",
    "Checking the database. Please wait.": "Sinusuri ang database. Pakihintay.",
    "Records found": "Mga nahanap na rekord",
    "Places blacked out": "Mga lugar na tinakpan",
    "Words to check on this page": "Mga salitang susuriin sa pahinang ito",
    "Your changes to {ref} could not be saved when the screen was locked. Sign out and lose them?":
        "Hindi na-save ang mga pagbabago ninyo sa {ref} nang i-lock ang screen. Mag-sign out at "
        "mawala ang mga ito?",
    "Your changes to {ref} could not be saved when the screen was locked. They are still here: "
    "save them now.":
        "Hindi na-save ang mga pagbabago ninyo sa {ref} nang i-lock ang screen. Narito pa ang mga "
        "ito: i-save na ngayon.",
    "Pages cannot be turned, split, joined or put back now, because they would have to be read "
    "again, and that needs the trial or a licence (Help > Licence). Moving and taking out pages "
    "still works.":
        "Hindi puwedeng iikot, hatiin, pagsamahin o ibalik ang mga pahina ngayon, dahil kailangan "
        "itong basahing muli, at kailangan nito ng trial o lisensya (Tulong > Lisensya). Puwede "
        "pa ring maglipat at mag-alis ng pahina.",
}
