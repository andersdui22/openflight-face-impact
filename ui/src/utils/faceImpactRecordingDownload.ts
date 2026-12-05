import { setupRequest } from './faceImpactCameraSetupRequest';
import { getServerOrigin } from './serverOrigin';

function download(href: string, name: string) {
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = name;
  anchor.click();
}

export async function downloadRecordingZip(id: string, interval?: { first: number; last: number }) {
  const response = await setupRequest('continuous-export', { id, ...interval });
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
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' }));
  try {
    download(url, `openflight-shot-${id}.json`);
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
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
