# VTO — Netwerkinstellingen, juiste 20 cm-ijking en zoom

VTO krijgt een apart instellingenmenu voor netwerk en videobron, een gecorrigeerde
afstandsmeting op basis van de afstootplank, en zoom op het beeld die de nullijn en
referentielijnen laat meebewegen — live én in de opname.

## Voor wie
- De gebruiker en collega's (atletiektrainers/-officials) die bij de afsprongbak op een Mac
  (Intel of Apple Silicon) de afzet beoordelen met een camera-, RTSP- of NDI-beeld.

## Core features and experience

### 1. Netwerk- en bron-instellingenmenu
- Een apart **instellingenvenster "Netwerk & bron"** brengt twee dingen samen:
  - **Netwerkkaart kiezen.** Een lijst van de netwerkkaarten/-adapters van de Mac (bekabeld,
    wifi, enz.), met een standaardkeuze **"Automatisch (alle netwerken)"**. De gekozen kaart
    wordt gebruikt om NDI-bronnen op te zoeken, zodat je op het juiste netwerk zoekt wanneer de
    Mac meerdere verbindingen heeft.
  - **Bron (feed) kiezen.** De keuze tussen capture-apparaat, RTSP-stream en NDI, inclusief de
    NDI-bronnenlijst met een **Vernieuwen**-knop. RTSP-adres en het ZowieCam-adres blijven hier
    handmatig invoerbaar.
- Op het hoofdscherm blijft een **compacte balk** met de actieve bron en de **Start/Stop**-knop,
  plus een knop **Instellingen** die dit venster opent.
- Belangrijk over het 'Lokaal netwerk'-venster van macOS: bij een **niet-ondertekende** app
  verschijnt dat systeemvenster niet betrouwbaar. Daarom is de netwerkkaartkeuze de werkende
  manier om de juiste verbinding te kiezen. Vindt de NDI-scan niets, dan toont VTO een duidelijke
  melding met de route naar **Systeeminstellingen → Privacy en beveiliging → Lokaal netwerk**.

### 2. Juiste afstandsmeting via de afstootplank
- De vier referentiepunten krijgen de juiste betekenis:
  - **Punt 1 en 2** = de buitenste punten van de **nullijn** (de afstootplank, 1 m 20 breed).
    Deze bepalen de nullijn zelf en de richting ervan.
  - **Punt 3 en 4** = de buitenste punten van de **afstootbalk**, die **20 cm vóór de nullijn**
    ligt. De loodrechte afstand tussen de nullijn en deze balklijn staat dus voor **20 cm** en
    vormt de ijkmaat.
- De meting wordt daarop gebaseerd: klik je op de balklijn, dan leest VTO **20 cm**; klik je op
  de nullijn, dan **0 cm**. Een punt verder dan de nullijn (in het zand) telt als overschrijding.
  Dit vervangt de huidige, foute uitkomst (bijv. 7 cm waar 20 cm hoort te staan).
- Reset/opnieuw zetten, bewaren en terughalen van de punten blijft werken zoals nu, zowel live
  als in de opname.

### 3. Zoom op het beeld (live én opname)
- **Ctrl + scrollwiel** zoomt in en uit, op de plek van de muis.
- **Ctrl + kader slepen** zoomt in op het gesleepte gebied.
- Beide werken **identiek** in de live-weergave en in de opname-/reviewweergave.
- De **nullijn en de referentielijnen zoomen mee** met het beeld en blijven op hun plek liggen.
- Als je bent ingezoomd, kun je **slepen om te verschuiven**; **dubbelklik** zet het beeld terug
  op volledig passend. Zoomen is puur een kijkfunctie: het verandert de opgeslagen opname en de
  bewaarde referentiepunten niet.

### 4. Frame-voor-frame met het scrollwiel
- In de opname/review betekent **scrollwiel zonder toetsen**: één frame vooruit of achteruit per
  klik van het wiel — naast de bestaande knoppen en toetsen. (Met Ctrl erbij blijft het zoomen.)

