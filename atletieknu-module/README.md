# atletieknu – Atletiek.nu-gegevens in je eigen Python-app

Een losse Python-module die **wedstrijden, tijdschema's, startlijsten en uitslagen** uit Atletiek.nu leest.
Ze heeft geen Qt, geen database en geen account nodig, en ze leest alleen: ze schrijft nooit naar Atletiek.nu.

> **Let op:** de module gebruikt de mobiele pagina's die de Atletiek.nu-app zelf gebruikt. Dat is **geen officiële API**,
> dus Atletiek.nu kan het formaat zonder waarschuwing veranderen. Velden die niet gevonden worden, blijven leeg in plaats van een fout te geven.
> Gebruik de gegevens volgens de voorwaarden van Atletiek.nu. De module werkt rustig: standaard minstens 0,4 s tussen twee verzoeken.

## Installatie

1. Kopieer de map `atletieknu/` naar je eigen project.
2. Installeer de enige afhankelijkheid: `pip install requests`

Je hebt Python 3.9 of nieuwer nodig.

## Snel voorbeeld

```python
from atletieknu import search_competitions, timetable, startlist, results, find_event

wedstrijden = search_competitions("BE", "Indoor Gent")          # land, zoekterm
wedstrijd = wedstrijden[0]

proeven = timetable(wedstrijd["id"])                             # gesorteerd op startuur
proef = find_event(proeven, time="14:15", name="ver")[0]         # kies op startuur + naam

for atleet in startlist(wedstrijd["id"], proef):
    print(atleet["bib"], atleet["name"], atleet["club"])

for rij in results(wedstrijd["id"], proef):
    print(rij["place"], rij["name"], rij["result"], [p["mark"] for p in rij["attempts"]])
```

Alle functies geven gewone lijsten en woordenboeken terug, die je meteen met `json.dumps(...)` kunt omzetten.

## Functies

| Functie | Wat | Geeft terug |
|---|---|---|
| `search_competitions(country="BE", query="", days_back=14, days_ahead=120, start=None, end=None)` | Wedstrijden zoeken op land (ISO-2) en naam, binnen een periode (dagen terug/vooruit of Unix-tijdstippen `start`/`end`) | lijst van wedstrijden |
| `timetable(competition_id)` | Alle proeven van een wedstrijd, gesorteerd op tijd | lijst van proeven |
| `startlist(competition_id, proef)` | Startlijst van één proef | lijst van atleten |
| `results(competition_id, proef)` | Uitslag van één proef (leeg als er nog geen uitslag is) | lijst van uitslagrijen |
| `find_event(proeven, time="", name="", group="")` | Proeven uit het tijdschema kiezen op startuur, (deel van de) naam en/of groep | lijst van proeven |
| `is_jump(naam)` | Is dit ver- of hink-stap-springen? (NL/EN/DE/FR) | `True` / `False` |
| `configure(timeout=20, language="nl_NL", user_agent=..., min_interval=0.4)` | De standaardinstellingen aanpassen | `Client` |
| `Client(...)` | Eigen client met eigen instellingen; heeft dezelfde methodes | |

`proef` is een rij uit `timetable()`. Je kunt ook de twee ids los geven: `startlist(45558, "1624550", "1")`.

### Velden

**Wedstrijd:** `id`, `name`, `date` (bv. "28 November 2026"), `date_iso` ("2026-11-28"), `dates` / `dates_iso`
(alle dagen van een meerdaagse wedstrijd), `place`, `registrations` (aantal inschrijvingen of `None`) en `cancelled` (afgelast).

**Proef (tijdschema):** `startlist_id`, `discipline_id`, `name`, `group`, `time` en `date` (lokale tijd van deze computer),
`start_iso`, `time_site` (het uur zoals de website het toont), `begin` (ruw Unix-tijdstip), `status` (bv. "Uitslagen"),
`finished` en `is_jump`.

**Atleet (startlijst):** `id`, `name`, `bib` (borstnummer), `category`, `club`, `heat` (serie, bv. "Serie 1") en
`order` (volgorde of baan).

**Uitslagrij:** `place`, `id`, `name`, `bib`, `category`, `club`, `result` (beste prestatie, of bv. "DQ"),
`wind` (van de beste poging of van de serie), `points` (meerkamp, anders `None`), `record` (bv. "PB" of "SB"),
`heat`, `heat_wind` en `attempts`.
Elke poging in `attempts` heeft: `mark` (bv. "6,85", "X", "-" of "r"), `wind`, `best` en `foul`.
Bij loopnummers met series is `place` de plaats binnen de serie, zoals Atletiek.nu die toont.

Prestaties en wind blijven tekst, zoals de website ze toont ("6,85", "+1,6").
Zo gaat er niets verloren aan notaties zoals "X", "DQ" of "DNS".

## Fouten

Alle fouten zijn subklassen van `AtletiekNuError`:

| Fout | Wanneer |
|---|---|
| `NetworkError` | Geen verbinding (offline, time-out) |
| `HTTPStatusError` | De website gaf een foutcode (`.status`, bv. 500) |
| `BlockedError` | Atletiek.nu blokkeert tijdelijk verzoeken; probeer het later opnieuw |

```python
from atletieknu import timetable, AtletiekNuError, BlockedError

try:
    proeven = timetable(45558)
except BlockedError:
    print("Even wachten en later opnieuw proberen.")
except AtletiekNuError as fout:
    print("Fout:", fout)
```

## Instellingen

```python
import atletieknu
atletieknu.configure(timeout=10, language="en_GB", user_agent="MijnScorebord/1.0", min_interval=1.0)

# of een aparte client:
client = atletieknu.Client(language="fr_FR")
client.timetable(45558)
```

## Commandoregel

Vanuit de map waarin `atletieknu/` staat:

```
python -m atletieknu zoek BE "Indoor Gent"
python -m atletieknu zoek NL Utrecht --terug 30 --vooruit 0
python -m atletieknu tijdschema 45558 --sprong
python -m atletieknu startlijst 45558 --tijd 13:00 --naam ver
python -m atletieknu uitslag 45558 1624550 1
python -m atletieknu --json uitslag 45558 --naam ver --groep PUP-V
```

Past de keuze op meer dan één proef, dan toont het commando die proeven en vraagt het om een preciezere keuze.

## Voorbeeldscript

`python examples/voorbeeld.py [LAND] [ZOEKTERM]` doorloopt de hele keten:
het zoekt een wedstrijd, kiest een sprongproef uit het tijdschema en drukt de startlijst en de uitslag af als tabellen.

## Testen

```
python -m unittest discover -s tests -v     # zonder internet, met opgeslagen pagina's
python tests/live_check.py                  # één controle tegen de echte website
```

Verandert Atletiek.nu zijn pagina's, dan meldt `live_check.py` dat het eerst.
Sla dan een nieuwe pagina op in `tests/fixtures/` en pas `atletieknu/parse.py` aan.
