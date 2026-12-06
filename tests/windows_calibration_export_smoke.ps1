param([string]$Portable = 'out/OpenFlight-Face-Impact-Windows')
$ErrorActionPreference = 'Stop'
$root = Join-Path ([IO.Path]::GetTempPath()) "openflight-calibration-fixture-$([guid]::NewGuid().ToString('N'))"
$profileEnv = $env:OPENFLIGHT_PROFILES_PATH
$appdata = $env:APPDATA
$localappdata = $env:LOCALAPPDATA
try {
  $original = Convert-Path -LiteralPath $Portable
  $fixture = Join-Path $root 'OpenFlight Fixture'
  $ui = Join-Path $fixture 'resources/app/dist'
  $store = Join-Path $root 'Roaming/openflight-face-impact-portable'
  $backendProfile = Join-Path $root 'backend/profiles.json'
  $clip = Join-Path $root 'backend/profiles.face-impact.recordings/board-test'
  $downloads = Join-Path $root 'downloads'
  New-Item -ItemType Directory -Force -Path $ui,$store,$clip,$downloads | Out-Null
  $env:APPDATA = Join-Path $root 'Roaming'
  $env:LOCALAPPDATA = Join-Path $root 'Local'
  $env:OPENFLIGHT_PROFILES_PATH = $backendProfile
  Get-ChildItem -LiteralPath $original -File | Copy-Item -Destination $fixture
  Copy-Item -LiteralPath (Join-Path $original 'locales') -Destination $fixture -Recurse
  $exe = Join-Path $fixture 'OpenFlight Face Impact.exe'
  $appPath = Split-Path -Parent $ui
  '{"name":"openflight-face-impact-portable","version":"1.0.0","main":"seed.cjs"}' |
    Set-Content -LiteralPath (Join-Path $appPath 'package.json') -Encoding ascii
  @'
const {app, BrowserWindow} = require('electron');
const {join} = require('node:path');
app.setPath('userData', join(process.env.APPDATA, 'openflight-face-impact-portable'));
app.whenReady().then(async () => {
  const window = new BrowserWindow({show: false});
  await window.loadFile(join(__dirname, 'dist/index.html'));
  await window.webContents.executeJavaScript(`
    localStorage.setItem('test-secret-unrelated', 'must-not-export');
    localStorage.setItem('openflight.face-impact.camera-identity', 'elp-fixture');
    localStorage.setItem('openflight.face-impact.player-club-profiles.v2',
      JSON.stringify({players:[{id:'p',name:'Fixture'}],profiles:[{
        id:'c',playerId:'p',club:'8 Iron Fixture',mode:{width:640,height:480,pixel_format:'NV12'},
        reference_px:[[1,2],[5,4],[6,9],[7,10]], camera_identity:'elp-fixture',
        calibration_json:JSON.stringify({schema:'openflight-real-shot-calibration-candidate-v1',
          recording_id:'board-test',camera_identity:'elp-fixture',mode:{width:640,height:480,pixel_format:'NV12'},
          optics:{camera_matrix:[[840,0,320],[0,842,240],[0,0,1]],distortion:[0,0,0,0,0]},
          fit_images:[{index:0,sha256:'039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81'}],
          validation_images:[{index:1,sha256:'787c798e39a5bc1910355bae6d0cd87a36b2e10fd0202a83e3bb6b005da83472'}]}),
        retained_live_measurements:{ball_radius_mm:20.25},
        recorded_surface_reviews:[{schema:'openflight-saved-recorded-surface-review-v1',
          recordingId:'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', profileBindingSha256:'c'.repeat(64),
          surface:'curved',handedness:'right',fitIndexes:[0,1,2],checkIndexes:[3,4],
          independentSurfaceErrorMm:0.1,independentScaleErrorMm:0.2,
          physicallyValidated:false,metricImpactReady:false}],
      }]}));
  `);
  window.webContents.session.flushStorageData();
  app.quit();
}).catch(() => app.exit(1));
'@ | Set-Content -LiteralPath (Join-Path $appPath 'seed.cjs') -Encoding utf8
  '<!doctype html><title>Synthetic OpenFlight Profile</title>' | Set-Content -LiteralPath (Join-Path $ui 'index.html') -Encoding ascii
  '{"schema":"openflight-continuous-v1","capture_purpose":"optics_checkerboard","id":"board-test","identity":{"opened":"elp-fixture"},"mode":{"width":640,"height":480,"pixel_format":"NV12"}}' |
    Set-Content -LiteralPath (Join-Path $clip 'recording.json') -Encoding ascii
  [IO.File]::WriteAllBytes((Join-Path $clip 'frames.bin'), [byte[]](1,2,3,4,5,6))
  @(
    '{"index":0,"offset":0,"size":3,"sha256":"039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81"}',
    '{"index":1,"offset":3,"size":3,"sha256":"787c798e39a5bc1910355bae6d0cd87a36b2e10fd0202a83e3bb6b005da83472"}'
  ) | Set-Content -LiteralPath (Join-Path $clip 'frames.jsonl') -Encoding ascii
  $seed = Start-Process -FilePath $exe -WorkingDirectory $fixture -WindowStyle Hidden -PassThru
  if (!$seed.WaitForExit(30000)) { Stop-Process -Id $seed.Id; throw 'Seed window did not finish' }
  if ($seed.ExitCode -ne 0) { throw 'Seed window failed' }
  function SourceHashes {
    @(Get-ChildItem -LiteralPath $store,$clip -File -Recurse |
      ForEach-Object { "$($_.FullName) $((Get-FileHash -LiteralPath $_.FullName).Hash)" } |
      Sort-Object)
  }
  $before = SourceHashes
  powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File './scripts/calibration-export/Export-OpenFlight-Calibration.ps1' -Installation $fixture -Destination $downloads
  if ($LASTEXITCODE -ne 0) { throw 'Calibration export failed' }
  if (Compare-Object $before (SourceHashes)) { throw 'Export modified an original file' }
  $zip = @(Get-ChildItem -LiteralPath $downloads -Filter '*.zip')
  if ($zip.Count -ne 1) { throw 'Expected one ZIP' }
  $extracted = Join-Path $root 'unpacked'
  Expand-Archive -LiteralPath $zip[0].FullName -DestinationPath $extracted
  $recovered = Join-Path $extracted 'profile-1/openflight-calibration.json'
  $raw = Get-Content -LiteralPath $recovered -Raw
  $saved = $raw | ConvertFrom-Json
  $club = $saved.storage.'openflight.face-impact.player-club-profiles.v2'.profiles[0]
  $fit = $club.calibration_json | ConvertFrom-Json
  if ($raw.Contains('must-not-export') -or $fit.optics.camera_matrix[0][0] -ne 840 -or
      $club.retained_live_measurements.ball_radius_mm -ne 20.25 -or $saved.metric_impact_admitted) {
    throw 'Wrong scope or missing recovered optics'
  }
  $surface = $club.recorded_surface_reviews[0]
  if ($surface.recordingId -ne 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb' -or
      $surface.physicallyValidated -cne $false -or $surface.metricImpactReady -cne $false) {
    throw 'Saved surface review was not preserved as review-only'
  }
  $report = Get-Content -LiteralPath (Join-Path $extracted 'profile-1/export-result.json') -Raw | ConvertFrom-Json
  if ($report.evidence[0].packaged_frames -ne 2) { throw 'Exact selected frame evidence was not exported' }
  foreach ($line in (Get-Content -LiteralPath (Join-Path $extracted 'SHA256SUMS.txt'))) {
    $expected,$file = $line -split '  ',2
    if ((Get-FileHash -LiteralPath (Join-Path $extracted $file)).Hash -ne $expected) { throw 'Invalid checksum' }
  }
  Write-Host 'Exported exact synthetic optics and two original frame payloads; all inputs unchanged.'
} finally {
  $env:OPENFLIGHT_PROFILES_PATH = $profileEnv
  $env:APPDATA = $appdata
  $env:LOCALAPPDATA = $localappdata
  Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}
