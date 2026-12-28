# Changelog

## 1.4.1 — 2026-12-28 — Web Recorder: file deschise târziu
- Corectat: o filă deschisă chiar înainte de STOP putea lipsi din sesiune; acum e atașată și salvată în snapshot-ul final.
- Corectat: o filă nouă încă goală (`about:blank`) nu mai pierde snapshot-ul programat; se verifică din nou după o secundă.
- Teste: 29 OK, de două ori la rând; testul cap-coadă 5/5.

## 1.4.0 — 2026-12-28 — Web Recorder: browser real, mai multe file
- Motor nou „Browser real”: Chrome/Edge pornit de NexusX (profil propriu, sesiune păstrată, port de depanare doar local),
  pentru pagini care nu se deschid în browserul de automatizare.
- Lista filelor deschise: alegi ce file se înregistrează; mai multe linkuri deodată, fiecare în fila lui;
  filele noi deschise de click-uri sau popup-uri sunt documentate automat.
- Snapshot pentru fiecare pagină vizitată (nu doar ultima): text lizibil `page.md` (titluri, tabele, cod, linkuri,
  conținutul din iframe-uri), HTML, linkuri, screenshot, status HTTP; `ALL_PAGES_TEXT.md` le adună pe toate.
- Rețea: o intrare pe request cu metoda HTTP reală și statusul; corpul răspunsurilor API (JSON/text) salvat cu
  cheile secrete mascate.
- Corectat: codurile OAuth (`code`, `state`, tokenuri) apăreau în clar în network log, evenimente și raport;
  acum sunt mascate peste tot (și în motorul Selenium).
- Corectat: raportul Selenium arăta URL-ul de start, deși artefactele erau de pe ultima pagină; acum arată URL-ul final
  și avertizează când pagina a răspuns cu 4xx/5xx (ex. 403 după redirecționarea de login).
- Corectat: lipirea în câmpurile de text putea pune o valoare veche din clipboard; acum se citește clipboard-ul Windows,
  iar `https://` gol se înlocuiește în loc să se dubleze.
- Corectat: iconița NexusX lipsea din taskbar cu Python 3.14 (Tk 9 nu mai setează iconița ferestrei); acum se
  setează direct prin Windows (WM_SETICON).
- Corectat: mai multe operații în fundal (Link Map, Split, Link Checker, rezumat folder, e-mail) citeau setări din
  interfață din alt fir; putea da „main thread is not in main loop” sau blocaje. Valorile se citesc acum înainte de start.
- Teste: `tests/test_web.py` (mascare, lista de file, înregistrare reală cap-coadă cu Chromium și server local);
  testul UI așteaptă rezultatul Link Map în loc de 2 s fixe.
  Rezultat: 29 teste, toate OK (`python -m unittest discover -s tests`, Windows, Python 3.14 / Tk 9.0.4).

## 1.3.1 — 2026-12-26 — Link Checker
- O singură cerere pentru fiecare pagină, oricâte ancore (`#secțiune`) trimit la ea; duplicatele nu mai ocupă firele de lucru.
- Corectat: verificarea se bloca dacă același link invalid (fără `https://`) apărea de două ori.
- Corectat: o adresă terminată în `#` nu mai e raportată ca redirecționare.

## 1.3.0 — 2026-12-26 — aspect
- Temă plată: fără chenare albe, taburi, tabele și bare de derulare în culorile temei.
- Corectat: listele derulante aveau text alb pe fond deschis în temele întunecate.
- Link Checker: totalurile sunt butoane colorate care filtrează tabelul.
- Barele de butoane trec pe rândul următor în loc să fie tăiate (ex. „Sterge”, „Editeaza”, „Email Link Map”).

## 1.2.0 — 2026-12-26 — Link Map cu dovezi și limite
Idei inspirate din [REA](https://github.com/morluto/rea) (MIT); nu s-a preluat cod.
- Fiecare legătură între proiecte are siguranță (sigur / probabil / de verificat) și dovada (fișier:linie).
  În aplicație: dublu-click pe legătură.
- Secțiune „Limitele analizei”: fișiere prea mari sau binare, importuri calculate la rulare, linii minificate.
- Aplicații Electron: canale IPC (cine trimite, cine primește, canale fără pereche) și punțile din preload.
- JavaScript/TypeScript: importurile pe mai multe linii, `export … from` și importurile relative care ies din proiect.
- Raportul HTML are aspect nou (carduri cu totaluri, temă deschisă/închisă).

## 1.1.2 — 2026-12-26 — performanță
- Link Map de ~2,7× mai rapid (25 MB de cod: 3,3 s → 1,2 s), cu aceleași legături găsite.
- Scanarea cu MD5 și numărare de linii de ~3,6× mai rapidă (1,57 s → 0,44 s): fiecare fișier este deschis o singură dată.
- Link Checker: interfața nu se mai blochează la liste mari (totalurile se recalculează de cel mult 4 ori pe secundă).

## 1.1.1 — 2026-12-26 — performanță
- Redactarea secretelor este de ~14× mai rapidă (25 MB de cod: 15,3 s → 1,1 s), cu rezultat identic.
- OneNote: un text nu mai este pierdut când lângă el există octeți UTF-8 invalizi.

## Nelansat — Link Checker: autentificare SSO / MFA
- Browserul vizibil așteaptă acum până la 180 s confirmarea MFA de pe alt dispozitiv; înainte renunța după ~20 s.
  Logarea rămâne ca în ULaE v2.0 (profil persistent + 🔑 SSO LOGIN o dată).
- Pornire fără fereastră cmd: `NexusX.vbs` (acceptă `--minimized`).
- Butonul X trimite aplicația în tray în mod implicit (și pentru configurațiile existente); ieșire din meniul tray.

## 1.1.0 — 2026-10-18 — funcțiile UCeX v7.0
- Tab nou ✂ Split & Merge (din UCeX v7): split egal/fix KB-MB-GB, antete pentru text, merge cu ordine manuală.
  Corectat: split text pe granițe de linie, merge care chiar elimină antetele (bug v7), manifest + verificare SHA-256, părți lipsă.
- Tab nou 📓 OneNote (din UCeX v7): .onepkg/.one → text, imagini, atașamente, raport. Nou: cititor CAB intern, text UTF-16,
  imagini decupate din secțiuni, Markdown combinat, trimitere în Code Export.

## 1.0.0 — 2026-10-18 — NexusX (UCeX v6.7 + ULaE v2.0)
- Unificare UCeX v6.7 (Code Export, Export Manager, Web Recorder) și ULaE v2.0 (Link Checker, SSO, Surse) într-o singură aplicație.
- Nou: Link Map (legături între tool-uri, resurse comune, graf Mermaid), extragerea linkurilor dintr-o pagină, redactare secrete,
  email cu un click pentru orice rezultat (Outlook / SMTP / .eml), icon propriu în taskbar + system tray cu acțiuni rapide.
- Link Checker: parser DOCX complet (antete/subsoluri/note/comentarii, câmpuri HYPERLINK, cross-references REF/PAGEREF,
  TOC, secțiuni), XLSX/PPTX/HTML/MD, verificare HTTP paralelă cu cache și retry, detecție login SSO, ancore, căi locale/UNC.
- Code Export: motor de export unificat, Parte N/M exact, TOC/statistici reale, binare sărite, split JSON corect, ZIP cu toate părțile.
- Migrare automată: perechi Export Manager, catalog surse ULaE, profil Playwright SSO.
- Teste automate (motor + GUI headless).
