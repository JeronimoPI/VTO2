# Atletiek.nu-module voor gebruik in andere apps

Een losse Python-module die wedstrijden, tijdschema's, startlijsten en uitslagen ophaalt uit Atletiek.nu.
Ze staat volledig los van VTO en wordt in een andere Python-app gebruikt door één map te kopiëren en te importeren.

## Voor wie
- Ontwikkelaars (of de gebruiker zelf) die Atletiek.nu-gegevens nodig hebben in een andere Python-toepassing, zoals een scorebord, jury-app of overzichtsscherm.

## Kernfuncties en ervaring
- **Wedstrijden zoeken**: op land, zoekterm (naam) en datumbereik. Je krijgt per wedstrijd: id, naam, datum en plaats.
- **Tijdschema met proeven**: per wedstrijd alle proeven met startuur, datum, naam van de proef en groep/categorie, gesorteerd op tijd.
- **Startlijst per proef**: per atleet de naam, het borstnummer, de categorie en de club.
- **Uitslagen per proef**: per atleet de plaats, naam, borstnummer, club en beste prestatie, en waar Atletiek.nu ze toont ook de afzonderlijke pogingen (met wind, als die vermeld staat).
- **Handige extra**: een hulpfunctie die herkent of een proef een sprongproef is (ver, hink-stap-sprong), zoals VTO dat nu al doet.
- **Gewone Python-gegevens**: alle functies geven gewone Python-lijsten en -woordenboeken terug, die je makkelijk naar JSON omzet. De module heeft geen Qt nodig, geen VTO-instellingen en geen database.
- **Duidelijke foutmeldingen**: een eigen fouttype bij geen verbinding, een foutcode van de website of een tijdelijke blokkade door Atletiek.nu. Zo kan de andere app daar netjes op reageren.
- **Instelbaar**: wachttijd per verzoek, taal (standaard Nederlands) en de herkenningsnaam waarmee de module zich aanmeldt bij de website.
- **Werkende voorbeelden**: een voorbeeldscript dat de hele keten doorloopt (wedstrijd zoeken → proef uit het tijdschema kiezen → startlijst → uitslag) en de resultaten afdrukt.
- **Uitleg in het Nederlands**: een korte README met installatie, de functielijst en voorbeelden.

## Gebruikersflow
1. De map `atletieknu` in het eigen project kopiëren en het pakket `requests` installeren.
2. In de code: `from atletieknu import search_competitions, timetable, startlist, results`.
3. Een wedstrijd zoeken, het id nemen en het tijdschema ophalen.
4. Uit het tijdschema een proef kiezen op startuur en naam, en daarmee de startlijst of de uitslag ophalen.
5. Zonder eigen code kan het voorbeeldscript ook vanaf de commandoregel draaien, bijvoorbeeld `python -m atletieknu zoek BE "Indoor Gent"`.

## UI/UX-gevoel
- Er is geen scherm: het is een bibliotheek.
- Functienamen zijn kort en duidelijk, de velden in de teruggegeven gegevens hebben vaste namen en de foutmeldingen zijn begrijpelijk in het Nederlands.
- Het voorbeeldscript drukt overzichtelijke tabellen af.

## Implementatiefasen
1. **Fase 1 – MVP (nu)**
   - De losse module met zoeken, tijdschema, startlijst en uitslagen, plus de sprongherkenning en de eigen foutmeldingen.
   - Een voorbeeldscript met commandoregel, een README en automatische tests met opgeslagen voorbeeldpagina's (die werken zonder internet).
   - Een eenmalige controle tegen de echte website.
   - Je ontvangt alles als downloadbaar zip-bestand en als map in de projectopslag.
2. **Fase 2**
   - Een tijdelijk geheugen (cache), zodat dezelfde vraag niet steeds opnieuw naar Atletiek.nu gaat.
   - Automatisch opnieuw proberen bij een tijdelijke fout.
   - Een "live volgen"-functie die een uitslag om de paar seconden ververst en alleen wijzigingen meldt.
3. **Fase 3**
   - De module installeerbaar maken als pakket (`pip install`).
   - Optioneel VTO zelf dezelfde module laten gebruiken, zodat er maar één versie bestaat.
   - Optioneel een kleine webdienst zodat ook apps in andere programmeertalen de gegevens kunnen opvragen.

## Aannames
- **Bron**: de module gebruikt dezelfde mobiele Atletiek.nu-pagina's als VTO nu, de pagina's die de Atletiek.nu-app zelf gebruikt. Dat is geen officiële API, dus Atletiek.nu kan het formaat zonder waarschuwing veranderen. De code leest de pagina's daarom voorzichtig: ontbrekende velden blijven leeg in plaats van een fout te geven.
- **Uitslagen zijn nieuw**: VTO haalt vandaag nog geen uitslagen op. Welke uitslagvelden beschikbaar zijn, wordt tijdens het bouwen vastgesteld op een echte wedstrijd. Zijn pogingen of wind niet te vinden, dan levert de module alleen plaats, atleet en beste prestatie.
- **Alleen lezen**: de module schrijft nooit naar Atletiek.nu en vraagt geen account of wachtwoord.
- **Gebruik**: de gebruiker is zelf verantwoordelijk voor het gebruik van de gegevens volgens de voorwaarden van Atletiek.nu. Er wordt rustig gewerkt: geen massale verzoeken en standaard maximaal een paar verzoeken per seconde.
- **Python**: versie 3.9 of nieuwer. De enige extra afhankelijkheid is `requests`.
- **Standaardwaarden**: land België en zoekbereik van 14 dagen terug tot 120 dagen vooruit, net als in VTO. Beide zijn per aanroep aan te passen.
- **Tijden**: startuur en datum worden in de lokale tijd van de computer gegeven. Daarnaast komt het ruwe tijdstip mee, zodat de andere app zelf kan omrekenen.
- **VTO blijft ongewijzigd**: VTO blijft zijn eigen bestaande Atletiek.nu-code gebruiken. Er wordt nu niets aan de VTO-app veranderd.
- **Taal**: code en commentaar in het Engels, README en foutmeldingen in het Nederlands.
