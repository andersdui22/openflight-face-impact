import { useState, type FormEvent } from 'react';
import './RealShotContactEvidenceDraft.css';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ReplayContactBracket } from '../utils/replayContactBrackets';
import { makeMetricShot, type MetricPoint as Point, type MetricShot } from '../utils/realShotMetricHistory';
import { RealShotImpactDiagram } from './RealShotImpactDiagram';
import type { LiveMetricSetup } from './RealShotLiveMetricSetup';
import type { OpticalRimGuide } from './RealShotOpticalRimReview';

export type ContactRecording = {
  id: string;
  mode: { width: number; height: number };
  frames: { index: number; sha256?: string }[];
};
type Endpoint = {
  index: number;
  frame_sha256: string;
  uri: string;
  markers: Record<string, Point>;
  rim: Point[];
};

type StressGroup = { attempted: number; supported: number; max_shift_mm: number | null };
type PixelSensitivity = {
  step_px: 1;
  physically_validated: false;
  method: 'one_axis_one_endpoint_pixel_stress';
  groups: Record<'single_marker_shift' | 'ball_rim_translation', StressGroup> & {
    ball_rim_radial?: StressGroup;
    common_marker_rim_translation?: StressGroup;
    opposing_marker_rim_translation?: StressGroup;
  };
};

const coupledCases = [
  ['same_whole_frame_translation', 'Both images: ball and club shifted together', 4],
  ['same_relative_translation', 'Both images: ball and club shifted apart the same way', 4],
  ['opposite_endpoint_relative_translation', 'Ball-to-club shift reverses between images', 4],
  ['same_ball_rim_size', 'Both ball silhouettes expanded or shrunk', 2],
] as const;

type CoupledSensitivity = {
  step_px: 1;
  physically_validated: false;
  method: 'two_endpoint_coupled_pixel_stress';
  groups: Record<(typeof coupledCases)[number][0], StressGroup>;
};

function validCoupledSensitivity(value?: CoupledSensitivity): value is CoupledSensitivity {
  return (
    value?.method === 'two_endpoint_coupled_pixel_stress' &&
    value.physically_validated === false &&
    value.step_px === 1 &&
    coupledCases.every(([key, , count]) => {
      const row = value.groups?.[key];
      return (
        row?.attempted === count &&
        Number.isSafeInteger(row.supported) &&
        row.supported >= 0 &&
        row.supported <= count &&
        (row.supported === 0
          ? row.max_shift_mm === null
          : row.max_shift_mm !== null && Number.isFinite(row.max_shift_mm) && row.max_shift_mm >= 0)
      );
    })
  );
}

function CoupledSensitivitySummary({ value }: { value: CoupledSensitivity }) {
  return (
    <section aria-label="Both-frame optical sensitivity">
      <h3>Both-frame optical sensitivity</h3>
      <dl>
        {coupledCases.map(([key, label]) => {
          const row = value.groups[key];
          return (
            <div key={key}>
              <dt>{label}</dt>
              <dd>
                {row.supported} of {row.attempted} scenarios supported
                {row.max_shift_mm === null
                  ? '; no supported shift.'
                  : `; largest estimated shift ${row.max_shift_mm.toFixed(2)} mm.`}
              </dd>
            </div>
          );
        })}
      </dl>
      <p>Changes to both images are hypothetical. This does not change the estimate or bound physical accuracy.</p>
    </section>
  );
}

type MarkerHoldout = {
  method: 'one_observed_marker_held_out_per_trial';
  physically_validated: false;
  frames: (StressGroup & { frame_index: number })[];
};

function MarkerHoldoutSummary({ value }: { value: MarkerHoldout }) {
  return (
    <section aria-label="Observed marker holdout">
      <h3>Observed marker holdout</h3>
      <dl>
        {value.frames.map((row) => (
          <div key={row.frame_index}>
            <dt>Frame {row.frame_index}</dt>
            <dd>
              {row.attempted === 0
                ? 'Not tested: five observed markers are needed to leave one out.'
                : `${row.supported} of ${row.attempted} alternatives supported${
                    row.max_shift_mm === null
                      ? '; no supported shift.'
                      : `; largest estimated shift ${row.max_shift_mm.toFixed(2)} mm.`
                  }`}
            </dd>
          </div>
        ))}
      </dl>
      <p>
        The original estimate is unchanged. This check is not a physical uncertainty bound or a vote to drop a marker.
      </p>
    </section>
  );
}

