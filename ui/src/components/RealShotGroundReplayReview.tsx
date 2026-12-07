import { useState } from 'react';
import { reviewLocalGroundMesh, type BoundStudioSole } from '../services/clubStudioMesh';
import { GroundClearancePlot } from './GroundClearancePlot';
import { GuidedGroundStrikeReview, type GuidedGroundInputs, type GuidedGroundClub } from './GuidedGroundStrikeReview';
import type { ContactRecording } from './RealShotContactEvidenceDraft';
import { parseGroundClearanceSamples } from '../utils/groundClearanceSamples';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

const SCHEMA = 'openflight-ground-replay-review-v1';

type Observation = {
  status: 'estimated' | 'sampled' | 'no_crossing_in_model' | 'withheld';
  reason: string | null;
  ball_relative_mm: number | null;
  frame_bracket: [number, number] | null;
  sample_frame: number | null;
};

type GroundReplay = {
  schema: typeof SCHEMA;
  recording_id: string;
  sole_mesh_sha256?: string | null;
  physically_validated: false;
  archived: false;
  result: {
    physically_validated: false;
    sensor_timing_verified: false;
    departure_order?: unknown;
    analysis: { first_contact: Observation; low_point: Observation; clearance_samples?: unknown };
  };
};

const reasons: Record<string, string> = {
  missing_or_unqualified_replay_pose: 'The original frames did not support enough reliable club poses.',
  pose_original_frame_mismatch: 'The club observations did not match the original frame evidence.',
  nonconsecutive_delivery_evidence: 'The recording did not support a continuous frame window.',
  repeated_frame_evidence: 'Some frame evidence was repeated.',
  rotating_sole_path_crosses_between_clear_samples:
    'The sole may pass below the plane between two clear frames. The first crossing could not be established.',
};

function observation(value: unknown, kind: 'crossing' | 'low-point'): value is Observation {
  if (!value || typeof value !== 'object') return false;
  const row = value as Observation;
  if (row.status === 'withheld' || (kind === 'crossing' && row.status === 'no_crossing_in_model')) {
    return row.ball_relative_mm === null;
  }
  if (!Number.isFinite(row.ball_relative_mm)) return false;
  if (kind === 'low-point')
    return row.status === 'sampled' && Number.isSafeInteger(row.sample_frame) && row.sample_frame! >= 0;
  return (
    row.status === 'estimated' &&
    Array.isArray(row.frame_bracket) &&
    row.frame_bracket.length === 2 &&
    row.frame_bracket.every((index) => Number.isSafeInteger(index) && index >= 0) &&
    row.frame_bracket[1] > row.frame_bracket[0]
  );
}

function validReview(value: unknown, recordingId: string): value is GroundReplay {
  if (!value || typeof value !== 'object') return false;
  const reply = value as GroundReplay;
  return (
    reply.schema === SCHEMA &&
    reply.recording_id === recordingId &&
    reply.archived === false &&
    reply.physically_validated === false &&
    reply.result?.physically_validated === false &&
    reply.result.sensor_timing_verified === false &&
    observation(reply.result.analysis?.first_contact, 'crossing') &&
    observation(reply.result.analysis?.low_point, 'low-point')
  );
}

function GroundDepartureNotice({ value, crossing }: { value: unknown; crossing: Observation }) {
  if (!value || typeof value !== 'object') return null;
  const row = value as Record<string, unknown>;
  if (row.physically_validated !== false || row.sensor_timing_verified !== false) return null;
  const separate = crossing.status === 'estimated';
  let text = 'Inconclusive. The original frames did not establish separate intervals.';
  if (row.order === 'modeled_crossing_before_departure' && separate) {
    text = 'The modeled sole crossing precedes the detected ball departure in these frames.';
  } else if (row.order === 'departure_before_modeled_crossing' && separate) {
    text = 'The detected ball departure precedes the modeled sole crossing in these frames.';
  } else if (row.order !== 'inconclusive') {
    return null;
  }
  return (
    <section aria-label="Ground model and ball departure">
      <h4>Ground model and ball departure</h4>
      <p>{text}</p>
      <p>This does not identify which physical contact occurred first.</p>
    </section>
  );
}

function position(offset: number) {
  return `${Math.abs(offset).toFixed(1)} mm ${offset < 0 ? 'before' : offset > 0 ? 'after' : 'from'} the ball reference`;
}

function GroundOutcome({ row, name }: { row: Observation; name: string }) {
  return (
    <section aria-label={name}>
      <h4>{name}</h4>
      {row.status === 'withheld' ? (
        <p>Withheld. {reasons[row.reason ?? ''] ?? 'The reviewed evidence did not support this result.'}</p>
      ) : row.status === 'no_crossing_in_model' ? (
        <p>No crossing found in the reviewed model window. This does not rule out physical contact.</p>
      ) : (
        <>
          <p>Model estimate: {position(row.ball_relative_mm!)}.</p>
          {row.status === 'estimated' ? (
            <p>First model crossing between frames {row.frame_bracket!.join('–')}.</p>
          ) : (
            <p>Lowest sampled club position at frame {row.sample_frame}.</p>
          )}
        </>
      )}
    </section>
  );
}

