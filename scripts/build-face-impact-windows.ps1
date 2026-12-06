# Gate 10: Build an unpackaged portable Electron directory (NOT a release).
# Run from repository root on Windows with Node/npm installed.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$ui = Join-Path $root 'ui'
Push-Location $ui
try {
  npm ci
  if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
  npm run build
  if ($LASTEXITCODE -ne 0) { throw 'npm run build failed' }
} finally { Pop-Location }
$electron = Join-Path $ui 'node_modules/electron/dist'
if (!(Test-Path (Join-Path $electron 'electron.exe'))) {
  # npm installations with restricted lifecycle scripts can skip Electron's
  # postinstall download. Invoke its official install script explicitly.
  Push-Location $ui
  try {
    node node_modules/electron/install.js
    if ($LASTEXITCODE -ne 0) { throw 'Electron runtime installation failed' }
  } finally { Pop-Location }
}
if (!(Test-Path (Join-Path $electron 'electron.exe'))) { throw 'Electron Windows binary missing after install' }
$output = Join-Path $root 'out/OpenFlight-Face-Impact-Windows'
if (Test-Path $output) { Remove-Item $output -Recurse -Force }
New-Item -ItemType Directory -Force -Path $output | Out-Null
Copy-Item (Join-Path $electron '*') $output -Recurse -Force
Rename-Item (Join-Path $output 'electron.exe') 'OpenFlight Face Impact.exe'
$appDir = Join-Path $output 'resources/app'
# A separately built Python backend can be staged for a development-only bundle.
# Never claim hardware validation or silently include an arbitrary executable.
$backendSource = $env:OPENFLIGHT_BACKEND_BUILD_EXE
if ($backendSource) {
  if (!(Test-Path -LiteralPath $backendSource -PathType Leaf)) {
    throw 'OPENFLIGHT_BACKEND_BUILD_EXE must point to an existing backend executable'
  }
  $backendSource = (Resolve-Path -LiteralPath $backendSource).Path
  if ([System.IO.Path]::GetExtension($backendSource).ToLowerInvariant() -ne '.exe') {
    throw 'Backend staging requires an .exe file'
  }
  $backendDir = Join-Path $output 'resources/backend'
  New-Item -ItemType Directory -Force -Path $backendDir | Out-Null
  Copy-Item -LiteralPath $backendSource -Destination (Join-Path $backendDir 'OpenFlightFaceImpactBackend.exe')
  $dependencies = Join-Path (Split-Path -Parent $backendSource) '_internal'
  foreach ($file in @('face_impact_mf.dll', 'cv2/cv2.pyd', 'face_impact_exit_guard.exe')) {
    if (!(Test-Path -LiteralPath (Join-Path $dependencies $file) -PathType Leaf)) {
      throw "Incomplete Python camera backend: missing $file"
    }
  }
  Copy-Item -LiteralPath $dependencies -Destination $backendDir -Recurse
  Get-Content (Join-Path $PSScriptRoot 'Record-with-ELP-camera.cmd') |
    Set-Content (Join-Path $output 'Record with ELP camera.cmd') -Encoding ascii
  $kit = Join-Path $output 'Calibration export'
  New-Item -ItemType Directory -Path $kit | Out-Null
  Copy-Item (Join-Path $PSScriptRoot 'calibration-export/*') -Destination $kit
}

New-Item -ItemType Directory -Force -Path (Join-Path $appDir 'electron') | Out-Null
Copy-Item (Join-Path $ui 'electron/main.js') (Join-Path $appDir 'electron/main.js')
Copy-Item (Join-Path $ui 'electron/resolveTargetUrl.js') (Join-Path $appDir 'electron/resolveTargetUrl.js')
Copy-Item (Join-Path $ui 'electron/backendProcess.js') (Join-Path $appDir 'electron/backendProcess.js')
Copy-Item (Join-Path $ui 'electron/backendStartupLog.js') (Join-Path $appDir 'electron/backendStartupLog.js')
Copy-Item (Join-Path $ui 'electron/windowsExitGuard.js') (Join-Path $appDir 'electron/windowsExitGuard.js')
Copy-Item (Join-Path $ui 'electron/packagedFixtureStart.js') (Join-Path $appDir 'electron/packagedFixtureStart.js')
Copy-Item (Join-Path $ui 'electron/desktopPreload.cjs') (Join-Path $appDir 'electron/desktopPreload.cjs')
Copy-Item (Join-Path $ui 'dist') (Join-Path $appDir 'dist') -Recurse
@'
{"name":"openflight-face-impact-portable","version":"0.0.0-gate10","private":true,"type":"module","main":"electron/main.js"}
'@ | Set-Content -Path (Join-Path $appDir 'package.json') -Encoding utf8
$readme = if ($backendSource) {
@'
OpenFlight Face Impact development-only Windows test bundle (UI + Python backend).
Extract all files to one folder. Close any other OpenFlight instance.
Double-click "Record with ELP camera.cmd". In the left menu, open Settings and
choose Camera setup.
Scan for and select the ELP Media Foundation device, enable physical diagnostics
and select a mode. Use Players and My clubs to choose a profile, then use
Live training to enable automatic shots. Navigation does not stop training.
In Club library, freeze and correct a live image to save a 2D reference.
Use Settings > Calibration to fit optics and link them to the club profile.
Use Export data in Live training for the session evidence ZIP. It contains
saved ball and marker pixels, separate estimates and calibration receipts
when available. Include original clips only if they were retained.
Ordinary diagnostics do not disconnect or change the proven camera mode.
An unavailable arrival timestamp remains unset in an export.
In Settings > Image quality & profiles, Normal Vision uses driver-supported
auto exposure for setup. High Speed Tracking is an advertised-mode starter,
not a verified sensor cadence. The backend runs without radar.
Keep the resources and backend _internal folders intact.
Physical camera operation and impact measurements are not validated by this build.
'@
} else {
@'
Gate 10 development-only Windows portable bundle (UI only).
Double-click OpenFlight Face Impact.exe. No Python backend or physical camera
support is included. Use the complete Windows test bundle to connect a camera.
'@
}
$readme | Set-Content -Path (Join-Path $output 'README.txt') -Encoding utf8
if (!(Test-Path (Join-Path $appDir 'dist/index.html'))) { throw 'Bundled UI missing' }
if (!(Test-Path (Join-Path $appDir 'electron/backendProcess.js'))) { throw 'Bundled backend process module missing' }
if (!(Test-Path (Join-Path $appDir 'electron/backendStartupLog.js'))) { throw 'Bundled startup log module missing' }
if (!(Test-Path (Join-Path $appDir 'electron/windowsExitGuard.js'))) { throw 'Bundled Windows shutdown guard missing' }
if (!(Test-Path (Join-Path $appDir 'electron/packagedFixtureStart.js'))) { throw 'Bundled camera fixture smoke helper missing' }
Write-Host "Portable EXE staged: $output"
