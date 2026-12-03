# VTO — wijzigingen

Schrijf onder "Unreleased" wat er nieuw is. Bij een release komt deze lijst automatisch
in "Wat is er nieuw" (op GitHub en in de update-melding van VTO). Een kop met het
versienummer (bv. `## 0.3.0`) heeft voorrang.

## Unreleased

- Bouwen op GitHub gebeurt alleen nog bij een release (of met de knop Run workflow), niet meer bij elke opslag: dat spaart de beperkte bouwminuten.

- Capturekaart: VTO vraagt nu zelf formaat, resolutie en beeldsnelheid (standaard 1920×1080 @ 120 fps, MJPG) en gebruikt het beste stuurprogramma (Windows: DirectShow, Mac: AVFoundation). Eerder opende de kaart in zijn standaardmodus (bv. 16–30 fps).
- Instellingen → Netwerk & bron: kies resolutie, beeldsnelheid en formaat; VTO toont hoeveel geheugen een opname nodig heeft.
- Opnames krijgen een hele beeldsnelheid in het bestand (bv. 119,87 → 120 fps), zodat ze op elke computer even snel afspelen en altijd MP4 blijven.
- De echte beeldsnelheid staat live bij de bron (bv. "1920×1080 · 118 fps"); het live beeld ververst maximaal 60× per seconde zodat het inlezen niet vertraagt.
- Volgorde-scherm toont onder de naam de beste geldige afzet tot nu toe.

- Eigen VTO-pictogram voor de app op Mac en Windows (Dock, taakbalk, installer en snelkoppelingen).
- Overtreding pas als de getoonde waarde onder 0 ligt (vanaf −0.1 cm); een meting die 0.0 cm toont is geldig. Overtredingen worden met een minteken getoond.

## 0.3.2

- Opgeslagen video's bevatten nu de nullijn, de 20 cm-lijn en de referentiepunten 1–4. Een onbewerkte kopie staat in de submap "Origineel"; VTO gebruikt die voor review en meten, zodat de lijn de schoen op de nullijn niet verbergt.
- Review: scrollen of klikken op de framebalk en de pijltjestoetsen verplaatsen nu ook echt het beeld.
- Sneltoetsen voor afspelen, frames, meten, uitslag, volgende atleet, foto's en meer; alles staat in Instellingen → tabblad Shortcuts, samen met de muisbediening.
- Knop "Volgende atleet ▶" in de uitslagbalk, rechts naast de keuze van de fout (ook toets N).
- Volgorde-scherm toont na Geldig/Overtreding enkele seconden het resultaat van de atleet (groen of rood).

- Atletiek.nu: kies de proef uit het tijdschema op startuur en naam (bv. "14:30 verspringen").
- Meten: elke klik is een nieuwe meting; Esc verwijdert de meting.
- Cam Control (was ZowieCam) is een inklapbare balk, standaard dicht; open met ▼.
- Reference is één knop met Set / Recall en Clear, telkens met een bevestiging (Ja/Nee).
- Overlay is een aan/uit-knop.
- Startvolgorde: het atleetveld toont de startlijst als "1. 5415 – Naam" met de ronde; na Geldig of Overtreding op de net opgenomen sprong gaat VTO naar de volgende atleet, na de laatste naar de eerste in de volgende ronde.
- Volgorde-scherm: groot scherm "Nu aan de beurt / Volgende" voor jury en atleten, volledig scherm op een tweede monitor (F11/dubbelklik).
- Updates werken nu met een privé-repository: de installers staan ook in de publieke downloadrepository VTO-releases, en daar zoekt VTO naar nieuwe versies.
- Opnemen op Windows: valt nu echt terug op AVI als MP4 niet lukt (Media Foundation opende eerder codecs die FFmpeg weigerde), en elke clip wordt na het opslaan teruggelezen.
- Live uitslagen: zijpaneel (verbergbaar) met per atleet de beste geldige afzet en het aantal overtredingen van de lopende proef.
- Auto-meten en Leeg beeld geven altijd zichtbaar antwoord bij de knop.
- Opnemen werkt ook als de bron een onmogelijke beeldsnelheid meldt (bv. RTSP); de echte beeldsnelheid wordt gemeten. Lukt MP4 niet, dan wordt het een AVI, en een map zonder schrijfrechten krijgt een duidelijke melding.