function GroundReplayPlot({ crossing, low }: { crossing: Observation; low: Observation }) {
  const events = [
    { offset: crossing.ball_relative_mm, label: 'Ground crossing', color: '#155e54', y: 40 },
    { offset: low.ball_relative_mm, label: 'Low point', color: '#075985', y: 108 },
  ].filter(
    (event): event is { offset: number; label: string; color: string; y: number } =>
      typeof event.offset === 'number' && Number.isFinite(event.offset)
  );
  if (!events.length) return null;
  const scale = Math.max(10, ...events.map((event) => Math.abs(event.offset))) * 1.18;
  return (
    <svg
      role="img"
      aria-label="Modeled positions relative to the ball reference"
      viewBox="0 0 640 155"
      style={{ display: 'block', width: '100%', maxWidth: '640px', background: '#f1f5f4', borderRadius: '8px' }}
    >
      <line x1="30" x2="610" y1="75" y2="75" stroke="#64748b" />
      <line x1="320" x2="320" y1="30" y2="116" stroke="#64748b" strokeDasharray="4 4" />
      <text x="30" y="146" fill="#334155" fontSize="14">
        Before
      </text>
      <text x="320" y="146" fill="#334155" fontSize="14" textAnchor="middle">
        Ball reference
      </text>
      <text x="610" y="146" fill="#334155" fontSize="14" textAnchor="end">
        After
      </text>
      {events.map(({ offset, label, y, color }) => {
        const x = 320 + (265 * offset) / scale;
        return (
          <g key={label}>
            <line x1={x} x2={x} y1={y} y2="75" stroke={color} strokeWidth="2" />
            <circle cx={x} cy={y} r="5" fill={color} />
            <text
              x={Math.max(78, Math.min(562, x))}
              y={y + (y < 75 ? -10 : 20)}
              fill={color}
              fontSize="13"
              textAnchor="middle"
            >
              {label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function RealShotGroundReplayReview({
  recordingId,
  guided,
  readiness,
  onRemoveStudioSole,
}: {
  recordingId: string;
  guided?: { recording: ContactRecording; currentIndex: number; inputs: GuidedGroundInputs; club: GuidedGroundClub };
  readiness?: boolean[];
  onRemoveStudioSole?: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<GroundReplay | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const analysis = result?.result.analysis;
  const samples = parseGroundClearanceSamples(analysis?.clearance_samples);

  function invalidate() {
    setResult(null);
    setError('');
  }

  async function review(guidedEvidence?: object, sourceMesh?: BoundStudioSole) {
    if ((!file && !guidedEvidence) || busy) return;
    setBusy(true);
    setResult(null);
    setError('');
    try {
      if (!guidedEvidence && file && file.size > 128 * 1024)
        throw new Error('Choose a ground replay evidence file up to 128 KiB.');
      const evidence: unknown = guidedEvidence ?? JSON.parse(await file!.text());
      if (!evidence || typeof evidence !== 'object' || !('id' in evidence) || evidence.id !== recordingId) {
        throw new Error('The evidence must name the open strike recording.');
      }
      const data: unknown = sourceMesh
        ? await reviewLocalGroundMesh(sourceMesh.file, evidence)
        : await (await setupRequest('continuous-ground-replay-review', evidence)).json();
      if (!validReview(data, recordingId) || (sourceMesh && data.sole_mesh_sha256 !== sourceMesh.result.mesh_sha256))
        throw new Error('The response was not a matching non-saving model review.');
      setResult(data);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Ground replay review failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Ground model review">
      <summary>Review Ground Impact and Low Point</summary>
      <p>Review first ground crossing and the lowest sampled club position separately. Nothing is saved.</p>
      {readiness && (
        <>
          {!guided && (
            <p>
              In Settings → Calibration, review the ground board, stationary ball and measured sole. Then reopen the
              strike recording and select the club with compatible saved optics and the same measured ball size.
            </p>
          )}
          <ul aria-label="Ground replay preparation">
            {['Ground board', 'Stationary ball', 'Measured sole for selected club', 'Compatible club and optics'].map(
              (name, i) => (
                <li key={name}>
                  {name}: {readiness[i] ? 'Ready' : 'Not ready'}
                </li>
              )
            )}
          </ul>
        </>
      )}
      {onRemoveStudioSole && (
        <div>
          <p>Original registered scan selected for this club’s sole.</p>
          <button type="button" disabled={busy} onClick={onRemoveStudioSole}>
            Remove selected scan sole
          </button>
        </div>
      )}
      {guided && (
        <GuidedGroundStrikeReview
          key={JSON.stringify([guided.inputs, guided.club])}
          {...guided}
          disabled={busy}
          onReview={review}
          onInvalidate={invalidate}
        />
      )}
      <details open={!guided}>
        <summary>Advanced: open a prepared Ground evidence file</summary>
        <label>
          Ground replay evidence
          <input
            type="file"
            accept=".json,application/json"
            disabled={busy}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setResult(null);
              setError('');
            }}
          />
        </label>
        <button type="button" disabled={!file || busy} onClick={() => void review()}>
          {busy ? 'Reviewing original frames…' : 'Review ground replay without saving'}
        </button>
      </details>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div aria-label="Conditional ground model results" aria-live="polite">
          <p>
            Conditional model only. Not saved or physically validated. Frame indices do not establish sensor timing.
          </p>
          {samples.length > 0 ? (
            <GroundClearancePlot
              samples={samples}
              contact={result.result.analysis.first_contact.ball_relative_mm}
              low={
                result.result.analysis.low_point.ball_relative_mm !== null
                  ? {
                      offset: result.result.analysis.low_point.ball_relative_mm,
                      frame: result.result.analysis.low_point.sample_frame,
                    }
                  : null
              }
            />
          ) : (
            <GroundReplayPlot crossing={result.result.analysis.first_contact} low={result.result.analysis.low_point} />
          )}
          <GroundOutcome name="Ground Impact" row={result.result.analysis.first_contact} />
          <GroundDepartureNotice
            value={result.result.departure_order}
            crossing={result.result.analysis.first_contact}
          />
          <GroundOutcome name="Low Point" row={result.result.analysis.low_point} />
        </div>
      )}
    </details>
  );
}
