import { useMemo, useRef, useState, type PointerEvent } from 'react';
import { loadLocalClubMesh, type BoundStudioSole } from '../services/clubStudioMesh';
import ClubStudioScaleReview from './ClubStudioScaleReview';
import ClubStudioFaceReview from './ClubStudioFaceReview';
import ClubStudioRegistrationReview from './ClubStudioRegistrationReview';
import { ClubStudioVisualLibrary } from './ClubStudioVisualLibrary';
import { ClubStudioSoleReview } from './ClubStudioSoleReview';
import { MAX_VISUAL_MESH_BYTES } from '../utils/realShotVisualMeshStore';
import './clubStudio.css';

import {
  INITIAL_MESH_VIEW,
  PREVIEW_SIZE,
  pickStudioPoint,
  projectStudioMesh,
  studioTriangleColor,
  studioViewOutward,
  type ClubStudioMesh,
  type MeshPoint,
  type MeshPick,
} from './clubStudioPreview';

const TURN = Math.PI / 12;
const DOT_LABELS = ['Dot 1', 'Dot 2', 'Dot 3', 'Dot 4', 'Dot 5'] as const;
const FACE_LABELS = ['Face centre', 'Heel edge', 'Toe edge', 'Top edge', 'Sole edge'] as const;
const REGISTRATION_LABELS = [
  'Landmark 1',
  'Landmark 2',
  'Landmark 3',
  'Landmark 4',
  'Landmark 5',
  'Landmark 6',
  'Landmark 7',
] as const;
type PointLabel = (typeof DOT_LABELS)[number] | (typeof FACE_LABELS)[number] | (typeof REGISTRATION_LABELS)[number];
type VisualPoints = Partial<Record<PointLabel, MeshPick>>;
type SampleKind = 'fit' | 'heldOut' | 'outline';
type CaptureMode = 'annotation' | 'sole' | SampleKind;
const SAMPLE_LIMITS = { fit: 32, heldOut: 16, outline: 24 };
const SAMPLE_NAMES = { fit: 'Fit', heldOut: 'Held-out', outline: 'Outline' };
const EMPTY_FACE_SAMPLES: Record<SampleKind, MeshPoint[]> = { fit: [], heldOut: [], outline: [] };

type Props = {
  loadMesh?: (file: File) => Promise<ClubStudioMesh>;
  onGroundSole?: (source: BoundStudioSole) => void;
};

