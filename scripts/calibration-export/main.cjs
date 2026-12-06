'use strict';

const {app, BrowserWindow} = require('electron');
const {existsSync, readFileSync} = require('node:fs');
const {join} = require('node:path');
const {pathToFileURL} = require('node:url');
const {selectedStorage, sourceCandidates, saveFitEvidence, writeJson} = require('./storage.cjs');

const config = JSON.parse(readFileSync(join(__dirname, 'export-job.json'), 'utf8').replace(/^\uFEFF/, ''));
app.setPath('userData', config.copy);
app.setPath('sessionData', config.copy);
app.disableHardwareAcceleration();

app.whenReady().then(async () => {
  const window = new BrowserWindow({show: false, webPreferences: {sandbox: true, contextIsolation: true}});
  // Navigate to the authority used by the original UI, but supply inert HTML instead.
  const source = pathToFileURL(config.originalIndex).href;
  window.webContents.session.protocol.handle('file', (request) => new Response(
    request.url === source ? '<!doctype html><meta charset="utf-8"><title>OpenFlight Export</title>' : '',
    {status: request.url === source ? 200 : 404, headers: {'Content-Type': 'text/html'}},
  ));
  window.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  await window.loadURL(source);
  const rows = await window.webContents.executeJavaScript(
    "Object.keys(localStorage).filter((key) => key.startsWith('openflight.face-impact.')).map((key) => [key, localStorage.getItem(key)])",
  );
  const storage = selectedStorage(rows);
  const candidates = sourceCandidates(storage);
  writeJson(join(config.output, 'openflight-calibration.json'), {
    schema: 'openflight-calibration-rescue-v1', reader_installation_backend_sha: config.backendSourceSha ?? null,
    origin_kind: 'openflight-portable-file', storage, metric_impact_admitted: false,
  });
  const evidence = [];
  for (const [i, candidate] of candidates.entries()) {
    let count = null;
    let error = null;
    for (const root of config.recordingRoots) {
      try {
        count = saveFitEvidence(root, candidate, join(config.output, 'fit-evidence', String(i + 1)));
        if (count) break;
      } catch {
        error = 'Original frame evidence was unreadable or failed verification.';
        break;
      }
    }
    evidence.push({
      recording_id: candidate.recording_id, candidate_sha256: candidate.candidate_sha256 ?? null,
      packaged_frames: count ?? 0, status: count ? 'verified_selected_original_payloads' :
        (error || 'No matching verified original frames were found.'),
    });
  }
  writeJson(join(config.output, 'export-result.json'), {selected_keys: Object.keys(storage).length,
    saved_optics_candidates: candidates.length, evidence});
  app.exit(Object.keys(storage).length ? 0 : 3);
}).catch((error) => {
  const output = join(config.output, 'export-error.json');
  if (!existsSync(output)) writeJson(output, {error: error.code || error.name || 'Unknown error'});
  app.exit(1);
});
