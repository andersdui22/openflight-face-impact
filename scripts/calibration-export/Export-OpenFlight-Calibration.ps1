param(
  [string]$Installation,
  [string]$Destination
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$here = $PSScriptRoot

function Is-PlainItem([string]$Path, [string]$Kind) {
  $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
  if ($null -eq $item -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
  return ($item.PSIsContainer -eq ($Kind -eq 'directory'))
}

function Find-Installations {
  if ($Installation) { return @(Convert-Path -LiteralPath $Installation) }
  $places = @($here, (Split-Path -Parent $here), (Join-Path $HOME 'Downloads'),
    [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('MyDocuments'))
  if ($env:LOCALAPPDATA) {
    $places += Join-Path $env:LOCALAPPDATA 'Programs'
  }
  $find = [Collections.Generic.List[string]]::new()
  foreach ($place in $places) {
    if (!$place -or !(Is-PlainItem $place 'directory')) { continue }
    $find.Add($place)
    foreach ($sub in (Get-ChildItem -LiteralPath $place -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match 'Open.?Flight' -and !( $_.Attributes -band [IO.FileAttributes]::ReparsePoint) })) {
      $find.Add($sub.FullName)
      foreach ($child in (Get-ChildItem -LiteralPath $sub.FullName -Directory -ErrorAction SilentlyContinue |
          Where-Object { $_.Name -match 'Open.?Flight' -and !( $_.Attributes -band [IO.FileAttributes]::ReparsePoint) })) {
        $find.Add($child.FullName)
      }
    }
  }
  return @($find | Select-Object -Unique)
}

function Write-Json([string]$Path, $Value) {
  [IO.File]::WriteAllText($Path, (ConvertTo-Json -InputObject $Value -Depth 20),
    [Text.UTF8Encoding]::new($false))
}

$work = $null
$pending = $null
try {
  if (!$env:APPDATA) { throw 'Windows AppData is unavailable.' }
  if (Get-Process -Name 'OpenFlight Face Impact','OpenFlightFaceImpactBackend' -ErrorAction SilentlyContinue) {
    throw 'Close OpenFlight completely, then double-click the export command again. No files have been changed.'
  }
  $found = @(Find-Installations | Where-Object {
    (Is-PlainItem (Join-Path $_ 'OpenFlight Face Impact.exe') 'file') -and
    (Is-PlainItem (Join-Path $_ 'resources/app/dist/index.html') 'file')
  })
  if (!$found.Count) {
    throw 'OpenFlight was not found. Extract this export kit into the folder containing OpenFlight Face Impact.exe and retry.'
  }
  $roots = @(Join-Path $HOME '.config/openflight/profiles.face-impact.recordings')
  if ($env:OPENFLIGHT_PROFILES_PATH) {
    $roots += [IO.Path]::ChangeExtension($env:OPENFLIGHT_PROFILES_PATH, '.face-impact.recordings')
  }
  $storageRoots = @($env:APPDATA, $env:LOCALAPPDATA) | Where-Object { $_ } | Select-Object -Unique
  $stores = @(
    foreach ($root in $storageRoots) {
      foreach ($name in @('openflight-face-impact-portable', 'OpenFlight Face Impact', 'openflight-face-impact')) {
        $profile = Join-Path $root $name
        $local = Join-Path $profile 'Local Storage'
        $store = Join-Path $local 'leveldb'
        if ((Is-PlainItem $profile 'directory') -and (Is-PlainItem $local 'directory') -and
            (Is-PlainItem $store 'directory') -and (Is-PlainItem (Join-Path $store 'CURRENT') 'file')) {
          $store
        }
      }
    }
  )
  if (!$stores.Count) {
    throw 'No saved OpenFlight desktop profile was found in the known AppData locations. The tool has not changed your files.'
  }
  $portable = $found[0]
  $work = Join-Path ([IO.Path]::GetTempPath()) ('OpenFlight-Calibration-' + [Guid]::NewGuid().ToString('N'))
  $runtime = Join-Path $work 'renderer'
  $appCopy = Join-Path $runtime 'resources/app'
  $export = Join-Path $work 'export'
  New-Item -ItemType Directory -Path $appCopy,$export -Force | Out-Null
  $exe = Join-Path $runtime 'OpenFlight Face Impact.exe'
  # Electron receives a new, inert resources/app and only needs its root runtime files.
  Get-ChildItem -LiteralPath $portable -File | Where-Object {
    $_.Name -eq 'OpenFlight Face Impact.exe' -or
      $_.Extension -in @('.dll', '.pak', '.bin', '.dat') -or $_.Name -eq 'vk_swiftshader_icd.json'
  } | Where-Object { Is-PlainItem $_.FullName 'file' } | Copy-Item -Destination $runtime
  $locales = Join-Path $portable 'locales'
  if (Is-PlainItem $locales 'directory') {
    $destLocales = Join-Path $runtime 'locales'
    New-Item -ItemType Directory -Path $destLocales | Out-Null
    foreach ($lang in (Get-ChildItem -LiteralPath $locales -Filter '*.pak' -File)) {
      if (Is-PlainItem $lang.FullName 'file') { Copy-Item -LiteralPath $lang.FullName -Destination $destLocales }
    }
  }
  foreach ($name in @('main.cjs', 'storage.cjs')) {
    Copy-Item -LiteralPath (Join-Path $here $name) -Destination $appCopy
  }
  Write-Json (Join-Path $appCopy 'package.json') @{name='openflight-calibration-rescue'; version='1.0.0'; main='main.cjs'}
  $success = 0
  $candidates = 0
  $attempt = 0
  $dig = Join-Path $portable 'resources/backend/_internal/face-impact-source-sha.txt'
  $sha = if (Is-PlainItem $dig 'file') { ([IO.File]::ReadAllText($dig)).Trim() } else { '' }
  if ($sha -notmatch '^[0-9a-f]{40}$') { $sha = $null }
  foreach ($store in $stores) {
    $attempt += 1
    $sandbox = Join-Path $work "state-$attempt"
    $stateCopy = Join-Path $sandbox 'Local Storage/leveldb'
    $result = Join-Path $export "profile-$attempt"
    New-Item -ItemType Directory -Path $stateCopy,$result -Force | Out-Null
    foreach ($record in (Get-ChildItem -LiteralPath $store -File)) {
      if ($record.Name -match '^(CURRENT|MANIFEST-[0-9]+|[0-9]+\.(ldb|sst|log))$' -and
          (Is-PlainItem $record.FullName 'file')) {
        Copy-Item -LiteralPath $record.FullName -Destination $stateCopy
      }
    }
    $job = Join-Path $appCopy 'export-job.json'
    Write-Json $job @{copy=$sandbox; output=$result; originalIndex=(Join-Path $portable 'resources/app/dist/index.html');
      backendSourceSha=$sha; recordingRoots=$roots}
    $child = Start-Process -FilePath $exe -WorkingDirectory $runtime -WindowStyle Hidden -PassThru
    if (!$child.WaitForExit(60000)) {
      Stop-Process -Id $child.Id
      throw 'The isolated export reader did not finish in 60 seconds. OpenFlight originals were not used for writes.'
    }
    if ($child.ExitCode -ne 0) {
      Remove-Item -LiteralPath $result -Recurse -Force
      continue
    }
    $count = Get-Content -LiteralPath (Join-Path $result 'export-result.json') -Raw | ConvertFrom-Json
    $success += 1
    $candidates += $count.saved_optics_candidates
  }
  if (!$success) { throw 'No OpenFlight profile data could be read from the isolated copies. Original files are unchanged.' }
  if (!$Destination) {
    $Destination = [Environment]::GetFolderPath('DesktopDirectory')
    if (!$Destination -or !(Test-Path -LiteralPath $Destination -PathType Container)) { $Destination = $HOME }
  }
  $Destination = Convert-Path -LiteralPath $Destination
  $zip = Join-Path $Destination ('OpenFlight-Calibration-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' +
    [Guid]::NewGuid().ToString('N').Substring(0,8) + '.zip')
  $pending = "$zip.partial"
  $lines = foreach ($file in (Get-ChildItem -LiteralPath $export -File -Recurse | Sort-Object FullName)) {
    $name = $file.FullName.Substring($export.Length + 1).Replace('\','/')
    '{0}  {1}' -f (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant(),$name
  }
  [IO.File]::WriteAllLines((Join-Path $export 'SHA256SUMS.txt'), [string[]]$lines, [Text.Encoding]::ASCII)
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [IO.Compression.ZipFile]::CreateFromDirectory($export, $pending, [IO.Compression.CompressionLevel]::Optimal, $false)
  [IO.File]::Move($pending, $zip)
  $pending = $null
  Write-Host "Saved: $zip"
  Write-Host "Saved optics candidates: $candidates"
  if (!$candidates) { Write-Warning 'No stored checkerboard fit was found. Keep the existing installation and original calibration recordings.' }
  Write-Host 'No data was uploaded. Original OpenFlight data and installations were left unchanged.'
} catch {
  Write-Host ("Export failed: " + $_.Exception.Message) -ForegroundColor Red
  exit 1
} finally {
  if ($work -and (Test-Path -LiteralPath $work)) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
  if ($pending -and (Test-Path -LiteralPath $pending)) { Remove-Item -LiteralPath $pending -Force -ErrorAction SilentlyContinue }
}