export default function RealShotClubStudio({ loadMesh = loadLocalClubMesh, onGroundSole }: Props) {
  const [mesh, setMesh] = useState<ClubStudioMesh | null>(null);
  const [sourceFile, setSourceFile] = useState<File>();
  const [view, setView] = useState(INITIAL_MESH_VIEW);
  const [showColors, setShowColors] = useState(true);
  const [dotCount, setDotCount] = useState<4 | 5>(4);
  const [label, setLabel] = useState<PointLabel>('Dot 1');
  const [points, setPoints] = useState<VisualPoints>({});
  const [facePicking, setFacePicking] = useState(false);
  const [registrationPicking, setRegistrationPicking] = useState(false);
  const [capture, setCapture] = useState<CaptureMode>('annotation');
  const [soleTriangles, setSoleTriangles] = useState<number[]>([]);
  const soleSelection = useMemo(() => new Set(soleTriangles), [soleTriangles]);
  const previewRef = useRef<SVGSVGElement>(null);
  const [samples, setSamples] = useState(EMPTY_FACE_SAMPLES);
  const [outward, setOutward] = useState<MeshPoint | null>(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');

  const preview = useMemo(() => (mesh ? projectStudioMesh(mesh, view) : null), [mesh, view]);
  const pickOnPreview = (event: PointerEvent<SVGSVGElement>) => {
    if (!mesh || !preview || preview.sampled || event.button !== 0) return;
    const transform = event.currentTarget.getScreenCTM();
    if (!transform) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
    const next = pickStudioPoint(mesh, preview.projected, point.x, point.y);
    if (capture === 'sole') {
      if (next) {
        setSoleTriangles((selected) =>
          selected.includes(next.triangleIndex)
            ? selected.filter((index) => index !== next.triangleIndex)
            : [...selected, next.triangleIndex].sort((a, b) => a - b)
        );
      }
      return;
    }
    if (next && capture !== 'annotation') {
      if (samples[capture].length >= SAMPLE_LIMITS[capture]) {
        setMessage('This sample set is full.');
      } else if (
        Object.values(samples)
          .flat()
          .some((p) => p.every((axis, i) => axis === next.modelPoint[i]))
      ) {
        setMessage('This point is already in a surface sample set.');
      } else {
        setSamples((previous) => ({ ...previous, [capture]: [...previous[capture], next.modelPoint] }));
        setMessage(`${SAMPLE_NAMES[capture]} point added.`);
      }
      return;
    }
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
  const openMesh = async (file: File, expectedSha256?: string) => {
    setMessage('');
    setMesh(null);
    setSourceFile(undefined);
    setSoleTriangles([]);
    setPoints({});
    setFacePicking(false);
    setRegistrationPicking(false);
    setCapture('annotation');
    setSamples(EMPTY_FACE_SAMPLES);
    setOutward(null);
    setDotCount(4);
    setLabel('Dot 1');
    setView(INITIAL_MESH_VIEW);
    setShowColors(true);
    if (file.size === 0 || file.size > MAX_VISUAL_MESH_BYTES) {
      setMessage('Choose a nonempty mesh file of at most 8 MiB.');
      return;
    }
    setLoading(true);
    try {
      const imported = await loadMesh(file);
      if (expectedSha256 && expectedSha256 !== imported.sourceSha256) {
        throw new Error(
          'Saved bytes no longer match their source identity. Open the original model and replace this copy.'
        );
      }
      setMesh(imported);
      setSourceFile(file);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'The mesh could not be opened.');
    } finally {
      setLoading(false);
    }
  };
  const dotLabels = DOT_LABELS.slice(0, dotCount);
  const labels = [...dotLabels, ...FACE_LABELS, ...(registrationPicking ? REGISTRATION_LABELS : [])];
  const pickedLabels = labels.filter((name) => points[name]);

  return (
    <details aria-label="Club Studio" className="club-studio">
      <summary className="club-studio-title">3D Club Studio (optional)</summary>
      <p className="club-studio-note">
        Visual preview only. Source PLY vertex colors may be shown, but textures and materials are not rendered. Saved
        visual files and landmark reviews are separate. Neither registers a model to the camera or validates physical
        impact.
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
      <ClubStudioVisualLibrary
        busy={loading}
        model={mesh && sourceFile ? { file: sourceFile, sourceSha256: mesh.sourceSha256 } : undefined}
        onOpen={({ file, sourceSha256 }) => openMesh(file, sourceSha256)}
      />
      {mesh && preview && (
        <>
          <p className="club-studio-metadata">
            {sourceFile?.name} · {mesh.sourceFormat.toUpperCase()} · {mesh.triangles.length} triangles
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
          {mesh.vertexRgb && (
            <label className="club-studio-label">
              <input type="checkbox" checked={showColors} onChange={(event) => setShowColors(event.target.checked)} />
              Show source vertex colors
            </label>
          )}
          {!preview.sampled && (
            <div className="club-studio-label">
              <label>
                <input
                  type="checkbox"
                  checked={facePicking}
                  onChange={(event) => {
                    setFacePicking(event.currentTarget.checked);
                    if (!event.currentTarget.checked) setCapture('annotation');
                  }}
                />
                Show face candidate picking
              </label>
              {facePicking && (
                <fieldset className="club-studio-point-controls">
                  <legend>Face candidate picks</legend>
                  <label>
                    Mesh pick mode
                    <select
                      value={capture}
                      onChange={(event) => {
                        const choice = event.currentTarget.value;
                        setCapture(
                          choice === 'fit' || choice === 'heldOut' || choice === 'outline' ? choice : 'annotation'
                        );
                      }}
                    >
                      <option value="annotation">Labelled annotation</option>
                      <option value="fit">Fit surface</option>
                      <option value="heldOut">Held-out surface</option>
                      <option value="outline">Outline edge</option>
                      {capture === 'sole' && (
                        <option value="sole" disabled>
                          Review sole triangles
                        </option>
                      )}
                    </select>
                  </label>
                  <button type="button" onClick={() => setOutward(studioViewOutward(view))}>
                    Confirm strike side faces me
                  </button>
                  <button type="button" disabled={!outward} onClick={() => setOutward(null)}>
                    Clear strike side
                  </button>
                  {outward && <span>Strike-side viewing direction recorded.</span>}
                  {(['fit', 'heldOut', 'outline'] as const).map((kind) => {
                    const name = SAMPLE_NAMES[kind];
                    return (
                      <div className="club-studio-controls" key={kind}>
                        <span>
                          {name} points: {samples[kind].length}
                        </span>
                        <button
                          type="button"
                          disabled={!samples[kind].length}
                          onClick={() =>
                            setSamples((previous) => ({ ...previous, [kind]: previous[kind].slice(0, -1) }))
                          }
                        >
                          Undo {name.toLowerCase()} point
                        </button>
                        <button
                          type="button"
                          disabled={!samples[kind].length}
                          onClick={() => setSamples((previous) => ({ ...previous, [kind]: [] }))}
                        >
                          Clear {name.toLowerCase()} points
                        </button>
                      </div>
                    );
                  })}
                </fieldset>
              )}
            </div>
          )}
          {!preview.sampled && (
            <fieldset className="club-studio-point-controls">
              <legend>Manual mesh annotations</legend>
              <label>
                <input
                  type="checkbox"
                  checked={registrationPicking}
                  onChange={(event) => {
                    const selected = event.currentTarget.checked;
                    setRegistrationPicking(selected);
                    if (!selected && REGISTRATION_LABELS.some((name) => name === label)) setLabel('Dot 1');
                    if (selected) setCapture('annotation');
                  }}
                />
                Show additional measured landmarks
              </label>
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
                    setCapture('annotation');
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
                  {registrationPicking && (
                    <optgroup label="Measured registration landmarks">
                      {REGISTRATION_LABELS.map((name) => (
                        <option key={name}>{name}</option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </label>
            </fieldset>
          )}
          {capture === 'sole' && <p>Click original triangles to add or remove them from the sole region.</p>}
          <svg
            ref={previewRef}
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
                fill={
                  soleSelection.has(index) ? '#db922b' : (showColors && studioTriangleColor(mesh, index)) || '#22547e'
                }
                data-selected-sole={soleSelection.has(index) ? index : undefined}
                stroke={showColors && mesh.vertexRgb && !soleSelection.has(index) ? '#8bbfdb66' : '#8bbfdb'}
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
            {facePicking &&
              samples.fit.map((point, index) => {
                const [x, y] = preview.project(point);
                return (
                  <rect key={index} x={x - 2} y={y - 2} width={4} height={4} fill="#6ee7b7" pointerEvents="none" />
                );
              })}
            {facePicking &&
              samples.heldOut.map((point, index) => {
                const [x, y] = preview.project(point);
                return (
                  <rect key={index} x={x - 2} y={y - 2} width={4} height={4} fill="#f0abfc" pointerEvents="none" />
                );
              })}
            {facePicking && samples.outline.length > 0 && (
              <g pointerEvents="none" aria-label="Manually picked outline preview">
                <polyline
                  points={(samples.outline.length >= 4 ? [...samples.outline, samples.outline[0]] : samples.outline)
                    .map((point) => preview.project(point).slice(0, 2).join(','))
                    .join(' ')}
                  fill="none"
                  stroke="#38e8ef"
                  strokeWidth={1.5}
                  strokeDasharray="4 2"
                />
                {samples.outline.map((point, index) => {
                  const [x, y] = preview.project(point);
                  return <rect key={index} x={x - 2} y={y - 2} width={4} height={4} fill="#38e8ef" />;
                })}
              </g>
            )}
          </svg>
          <p className="club-studio-note">
            {preview.sampled
              ? 'Reduced preview. Point picking is off for this mesh.'
              : capture === 'annotation'
                ? `Select the surface to place or replace ${label}. Dots are local labels, not tracking identities.`
                : capture === 'outline'
                  ? 'Pick the striking-face edge in order. The dashed cyan line is a proposed outline, not a measured boundary.'
                  : capture === 'sole'
                    ? 'Selected original sole triangles are shown in gold.'
                    : 'Select the striking surface: fit points are green; separate held-out points are purple.'}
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
                              setCapture('annotation');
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
                      setSoleTriangles([]);
                      setSamples(EMPTY_FACE_SAMPLES);
                      setOutward(null);
                      setMessage('All mesh points cleared.');
                    }}
                  >
                    Clear all mesh points
                  </button>
                </>
              )}
              <ClubStudioScaleReview
                labels={pickedLabels}
                points={points}
                renderAdditionalReview={(scale) => (
                  <>
                    {facePicking && (
                      <ClubStudioFaceReview
                        centre={points['Face centre']?.modelPoint}
                        toe={points['Toe edge']?.modelPoint}
                        top={points['Top edge']?.modelPoint}
                        outward={outward}
                        fit={samples.fit}
                        heldOut={samples.heldOut}
                        perimeter={samples.outline}
                        sourceSha256={mesh.sourceSha256}
                        scale={scale}
                      />
                    )}
                    <ClubStudioRegistrationReview
                      key={mesh.sourceSha256}
                      sourceSha256={mesh.sourceSha256}
                      labels={pickedLabels}
                      points={points}
                      scale={scale}
                      renderSoleReview={(registration, measurementFrame) =>
                        sourceFile && (
                          <ClubStudioSoleReview
                            key={'sole-' + JSON.stringify(registration)}
                            meshSha={mesh.sourceSha256}
                            file={sourceFile}
                            registration={registration}
                            frame={measurementFrame}
                            selected={soleTriangles}
                            selectable={!preview.sampled}
                            onPick={() => {
                              setCapture('sole');
                              previewRef.current?.scrollIntoView({ block: 'center' });
                            }}
                            onClear={() => setSoleTriangles([])}
                            onUse={onGroundSole}
                          />
                        )
                      }
                    />
                  </>
                )}
              />
            </section>
          )}
        </>
      )}
    </details>
  );
}
