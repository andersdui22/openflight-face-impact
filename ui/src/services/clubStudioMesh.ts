import type { ClubStudioMesh } from '../components/clubStudioPreview';
import { getServerOrigin } from '../utils/serverOrigin';

export async function loadLocalClubMesh(file: File): Promise<ClubStudioMesh> {
  const format = file.name.split('.').pop()?.toLowerCase();
  if (!format || !['obj', 'stl', 'ply', 'glb', 'gltf'].includes(format)) {
    throw new Error('Choose OBJ, STL, PLY, GLB or GLTF');
  }
  const response = await fetch(`${getServerOrigin()}/api/face-impact/camera-setup/club-mesh-preview?format=${format}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream', 'X-OpenFlight-Camera-Setup': '1' },
    body: file,
    cache: 'no-store',
  });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(typeof result?.error === 'string' ? result.error : 'Local mesh preview unavailable');
  }
  return response.json();
}
