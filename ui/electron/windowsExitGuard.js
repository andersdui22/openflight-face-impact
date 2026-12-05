// Last resort after this instance's owned backend has exited. The retained
// Windows process handle identifies this exact GUI even if a PID is reused.
import { spawn } from 'node:child_process';
import { join } from 'node:path';

const command = `
$ErrorActionPreference = 'Stop'
$parent = [Diagnostics.Process]::GetProcessById([int]$env:OPENFLIGHT_EXIT_PARENT)
if ($parent.MainModule.FileName -ine $env:OPENFLIGHT_EXIT_IMAGE) { exit 1 }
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
[Console]::WriteLine('OPENFLIGHT_GUARD_READY')
if ([Console]::ReadLine() -cne 'arm') { exit 0 }
if ($parent.WaitForExit(5000)) { exit 0 }
try {
  $row = @{at=[DateTime]::UtcNow.ToString('o');event='desktop-exit-watchdog-enforced';gui_pid=$parent.Id} | ConvertTo-Json -Compress
  [IO.File]::AppendAllText($env:OPENFLIGHT_EXIT_LOG, $row + [Environment]::NewLine)
} catch { }
if (![OpenFlightExit]::TerminateProcess($handle, 0) -and !$parent.HasExited) { exit 1 }
`;

export function armWindowsExitGuard({ imagePath, logPath, launch = spawn, timeoutMs = 3500 }) {
  return new Promise((resolve) => {
    let child;
    try {
      child = launch(
        join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'),
        ['-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(command, 'utf16le').toString('base64')],
        {
          stdio: ['pipe', 'pipe', 'ignore'], detached: true, windowsHide: true,
          env: {
            ...process.env, OPENFLIGHT_EXIT_PARENT: String(process.pid), OPENFLIGHT_EXIT_IMAGE: imagePath,
            OPENFLIGHT_EXIT_LOG: logPath,
          },
        },
      );
    } catch {
      resolve(false);
      return;
    }
    let handshakeStarted = false;
    let settled = false;
    let output = '';
    const finish = (ok) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (!ok) child.stdin.destroy();
      child.stdout.destroy();
      child.unref();
      resolve(ok);
    };
    const timer = setTimeout(() => finish(false), timeoutMs);
    child.once('error', () => finish(false));
    child.once('exit', () => finish(false));
    child.stdin.once('error', () => finish(false));
    child.stdout.on('data', (data) => {
      output = (output + data).slice(-256);
      if (output.includes('OPENFLIGHT_GUARD_READY') && !settled && !handshakeStarted) {
        handshakeStarted = true;
        child.stdin.end('arm\n', () => finish(true));
      }
    });
  });
}
