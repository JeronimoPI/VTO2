# VTO 0.3.4 en 0.3.5: tussenbeelden, instelbare clipduur, REC-teken en betrouwbaardere opnames

VTO krijgt tussenbeelden voor beeld-per-beeldanalyse op 2×, 4× of 8× de opgenomen beeldsnelheid.
Daarnaast komen een instelbare clipduur, een duidelijk REC-teken, een waarschuwing bij gemiste beelden en een Mac die VTO op de achtergrond niet meer afremt.

## Voor wie
- Juryleden en trainers die met VTO de afzet van verspringers en hink-stap-springers bekijken en meten. Vooral bij camera's die maar 50 of 60 beelden per seconde opnemen.

## Kernfuncties en ervaring

### A. Release 0.3.4 (al gebouwd, nog niet gepubliceerd)
- Bevat de oplossingen voor NDI en RTSP, het spiegelen en de juiste beeldsnelheid na een drukke computer.
- Eerst draait de pre-releasecontrole op Windows, Mac Intel en Mac Apple Silicon. Pas als die op alle drie slaagt, wordt 0.3.4 gepubliceerd.

### B. Opname
- **Clipduur instellen** in Instellingen → Opname: seconden vóór het drukken (0–5 s) en seconden na het drukken (1–5 s), in stappen van 0,5 s.
- **De opnameknop toont de ingestelde tijden**, bv. "● Opnemen (−3 s / +5 s)", en past zich direct aan bij een wijziging.
- **REC-teken in het videobeeld** zolang de opname loopt: een rood knipperend "● REC" met een aftelling van de resterende seconden. Ook de opnameknop kleurt rood.
- **Waarschuwing bij gemiste beelden** meteen na het opslaan, als de clip duidelijk minder beelden heeft dan de camera-instelling belooft (meer dan 5 % minder). Voorbeeld: "Deze clip heeft 712 van de verwachte 960 beelden (74 %). De camera of USB-poort haalt 120 fps niet; kies een lagere stand of een andere poort."
  - De melding komt in een balk die vanzelf verdwijnt, niet in een venster dat de wedstrijd ophoudt.
  - De clip wordt gewoon bewaard.
- **Mac: App Nap uit.** macOS mag VTO niet vertragen als het venster op de achtergrond staat of het scherm gedeeltelijk bedekt is. Dat geldt zowel voor opname als voor het live beeld.

### C. Tussenbeelden (Frame Interpolation) in de speler
- **Keuzelijst "Frame Interpolation"** bij de afspeelknoppen: UIT – Native, 2×, 4×, 8×.
- **Bewerkingsmethode kiesbaar in de speler:**
  - **Ingebouwd (bewegingsschatting):** werkt op elke computer, standaard.
  - **AI (RIFE):** scherpere randen van voet en lijn. Gebruikt de videokaart via Vulkan/Metal: NVIDIA, AMD, Intel, Apple Silicon en Intel-Mac.
  - Is er geen geschikte videokaart, dan valt VTO automatisch terug op de processor of op de ingebouwde methode, met een korte melding.
- **Echte tussenbeelden, geen kopieën:** elk tussenbeeld wordt berekend uit de beweging tussen de twee echte beelden ervoor en erna.
- **De bronsnelheid wordt automatisch bepaald** uit de tijdstempels van de clip. Dat werkt ook bij 25, 30, 50, 59,94, 100 en 120 fps en bij clips met wisselende beeldtijden.
- **Navigatie per virtueel beeld:** vorige/volgende, pijltjestoetsen, scrollwiel, tijdlijn, afspelen/pauze en slow motion stappen telkens één virtueel beeld. De duur en de tijdstempels van de clip blijven ongewijzigd.
  - Voorbeeld bij 60 fps in 2×: 0,000 ms Origineel · 8,333 ms Tussenbeeld · 16,667 ms Origineel.
- **Informatie in beeld (verbergbaar):**
  - bron-fps en virtuele fps;
  - nummer van het originele beeld en van het virtuele beeld;
  - tijdstempel in milliseconden;
  - een gekleurd label: **groen ORIGINEEL** of **oranje TUSSENBEELD (geschat)**.
