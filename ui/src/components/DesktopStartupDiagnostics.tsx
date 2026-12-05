import { useState } from 'react';

export function DesktopStartupDiagnostics() {
  const exportLog = window.openFlightDesktop?.exportStartupDiagnostics;
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  if (!exportLog) return null;

  async function saveDiagnostics() {
    if (!exportLog) return;
    setBusy(true);
    setStatus('');
    try {
      const result = await exportLog();
      if (result === 'saved') setStatus('Startup report saved.');
      if (result === 'unavailable') setStatus('The startup report could not be saved.');
    } catch {
      setStatus('The startup report could not be saved.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="impact-controls" aria-label="Backend startup diagnostics">
      <h2>Backend startup</h2>
      <p>The report shows startup and loopback connection events. It does not contain images or camera identifiers.</p>
      <button type="button" disabled={busy} onClick={() => void saveDiagnostics()}>
        Export startup diagnostics
      </button>
      {status && <p role="status">{status}</p>}
    </section>
  );
}
