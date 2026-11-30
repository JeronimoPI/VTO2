# VTO — build voor Intel én Apple Silicon

De GitHub-build maakt nu per ongeluk alleen een Apple Silicon-versie, die niet opent op een
Intel-Mac ("niet ondersteund"). Dit plan past de automatische build aan zodat er twee
losse versies ontstaan — één voor Intel en één voor Apple Silicon — zodat elke Mac werkt.

## Voor wie
- De gebruiker (Intel-Mac, macOS Sequoia 15.7.9) en toekomstige gebruikers met een
  Apple Silicon-Mac (M1/M2/M3/M4).

## Wat er verandert en wat je krijgt
- De GitHub-workflow bouwt voortaan **twee** apps naast elkaar:
  - een **Intel-versie** (werkt op jouw Mac en alle oudere Intel-Macs),
  - een **Apple Silicon-versie** (werkt op M1/M2/M3/M4-Macs).
- Na een geslaagde build vind je bij **Artifacts** twee duidelijk benoemde downloads, bijv.
  `VTO-macOS-Intel` en `VTO-macOS-AppleSilicon`, elk met een `.dmg` erin.
- De gebruikerservaring in de app zelf verandert niet; alleen welke versie je downloadt.

## Hoe je het gebruikt
1. Zet de aangepaste code op GitHub (**Save to GitHub**).
2. GitHub → tab **Actions** → de workflow **"Build VTO (macOS)"** draait (automatisch bij
   een push, of met **Run workflow**).
3. Wacht tot de run groen is → open de run → bij **Artifacts** staan nu twee downloads.
4. Jij (Intel) downloadt **`VTO-macOS-Intel`**, pakt uit, opent `VTO.dmg` en sleept VTO naar
   Programma's. Een collega met een nieuwere Mac neemt de Apple Silicon-versie.

## Eerste keer openen (belangrijk op jouw Mac)
De app is **niet ondertekend** (prima voor eigen gebruik). Als macOS klaagt:
- **Rechtsklik op VTO.app → Open** → in het venster nogmaals **Open**, of
- in Terminal: `xattr -dr com.apple.quarantine "/Applications/VTO.app"`.
- Verschijnt er een melding onder **Systeeminstellingen → Privacy & beveiliging**, kies daar
  **"Toch openen"**.
Dit is iets anders dan de eerdere "niet ondersteund"-fout: die kwam door de verkeerde
processor-versie en wordt met dit plan opgelost. De meldingen hierboven gaan enkel over het
niet-ondertekend zijn.

## Implementatiefasen

### Fase 1 — nu: build voor beide processors
- De build-workflow maakt zowel een Intel- als een Apple Silicon-app en levert ze als twee
  aparte, duidelijk benoemde downloads op GitHub.
- Korte instructies toegevoegd zodat je weet welke versie je nodig hebt.

### Fase 2 — later: Windows
- Dezelfde app verpakken als Windows-installer (zoals eerder voorzien).

### Fase 3 — later: uitbreidingen
- Sessies/atleten, clips doorbladeren, exporteren/delen, meerdere camera's.

## Aannames
- "Niet ondersteund" komt door een arm64-only build op een Intel-Mac; dit wordt opgelost
  door op aparte Intel- en Apple Silicon-servers te bouwen (geen gecombineerde/universele
  app, maar twee losse versies — betrouwbaarder met deze videobibliotheken).
- Elke versie draait **native** (geen Rosetta nodig).
- De apps blijven **niet-ondertekend**; code signing/notarisatie is alleen nodig voor brede
  verspreiding en valt buiten dit plan.
- Draaien vanuit de broncode (`python main.py`) werkte al op Intel; dit plan raakt alleen de
  kant-en-klare `.dmg`-build.
- De hardware-paden (capture/RTSP/NDI/Stream Deck/ZowieCam) blijven te verifiëren op de Mac
  zelf; dit plan verandert daar niets aan.