- **Sneltoetsen:**
  - `I` schakelt direct tussen native en de laatst gekozen vermenigvuldiging;
  - `O` springt naar het dichtstbijzijnde originele beeld.
  - Beide staan in het tabblad Sneltoetsen.
- **Vlot en zonder bevriezen:**
  - tussenbeelden worden op de achtergrond rond de huidige positie berekend, in beide richtingen;
  - ze worden bewaard en hergebruikt;
  - het rekenwerk stopt meteen als je ergens anders in de clip springt.
  - Kan een stand niet vlot genoeg mee, dan verschijnt de knop **"Fragment voorbereiden"**. Die berekent vooraf het stuk rond de afzet (standaard ±0,5 s, instelbaar), met een voortgangsbalk.

### D. Meten en beslissen op tussenbeelden
- Lijnen, referentiepunten, zoom, meten en de automatische voetdetectie werken ook op tussenbeelden. De overlays worden apart over het beeld getekend en nooit in het tussenbeeld verwerkt.
- **Op een tussenbeeld:**
  - een meting heet **"geschat"**, met het oranje label in de meting, in de snapshot en in de resultaten/Excel;
  - **Geldig/Overtreding** vraagt eerst een bevestiging en toont de knop "Naar origineel beeld";
  - de automatische meting maakt nooit een officiële beslissing op enkel een tussenbeeld.
- **Officiële resultaten blijven gekoppeld aan het originele beeldnummer.** Bij een geschatte meting worden de twee omringende originele beelden mee opgeslagen.
- **Het originele videobestand wordt nooit gewijzigd.**

### E. Instellingen → Frame Interpolation
- Aan/uit. **Standaard staat het uit.**
- Standaardvermenigvuldiging (2×/4×/8×).
- Methode: Ingebouwd of AI (RIFE).
- Versnelling: Automatisch, Videokaart of Alleen processor. Daaronder staat welke videokaart gevonden is.
- Cachegrootte in MB (standaard 1024 MB) en hoeveel originele beelden vooruit en achteruit worden voorbereid (standaard 8).
- Beeldinformatie tonen/verbergen.
- Knop **"Cache wissen"**.

### F. Release 0.3.5
- Alles uit B tot en met E, met dezelfde pre-releasecontrole op alle drie de platformen vóór publicatie.
- De bestaande updatemelding werkt gewoon.

## Gebruikersflow
1. Instellingen → Opname: kies bv. 2 s vóór en 3 s na. De knop toont "● Opnemen (−2 s / +3 s)".
2. Druk op opnemen: rood "● REC" met aftelling in beeld. Na het opslaan verschijnt alleen een melding als er beelden ontbreken.
3. Open de clip in de speler en kies Frame Interpolation 4× (of druk `I`). Het label toont bv. "60 fps → 240 fps".
4. Stap met de pijltjes door de afzet. Groene beelden zijn echt, oranje beelden zijn geschat.
5. Meet op het beste beeld:
   - is het een tussenbeeld, dan wordt de meting als "geschat" bewaard;
   - druk `O` voor het dichtstbijzijnde originele beeld voor de officiële beslissing.
6. Geldig/Overtreding gaat zoals nu, met een extra bevestiging als je op een tussenbeeld staat.

## UI/UX-gevoel
- Past in de bestaande speler: één extra keuzelijst bij de afspeelknoppen en een compacte informatiebalk boven in het beeld.
- **Kleuren met een vaste betekenis:**
  - groen = origineel;
  - oranje = tussenbeeld;
  - rood = opname bezig.
  - De labels staan altijd ook in tekst, zodat ze niet alleen op kleur steunen.
- Geen vensters tijdens de wedstrijd, behalve de bevestiging bij een beslissing op een tussenbeeld.
- Rekenwerk toont een kleine voortgangsindicator in plaats van een bevroren beeld.

