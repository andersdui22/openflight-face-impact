import { getServerOrigin } from './serverOrigin';

export async function setupRequest(action: string, data: object = {}) {
  const response = await fetch(`${getServerOrigin()}/api/face-impact/camera-setup/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-OpenFlight-Camera-Setup': '1' },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(error?.error ?? 'Camera setup unavailable');
  }
  return response;
}
