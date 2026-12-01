# VTO — 3 aparte build-workflows (macOS Intel / macOS Apple Silicon / Windows)

De huidige gecombineerde macOS-build wordt opgesplitst in drie losstaande GitHub-workflows,
elk met een eigen downloadbaar installatiebestand. Er komt een Windows-workflow bij die een
echt installatieprogramma (Setup.exe) maakt.

## Voor wie
- De gebruiker en collega's die VTO installeren op een Intel-Mac, een Apple Silicon-Mac
  (M1/M2/M3/M4) of een Windows-pc, elk met het juiste, kant-en-klare installatiebestand.

## Core features and experience
- **Drie afzonderlijke workflows**, elk apart te starten en te volgen in de GitHub-tab
  **Actions**:
  1. **VTO — macOS (Intel)** → draait op een Intel-bouwserver → download **`VTO-macOS-Intel`**
     met `VTO-Intel.dmg`.
  2. **VTO — macOS (Apple Silicon)** → draait op een Apple Silicon-bouwserver → download
     **`VTO-macOS-AppleSilicon`** met `VTO-AppleSilicon.dmg`.
  3. **VTO — Windows** → draait op een Windows-bouwserver → download **`VTO-Windows-Setup`**
     met **`VTO-Setup.exe`** (een echt installatieprogramma).
- **Onafhankelijk**: faalt of herbouwt één platform, dan blijven de andere twee ongemoeid.
  Elke workflow start automatisch bij een push én is los te starten met **Run workflow**.
- **macOS blijft ondertekend + genotariseerd** (zoals eerder afgesproken): beide Mac-workflows
  ondertekenen met je Developer ID, notariseren en "stapelen" de app en de `.dmg`, met de
  juiste Info.plist-/Bonjour-/netwerkinstellingen voor de 'Lokaal netwerk'-toestemming en NDI.
- **Windows-installatieprogramma**: de Windows-workflow bouwt `VTO.exe` en verpakt die in een
  **Setup.exe** die VTO in Program Files installeert en een snelkoppeling in het Startmenu
  plaatst. De app is **niet ondertekend**: bij de eerste start toont Windows SmartScreen een
  "onbekende uitgever"-melding die je wegklikt via **Meer informatie → Toch uitvoeren**.

## User flow
1. **Save to GitHub** → in de tab **Actions** zie je nu drie workflows.
2. Elke workflow bouwt zijn eigen installatiebestand; wacht tot de gewenste groen is.
3. Open de run → bij **Artifacts** staat het bijbehorende bestand:
   - Intel-Mac → `VTO-macOS-Intel` (`.dmg`)
   - Apple Silicon-Mac → `VTO-macOS-AppleSilicon` (`.dmg`)
   - Windows-pc → `VTO-Windows-Setup` (`VTO-Setup.exe`)
4. **macOS**: open de `.dmg`, sleep VTO naar Programma's; bij eerste NDI-gebruik "Sta toe" voor
   lokaal netwerk. **Windows**: dubbelklik `VTO-Setup.exe`, doorloop de installatie, start VTO.

## UI/UX feel
- De app zelf verandert niet. Dit gaat over hoe de installatiebestanden worden gemaakt en
  aangeboden. Op Windows is er voortaan een vertrouwde installatiewizard in plaats van losse
  bestanden.

## Implementatiefasen

### Fase 1 — nu: drie workflows + installatiebestanden
- De gecombineerde macOS-workflow vervangen door twee losse Mac-workflows (Intel en Apple
  Silicon, elk met ondertekening + notarisatie zoals afgesproken) en een nieuwe Windows-workflow
  die een Setup.exe-installatieprogramma maakt. De bestaande logica-tests blijven in elke
  workflow als controle vooraf.

### Fase 2 — later: Windows-ondertekening
- De Windows-app ondertekenen met een code-signing certificaat zodra je dat hebt, zodat de
  SmartScreen-waarschuwing verdwijnt.

### Fase 3 — later: uitbreidingen
- Sessies/atleten, clips doorbladeren, exporteren/delen, meerdere camera's.

## Assumptions
- "MacOs AMD" = de Apple Silicon-versie (arm64). Macs hebben geen AMD-processor; er komen dus
  drie bestanden: Intel-Mac, Apple Silicon-Mac en Windows.
- De drie workflows worden drie aparte bestanden onder de GitHub-workflowmap; de huidige
  gecombineerde macOS-workflow wordt daardoor vervangen.
- De macOS-ondertekening + notarisatie uit het vorige akkoord blijft van kracht en wordt in
  beide Mac-workflows toegepast; de bijbehorende Apple Developer-secrets stel jij in GitHub in.
  Zolang die er niet zijn, leveren de Mac-workflows — zoals nu — een niet-ondertekende app.
- Het Windows-installatieprogramma wordt gemaakt met een standaard installer-bouwer op de
  Windows-bouwserver; de app is voorlopig **niet ondertekend** (SmartScreen-melding bij eerste
  start, weg te klikken).
- NDI op Windows vereist de NDI-runtime (meegeleverd bij de app of via NDI Tools op de pc),
  net als op macOS; de gebruiker moet de NDI-licentievoorwaarden naleven.
- De drie workflows draaien op push en zijn los handmatig te starten (**Run workflow**); elk
  faalt of slaagt onafhankelijk van de andere.
- Aan de app-functionaliteit zelf verandert niets; alleen de build/verpakking en de verdeling
  over drie workflows worden aangepast.
