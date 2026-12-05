import { useMemo, useState, type PointerEvent } from 'react';
import { loadLocalClubMesh } from '../services/clubStudioMesh';
import ClubStudioScaleReview from './ClubStudioScaleReview';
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
const DOT_LABELS = ['Dot 1', 'Dot 2', 'Dot 3', 'Dot 4', 'Dot 5'] as const;
const FACE_LABELS = ['Face centre', 'Heel edge', 'Toe edge', 'Top edge', 'Sole edge'] as const;
type PointLabel = (typeof DOT_LABELS)[number] | (typeof FACE_LABELS)[number];
type VisualPoints = Partial<Record<PointLabel, MeshPick>>;

type Props = {
  loadMesh?: (file: File) => Promise<ClubStudioMesh>;
};

export default function RealShotClubStudio({ loadMesh = loadLocalClubMesh }: Props) {
  const [mesh, setMesh] = useState<ClubStudioMesh | null>(null);
  const [name, setName] = useState('');
  const [view, setView] = useState(INITIAL_MESH_VIEW);
  const [dotCount, setDotCount] = useState<4 | 5>(4);
  const [label, setLabel] = useState<PointLabel>('Dot 1');
  const [points, setPoints] = useState<VisualPoints>({});
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');

  const preview = useMemo(() => (mesh ? projectStudioMesh(mesh, view) : null), [mesh, view]);
  const pickOnPreview = (event: PointerEvent<SVGSVGElement>) => {
    if (!mesh || !preview || preview.sampled || event.button !== 0) return;
    const transform = event.currentTarget.getScreenCTM();
    if (!transform) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
    const next = pickStudioPoint(mesh, preview.projected, point.x, point.y);
    if (next) setPoints((previous) => ({ ...previous, [label]: next }));
    setMessage(next ? `${label} selected on the mesh.` : 'No surface at this point. Previous picks were kept.');
  };
  const clearPoint = (selected: PointLabel) => {
    setPoints((previous) => {
      const next = { ...previous };
      delete next[selected];
      return next;
    });
  };
  const openMesh = async (file: File) => {
    setMessage('');
    setMesh(null);
    setPoints({});
    setDotCount(4);
    setLabel('Dot 1');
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
  const dotLabels = DOT_LABELS.slice(0, dotCount);
  const labels = [...dotLabels, ...FACE_LABELS];
  const pickedLabels = labels.filter((name) => points[name]);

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
          {!preview.sampled && (
            <fieldset className="club-studio-point-controls">
              <legend>Manual mesh annotations</legend>
              <label>
                Marker layout
                <select
                  value={dotCount}
                  onChange={(event) => {
                    const count = event.currentTarget.value === '5' ? 5 : 4;
                    setDotCount(count);
                    if (count === 4) {
                      clearPoint('Dot 5');
                      if (label === 'Dot 5') setLabel('Dot 1');
                      setMessage(points['Dot 5'] ? 'The optional fifth point was cleared.' : '');
                    } else {
                      setMessage('');
                    }
                  }}
                >
                  <option value={4}>Four dots</option>
                  <option value={5}>Five dots</option>
                </select>
              </label>
              <label>
                Point to place
                <select
                  value={label}
                  onChange={(event) => {
                    const choice = labels.find((name) => name === event.currentTarget.value);
                    if (choice) setLabel(choice);
                    setMessage('');
                  }}
                >
                  <optgroup label="Reflective dots">
                    {dotLabels.map((name) => (
                      <option key={name}>{name}</option>
                    ))}
                  </optgroup>
                  <optgroup label="Face landmarks">
                    {FACE_LABELS.map((name) => (
                      <option key={name}>{name}</option>
                    ))}
                  </optgroup>
                </select>
              </label>
            </fieldset>
          )}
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
            {pickedLabels.map((name) => {
              const point = points[name];
              if (!point) return null;
              const [x, y] = preview.project(point.modelPoint);
              const active = name === label;
              return (
                <g key={name} pointerEvents="none">
                  <circle
                    cx={x}
                    cy={y}
                    r={active ? 4.5 : 3.5}
                    fill={active ? '#fbbf24' : '#e6f4ff'}
                    stroke="#0f172a"
                    aria-label={`${name} annotation`}
                  />
                  {active && (
                    <text className="club-studio-point-label" x={x + 7} y={y - 6} fill="#fbbf24">
                      {name}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          <p className="club-studio-note">
            {preview.sampled
              ? 'Reduced preview. Point picking is off for this mesh.'
              : `Select the surface to place or replace ${label}. Dots are local labels, not tracking identities.`}
          </p>
          {!preview.sampled && (
            <section aria-label="Visual point review" className="club-studio-point-review">
              <p className="club-studio-note">
                {pickedLabels.length} of {labels.length} points. Source coordinates only. These annotations are
                temporary; they do not define physical scale or calibration.
              </p>
              {pickedLabels.length > 0 && (
                <>
                  <ul>
                    {pickedLabels.map((name) => {
                      const point = points[name];
                      if (!point) return null;
                      return (
                        <li key={name}>
                          <span>
                            {name}: {point.modelPoint.map((axis) => axis.toPrecision(5)).join(', ')}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setLabel(name);
                              setMessage('');
                            }}
                          >
                            Select {name}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              clearPoint(name);
                              setMessage(`${name} cleared.`);
                            }}
                          >
                            Clear {name}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                  <button
                    type="button"
                    onClick={() => {
                      setPoints({});
                      setMessage('All mesh points cleared.');
                    }}
                  >
                    Clear all mesh points
                  </button>
                </>
              )}
              <ClubStudioScaleReview labels={pickedLabels} points={points} />
            </section>
          )}
        </>
      )}
    </details>
  );
}
