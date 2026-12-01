# VTO — 'Lokaal netwerk'-toestemming op macOS correct afhandelen

VTO vraagt voortaan netjes de macOS-toestemming 'Lokaal netwerk' aan en toont bij het starten
een lijst met gevonden NDI-camera's. Zo kun je apparaten op je netwerk gebruiken zonder
handmatig adressen in te typen, en verschijnt VTO zichtbaar in de beveiligingsinstellingen.

## Voor wie
- De gebruiker en collega's die VTO op een Mac (Intel of Apple Silicon) gebruiken en camera's,
  NDI-bronnen, RTSP-streams of een ZowieCam op het lokale netwerk benaderen.

## Core features and experience
- **'Lokaal netwerk'-venster bij opstarten.** Zodra VTO start, doet de app een korte scan naar
  NDI-bronnen op het netwerk. Daardoor toont macOS meteen het venster *"VTO wil apparaten op je
  lokale netwerk zoeken en ermee verbinden"*, dat je één keer toestaat.
- **Lijst met gevonden NDI-bronnen.** De gevonden NDI-camera's verschijnen in een keuzelijst in
  de bronkiezer. Je kiest een bron uit de lijst in plaats van hem handmatig in te typen;
  handmatig invoeren van RTSP en het ZowieCam-adres blijft gewoon mogelijk.
- **Zichtbaar in Systeeminstellingen.** Na de eerste keer staat VTO onder
  **Systeeminstellingen → Privacy en beveiliging → Lokaal netwerk**, waar je de toegang aan of
  uit kunt zetten. Staat hij uit, dan toont VTO een duidelijke melding met de weg naar die
  instelling.
- **Vaste app-identiteit.** VTO houdt in elke build dezelfde interne app-identiteit aan. Dat is
  belangrijk omdat macOS de toestemming aan die identiteit koppelt: bij een nieuwe versie hoef
  je niet opnieuw toestemming te geven en blijft de instelling behouden.
- **Werkt op Intel én Apple Silicon.** Beide Mac-versies krijgen exact dezelfde instellingen en
  hetzelfde gedrag, en dit wordt meegenomen in de automatische GitHub-builds. De Intel-build
  draait op de nieuwe **`macos-15-intel`**-server (de vorige `macos-13` is door GitHub uitgezet),
  de Apple Silicon-build op `macos-15`.
- **Dekt de gebruikte netwerktypes.** De toestemming en ontdekking gelden voor het verkeer dat
  VTO echt gebruikt: NDI (ontdekking + stream), RTSP-video en de ZowieCam-besturing.
- De rest van de app verandert niet; alleen het aanvragen van de toestemming en de NDI-lijst
  komen erbij.

## User flow
1. Je opent VTO. Direct verschijnt het macOS-venster 'Lokaal netwerk' → kies **Sta toe**.
2. De bronkiezer toont een lijst met gevonden NDI-camera's; je kiest er een (of typt een
   RTSP-/ZowieCam-adres in zoals voorheen).
3. Later kun je de toegang bekijken of wijzigen onder **Systeeminstellingen → Privacy en
   beveiliging → Lokaal netwerk**. Zet je hem uit, dan legt VTO uit hoe je hem weer aanzet.

## UI/UX feel
- De bronkiezer krijgt er een NDI-keuzelijst bij met een kleine **Vernieuwen**-knop om opnieuw
  te scannen. Gebeurt er even niets, dan staat er "Zoeken naar NDI-bronnen…". Wordt niets
  gevonden, dan "Geen NDI-bronnen gevonden". De donkere studio-stijl blijft ongewijzigd.

## Implementatiefasen

### Fase 1 — nu: toestemming + NDI-ontdekking
- De macOS-toestemmingsteksten en Bonjour-instellingen correct in de app-identiteit zetten, bij
  het starten een korte NDI-ontdekking uitvoeren die het toestemmingsvenster oproept, de
  gevonden bronnen in een lijst tonen, een nette melding geven als de toegang uit staat, en dit
  identiek meenemen in de Intel- en Apple Silicon-builds op GitHub.

### Fase 2 — later: ontdekking verbreden
- Ook ZowieCam-/overige apparaten automatisch opsporen en tonen (waar het protocol dat toelaat).

### Fase 3 — later: Windows
- Dezelfde bron-ontdekking op Windows, afgestemd op hoe Windows netwerktoegang afhandelt.

## Assumptions
- "Lokaal netwerk"-toestemming betreft het macOS-privacyvenster dat vanaf recente macOS-versies
  (o.a. Sequoia) verschijnt wanneer een app apparaten op het lokale netwerk zoekt of benadert.
- De app-identiteit (bundle-ID) blijft **com.vto.videotakeoff**, ongewijzigd ten opzichte van de
  huidige build, en wordt in alle toekomstige builds gelijk gehouden.
- NDI-ontdekking gebeurt via Bonjour/mDNS voor het standaard NDI-servicetype; dit is wat het
  toestemmingsvenster bij opstarten oproept. Vindt de scan niets (bijv. geen NDI op het netwerk),
  dan verschijnt het venster alsnog door de scanpoging zelf.
- RTSP en ZowieCam blijven via handmatig adres werken; hun verkeer valt ook onder dezelfde
  'Lokaal netwerk'-toestemming.
- Code-ondertekening blijft zoals eerder afgesproken: onondertekend tenzij jij de Apple
  Developer-secrets in GitHub zet; als ze er zijn, wordt met één vaste identiteit ondertekend en
  genotariseerd. De toestemming werkt ook bij een onondertekende app.
- De Intel-GitHub-build wijzigt van de uitgezette `macos-13`-server naar **`macos-15-intel`**,
  de laatste beschikbare Intel-bouwserver van GitHub; de app zelf blijft identiek.
- Het daadwerkelijke verschijnen van het venster, de vermelding in Systeeminstellingen en de
  NDI-ontdekking zijn alleen op een echte Mac te verifiëren (met NDI op het netwerk); in de
  bouwomgeving hier worden alleen de instellingen, de code en de logica-tests gecontroleerd.
- Er wordt geen bestaande functionaliteit gewijzigd buiten het aanvragen van de toestemming en
  de NDI-lijst.
