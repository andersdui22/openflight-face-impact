# Windows-test: optag slag i simulatoren

Dato: 4. december 2026, CET. Dette er en testpakke fra draft-PR'en, ikke en
release og ikke en installeret V1.0. Pakken bygges af det eksisterende
workflow `Face Impact Windows Python backend prototype`. Hent artefaktet
`face-impact-windows-portable-with-mock-backend`, når checket er grønt.
Pak hele ZIP-filen ud i en ny mappe. Notér
commit-SHA fra PR'en og artefaktets SHA-256.

Kun artefaktet fra backend-workflowet indeholder Python, OpenCV og
Media Foundation. Gate 10-artefaktet (`gate10-windows-portable-development-only`)
indeholder kun brugerfladen og kan ikke bruge kameraet. Syntetiske tal i
`REAL_GOLF_SHOT_TRACKING_I1_METRICS.json` er ikke præcision på de slag,
du optager.

## Kamera

Luk OBS, Windows Kamera og andre programmer, der holder USB-enheden.
Sæt ét ELP OV9281 i USB. I Enhedshåndtering skal det være det eneste
kamera, du vil måle med. Dæk objektivet kort, når preview er i gang, og
bekræft at billedet bliver mørkt.

## Start

Dobbeltklik **Record with ELP camera.cmd** i den udpakkede mappe.
Luk den tidligere OpenFlight-version først. Vælg **Scan Windows cameras**,
vælg ELP-enheden og slå **Enable physical diagnostics** til. Vælg derefter
den ønskede Media Foundation-tilstand, og start preview.

Backend lytter kun på `127.0.0.1:8080`. Både EXE og CMD bruger
`--mock` til at fravælge den nedarvede OPS-radar. Det simulerer ikke ELP:
kameraet vælges særskilt fra desktop-appen. I `f4e07e0` fjernede
CMD-starten dette flag, så backend startede radarmonitoren, og
kameraruten afviste opsætning uden softwaretesttilstand. OpenCV-indeks
bruges ikke til dette native kameravalg.

## Optag

1. Åbn kameravisningen og vent, til preview kommer fra ELP-kameraet.
2. I **Shot Replay** tryk **Record shot**. Åbn **Continuous Recording and Frame Replay** for avancerede optageindstillinger og analyse.
   Det starter 5 sekunder med 3 sekunders nedtælling via den eksisterende
   optager. Slå, når nedtællingen er slut. Varighed og nedtælling kan
   ændres, før du trykker Start Recording.
3. Når optagelsen er færdig, åbnes klippet i panelet. Tryk **Export shot ZIP**.
   ZIP-filen indeholder frames og `shot-metadata.json` med tilstand,
   anmodet FPS, eksponering, gain og host-tidsstempler. Host-tid er ikke
   sensoreksponering, og filen er ikke en træfpunktsmåling.
4. Kør Analyze Recording, hvis du vil se billedplan-diagrammet.
   Under Repeated shot tracking står estimeret kontaktframe, når der er tilstødende observationer. Ved et hul vises kun intervallet for boldafgang. Teksten siger,
   at det ikke er millimetre og ikke en fysisk måling.

## Måling bagefter

Optagelsen ligger som en mappe med `recording.json`, `frames.jsonl`,
`frames.bin` og `result.json` ved siden af session-arkivet. På en maskine
med repoet og `uv`:

```powershell
uv run python scripts/measure-real-shot-tracking.py --recording <mappen> --out maal.json
```

Scriptet hasher `frames.bin` og skriver legacy-tal og de nye tal for den
samme optagelse. Det finder ikke en sand position. Resultatet er
uverificeret.

## Det, der skal sendes retur

- PR-commit og artefaktets SHA-256.
- `maal.json` fra scriptet.
- ZIP-filen fra **Export shot ZIP** (`shot-metadata.json` og frames).
- Analyse-JSON fra knappen Export analysis JSON, hvis analysen blev kørt.
- Mappen med `recording.json`, `frames.jsonl`, `frames.bin` og
  `result.json`, hvis filerne kan sendes. `frames.bin` kan være stor.
- Kameraets navn i Enhedshåndtering, den valgte opløsning og om preview
  reagerede, da objektivet blev dækket.
- Hvad diagrammet viste, og om andet slag blev et nyt shot-nummer.