## Implementatiefasen
1. **Fase 1 – MVP (nu)**
   - Release 0.3.4 na geslaagde controle op alle drie de platformen.
   - Daarna B tot en met E volledig:
     - instelbare clipduur, knoptekst, REC-teken, waarschuwing bij gemiste beelden en App Nap uit;
     - tussenbeelden 2×/4×/8× met de ingebouwde methode en de AI-methode (RIFE), achtergrondberekening, cache, "Fragment voorbereiden" en de informatiebalk;
     - meten met "geschat"-markering en de instellingen.
   - Vóór het bouwen van de tussenbeelden wordt het voorstel getoetst op echte clips: kwaliteit, snelheid per platform en installatiegrootte. Wijkt dat sterk af van de aannames hieronder, dan volgt eerst een korte melding.
   - Afsluiten met release 0.3.5.
2. **Fase 2**
   - Een vergelijkingsweergave: origineel en tussenbeeld naast elkaar, of als overlay met een schuifje.
   - Een snelheidstest in Instellingen die aanbeveelt welke methode en stand deze computer vlot aankan.
   - Tussenbeelden exporteren als aparte vertraagde video, met het label in beeld.
3. **Fase 3**
   - Ondertekende en genotariseerde installers, zodat macOS en Windows geen beveiligingsmelding meer tonen. Daarvoor zijn ontwikkelaarsaccounts nodig.
   - Nieuwere AI-modellen of extra versnelling (bv. TensorRT op NVIDIA) als ze aantoonbaar nauwkeuriger zijn.

## Aannames
- **Keuze van de technieken:**
  - **Ingebouwd:** de bewegingsschatting zit al in VTO's beeldbibliotheek (OpenCV). Er komt dus niets extra's bij in de installatie.
  - **AI:** het open RIFE-programma voor Vulkan. Dat werkt lokaal op NVIDIA, AMD, Intel en Apple (op de Mac via Metal) en heeft geen CUDA, Python of internet nodig.
  - **FFmpeg-interpolatie wordt niet gebruikt:** die is traag, rekent alleen op de processor en vergt een extra programma in de installatie.
- **Installatiegrootte:**
  - De AI-methode met één model maakt de installer naar schatting 40–100 MB groter per platform.
  - De ingebouwde methode voegt bijna niets toe.
- **Snelheid (schatting, 1080p, wordt gemeten in fase 1):**
  - De ingebouwde methode haalt 2× vlot op een recente computer.
  - 4× en 8× zullen meestal "Fragment voorbereiden" nodig hebben, net als de AI-methode op de processor.
  - De AI-methode met videokaart rekent enkele tot tientallen tussenbeelden per seconde.
- **Risico's:**
  - Het RIFE-programma wordt sinds 2022 niet meer bijgewerkt.
  - Op oude videokaarten zonder Vulkan werkt het niet. VTO valt dan automatisch terug op de ingebouwde methode.
  - Op de Mac moet het mee in de app verpakt zitten, zodat er geen aparte beveiligingsmelding komt.
  - Tussenbeelden zijn schattingen: bij snelle bewegingen of bewegingsonscherpte kan de voet vervormd lijken. Daarom de verplichte markering "geschat".
- **Clipduur:**
  - Vóór kan 0 tot 5 s, na kan 1 tot 5 s, zodat er altijd een stuk na het drukken in zit.
  - De huidige 3 s vóór en 5 s na blijft de standaard.
- **Gemiste beelden:** een clip krijgt de waarschuwing vanaf 5 % minder beelden dan verwacht. Netwerkcamera's (RTSP/NDI) krijgen de waarschuwing alleen als hun snelheid betrouwbaar bekend is.
- **Tussenbeelden en clipsoorten:**
  - Tussenbeelden worden gemaakt van de onbewerkte opname, de map Origineel. De lijnen worden daarna apart getekend.
  - Oude clips zonder onbewerkte kopie gebruiken de gewone clip.
- **Cache:** de cache staat in het werkgeheugen en optioneel tijdelijk op schijf. Hij wordt gewist bij het afsluiten of met de knop.
- **Rest van de app:** de bestaande speler wordt uitgebreid, niet vervangen. Alle huidige knoppen en sneltoetsen blijven werken. De Mac-versie voor Intel blijft ondersteund zoals nu.
- **Lokaal:** alles werkt zonder cloud, zonder betaalde diensten en zonder dat de gebruiker iets extra hoeft te installeren.
