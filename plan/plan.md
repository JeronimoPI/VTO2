# VTO — Apple Silicon-build repareren (verouderde GitHub-runner)

De automatische GitHub-build faalde op de Apple Silicon-versie omdat die een macOS-server
gebruikte die GitHub op 2 november 2026 heeft uitgezet. Dit plan laat die versie op de
nieuwe, actieve server bouwen, zodat er weer twee werkende downloads ontstaan.

## Voor wie
- De gebruiker (Intel-Mac) en toekomstige gebruikers met een Apple Silicon-Mac (M1/M2/M3/M4).

## Wat het probleem is
- In de build-run faalt **"build-macos (macos-14, AppleSilicon)"** met de melding
  *"The configuration 'macos-14-arm64-us-default' is not supported"*.
- Reden: GitHub heeft de `macos-14`-server uitgefaseerd; elke taak die hem opvraagt wordt
  meteen geannuleerd. Dit staat los van jouw account of Mac.
- De **Intel-versie (macos-13)** bouwt wél correct; daar verandert niets aan.

## Wat er verandert en wat je krijgt
- De Apple Silicon-taak gaat voortaan op de **nieuwe `macos-15`-server** (Apple Silicon)
  draaien in plaats van de uitgezette `macos-14`.
- Na een geslaagde run staan er bij **Artifacts** opnieuw twee duidelijk benoemde downloads:
  - **`VTO-macOS-Intel`** (voor jouw Intel-Mac en alle oudere Intel-Macs),
  - **`VTO-macOS-AppleSilicon`** (voor M1/M2/M3/M4-Macs).
- Aan de app zelf en aan de Intel-versie verandert niets; alleen de mislukte Apple
  Silicon-taak wordt hersteld.

## Hoe je het gebruikt
1. Zet de aangepaste code op GitHub (**Save to GitHub**).
2. GitHub → tab **Actions** → de workflow **"Build VTO (macOS)"** draait (automatisch bij een
   push, of met **Run workflow**).
3. Wacht tot de run groen is → open de run → bij **Artifacts** staan twee downloads.
4. Jij (Intel) neemt **`VTO-macOS-Intel`**, pakt uit, opent de `.dmg` en sleept VTO naar
   Programma's. Een collega met een nieuwere Mac neemt de Apple Silicon-versie.

## Eerste keer openen (onveranderd)
De apps zijn **niet ondertekend** (prima voor eigen gebruik). Als macOS klaagt:
- **Rechtsklik op VTO.app → Open** → nogmaals **Open**, of
- Terminal: `xattr -dr com.apple.quarantine "/Applications/VTO.app"`, of
- **Systeeminstellingen → Privacy & beveiliging → "Toch openen"**.

## Implementatiefasen

### Fase 1 — nu: Apple Silicon-build herstellen
- De Apple Silicon-taak naar de actieve `macos-15`-server verplaatsen; de Intel-taak blijft
  op de werkende server staan. Resultaat: twee geslaagde, apart benoemde downloads.

### Fase 2 — later: Windows
- Dezelfde app verpakken als Windows-installer (zoals eerder voorzien).

### Fase 3 — later: uitbreidingen
- Sessies/atleten, clips doorbladeren, exporteren/delen, meerdere camera's.

## Aannames
- De fout komt volledig door de uitgefaseerde `macos-14`-server, niet door account-rechten
  of de code; het verplaatsen naar `macos-15` lost de Apple Silicon-build op.
- De Intel-versie blijft op de huidige, werkende Intel-server gebouwd worden (ongewijzigd).
- Er worden twee losse versies gemaakt (Intel en Apple Silicon), geen gecombineerde
  universele app — dit is betrouwbaarder met deze videobibliotheken en zoals eerder afgesproken.
- Beide versies draaien **native** (geen Rosetta nodig); de apps blijven **niet-ondertekend**.
- De hardware-paden (capture/RTSP/NDI/Stream Deck/ZowieCam) blijven te verifiëren op de Mac
  zelf; dit plan verandert daar niets aan.
