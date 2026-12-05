export type MeshPoint = readonly [number, number, number];
type Triangle = readonly [number, number, number];
export type ClubStudioMesh = {
  vertices: readonly MeshPoint[];
  triangles: readonly Triangle[];
  vertexRgb?: readonly MeshPoint[];
  sourceSha256: string;
  sourceFormat: string;
  units: 'unknown' | 'metres';
  physicallyValidated: false;
};

export type PreviewView = { yaw: number; pitch: number; zoom: number };
export const INITIAL_MESH_VIEW: PreviewView = { yaw: 0, pitch: 0, zoom: 1 };
export const PREVIEW_SIZE = 360;
const MAX_PREVIEW_FACES = 4000;

export type PreviewFace = {
  index: number;
  projected: readonly [MeshPoint, MeshPoint, MeshPoint];
  depth: number;
};

export type MeshPick = {
  triangleIndex: number;
  modelPoint: MeshPoint;
};

export function studioTriangleColor(mesh: ClubStudioMesh, triangle: number): string | undefined {
  const indexes = mesh.triangles[triangle];
  if (!indexes || !mesh.vertexRgb) return undefined;
  const [a, b, c] = indexes.map((index) => mesh.vertexRgb?.[index]);
  if (!a || !b || !c) return undefined;
  const color = a.map((value, channel) => Math.round((value + b[channel] + c[channel]) / 3));
  return `rgb(${color.join(', ')})`;
}

/** The source-space direction toward the orthographic viewer, not a mesh point. */
export function studioViewOutward({ yaw, pitch }: PreviewView): MeshPoint {
  return [-Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
}

export function projectStudioMesh(mesh: ClubStudioMesh, view: PreviewView) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const vertex of mesh.vertices) {
    for (const axis of [0, 1, 2]) {
      min[axis] = Math.min(min[axis], vertex[axis]);
      max[axis] = Math.max(max[axis], vertex[axis]);
    }
  }
  const centre = max.map((maximum, axis) => (maximum + min[axis]) / 2);
  const diameter = Math.hypot(...max.map((maximum, axis) => maximum - min[axis]));
  const scale = ((PREVIEW_SIZE * 0.84) / diameter) * view.zoom;
  const [cy, sy] = [Math.cos(view.yaw), Math.sin(view.yaw)];
  const [cp, sp] = [Math.cos(view.pitch), Math.sin(view.pitch)];
  const project = ([x, y, z]: MeshPoint): MeshPoint => {
    const px = ((x - centre[0]) * cy + (z - centre[2]) * sy) * scale;
    const py = (y - centre[1]) * scale;
    const pz = (-(x - centre[0]) * sy + (z - centre[2]) * cy) * scale;
    return [PREVIEW_SIZE / 2 + px, PREVIEW_SIZE / 2 - (py * cp - pz * sp), py * sp + pz * cp];
  };

  const projected = mesh.vertices.map(project);
  const stride = Math.ceil(mesh.triangles.length / MAX_PREVIEW_FACES);
  const faces: PreviewFace[] = [];
  for (let index = 0; index < mesh.triangles.length; index += stride) {
    const [a, b, c] = mesh.triangles[index];
    const points = [projected[a], projected[b], projected[c]] as const;
    faces.push({
      index,
      projected: points,
      depth: (points[0][2] + points[1][2] + points[2][2]) / 3,
    });
  }
  faces.sort((a, b) => a.depth - b.depth);
  return { faces, projected, project, sampled: stride > 1 };
}

export function pickStudioPoint(
  mesh: ClubStudioMesh,
  projected: readonly MeshPoint[],
  x: number,
  y: number
): MeshPick | null {
  let depth = -Infinity;
  let pick: MeshPick | null = null;
  for (let index = 0; index < mesh.triangles.length; index++) {
    const [i, j, k] = mesh.triangles[index];
    const [a, b, c] = [projected[i], projected[j], projected[k]];
    const cross = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
    if (Math.abs(cross) < 1e-8) continue;
    const u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / cross;
    const v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / cross;
    const w = 1 - u - v;
    if (u < -1e-9 || v < -1e-9 || w < -1e-9) continue;
    const hitDepth = u * a[2] + v * b[2] + w * c[2];
    if (hitDepth <= depth) continue;
    const [p, q, r] = [mesh.vertices[i], mesh.vertices[j], mesh.vertices[k]];
    depth = hitDepth;
    pick = {
      triangleIndex: index,
      modelPoint: [u * p[0] + v * q[0] + w * r[0], u * p[1] + v * q[1] + w * r[1], u * p[2] + v * q[2] + w * r[2]],
    };
  }
  return pick;
}
