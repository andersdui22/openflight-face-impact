# Gennemgang: tracking af golfslag, iteration 1

Dato: 4. december 2026, CET. Base `35da419c8ec15d7e3eb7ed8834e9d1a1170932de`.
Der er ingen rå optagelse af et virkeligt golfslag i repoet, i Git LFS,
i releases eller i docs. `session_logs/*.jsonl` er radarlog, ikke billeder.
Tallene i `REAL_GOLF_SHOT_TRACKING_I1_METRICS.json` er syntetiske.

## 1. Køllehoved

Fire lyse markører kan følges i billedplanet, når alle fire er synlige
(`offline_marker_tracking.py` `MarkerTracker.update` linje 115). Efter
mere end tre frames uden association glemmes geometrien (linje 19 og 108),
og næste firepunkt-frame starter en ny generation. Umarkeret køllehoved
genkendes ikke (`experimental_face_markers.py` linje 47). Iteration 1
holder samme generation i op til otte frames
(`real_shot_tracking.py` linje 19–20).

## 2. Bold før slaget

`ball_observation` (`recording_observations.py` linje 28) finder én rund
komponent. `BallContinuity` (linje 61) kræver tre stille observationer.
Centret er rammens omskrevne cirkel og hopper, når segmenteringen hopper.
Iteration 1 låser medianen af de seneste stille observationer.

## 3. Boldafgang og kontakt

Afgang bekræftes først, når flytningen er mindst én radius og næste frame
fortsætter udad (`recording_observations.py` linje 95–112). Bekræftelsen
ligger derfor efter første bevægelse. `synthetic_observed_impact.py`
linje 46 fastslår, at den syntetiske kontaktfunktion ikke vælger
kontaktøjeblikket. Gates 29–31 lukkes ikke. Iteration 1 interpolerer
tærskelkrydsningen mellem sidste stille frame og første kandidat og
mærker tiden som frameindeks, ikke sensoreksponering.

## 4. Køllehoved omkring impact

Analyse stempler en skive med radius plus 2 px væk, før markørerne findes
(`recording_observations.py` linje 163–164 i den hidtidige sti). En markør
lige uden for bolden forsvinder. Under et hul på fem frames med kun to
markører taber standardtrackeren identiteten. Iteration 1 fjerner kun
markører, hvis centrum ligger inde i boldens radius
(`real_shot_tracking.py` linje 33–51), og beholder posen i hullet.

## 5. Face impact-koordinater

Kalibreret millimeterkontakt findes kun, når kalibrering, boldkontur,
landemærker og fladepolygon allerede er givet
(`synthetic_observed_impact.py` linje 22). Optagelsesanalysen udgiver
ikke et slagpunkt. Iteration 1 mapper den låste bold gennem de fire
markører. Uden flademodel er resultatet normaliseret u/v.
Millimetre kræver en eksplicit, ikke-verificeret model.
`calibration_id` er tom, og `physically_validated` er false.

## 6. UI

`FaceImpactView.tsx` linje 36 tegner et syntetisk punkt i millimeter på
en kendt polygon. `FaceImpactContinuousRecording.tsx` linje 532 tegner
bold og markører på replay. Ingen af dem viste et slagpunkt fra en
optagelse. Iteration 1 viser billedplan-diagrammet i den samme
optagelsesflade via `RealShotTrackingSummary.tsx`.

## 7. Gentagne slag

Når `BallContinuity` først har sagt `ball_departed` (linje 72), bliver
den i den tilstand. Et senere slag i samme optagelse bliver ikke et nyt
slag. Iteration 1 venter, til bolden har været væk i seks frames, og
armer igen (`real_shot_tracking.py` `_cooldown`).

## 8. Windows-testversion

`WindowsUsbCamera.start` (`windows_usb.py` linje 268) og
`MediaFoundationCamera` (`windows_media_foundation.py` linje 105) er
kameraejeren. Kontinuerlig optagelse skriver `frames.bin` og
`frames.jsonl` (`continuous_recording.py`). Eksport-ZIP'en har nu også
`shot-metadata.json` med tilstand, anmodet FPS, eksponering/gain og
host-tidsstempler. Knapperne Record shot og Export shot ZIP sidder i
Shot Replay-flisen og i optagelsespanelet.
Den pakkede Electron-app starter stadig med `--mock`, medmindre
`OPENFLIGHT_FACE_IMPACT_CAMERA=1`. Workflowet er ikke ændret.

## Denne iteration

På den syntetiske sekvens, samme input før og efter:

| Mål | Før | Efter |
| --- | --- | --- |
| Bekræftede slag | 1 | 2 |
| Tidsfejl for første afgang | 2,286 frames | 0,000007 frames |
| Tidsfejl for andet slag | ikke segmenteret | 0,048 frames |
| Køllegenerationer hen over hullet | 1 og 2 | kun 1 |
| Boldens spredning mod sand position | 0,894 px RMS | 0,000 px lås |
| Markører ved boldkant | 3 | 4 |
| Fladepunkt i mm | findes ikke | 0,185 mm fejl mod den syntetiske model |

Fejlen på 0,185 mm er afvigelsen fra den samme syntetiske homografi.
Den er ikke en fysisk målefejl.

## Udviklerhandoff: Real Golf Shot Tracking iteration 1 (2026-12-04)

- Fortsat på draft-PR #67, `mdp-v1.2/real-golf-shot-tracking-i1`, fra
  Groks HEAD `d50a6a95bfd9c89f8dad465a0b484a3682049c10`. Base er fortsat
  `35da419c8ec15d7e3eb7ed8834e9d1a1170932de` i PR #65. PR #66 er
  afsluttet i basen; Real Golf Shot Tracking-gaten er fortsat åben.
