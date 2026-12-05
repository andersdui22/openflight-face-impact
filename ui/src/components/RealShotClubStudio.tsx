import { useMemo, useState, type PointerEvent } from 'react';
import { loadLocalClubMesh } from '../services/clubStudioMesh';
import './clubStudio.css';

import {
  INITIAL_MESH_VIEW,
  PREVIEW_SIZE,
  pickStudioPoint,
  projectStudioMesh,
  type ClubStudioMesh,
  type MeshPick,
} from './clubStudioPreview';

const MAX_INPUT_BYTES = 8 * 1024 * 1024;
const TURN = Math.PI / 12;

type Props = {
  loadMesh?: (file: File) => Promise<ClubStudioMesh>;
};

export default function RealShotClubStudio({ loadMesh = loadLocalClubMesh }: Props) {
  const [mesh, setMesh] = useState<ClubStudioMesh | null>(null);
  const [name, setName] = useState('');
  const [view, setView] = useState(INITIAL_MESH_VIEW);
  const [pick, setPick] = useState<MeshPick | null>(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');

  const preview = useMemo(() => (mesh ? projectStudioMesh(mesh, view) : null), [mesh, view]);
  const pickOnPreview = (event: PointerEvent<SVGSVGElement>) => {
    if (!mesh || !preview || preview.sampled || event.button !== 0) return;
    const transform = event.currentTarget.getScreenCTM();
    if (!transform) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
    const next = pickStudioPoint(mesh, preview.projected, point.x, point.y);
    setPick(next);
    setMessage(next ? '' : 'No surface at this point.');
  };
  const openMesh = async (file: File) => {
    setMessage('');
    setMesh(null);
    setPick(null);
    setView(INITIAL_MESH_VIEW);
    if (file.size === 0 || file.size > MAX_INPUT_BYTES) {
      setMessage('Choose a nonempty mesh file of at most 8 MiB.');
      return;
    }
    setLoading(true);
    try {
      setMesh(await loadMesh(file));
      setName(file.name);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'The mesh could not be opened.');
    } finally {
      setLoading(false);
    }
  };
  const marker = pick && preview ? preview.project(pick.modelPoint) : null;

  return (
    <details aria-label="Club Studio" className="club-studio">
      <summary className="club-studio-title">3D Club Studio (optional)</summary>
      <p className="club-studio-note">
        Visual preview only. No textures or materials are rendered, and nothing is saved to the club profile. This model
        is not registered to the camera or validated for physical impact.
      </p>
      <label className="club-studio-label">
        Open local club mesh (OBJ, STL, PLY, GLB, GLTF)
        <input
          className="club-studio-input"
          type="file"
          accept=".obj,.stl,.ply,.glb,.gltf"
          disabled={loading}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            if (file) void openMesh(file);
            event.currentTarget.value = '';
          }}
        />
      </label>
      <p role="status">{loading ? 'Opening mesh…' : message}</p>
      {mesh && preview && (
        <>
          <p className="club-studio-metadata">
            {name} · {mesh.sourceFormat.toUpperCase()} · {mesh.triangles.length} triangles
            <br />
            {mesh.units === 'unknown' ? 'Source units unknown' : 'Metres declared by file format; scale not verified'}
            <br />
            SHA-256: <code>{mesh.sourceSha256}</code>
          </p>
          <div className="club-studio-controls">
            <button type="button" onClick={() => setView((v) => ({ ...v, yaw: v.yaw - TURN }))}>
              Rotate left
            </button>
            <button type="button" onClick={() => setView((v) => ({ ...v, yaw: v.yaw + TURN }))}>
              Rotate right
            </button>
            <button type="button" onClick={() => setView((v) => ({ ...v, pitch: v.pitch - TURN }))}>
              Tilt down
            </button>
            <button type="button" onClick={() => setView((v) => ({ ...v, pitch: v.pitch + TURN }))}>
              Tilt up
            </button>
            <button
              type="button"
              disabled={view.zoom >= 4}
              onClick={() => setView((v) => ({ ...v, zoom: Math.min(4, v.zoom * 1.25) }))}
            >
              Zoom in
            </button>
            <button
              type="button"
              disabled={view.zoom <= 0.5}
              onClick={() => setView((v) => ({ ...v, zoom: Math.max(0.5, v.zoom / 1.25) }))}
            >
              Zoom out
            </button>
            <button type="button" onClick={() => setView(INITIAL_MESH_VIEW)}>
              Reset view
            </button>
          </div>
          <svg
            aria-label="Mesh preview"
            className="club-studio-preview"
            viewBox={`0 0 ${PREVIEW_SIZE} ${PREVIEW_SIZE}`}
            onPointerUp={pickOnPreview}
          >
            <title>Orthographic mesh preview</title>
            {preview.faces.map(({ index, projected }) => (
              <polygon
                key={index}
                points={projected.map(([x, y]) => `${x},${y}`).join(' ')}
                fill="#22547e"
                stroke="#8bbfdb"
                strokeWidth={0.8}
              />
            ))}
            {marker && <circle cx={marker[0]} cy={marker[1]} r={4} fill="#fbbf24" />}
          </svg>
          <p className="club-studio-note">
            {preview.sampled
              ? 'Reduced preview. Point picking is off for this mesh.'
              : 'Select the surface to inspect a point in source coordinates.'}
          </p>
          {pick && (
            <p role="status">
              Manual visual pick: {pick.modelPoint.map((axis) => axis.toPrecision(5)).join(', ')} (source units).
              <button type="button" onClick={() => setPick(null)}>
                Clear point
              </button>
            </p>
          )}
        </>
      )}
    </details>
  );
}
