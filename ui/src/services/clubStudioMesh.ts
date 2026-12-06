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
  const result: ClubStudioMesh = await response.json();
  if (
    result.vertexRgb &&
    (!Array.isArray(result.vertexRgb) ||
      result.vertexRgb.length !== result.vertices.length ||
      !result.vertexRgb.every(
        (row) => Array.isArray(row) && row.length === 3 && row.every((v) => Number.isInteger(v) && v >= 0 && v <= 255)
      ))
  ) {
    // Appearance has no role in geometry or triangle picking.
    return { ...result, vertexRgb: undefined };
  }
  return result;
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

export type ClubStudioFaceInput = {
  surface: 'planar' | 'curved';
  face_handedness?: 'left' | 'right';
  axes: { centre: MeshPoint; toe: MeshPoint; top: MeshPoint; view_outward: MeshPoint };
  scale: MeshScaleInput;
  fit: MeshPoint[];
  held_out: MeshPoint[];
  confirmed_review: true;
  outline?: { source_sha256: string; perimeter: MeshPoint[] };
};

export type ClubStudioOutlineCandidate = {
  source_sha256: string;
  vertex_count: number;
  surface: ClubStudioFaceInput['surface'];
  proposed_centre_source_xyz: MeshPoint;
  heel_to_toe_chord_mm: number;
  bottom_to_top_chord_mm: number;
  max_perimeter_residual_mm: number;
  physically_validated: false;
};

export type ClubStudioFaceCandidate = {
  surface: ClubStudioFaceInput['surface'];
  axes_in_source_coordinates: [MeshPoint, MeshPoint, MeshPoint];
  anatomical_toe_in_source_coordinates?: MeshPoint;
  fit_count: number;
  held_out_count: number;
  fit_rms_mm: number;
  held_out_max_error_mm: number;
  bulge_radius_mm: number | null;
  roll_radius_mm: number | null;
  max_error_mm: number;
  physically_validated: false;
  outline_review?: ClubStudioOutlineCandidate;
};

export async function reviewLocalClubStudioFace(input: ClubStudioFaceInput): Promise<ClubStudioFaceCandidate> {
  const response = await setupRequest('club-studio-face-review', input);
  return response.json();
}

export type StudioSoleResult = {
  schema: 'openflight-studio-sole-review-v1';
  mesh_sha256: string;
  measurement_frame_id: string;
  face_handedness?: 'left' | 'right' | null;
  triangle_indexes: number[];
  vertex_count: number;
  registration_max_check_mm: number;
  archived: false;
  physically_validated: false;
};

export type StudioSoleEvidence = {
  registration: object;
  measurement_frame_id: string;
  triangle_indexes: number[];
  sole_patch_confirmed: true;
};

export type BoundStudioSole = {
  file: File;
  evidence: StudioSoleEvidence;
  result: StudioSoleResult;
  clubKey: string;
};

async function reviewWithOriginalMesh(
  file: File,
  action: 'club-studio-sole-review' | 'continuous-ground-mesh-replay-review',
  evidence: object
) {
  const format = file.name.split('.').pop()?.toLowerCase();
  if (!format || !['obj', 'stl', 'ply', 'glb', 'gltf'].includes(format)) {
    throw new Error('Choose an original OBJ, STL, PLY, GLB or GLTF mesh.');
  }
  const body = new FormData();
  body.set('mesh', file);
  body.set('evidence', JSON.stringify(evidence));
  const response = await fetch(`${getServerOrigin()}/api/face-impact/camera-setup/${action}?format=${format}`, {
    method: 'POST',
    headers: { 'X-OpenFlight-Camera-Setup': '1' },
    body,
    cache: 'no-store',
  });
  const result = await response.json().catch(() => null);
  if (!response.ok)
    throw new Error(typeof result?.error === 'string' ? result.error : 'Original mesh review unavailable.');
  return result;
}

export async function reviewLocalStudioSole(file: File, evidence: StudioSoleEvidence): Promise<StudioSoleResult> {
  return reviewWithOriginalMesh(file, 'club-studio-sole-review', evidence);
}

export async function reviewLocalGroundMesh(file: File, evidence: object): Promise<unknown> {
  return reviewWithOriginalMesh(file, 'continuous-ground-mesh-replay-review', evidence);
}