Send ikke Benchmark B og ikke den private benchmarkpakke.

## Kontaktinterval og kalibreringskandidat

Under **Repeated shot tracking** vises en særskilt 2D-estimeret køllepose
inden for boldens afgangsinterval, når begge naboframes har en position
og mindst tre fælles observerede markører. Interpolationen bruger boldens
billedforskydning som indikator i frameintervallet, ikke fysisk tid.
JSON viser begge endepunkter med deres observationsflag og adskilt estimat.
Et hul eller tvetydigt markerfit giver ingen interpoleret pose.

Under **Continuous Recording and Frame Replay → Prepare camera and
clubface calibration** kan en separat checkerboard-optagelse tilpasses.
Behold ELP'ens placering, fokus og native mode. Brug et plant,
målt checkerboard, og flyt det til forskellige billedområder, afstande og
hældninger. Vælg mindst ti forskellige skarpe frames til fit og mindst tre
andre til validering. Indtast antallet af indvendige hjørner pr. akse og
mål den faktiske kvadratbredde. Vælg ikke flere frames af samme brætpose.
Programmet kontrollerer billedhashes og beregner en separat testfejl.

Tilføj, hvis målt, fire dot-centre i `marker_xy_mm` og slagfladens omrids
i perimeterorden i `face_outline_xy_mm`. Brug millimetre med ét fælles
nulpunkt på slagfladen, X mod tåen og Y op mod toplinjen. Brug kun dette
til en plan flade; krumninger eller forskudte markørplaner skal måles
særskilt. En dokumenterende referenceoptagelse med alle fire dots synlige,
entydigt nummereret i samme orden som målingen, er nødvendig for at knytte
fysisk markøridentitet til billederne.

Eksporten er en kandidat med kameraidentitet, native mode,
optagelsesproveniens, fit/holdout-fejl og målte koordinater, hvis de blev
indtastet. Den aktiverer ikke fysisk slagpunkt. Den senere fysiske
evaluering skal bruge kendt markørbinding, observerbar 3D-pose og
uafhængige træfmærker. Ingen kamera- eller benchmarkændringer følger med.

## Gem fire- eller femmarkørprofil pr. kølle

Åbn en referenceoptagelse i **Continuous Recording and Frame Replay**.
Vælg et skarpt billede ligefrem mod slagfladen, hvor alle monterede dots
kan skelnes. Notér deres billedkoordinater (X mod højre, Y nedad).
Vælg **Club marker profiles**, giv køllen et navn, og indtast en X Y-linje
pr. dot i samme faste rækkefølge. Sæt den øverste midterdot som nr. 5.
Gem profilen, vælg den til slagets optagelse og kør **Analyze Recording**.
Profiler gemmes lokalt i Windows-appen og tilbydes kun til samme
kameraidentitet og native optagetilstand. En profil kan være fire eller
fem dots; standardvalget uden profil er den tidligere firemarkørsporing.

Replay kræver ikke alle dots på én gang. En delmængde på mindst tre skal
passe entydigt til billedreferencen. Hvis to mulige identiteter er for
tætte, vises ingen pose; den seneste sikre vinkel bruges kun ved korte
huller. En dot bag bolden kan estimeres geometrisk i rapporten, men er
ikke observeret. Dette er en billedplan-reference, ikke fysisk kalibrering
af en krum driverslagflade.
En eksporteret kandidat for samme kamera og mode kan tilknyttes den
enkelte profil. Koplingen ændrer ikke tracking til millimetre og er ikke
fysisk valideret. Hvis kandidaten indeholder målte dots, skal antallet
svare til billedreferencens fire eller fem dots.

### Buet driverslagflade

En driver kan have bulge (vandret krumning) og roll (lodret krumning).
Brug ikke den plane jernmodel. Kandidatfelterne er `surface: "curved"`,
`model_id`, `evidence_source`, `marker_xyz_mm`, `face_outline_xy_mm`,
`bulge_radius_mm` og `roll_radius_mm`. Mål alle markører i det samme
3D-referencesystem med X mod tåen, Y mod toplinjen og Z ud mod bolden.
Indtast ikke katalogets nominelle værdier som målinger. Kandidaten lagrer
dybder og krumningsmål separat; den beregner endnu ikke boldkontakt med en
buet flade. Den lokale 2D-markerprofil kan bruges uden disse fysiske mål.
