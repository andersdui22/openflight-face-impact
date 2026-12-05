param(
  [Parameter(Mandatory)] [string] $EvidenceDirectory,
  [switch] $WithBackend,
  [string] $UsbFixtureExecutable
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Resolve-Path (Join-Path $root 'out/OpenFlight-Face-Impact-Windows/OpenFlight Face Impact.exe')
New-Item -ItemType Directory -Force -Path $EvidenceDirectory | Out-Null
$env:OPENFLIGHT_GATE11_SMOKE = '1'
$env:OPENFLIGHT_GATE11_EXPECT_BACKEND = if ($WithBackend) { '1' } else { '0' }
$env:OPENFLIGHT_PROFILES_PATH = Join-Path $EvidenceDirectory 'smoke-profiles.json'
# Exercise resource discovery. An inherited override could mask a missing bundle.
Remove-Item Env:OPENFLIGHT_BACKEND_EXECUTABLE -ErrorAction SilentlyContinue

function Wait-BackendPortReleased {
  $deadline = [DateTime]::UtcNow.AddSeconds(10)
  while (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue) {
    if ([DateTime]::UtcNow -ge $deadline) { throw 'Port 8080 still has a listener' }
    Start-Sleep -Milliseconds 200
  }
}

Wait-BackendPortReleased
if ($UsbFixtureExecutable) {
  if (!$WithBackend) { throw 'USB fixture smoke requires the backend' }
  $env:OPENFLIGHT_BACKEND_EXECUTABLE = (Resolve-Path $UsbFixtureExecutable).Path
  $env:OPENFLIGHT_GATE11_USB_FIXTURE = '1'
}
$closeModes = if ($WithBackend -and !$UsbFixtureExecutable) { @('internal', 'window', 'backend-loss', 'window') } else { @('internal') }
for ($launch = 1; $launch -le $closeModes.Count; $launch++) {
  $env:OPENFLIGHT_GATE11_SCREENSHOT = Join-Path $EvidenceDirectory "dashboard-$launch.png"
  $env:OPENFLIGHT_GATE11_RESULT = Join-Path $EvidenceDirectory "result-$launch.json"
  $env:OPENFLIGHT_GATE11_STARTUP_LOG = Join-Path $EvidenceDirectory "startup-$launch.jsonl"
  $closeMode = $closeModes[$launch - 1]
  $env:OPENFLIGHT_GATE11_CLOSE_MODE = $closeMode
  $env:OPENFLIGHT_GATE11_EXPECT_SAVED_SESSION = if ($launch -gt 1) { '1' } else { '0' }
  $env:OPENFLIGHT_GATE11_EXPECT_REJECTED_SHOT = if ($launch -eq 4) { '1' } else { '0' }
  $exerciseExitFallback = $launch -eq 4 -and $WithBackend -and !$UsbFixtureExecutable
  $env:OPENFLIGHT_GATE11_TEST_EXIT_FALLBACK = if ($exerciseExitFallback) { '1' } else { '0' }

  $cameraLauncher = $launch -eq 1 -and $WithBackend -and !$UsbFixtureExecutable
  if ($cameraLauncher) {
    $process = Start-Process -FilePath $env:ComSpec -WorkingDirectory (Split-Path -Parent $exe) -ArgumentList '/d /c call "Record with ELP camera.cmd"' -PassThru
  } else {
    $process = Start-Process -FilePath $exe -PassThru
  }
  try {
    if ($cameraLauncher) {
      $deadline = [DateTime]::UtcNow.AddSeconds(25)
      while ($true) {
        try {
          $inventory = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/api/face-impact/camera-setup/inventory' -Method Post `
            -Headers @{'X-OpenFlight-Camera-Setup'='1'} -ContentType 'application/json' -Body '{}' -TimeoutSec 2
          break
        } catch {
          if ($process.HasExited -or [DateTime]::UtcNow -ge $deadline) { throw }
          Start-Sleep -Milliseconds 250
        }
      }
      if ($null -eq $inventory.devices -or $inventory.fixture_identity -ne 'fixture:camera-setup-v1') {
        throw 'ELP launcher did not expose the real Windows inventory endpoint'
      }
      Write-Host "ELP launcher: Media Foundation inventory returned $(@($inventory.devices).Count) devices; none opened."
    }
    if (!$process.WaitForExit(90000)) { throw 'Packaged Electron smoke timed out' }
    if ($process.ExitCode -ne 0) { throw "Packaged Electron exited with $($process.ExitCode)" }
    $result = Get-Content -LiteralPath $env:OPENFLIGHT_GATE11_RESULT -Raw | ConvertFrom-Json
    if (!$result.ok) { throw "Packaged Electron smoke failed: $($result.error)" }
    if ($result.groups -ne 6 -or $result.pages -ne 13 -or $result.backend_ready -ne $WithBackend.IsPresent -or
        $result.restored_session -ne ($launch -gt 1) -or $result.exported_session -ne ($launch -gt 1) -or
        $result.restored_rejection -ne ($launch -eq 4) -or [bool]$result.recording_import -ne ($launch -eq 4) -or $result.close_mode -ne $closeMode -or
        $result.reconnected -ne ($WithBackend -and $launch -eq 1) -or
        $result.colored_ply_checked -ne $cameraLauncher -or
        $result.usb_fixture -ne [bool]$UsbFixtureExecutable -or [bool]$result.original_zip_import -ne $cameraLauncher) {
      throw 'Unexpected dashboard or backend state'
    }
    if (!(Test-Path -LiteralPath $env:OPENFLIGHT_GATE11_SCREENSHOT)) { throw 'Missing dashboard screenshot' }
    if ($exerciseExitFallback -and !$result.desktop_exit_fallback) {
      throw 'Expected bounded desktop exit after confirmed backend release'
    }
    if ($exerciseExitFallback -and !(Select-String -LiteralPath $env:OPENFLIGHT_GATE11_STARTUP_LOG -Pattern 'desktop-exit-watchdog-enforced' -Quiet)) {
      throw 'Expected independent Windows process guard to exit a blocked Electron loop'
    }
    $expectedExitMode = if ($exerciseExitFallback) { 'fallback' } else { 'explicit' }
    if ($WithBackend -and $result.desktop_exit_mode -ne $expectedExitMode) {
      throw "Expected a verified terminal exit after owned backend release; got $($result.desktop_exit_mode)"
    }
    if ($WithBackend) {
      $expectedShutdown = if ($closeMode -eq 'backend-loss') { 'already-exited' } else { 'graceful' }
      if ($result.backend_shutdown -ne $expectedShutdown) {
        throw "Backend shutdown for ${closeMode}: expected $expectedShutdown, got $($result.backend_shutdown)"
      }
      if (Get-Process -Id $result.backend_pid -ErrorAction SilentlyContinue) { throw 'Owned backend process still running' }
    }
    Wait-BackendPortReleased
    Write-Host "Packaged Electron launch ${launch}: six menu groups and thirteen desktop pages, mock backend ready=$($result.backend_ready), $($result.camera), restored session=$($result.restored_session), exported session=$($result.exported_session), reconnected=$($result.reconnected), original PLY colors checked=$($result.colored_ply_checked), close=$closeMode, desktop exit fallback=$($result.desktop_exit_fallback), backend shutdown=$($result.backend_shutdown), port 8080 released."
  } finally {
    if (!$process.HasExited) {
      if (Test-Path -LiteralPath $env:OPENFLIGHT_GATE11_STARTUP_LOG) {
        Get-Content -LiteralPath $env:OPENFLIGHT_GATE11_STARTUP_LOG -Tail 40
      }
      taskkill.exe /PID $process.Id /T /F
    }
    $process.Dispose()
  }
}
