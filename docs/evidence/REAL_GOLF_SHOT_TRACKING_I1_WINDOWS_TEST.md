# Windows-test: optag slag i simulatoren

Dato: 4. december 2026, CET. Dette er en testpakke fra draft-PR'en, ikke en
release og ikke en installeret V1.0. Pakken bygges af det eksisterende
workflow `Face Impact Windows Python backend prototype`. Hent artefaktet
`face-impact-windows-portable-with-mock-backend`, når checket er grønt.
Pak den udpakkede mappe `OpenFlight-Face-Impact-Windows` ud. Notér
commit-SHA fra PR'en og artefaktets SHA-256.

Standardstarten bruger mock-backend og åbner ikke kameraet. Rigtige slag
kræver tilvalget nedenfor. Syntetiske tal i
`REAL_GOLF_SHOT_TRACKING_I1_METRICS.json` er ikke præcision på de slag,
du optager.

## Kamera

Luk OBS, Windows Kamera og andre programmer, der holder USB-enheden.
Sæt ét ELP OV9281 i USB. I Enhedshåndtering skal det være det eneste
kamera, du vil måle med. Dæk objektivet kort, når preview er i gang, og
bekræft at billedet bliver mørkt.

## Start

Dobbeltklik **Record with ELP camera.cmd** i den udpakkede mappe.
Filen sætter `OPENFLIGHT_FACE_IMPACT_CAMERA=1` og starter
`OpenFlight Face Impact.exe`. Uden den fil starter exe-filen med
`--mock`, og optagelsen er ikke fra ELP-kameraet. Backend lytter kun på
`127.0.0.1:8080`.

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
