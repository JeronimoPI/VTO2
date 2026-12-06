# VTO 0.4.0 — Nieuwe schermindeling, gladde lijnen, lijninstellingen, sneltoetsenoverzicht, vergrootglas, sneltoetsprofielen en Cam Control-status

VTO krijgt een rustigere indeling: het videobeeld blijft altijd even groot, de bediening die bij Live of Review hoort schuift op zijn plek, en minder vaak gebruikte instellingen verhuizen naar Instellingen.
Daarnaast komen er gladde, instelbare lijnen, een PDF-overzicht van de sneltoetsen, een vergrootglas, sneltoetsprofielen en een duidelijke verbindingsstatus voor Cam Control.

## Voor wie
- Jury-operators die tijdens een wedstrijd afzetten opnemen, beoordelen en meten, vaak met wisselende personen op dezelfde laptop.
- Wedstrijdleiding die een papieren overzicht van de toetsen bij de jurytafel wil hebben.

## Kernfuncties en ervaring

### 1. Nieuwe schermindeling
**Bovenste balk (altijd zichtbaar)**
- Het Source-deel wordt compacter: een korte bronnaam (die bij te lange tekst wordt afgekapt) met de knoppen Instellingen, Uitslagen, Live uitslagen en Volgorde-scherm.
- De knop Start/Stop schuift naar links, direct na deze knoppen.
- Rechts in dezelfde balk komt het blok **Measure to null line**: Measure, de meetwaarde (– cm), Auto-meten en Leeg beeld. Het werkt zowel in Live als in Review.
- De knoppen "Meetinstellingen" en "Wedstrijd" verdwijnen uit de balk. Hun inhoud wordt een eigen tabblad in Instellingen.

**Onderste blok in Live**
- Atleet, Opnemen, Reference, Opnamekader en Rotatie blijven waar ze nu staan.
- **Foto** (Zoals getoond / Volledig beeld) komt op de plek waar nu Measure to null line staat.
- **Save** (opslagmap en bestandsnaam) verhuist naar Instellingen, met een eigen blok "Opslaan".
- Het Overlay-blok is in Live niet meer te zien.
- Het blok Uitslag is in Live niet te zien.

**In Review**
- Het hele blok **Review + Uitslag** schuift over het onderste Live-blok (Atleet, Opnemen, …) heen. Het bevat de frameknoppen, de tijdlijn, slow-motion, vergelijken en exporteren, plus Geldig, Overtreding, de reden en Volgende atleet.
  - Het onderste gebied blijft daarbij steeds even hoog, dus het videobeeld verandert niet van grootte.
  - Terug naar Live schuift het Live-blok weer terug.
- Het **Overlay-menu** staat verticaal aan de linkerkant over het beeld en is altijd open zolang je in Review bent. Het bevat:
  - Overlay aan/uit
  - In front / Behind
  - Colour
  - Opacity
  - Flip side
- Het Overlay-menu is half doorzichtig, ligt over het beeld en verandert de grootte van het beeld niet.
- "Back to Live" blijft goed bereikbaar in Review. De meetknoppen staan bovenin.

### 2. Cam Control-verbindingsstatus
- De knop **Connect** in Cam Control toont de staat van de verbinding:
  - grijs: niet verbonden
  - **groen**: verbonden en de camera antwoordt
  - **rood**: de verbinding is weggevallen; de camera antwoordt niet meer
- VTO controleert de verbinding regelmatig op de achtergrond (ongeveer elke 2 seconden), zonder dat de camerabediening trager wordt.
- Antwoordt de camera weer, dan wordt de knop vanzelf weer groen.
- Bij rood verschijnt ook een korte melding in de statusregel.

### 3. Gladde lijnen en labels
- Schuine lijnen tonen geen trapjes of losse stukjes meer. Ze worden getekend als doorlopende, gladde lijnen met kommagetallen in plaats van hele pixels.
- Dit geldt voor alle lijnen over het beeld:
  - nullijn
  - referentielijn
  - meetlijn
  - opnamekader en referentiepunten
  - de lijnen in het vergrootglas