- Bekræftet boldafgang over ikke-sammenhængende observationer beholder
  afgrænsningen mellem sidste observerede stabile bold og første observerede
  bevægelse. Der udfyldes ikke et interpoleret kontaktframe eller slagpunkt
  over mellemrummet. Ved naboframes er den hidtidige estimator bevaret.
  Den syntetiske regression skjuler frames 10–12 og forventer afgang
  bekræftet ved 14 med intervallet 9–13, uden kontaktkoordinater.
- Diagnostikkens oprindelige fold-ud-indgang **Continuous Recording and Frame
  Replay** er bevaret, så den kan bruges igen. De hurtige optage- og
  eksportknapper i Shot Replay er stadig til stede. CI på den overtagne SHA
  byggede Windows-pakken; browserens optagelsesforløb fejlede før
  optagestart. Tjek den aktuelle PR for resultater på den nye SHA.
- Udviklertest uden privat benchmarkdata: `uv run --python 3.12 --extra camera
  --extra ui --with requests pytest tests/test_real_shot_tracking.py
  tests/test_continuous_recording.py tests/test_benchmark_harness_integrity.py
  tests/test_windows_camera_launcher.py`. Fra `ui/`: `npm run build`,
  `npm test`, `npm run test:electron` og `npm run test:e2e -- camera-setup.spec.ts`.
- Næste databeslutning: brug den komplette Windows-testpakke på samme SHA
  som CI fra **Face Impact Windows Python backend prototype**. Følg
  `docs/evidence/REAL_GOLF_SHOT_TRACKING_I1_WINDOWS_TEST.md`, og indhent
  ejerens særskilt autoriserede udviklingsoptagelse med stabil bold, hele
  svinget og bolden væk efter slaget. Mål så frames og fejl mod synlige
  observationer før tuning af højhastighedssporing. Ingen fysisk
  præcisionspåstand eller verificeret sensortiming. Ingen merge, release
  eller ændring af benchmarkharness, graderingsregler eller benchmarkdata.

## Første autoriserede ELP-udviklingsreplay

Én fysisk udviklingsoptagelse (ikke et benchmark) blev gennemgået visuelt
og afspillet før og efter på samme 1.048 NV12-frames. Med dashboardets
uændrede analyseindstillinger gik den separate real-shot-sti fra 0 til
565 boldobservationer og fra 0 til ét bekræftet afgangsforløb. Det sidste
stillestående og første flyttede boldbillede er 560 og 561. Afgang er
bekræftet af næste bevægelsesobservation i 562. Det estimerede
tærskelkryds er ikke et fysisk kontakttidspunkt.

- En begrænset lokal lukning af små huller og lavere IR-grænser håndterer
  den fragmenterede boldrefleks, når de konfigurerede grænser ikke giver
  en kandidat. Hvis flere kandidater består samme niveau, afstår stien.
- Svage separate markørkandidater kan supplere de stærke, hvis de stærke
  stadig findes entydigt, og der højst er fire kandidater. Ved frame 564
  går antallet fra én til tre. Den fulde markørgeometri genvindes ikke
  omkring slaget. Face Impact rapporteres derfor ikke.
- Kun fire faktisk observerede og matchede markører kan levere
  kontaktgeometri. Prediktioner og tentative punkter tæller ikke.
- Ældre optagelsesfelter, benchmarkkode, graderingsregler og
  benchmarkdata er uændrede. Råoptagelse og billeder er ikke i repoet.
  Resultatet verificerer adfærd på udviklingsklippet, ikke nøjagtighed på
  uafhængige slag eller fysisk Face Impact.

### Opfølgning: svage og delvist synlige køllemarkører

På samme autoriserede klip er boldudfaldet uændret: én afgang 560→561,
bekræftet ved 562. Lokalt er antallet af adskilte markørkandidater ved
561/564/565/566 forbedret fra 1/3/1/0 til 2/4/2/1. Kandidater er ikke
fysiske identiteter. Pixelstøtte bevarer små eller aflange reflekser,
som konturens rundhed/areal ellers afviser; et konservativt boldundtag
afviser overlappende fragmenter. Én projiceret boldmaske bruges ved
kort post-afgangstab og registreres ikke som en boldobservation.

Fire kandidater ved 564 forankrer et kort lokalt match. Ved 560 og 563
matcher tre observerede dots, og det fjerde punkt estimeres. Ved 561–562
er der for få dots til en robust pose. Dette er image-plane-diagnostik
med lokalt referenceframe, ikke fysisk orientering eller Face Impact.
Det nye resultat kan ikke ændre de rapporterede kontaktkoordinater.

## Real ELP follow-up: stronger observations through departure

An owner-authorized development capture from the camera-fixed Windows build
was replayed through the dashboard analysis on the same bytes before and after.
Ball acquisition and the adjacent departure bracket were unchanged. In the first
frame after initial departure with a rejected full pose, three reflections passed
the configured luminance cutoff and the fourth candidate only appeared at a
lower cutoff. The weaker reflection was on a streak extending from the upper
marker. The partial match now uses the three stronger observations only when
the full fit fails, the partial geometric assignment passes the existing
residual and ambiguity checks, and its missing marker is predicted in the
observed ball region. It does not publish that point as observed. The short
window increased from three to four pose-supported frames, still with only
three observed markers on each of the two post-departure frames. The ball center
at the preceding observation is outside the projected marker quadrilateral, not
a physical impact measurement. No impact in millimetres or exact contact time is
claimed.

The dark export tail contained a single repeated payload already byte-identical
at Python receipt. Its cause upstream of that observation cannot be determined
from this capture. The real-shot path no longer treats repeated payloads as
independent evidence for ball lock, departure or marker identity; legacy
benchmark paths, capture, camera launch, and the detector's ball thresholds are
unchanged. Raw footage and per-frame evidence are kept private.