## User flow
1. Open **Instellingen → Netwerk & bron**: kies de netwerkkaart en de bron. Bij NDI druk je op
   **Vernieuwen** om camera's op het gekozen netwerk te zoeken en kies je er een. Sluit het venster.
2. Druk op **Start**; het live beeld verschijnt.
3. Zet de referentie: punt 1 en 2 op de uiteinden van de afstootplank (nullijn), punt 3 en 4 op
   de uiteinden van de afstootbalk. De meting is nu geijkt op 20 cm.
4. Zoom met **Ctrl + scrollwiel** of **Ctrl + kader slepen** om de afzet goed te bekijken; sleep
   om te verschuiven, dubbelklik om terug te zetten.
5. Neem op met **REC**; in de review blader je met het **scrollwiel** frame voor frame, met de
   slow-motion en met de knoppen, en kun je op dezelfde manier inzoomen.

## UI/UX feel
- De donkere studio-stijl blijft. De drukke bronbalk bovenin wordt rustiger: alleen de actieve
  bron, Start/Stop en een Instellingen-knop; de details verhuizen naar het nieuwe venster.
- Het instellingenvenster is overzichtelijk met twee duidelijke secties (Netwerk, Bron) en
  statusteksten zoals "Zoeken naar NDI-bronnen…" en "Geen NDI-bronnen gevonden".
- Bij het zoomen verschijnt subtiel het zoomniveau; de lijnen blijven scherp op hun plek liggen.

## Implementatiefasen

### Fase 1 — nu: de vier punten hierboven
- Netwerk- en bron-instellingenmenu met netwerkkaartkeuze + bronkeuze; gecorrigeerde 20 cm-ijking
  en meting op basis van afstootplank en afstootbalk; zoom met Ctrl+scrollwiel en Ctrl+kader in
  live en opname, met meebewegende nullijn/referentielijnen, slepen en dubbelklik-reset;
  scrollwiel = frame voor frame in de review. Werkt gelijk op de Intel- en Apple Silicon-build.

### Fase 2 — later: ontdekking en Windows
- Ook de ZowieCam/overige apparaten automatisch opsporen, en de netwerkkaartkeuze afstemmen op
  hoe Windows netwerktoegang afhandelt.

### Fase 3 — later: uitbreidingen
- Sessies/atleten, clips doorbladeren, exporteren/delen, meerdere camera's.

## Assumptions
- **Netwerkkaartkeuze** stuurt vooral de NDI-ontdekking (zoeken op de gekozen adapter);
  standaard staat hij op "Automatisch (alle netwerken)". RTSP en ZowieCam werken via het adres
  dat je invoert, ongeacht de gekozen kaart.
- Het automatische macOS-venster 'Lokaal netwerk' verschijnt bij een **niet-ondertekende** app
  niet betrouwbaar; de handmatige netwerkkaart- en bronkeuze is daarom de hoofdweg, met een
  duidelijke verwijzing naar de systeeminstelling als er niets gevonden wordt. De app blijft
  onondertekend tenzij de Apple Developer-secrets in GitHub staan (zoals eerder afgesproken).
- De **bronkeuze verhuist** van de bovenbalk naar het nieuwe instellingenvenster; op het
  hoofdscherm blijven alleen de actieve bron, Start/Stop en een Instellingen-knop staan.
- **Meting:** 0 cm op de nullijn, 20 cm op de afstootbalklijn, loodrecht op de nullijn gemeten;
  punten 1–2 geven de 1 m 20 brede plank/nullijn en de richting, de 20 cm-gap tussen beide lijnen
  is de ijkmaat. Verder dan de nullijn (zandzijde) telt als overschrijding.
- **Zoom** gaat tot een redelijk maximum (ongeveer 8×), werkt op de muispositie, en is puur een
  kijkfunctie: de opgeslagen clip en de bewaarde referentiepunten veranderen niet. Dubbelklik
  zet terug naar volledig passend; slepen verschuift bij inzoomen.
- In de review blijft **scrollwiel = frame voor frame**; **Ctrl + scrollwiel = zoomen**. De
  bestaande knoppen, sneltoetsen, slow-motion en het Stream Deck-jogwiel blijven werken.
- Buiten deze punten verandert er niets aan de app.