- Ook de meetwaarde en de andere teksten in beeld worden glad getekend.
- Volle, gestreepte en gestippelde lijnen behouden hun patroon. De lijnen blijven scherp bij inzoomen en op Retina- en andere hoge-resolutieschermen, op Windows en macOS.
- De lijnen liggen over het beeld heen. Het videobeeld wordt nooit aangepast, er komt geen extra vertraging en de processor wordt nauwelijks zwaarder belast.
- Kalibratie, meetcoördinaten en meetuitkomsten veranderen niet: dezelfde klik geeft exact dezelfde afstand als nu.
- De kopie met ingebrande lijnen ("Opname") krijgt dezelfde gladde lijnen. De originele kopie ("Origineel") blijft onaangeroerd.

### 4. Lijninstellingen (Instellingen → Weergave)
**Algemeen, voor alle lijnen samen:**

| Instelling | Mogelijkheden | Standaard |
|---|---|---|
| Anti-aliasing | Aan / Uit | Aan |
| Subpixel rendering | Aan / Uit | Aan |
| Lijndikte bij zoom | Vast / Schaalbaar | Vast |
| Hardwareversnelling | Aan / Uit | Aan indien ondersteund |

**Per lijn apart** (nullijn, referentielijn, meetlijn):

| Instelling | Mogelijkheden | Standaard |
|---|---|---|
| Zichtbaar | Aan / Uit | Aan |
| Kleur | vrije keuze | huidige kleur (nullijn rood, referentielijn oranje, meetlijn groen) |
| Lijndikte | 0,5 – 5 px | 1 px |
| Lijnstijl | Vol, gestreept, gestippeld | Vol |
| Transparantie | 0 – 100 % | 100 % |

- Een meetlijn bij een overtreding blijft altijd rood.
- Wijzigingen zijn direct zichtbaar en worden onthouden.
- Hardwareversnelling valt vanzelf terug op normaal tekenen als een computer het niet ondersteunt, en meldt dat in Instellingen.

### 5. Sneltoetsenoverzicht als PDF
- Knop "Overzicht als PDF…" in Instellingen → Shortcuts.
- Eén staande A4 in zwart-wit, met de toetsen die op dat moment gelden. Er staan op:
  - de naam van het actieve profiel en de datum
  - de toetsen per groep
  - de muisfuncties
- Functies zonder toets staan erop met "—".
- De PDF wordt alleen opgeslagen; printen doet de operator zelf.

### 6. Vergrootglas
- Een rond vergrootglas (ongeveer 160 × 160 px, standaard 4×) verschijnt altijd zodra de muis over het beeld beweegt, in Live en in Review. Het heeft een kruisje van 1 pixel en toont ook de lijnen.
- Bij Alt + pijltjes volgt het vergrootglas het meetpunt pixel voor pixel, totdat de muis weer beweegt.
- Het verschuift bij de rand van het beeld naar de andere kant, en verdwijnt als de muis het beeld verlaat. Het schuift ook opzij voor het Overlay-menu.
- In Instellingen → Weergave zet je het aan/uit en kies je 2×, 4× of 8×. Het is alleen te zien op het scherm en komt nooit in opnames of exports.

### 7. Sneltoetsprofielen
- In Instellingen → Shortcuts staat een keuzelijst "Profiel" met de knoppen Opslaan als…, Hernoemen en Verwijderen. "Standaard" blijft altijd bestaan en kun je niet aanpassen.
- Een toets wijzigen geldt direct en wordt bewaard in het actieve profiel.
- Bij elke start, als er een ander profiel dan Standaard actief is, vraagt VTO: "Terug naar de standaard sneltoetsen?"
  - Ja: Standaard wordt actief, het eigen profiel blijft bewaard.
  - Nee: het huidige profiel blijft actief.
- Toetsen die in 0.3.9 al zijn aangepast worden het profiel "Mijn toetsen".

