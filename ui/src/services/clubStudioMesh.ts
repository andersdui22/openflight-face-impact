import type { ClubStudioMesh, MeshPoint } from '../components/clubStudioPreview';
import { getServerOrigin } from '../utils/serverOrigin';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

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

export type MeshScaleSpan = { endpoints: [MeshPoint, MeshPoint]; measured_mm: number };
export type MeshScaleInput = {
  reference: MeshScaleSpan;
  check: MeshScaleSpan;
  max_error_mm: number;
  confirmed_readings: true;
};
export type MeshScaleReview = {
  mm_per_source_unit: number;
  check_discrepancy_mm: number;
  max_error_mm: number;
  physically_validated: false;
};

export async function reviewLocalClubMeshScale(input: MeshScaleInput): Promise<MeshScaleReview> {
  const response = await setupRequest('club-mesh-scale-review', input);
  return response.json();
}