function PixelSensitivitySummary({ value }: { value: PixelSensitivity }) {
  const cases = [
    ['Single marker shifted', value.groups.single_marker_shift],
    ['Whole ball rim shifted', value.groups.ball_rim_translation],
    ['Ball rim expanded or shrunk', value.groups.ball_rim_radial],
    ['Markers and ball rim shifted together', value.groups.common_marker_rim_translation],
    ['Markers and ball rim shifted in opposite directions', value.groups.opposing_marker_rim_translation],
  ] as const;
  return (
    <section aria-label="One-pixel sensitivity">
      <h3>One-pixel sensitivity</h3>
      <dl>
        {cases.map(
          ([label, group]) =>
            group && (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  {group.supported} of {group.attempted} scenarios supported
                  {group.max_shift_mm === null
                    ? '; no supported shift.'
                    : `; largest estimated shift ${group.max_shift_mm.toFixed(2)} mm.`}
                </dd>
              </div>
            )
        )}
      </dl>
      <p>
        Software stress test only. Unsupported scenarios are not zero error. This is not a physical uncertainty bound.
      </p>
    </section>
  );
}

const ids = ['A', 'B', 'C', 'D', 'E'];

function arrayOfNumbers(value: string) {
  const fields = value.trim().split(/[\s,]+/);
  const numbers = fields.map(Number);
  if (!value.trim() || !numbers.every(Number.isFinite)) throw new Error('Enter finite numeric values.');
  return numbers;
}

function measuredPoints(value: string, dimensions = 2) {
  return value
    .trim()
    .split(/[;\n]+/)
    .map((field) => {
      const values = arrayOfNumbers(field);
      if (values.length !== dimensions)
        throw new Error(
          'Enter ' + (dimensions === 3 ? 'X,Y,Z' : 'X,Y') + ' for each point, separated by a new line or semicolon.'
        );
      return values;
    });
}

function EndpointEditor({
  endpoint,
  dimensions,
  markerIds,
  hints,
  disabled,
  onEdit,
}: {
  endpoint: Endpoint;
  dimensions: ContactRecording['mode'];
  markerIds: string[];
  hints?: Point[];
  disabled: boolean;
  onEdit: (endpoint: Endpoint) => void;
}) {
  const [tool, setTool] = useState(markerIds[0]);
  const { width, height } = dimensions;
  const markers = Object.entries(endpoint.markers);
  return (
    <fieldset disabled={disabled} className="contact-review__frame">
      <legend>Original frame {endpoint.index}</legend>
      <label>
        Point type for frame {endpoint.index}
        <select value={tool} onChange={(event) => setTool(event.target.value)}>
          {markerIds.map((id) => (
            <option key={id} value={id}>
              Marker {id}
            </option>
          ))}
          <option value="rim">Optical ball rim</option>
        </select>
      </label>
      <svg
        role="img"
        aria-label={`Annotate original frame ${endpoint.index}`}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        width="480"
        style={{ display: 'block', maxWidth: '100%', touchAction: 'none', cursor: 'crosshair' }}
        onPointerDown={(event) => {
          if (disabled || event.button !== 0) return;
          event.stopPropagation();
          if (tool === 'rim' && endpoint.rim.length >= 128) return;
          const box = event.currentTarget.getBoundingClientRect();
          const point: Point = [
            Math.max(0, Math.min(width - 1, ((event.clientX - box.left) * width) / box.width)),
            Math.max(0, Math.min(height - 1, ((event.clientY - box.top) * height) / box.height)),
          ];
          onEdit(
            tool === 'rim'
              ? { ...endpoint, rim: [...endpoint.rim, point] }
              : { ...endpoint, markers: { ...endpoint.markers, [tool]: point } }
          );
          if (tool !== 'rim') setTool(markerIds.find((id) => id !== tool && !(id in endpoint.markers)) ?? 'rim');
        }}
      >
        <image href={endpoint.uri} width={width} height={height} />
        {hints && (
          <g aria-label="Diagnostic rim hints, not annotations" fill="none" stroke="#62e6c6" strokeWidth="0.6">
            {hints.map(([x, y], i) => (
              <circle key={i} cx={x} cy={y} r={2.2} />
            ))}
          </g>
        )}
        {markers.map(([id, [x, y]]) => (
          <g key={id}>
            <circle cx={x} cy={y} r="2" fill="#54acf8" />
            <text x={x + 4} y={y - 3} fill="#54acf8" fontSize="12">
              {id}
            </text>
          </g>
        ))}
        {endpoint.rim.map(([x, y], i) => (
          <circle key={i} cx={x} cy={y} r="1.5" fill="#e6cf42" />
        ))}
      </svg>
      <p>
        SHA-256 {endpoint.frame_sha256.slice(0, 12)} · {markers.length} markers · {endpoint.rim.length} rim points
      </p>
      <div className="contact-review__actions">
        <button
          type="button"
          disabled={endpoint.rim.length === 0}
          onClick={() => onEdit({ ...endpoint, rim: endpoint.rim.slice(0, -1) })}
        >
          Undo last rim point
        </button>
        <button type="button" onClick={() => onEdit({ ...endpoint, markers: {}, rim: [] })}>
          Clear frame points
        </button>
      </div>
    </fieldset>
  );
}

