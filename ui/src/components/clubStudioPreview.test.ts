import { describe, expect, it } from 'vitest';

import {
  INITIAL_MESH_VIEW,
  pickStudioPoint,
  projectStudioMesh,
  studioTriangleColor,
  studioViewOutward,
  type ClubStudioMesh,
  type MeshPoint,
} from './clubStudioPreview';

const mesh: ClubStudioMesh = {
  vertices: [
    [0, 0, 0],
    [2, 0, 0],
    [0, 3, 0],
  ],
  triangles: [[0, 1, 2]],
  sourceSha256: 'a'.repeat(64),
  sourceFormat: 'obj',
  units: 'unknown',
  physicallyValidated: false,
};

describe('Club Studio visual projection', () => {
  it('records the direction toward the viewer, not an inferred mesh normal', () => {
    const view = { yaw: 0.65, pitch: -0.3, zoom: 2 };
    const ray = studioViewOutward(view);
    expect(Math.hypot(...ray)).toBeCloseTo(1);
    const { project } = projectStudioMesh(mesh, view);
    const [ax, ay, az] = project([0, 0, 0]);
    const [bx, by, bz] = project(ray);
    expect(bx).toBeCloseTo(ax);
    expect(by).toBeCloseTo(ay);
    expect(bz).toBeGreaterThan(az);
  });
  it('picks the same unscaled model point through rotation and zoom', () => {
    const source: MeshPoint = [0.25, 0.5, 0];
    for (const view of [INITIAL_MESH_VIEW, { yaw: 0.56, pitch: -0.3, zoom: 2 }]) {
      const preview = projectStudioMesh(mesh, view);
      const [x, y] = preview.project(source);
      const picked = pickStudioPoint(mesh, preview.projected, x, y);
      expect(picked?.triangleIndex).toBe(0);
      picked?.modelPoint.forEach((axis, i) => expect(axis).toBeCloseTo(source[i]));
      expect(pickStudioPoint(mesh, preview.projected, -1, -1)).toBeNull();
    }
  });

  it('averages source vertex colors for display but the annotation remains identical', () => {
    const colored: ClubStudioMesh = {
      ...mesh,
      vertexRgb: [
        [30, 60, 120],
        [60, 90, 210],
        [0, 30, 30],
      ],
    };
    expect(studioTriangleColor(colored, 0)).toBe('rgb(30, 60, 120)');
    expect(studioTriangleColor(mesh, 0)).toBeUndefined();
    const projection = projectStudioMesh(colored, INITIAL_MESH_VIEW);
    const [x, y] = projection.project([0.3, 0.9, 0]);
    expect(pickStudioPoint(colored, projection.projected, x, y)).toEqual(
      pickStudioPoint(mesh, projection.projected, x, y)
    );
  });

  it('chooses the foremost surface if triangles overlap on screen', () => {
    const layers: ClubStudioMesh = {
      ...mesh,
      vertices: [...mesh.vertices, [0, 0, 1], [2, 0, 1], [0, 3, 1]],
      triangles: [
        [0, 1, 2],
        [3, 4, 5],
      ],
    };
    const preview = projectStudioMesh(layers, INITIAL_MESH_VIEW);
    const [x, y] = preview.project([0.5, 0.75, 1]);
    const picked = pickStudioPoint(layers, preview.projected, x, y);
    expect(picked?.triangleIndex).toBe(1);
    expect(picked?.modelPoint[2]).toBe(1);
  });

  it('marks previews that use a bounded number of triangles', () => {
    const preview = projectStudioMesh(
      {
        ...mesh,
        triangles: Array.from({ length: 10_000 }, () => mesh.triangles[0]),
      },
      INITIAL_MESH_VIEW
    );
    expect(preview.sampled).toBe(true);
    expect(preview.faces.length).toBeLessThanOrEqual(4000);
  });
});
