// Last resort after this instance's owned backend has exited. The retained
// Windows process handle identifies this exact GUI even if a PID is reused.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const command = `
$ErrorActionPreference = 'Stop'
$directory = $env:OPENFLIGHT_EXIT_HANDSHAKE
try {
$parent = [Diagnostics.Process]::GetProcessById([int]$env:OPENFLIGHT_EXIT_PARENT)
if ($parent.MainModule.FileName -ine $env:OPENFLIGHT_EXIT_IMAGE) { throw 'Owned GUI executable did not match' }
$handle = $parent.Handle
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class OpenFlightExit {
  [DllImport("kernel32.dll", SetLastError = true)]
  [return: MarshalAs(UnmanagedType.Bool)]
  public static extern bool TerminateProcess(IntPtr process, uint code);
}
'@
[IO.File]::WriteAllText((Join-Path $directory 'ready'), 'ready')
$armingDeadline = [DateTime]::UtcNow.AddSeconds(5)
$arm = Join-Path $directory 'arm'
while (![IO.File]::Exists($arm)) {
  if ([DateTime]::UtcNow -ge $armingDeadline -or $parent.HasExited) { exit 0 }
  Start-Sleep -Milliseconds 25
}
if ($parent.WaitForExit(5000)) { exit 0 }
try {
  $row = @{at=[DateTime]::UtcNow.ToString('o');event='desktop-exit-watchdog-enforced';gui_pid=$parent.Id} | ConvertTo-Json -Compress
  [IO.File]::AppendAllText($env:OPENFLIGHT_EXIT_LOG, $row + [Environment]::NewLine)
} catch { }
if (![OpenFlightExit]::TerminateProcess($handle, 0) -and !$parent.HasExited) { exit 1 }
} catch {
  $row = @{at=[DateTime]::UtcNow.ToString('o');event='desktop-exit-watchdog-error';error=$_.Exception.Message} | ConvertTo-Json -Compress
  [IO.File]::AppendAllText($env:OPENFLIGHT_EXIT_LOG, $row + [Environment]::NewLine)
  exit 1
} finally {
  Remove-Item -LiteralPath $directory -Recurse -Force -ErrorAction SilentlyContinue
}
`;

export function armWindowsExitGuard({ imagePath, logPath, onFailure = () => {}, launch = spawn, timeoutMs = 3500 }) {
  return new Promise((resolve) => {
    let child;
    let handshake;
    try {
      handshake = mkdtempSync(join(tmpdir(), 'openflight-close-'));
      child = launch(
        join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'),
        ['-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(command, 'utf16le').toString('base64')],
        {
          stdio: ['ignore', 'ignore', 'pipe'], detached: true, windowsHide: true,
          env: {
            ...process.env, OPENFLIGHT_EXIT_PARENT: String(process.pid), OPENFLIGHT_EXIT_IMAGE: imagePath,
            OPENFLIGHT_EXIT_LOG: logPath, OPENFLIGHT_EXIT_HANDSHAKE: handshake,
          },
        },
      );
    } catch (error) {
      if (handshake) rmSync(handshake, { recursive: true, force: true });
      onFailure(String(error));
      resolve(false);
      return;
    }
    let settled = false;
    let standardError = '';
    child.stderr?.setEncoding('utf8');
    child.stderr?.on('data', (data) => { standardError = (standardError + data).slice(-600); });
    const finish = (ok) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      clearInterval(poll);
      child.stderr?.destroy();
      if (!ok) {
        rmSync(handshake, { recursive: true, force: true });
        if (standardError.trim()) onFailure(standardError.trim());
      }
      child.unref();
      resolve(ok);
    };
    const timer = setTimeout(() => finish(false), timeoutMs);
    const poll = setInterval(() => {
      if (!existsSync(join(handshake, 'ready'))) return;
      try {
        writeFileSync(join(handshake, 'arm'), 'arm', { flag: 'wx' });
        finish(true);
      } catch {
        finish(false);
      }
    }, 25);
    child.once('error', () => finish(false));
    child.once('close', () => finish(false));
  });
}