function originalPng(blob: Blob) {
  if (blob.type !== 'image/png') throw new Error('The original replay frame is not a PNG.');
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('The original replay frame could not be read.'));
    reader.readAsDataURL(blob);
  });
}

export function RealShotContactEvidenceDraft({
  recording,
  optics,
  savedGeometry,
  rimGuide,
  suggestedPairs = [],
}: {
  recording: ContactRecording;
  optics: { raw: string; digest: string; source: string } | null;
  savedGeometry?: { setup: LiveMetricSetup; clubName: string };
  rimGuide?: OpticalRimGuide;
  suggestedPairs?: ReplayContactBracket[];
}) {
  const [first, setFirst] = useState('');
  const [endpoints, setEndpoints] = useState<Endpoint[]>([]);
  const [count, setCount] = useState(4);
  const [family, setFamily] = useState('iron');
  const [useSavedGeometry, setUseSavedGeometry] = useState(true);
  const [showHints, setShowHints] = useState(true);
  const savedSetup = useSavedGeometry ? savedGeometry?.setup : undefined;
  const curved = family === 'driver' || family === 'wood' || family === 'hybrid-curved';
  const [estimate, setEstimate] = useState<MetricShot | null>(null);
  const [error, setError] = useState('');
  const [sensitivity, setSensitivity] = useState<PixelSensitivity | null>(null);
  const [coupledSensitivity, setCoupledSensitivity] = useState<CoupledSensitivity | null>(null);
  const [markerHoldout, setMarkerHoldout] = useState<MarkerHoldout | null>(null);
  const [withheld, setWithheld] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const markerIds = savedSetup?.marker_ids_in_face_order ?? ids.slice(0, count);
  const ready =
    endpoints.length === 2 &&
    endpoints.every((endpoint) => Object.keys(endpoint.markers).length >= 4 && endpoint.rim.length >= 8);

  const frameHints = endpoints.map((endpoint) =>
    rimGuide?.recordingId === recording.id
      ? rimGuide.frames.find((row) => row.index === endpoint.index && row.sha256 === endpoint.frame_sha256)?.hints
      : undefined
  );

  function invalidate() {
    setEstimate(null);
    setSensitivity(null);
    setCoupledSensitivity(null);
    setMarkerHoldout(null);
    setWithheld(false);
    setError('');
  }

  async function loadPair(suggestion?: ReplayContactBracket) {
    const requestedFirst = suggestion ? String(suggestion.first) : first;
    if (suggestion) setFirst(requestedFirst);
    invalidate();
    setEndpoints([]);
    setConfirmed(false);
    setBusy(true);
    try {
      const index = Number(requestedFirst);
      const pair = recording.frames.slice(index, index + 2);
      if (
        requestedFirst.trim() === '' ||
        !Number.isSafeInteger(index) ||
        index < 0 ||
        pair.length !== 2 ||
        pair[0].index !== index ||
        pair[1].index !== index + 1
      ) {
        throw new Error('Choose the last stationary ball frame with an adjacent next frame.');
      }
      setEndpoints(
        await Promise.all(
          pair.map(async ({ index, sha256 }) => {
            if (!sha256) throw new Error('The original frame checksums are unavailable.');
            const response = await setupRequest('continuous-frame', { id: recording.id, index, view: 'raw' });
            return { index, frame_sha256: sha256, uri: await originalPng(await response.blob()), markers: {}, rim: [] };
          })
        )
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The original frames are unavailable.');
    } finally {
      setBusy(false);
    }
  }

  function manualFaceEvidence(value: (key: string) => string) {
    const markerCoordinates = measuredPoints(value('coordinates'), curved ? 3 : 2);
    if (markerCoordinates.length !== count)
      throw new Error(`Enter ${count} measured marker centers in A–${markerIds.at(-1)} order.`);
    return {
      calibration_id: value('calibration'),
      face_reference: {
        surface: curved ? 'curved' : 'planar',
        family: family.startsWith('hybrid-') ? 'hybrid' : family,
        model_id: value('model'),
        evidence_source: value('faceSource'),
        face_outline_xy_mm: measuredPoints(value('outline')),
        ...(curved
          ? {
              marker_xyz_mm: markerCoordinates,
              bulge_radius_mm: Number(value('bulge')),
              roll_radius_mm: Number(value('roll')),
            }
          : { marker_xy_mm: markerCoordinates }),
      },
      marker_ids_in_face_order: markerIds,
      marker_binding_source: value('binding'),
      ball_radius_mm: Number(value('radius')),
      ball_radius_source: value('radiusSource'),
    };
  }

  function resetFrameAnnotations() {
    setEndpoints((rows) => rows.map((row) => ({ ...row, markers: {}, rim: [] })));
    setConfirmed(false);
    invalidate();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!optics || !ready || !confirmed || busy) return;
    invalidate();
    const form = new FormData(event.currentTarget);
    const value = (key: string) => String(form.get(key) ?? '').trim();
    setBusy(true);
    try {
      const faceEvidence = savedSetup
        ? {
            calibration_id: 'optics-' + optics.digest,
            face_reference: savedSetup.face_reference,
            marker_ids_in_face_order: savedSetup.marker_ids_in_face_order,
            marker_binding_source: savedSetup.marker_binding_source,
            ball_radius_mm: savedSetup.ball_radius_mm,
            ball_radius_source: savedSetup.ball_radius_source,
          }
        : manualFaceEvidence(value);
      const response = await setupRequest('continuous-impact-draft-review', {
        id: recording.id,
        optics_candidate_json: optics.raw,
        ...faceEvidence,
        departure_confirmed: form.has('confirmed'),
        check_pixel_sensitivity: form.has('pixelSensitivity'),
        ...(form.has('coupledSensitivity') && { check_coupled_sensitivity: true }),
        check_marker_holdout: form.has('markerHoldout'),
        annotations: endpoints.map(({ index, frame_sha256, markers, rim }) => ({
          index,
          frame_sha256,
          marker_xy_px_by_id: markers,
          rim_xy_px: rim,
          source: 'operator_manual_visual_annotation',
        })),
        phase_hypotheses: arrayOfNumbers(value('phase')),
        phase_model_evidence: value('phaseSource'),
        tangency_tolerance_mm: Number(value('tolerance')),
        max_spread_mm: Number(value('spread')),
      });
      const result = await response.json();
      if (
        result.archived !== false ||
        result.physically_validated !== false ||
        result.sensor_contact_time_known !== false
      ) {
        throw new Error('The response did not identify a non-saving, unvalidated review.');
      }
      if (!result.impact) setWithheld(true);
      else {
        setEstimate(makeMetricShot(result, recording.id, null));
        const stress = result.pixel_sensitivity as PixelSensitivity | undefined;
        if (
          stress?.method === 'one_axis_one_endpoint_pixel_stress' &&
          stress.physically_validated === false &&
          stress.step_px === 1
        )
          setSensitivity(stress);
        const coupled = result.coupled_pixel_sensitivity as CoupledSensitivity | undefined;
        if (form.has('coupledSensitivity') && validCoupledSensitivity(coupled)) setCoupledSensitivity(coupled);
        const held = result.marker_holdout as MarkerHoldout | undefined;
        if (
          form.has('markerHoldout') &&
          held?.method === 'one_observed_marker_held_out_per_trial' &&
          held.physically_validated === false &&
          Array.isArray(held.frames) &&
          held.frames.length === endpoints.length &&
          held.frames.every(
            (row, i) =>
              row?.frame_index === endpoints[i].index &&
              row.attempted === (Object.keys(endpoints[i].markers).length === 5 ? 5 : 0) &&
              Number.isInteger(row.supported) &&
              row.supported >= 0 &&
              row.supported <= row.attempted &&
              (row.supported === 0
                ? row.max_shift_mm === null
                : Number.isFinite(row.max_shift_mm) && row.max_shift_mm !== null && row.max_shift_mm >= 0)
          )
        )
          setMarkerHoldout(held);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Contact review failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="contact-review" aria-label="Guided contact review">
      <summary>Build a contact review from original frames</summary>
      <p>
        For a planar or curved face with independently measured geometry. This review does not save a shot or validate
        physical accuracy.
      </p>
      {!optics ? (
        <p>
          Select a club with compatible saved optics, or review camera optics on a separate calibration recording from
          this exact camera and recording mode.
        </p>
      ) : (
        <>
          <p>
            {optics.source} · independent candidate {optics.digest.slice(0, 12)}
          </p>
          {suggestedPairs.length > 0 && (
            <section aria-label="Replay departure suggestions">
              <p>These are candidate frame pairs, not confirmed departures or sensor times. Check both originals.</p>
              <div className="contact-review__actions">
                {suggestedPairs.map((pair) => (
                  <button type="button" key={pair.first} disabled={busy} onClick={() => void loadPair(pair)}>
                    Inspect shot {pair.shot} · frames {pair.first}–{pair.last}
                  </button>
                ))}
              </div>
            </section>
          )}
          <label>
            Last stationary ball frame{' '}
            <input
              type="number"
              min="0"
              value={first}
              disabled={busy}
              onChange={({ target }) => {
                invalidate();
                setEndpoints([]);
                setConfirmed(false);
                setFirst(target.value);
              }}
            />
          </label>
          <button type="button" disabled={busy || !first.trim()} onClick={() => void loadPair()}>
            Load original contact frames
          </button>
          <form onSubmit={(event) => void submit(event)} onChange={invalidate}>
            <fieldset disabled={busy} className="contact-review__fields">
              <legend>Measured face and evidence</legend>
              {savedGeometry && (
                <label>
                  Geometry source{' '}
                  <select
                    value={savedSetup ? 'saved' : 'manual'}
                    onChange={(event) => {
                      setUseSavedGeometry(event.target.value === 'saved');
                      resetFrameAnnotations();
                    }}
                  >
                    <option value="saved">Saved measured geometry from {savedGeometry.clubName}</option>
                    <option value="manual">Enter independent measurements for this review</option>
                  </select>
                </label>
              )}
              {savedSetup ? (
                <div aria-label="Saved geometry used for this review">
                  <p>
                    {savedSetup.face_reference.model_id} · {savedSetup.face_reference.surface} face · {markerIds.length}{' '}
                    measured markers ({markerIds.join(', ')}) · ball radius {savedSetup.ball_radius_mm} mm
                  </p>
                  <p>
                    Use the club’s physical marker labels. Saved geometry does not identify any dot in these frames.
                  </p>
                </div>
              ) : (
                <>
                  <label>
                    Club and face type
                    <select value={family} onChange={({ target }) => setFamily(target.value)}>
                      <option value="iron">Iron · planar</option>
                      <option value="wedge">Wedge · planar</option>
                      <option value="driver">Driver · curved</option>
                      <option value="wood">Fairway wood · curved</option>
                      <option value="hybrid-planar">Hybrid · measured planar face</option>
                      <option value="hybrid-curved">Hybrid · measured curved face</option>
                    </select>
                  </label>
                  {curved && (
                    <>
                      <label>
                        Measured bulge radius in mm <input name="bulge" type="number" min="0.01" step="any" required />
                      </label>
                      <label>
                        Measured roll radius in mm <input name="roll" type="number" min="0.01" step="any" required />
                      </label>
                    </>
                  )}
                  <label>
                    Number of physical markers{' '}
                    <select
                      value={count}
                      onChange={({ target }) => {
                        setCount(Number(target.value));
                        resetFrameAnnotations();
                      }}
                    >
                      <option value="4">Four</option>
                      <option value="5">Five</option>
                    </select>
                  </label>
                  <p>
                    Enter {curved ? 'X,Y,Z' : 'X,Y'} marker coordinates and an X,Y outline in mm from the measured face
                    center (+X toe, +Y crown{curved ? ', +Z outward from the face tangent' : ''}). Use one point per
                    line and keep the same marker order in both images.
                  </p>
                  <label>
                    Calibration ID <input name="calibration" required />
                  </label>
                  <label>
                    Face model ID <input name="model" required />
                  </label>
                  <label>
                    Independent face measurement source <input name="faceSource" required />
                  </label>
                  <label>
                    Measured marker centers in A to {markerIds.at(-1)} order{' '}
                    <textarea key={curved ? 'xyz' : 'xy'} name="coordinates" required />
                  </label>
                  <label>
                    Measured face outline in perimeter order <textarea name="outline" required />
                  </label>
                  <label>
                    Marker identity evidence <input name="binding" required />
                  </label>
                  <label>
                    Ball radius in mm <input name="radius" type="number" min="0.01" step="any" required />
                  </label>
                  <label>
                    Independent ball radius source <input name="radiusSource" required />
                  </label>
                </>
              )}
              <label>
                Contact fractions (nominal first, then alternatives from 0 to 1) <input name="phase" required />
              </label>
              <label>
                Independent basis for the contact fractions <input name="phaseSource" required />
              </label>
              <label>
                Tangency tolerance in mm <input name="tolerance" type="number" min="0.01" step="any" required />
              </label>
              <label>
                Maximum spread in mm <input name="spread" type="number" min="0.01" step="any" required />
              </label>
            </fieldset>
            <p>
              Mark at least four visibly identifiable dots and eight points distributed around the visible optical ball
              rim on each original image. Do not mark inferred points or use an IR mask as the ball rim. Leave the
              review incomplete if the rim is not visible.
            </p>
            {frameHints.some(Boolean) && (
              <label>
                <input
                  type="checkbox"
                  checked={showHints}
                  onChange={(event) => {
                    event.stopPropagation();
                    setShowHints(event.target.checked);
                  }}
                />{' '}
                Show diagnostic rim hints in green. Only your yellow rim annotations count as observations.
              </label>
            )}
            <div className="contact-review__frames">
              {endpoints.map((endpoint, i) => (
                <EndpointEditor
                  key={`${endpoint.index}-${savedSetup ? 'saved' : 'manual'}-${markerIds.join(',')}`}
                  endpoint={endpoint}
                  dimensions={recording.mode}
                  markerIds={markerIds}
                  hints={showHints ? frameHints[i] : undefined}
                  disabled={busy}
                  onEdit={(updated) => {
                    invalidate();
                    setEndpoints((rows) => rows.map((row) => (row.index === updated.index ? updated : row)));
                  }}
                />
              ))}
            </div>
            <label>
              <input
                type="checkbox"
                name="confirmed"
                required
                checked={confirmed}
                disabled={busy || !ready}
                onChange={({ target }) => setConfirmed(target.checked)}
              />{' '}
              I verified the transition from stationary ball to departure on these two original frames.
            </label>
            <label>
              <input type="checkbox" name="pixelSensitivity" disabled={busy || !ready} onChange={invalidate} /> Check
              sensitivity to one-pixel annotation shifts
            </label>
            <label>
              <input type="checkbox" name="coupledSensitivity" disabled={busy || !ready} onChange={invalidate} /> Check
              sensitivity to linked optical changes in both frames
            </label>
            <label>
              <input type="checkbox" name="markerHoldout" disabled={busy || !ready} onChange={invalidate} /> Check
              sensitivity to leaving out one observed marker
            </label>
            <button disabled={!ready || !confirmed || busy}>Review annotated contact without saving</button>
          </form>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {withheld && <p role="status">No supported metric impact from this evidence.</p>}
      {estimate && (
        <div role="status">
          <p>Conditional estimate, not saved or physically validated. Sensor contact time is not known.</p>
          <RealShotImpactDiagram outline={estimate.outline_xy_mm} impact={estimate.impact} />
          <p>
            X {estimate.impact.x_mm.toFixed(2)} mm; Y {estimate.impact.y_mm.toFixed(2)} mm.
          </p>
          <p>
            Hypothesis range X {estimate.impact.x_bounds_mm.map((value) => value.toFixed(2)).join(' to ')} mm; Y{' '}
            {estimate.impact.y_bounds_mm.map((value) => value.toFixed(2)).join(' to ')} mm.
          </p>
          {sensitivity && <PixelSensitivitySummary value={sensitivity} />}
          {coupledSensitivity && <CoupledSensitivitySummary value={coupledSensitivity} />}
          {markerHoldout && <MarkerHoldoutSummary value={markerHoldout} />}
        </div>
      )}
    </details>
  );
}
