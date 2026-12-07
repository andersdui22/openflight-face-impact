import { setupRequest } from './faceImpactCameraSetupRequest';
import { getServerOrigin } from './serverOrigin';

function download(href: string, name: string) {
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = name;
  anchor.click();
}

function downloadJson(value: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + '\n'], { type: 'application/json' }));
  try {
    download(url, name);
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export async function uploadOriginalRecording(file: File) {
  const maximum = 2 * 1024 ** 3 + 40 * 1024 ** 2;
  if (!file.name.toLowerCase().endsWith('.zip') || !file.size || file.size > maximum) {
    throw new Error('Choose an original OpenFlight recording ZIP up to 2 GiB plus its manifest.');
  }
  const origin = new URL(getServerOrigin());
  if (
    origin.protocol !== 'http:' ||
    !['127.0.0.1', 'localhost'].includes(origin.hostname) ||
    origin.port !== '8080' ||
    origin.username ||
    origin.password
  ) {
    throw new Error('Original footage is only imported into this app’s local backend.');
  }
  const response = await fetch(`${origin.origin}/api/face-impact/camera-setup/continuous-original-import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/zip', 'X-OpenFlight-Camera-Setup': '1' },
    body: file,
  });
  const reply = await response.json().catch(() => null);
  if (!response.ok) throw new Error(reply?.error ?? 'Original recording import unavailable.');
  if (!/^[a-f0-9]{32}$/.test(reply?.recording_id) || !Number.isInteger(reply?.frames) || reply.frames < 1) {
    throw new Error('The saved original recording could not be identified.');
  }
  return reply as { recording_id: string; frames: number };
}

export async function downloadRecordingZip(
  id: string,
  interval?: { first: number; last: number },
  calibrationDiagnostics?: Record<string, unknown>
) {
  const response = await setupRequest('continuous-export', {
    id,
    ...interval,
    ...(calibrationDiagnostics && { calibration_diagnostics: calibrationDiagnostics }),
  });
  const result = await response.json();
  if (
    typeof result.download !== 'string' ||
    !/^\/api\/face-impact\/camera-setup\/continuous-download\/[a-zA-Z0-9_-]+$/.test(result.download)
  )
    throw new Error('The local recording download is unavailable.');
  download(`${getServerOrigin()}${result.download}`, '');
}

export function downloadShotMetadata(evidence: { shot_id?: string }) {
  const id = /^[a-f0-9]{32}$/.test(evidence.shot_id ?? '') ? evidence.shot_id : 'latest';
  const data = {
    schema: 'openflight-latest-shot-export-v1',
    native_media_included: false,
    note: 'Tracking evidence is not a verified sensor timestamp or physical contact measurement.',
    evidence,
  };
  downloadJson(data, `openflight-shot-${id}.json`);
}

export async function downloadLiveRunDiagnostics(runId: string) {
  const response = await setupRequest('continuous-live-run-diagnostics', { run_id: runId });
  const data = await response.json();
  if (
    !/^[a-f0-9]{32}$/.test(runId) ||
    data?.schema !== 'openflight-live-run-diagnostics-v1' ||
    data.run_id !== runId ||
    data.native_media_included !== false ||
    data.sensor_timing_verified !== false
  )
    throw new Error('The diagnostic export did not match the selected run.');
  downloadJson(data, `openflight-run-diagnostics-${runId}.json`);
}

export async function downloadLiveResultsCsv(sessionId: string, shotIds?: string[]) {
  const response = await setupRequest('continuous-live-results-csv', { session_id: sessionId, shot_ids: shotIds });
  if (!response.headers.get('Content-Type')?.toLowerCase().startsWith('text/csv')) {
    throw new Error('The local results export did not return a CSV.');
  }
  const url = URL.createObjectURL(await response.blob());
  const safeId = /^[a-f0-9]{32}$/.test(sessionId) ? sessionId : 'session';
  try {
    download(url, `openflight-${shotIds ? 'selected-shots' : 'session-results'}-${safeId}.csv`);
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export async function downloadLiveSessionBundle(sessionId: string, includeOriginals: boolean, shotIds?: string[]) {
  const response = await setupRequest('continuous-live-session-export', {
    session_id: sessionId,
    include_originals: includeOriginals,
    shot_ids: shotIds,
  });
  const result = await response.json();
  if (
    typeof result.download !== 'string' ||
    !/^\/api\/face-impact\/camera-setup\/continuous-download\/[a-zA-Z0-9_-]+$/.test(result.download)
  ) {
    throw new Error('The local session export is unavailable.');
  }
  download(`${getServerOrigin()}${result.download}`, '');
}

export async function downloadLiveDiagnosticBundle(runId: string, includeOriginals: boolean) {
  if (!/^[a-f0-9]{32}$/.test(runId)) throw new Error('The run to export could not be identified.');
  const result = await (
    await setupRequest('continuous-live-diagnostic-bundle', {
      run_id: runId,
      include_originals: includeOriginals,
      include_session_results: true,
    })
  ).json();
  if (
    typeof result.download !== 'string' ||
    !/^\/api\/face-impact\/camera-setup\/continuous-download\/[a-zA-Z0-9_-]+$/.test(result.download)
  ) {
    throw new Error('The local diagnostic ZIP is unavailable.');
  }
  download(`${getServerOrigin()}${result.download}`, '');
}