## Gebruikersflow
1. De operator start VTO. De vraag over sneltoetsen verschijnt en hij kiest Nee. Hij drukt Start, links in de bovenste balk. Bij Cam Control drukt hij Connect en de knop wordt groen.
2. In Live kiest hij de atleet en neemt op.
3. Daarna schakelt VTO naar Review. Het blok Review + Uitslag schuift over het Live-blok en links staat het Overlay-menu over het beeld. Het beeld blijft even groot.
4. Hij meet met Measure bovenin, verfijnt het punt met Alt + pijltjes terwijl het vergrootglas volgt, en kiest Geldig of Overtreding.
5. Met Volgende atleet gaat VTO terug naar Live. Het Live-blok schuift terug, het Overlay-menu verdwijnt en de zoom staat weer op het volledige beeld.
6. Valt de camerabediening weg, dan wordt Connect rood. Zodra de camera weer antwoordt, wordt de knop weer groen.

## UI/UX
- Zelfde stijl als de rest van VTO, goed leesbaar in donkere en lichte modus.
- Het in- en uitschuiven gaat met een korte, rustige beweging (ongeveer 0,2 s), zonder dat het beeld verspringt.
- Het Overlay-menu is een smalle, half doorzichtige kolom met de knoppen onder elkaar.
- In Instellingen komen er twee tabbladen bij: "Meten" (de huidige Meetinstellingen) en "Wedstrijd". Het blok "Opslaan" (map en bestandsnaam) komt erbij in het bestaande tabblad voor de opname.
- De kleuren van Connect zijn in beide modi goed te onderscheiden: grijs, groen en rood.

## Fases
**Fase 1 (nu bouwen, uitgebracht als 0.4.0):**
- nieuwe schermindeling
- Cam Control-status
- gladde lijnen en labels
- lijninstellingen
- PDF met sneltoetsen
- vergrootglas
- sneltoetsprofielen

Alles wordt getest, gevalideerd op Windows, macOS Intel en macOS Apple Silicon, en daarna gepubliceerd.

**Fase 2:** profielen en lijninstellingen exporteren en importeren als bestand, voor gebruik op een andere laptop. Ook een eigen logo of wedstrijdnaam op de PDF.

**Fase 3:** het vergrootglas ook bij het zetten van referentiepunten en het verslepen van het opnamekader. Ook het Overlay-menu kunnen inklappen met een lipje.

## Aannames
- De bronnaam in de bovenste balk wordt korter getoond. De volledige naam staat in de tooltip en in Instellingen.
- Measure to null line bovenin werkt in Live en Review, net als nu.
- In Review zijn Atleet, Opnemen, Reference, Opnamekader, Rotatie en Foto verborgen onder het Review + Uitslag-blok. Ze komen terug in Live.
- Het onderste gebied heeft een vaste hoogte, zodat het beeld niet verandert bij het wisselen tussen Live en Review. Het Review + Uitslag-blok wordt zo compact gemaakt dat het in die hoogte past.
- Uitslag is alleen te zien in Review (zoals gekozen). Volgende atleet blijft in Live ook bereikbaar via de sneltoets.
- Het Overlay-menu is altijd open in Review (zoals gekozen) en verdwijnt in Live.
- Cam Control: grijs = niet verbonden, groen = verbonden en antwoordt, rood = weggevallen. De controle loopt ongeveer elke 2 seconden en de knop wordt pas rood na een paar seconden zonder antwoord, om knipperen te voorkomen.
- Gladde lijnen: standaard 1 px (zoals gekozen). Met anti-aliasing aan kan een precies rechte 1 px-lijn iets zachter ogen. Met anti-aliasing uit krijg je de huidige harde lijn terug.
- De huidige instellingen voor nullijn en meetlijn gaan over naar de nieuwe blokken. Het opnamekader en de referentiepunten worden glad getekend, maar krijgen geen eigen instellingen.
- PDF: alleen opslaan, A4 staand, zwart-wit, Nederlands.
- Vergrootglas: altijd bij muis over het beeld, standaard 4×, alleen op het scherm.
- Profielen bevatten alleen sneltoetsen en worden op de laptop bewaard. De opstartvraag komt alleen als er een ander profiel dan Standaard actief is. Enter betekent Nee.
- Alles komt samen in versie 0.4.0 (zoals gekozen).
