import { useEffect, useState } from 'react';
import type { BoundStudioSole } from '../services/clubStudioMesh';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ClubMarkerProfile } from './RealShotClubProfiles';
import type { ContactRecording } from './RealShotContactEvidenceDraft';
import type { GroundAddressInput } from './RealShotGroundAddressReview';
import type { ReviewedGroundBoard } from './RealShotGroundBoardReview';
import type { GroundSoleInput } from './RealShotGroundSoleReview';

type Point = [number, number];
type Origin = {
  recording_id: string;
  frame_index: number;
  delivery_sequence: number;
  payload_sha256: string;
  luminance_sha256: string;
  duplicate_of_index: number | null;
};
type StrikeInputs = {
  schema: 'openflight-ground-strike-inputs-v1';
  recording_id: string;
  calibration_revision: string;
  marker_ids: string[];
  origins: Origin[];
  archived: false;
  physically_validated: false;
  sensor_timing_verified: false;
};
export type GuidedGroundInputs = {
  board: ReviewedGroundBoard;
  address: GroundAddressInput;
  sole: GroundSoleInput | BoundStudioSole;
};
export type GuidedGroundClub = ClubMarkerProfile & {
  live_metric_setup: NonNullable<ClubMarkerProfile['live_metric_setup']>;
};

const sha = (value: unknown) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);

function validStrike(value: unknown, recording: ContactRecording, first: number, last: number): value is StrikeInputs {
  if (!value || typeof value !== 'object') return false;
  const reply = value as StrikeInputs;
  return (
    reply.schema === 'openflight-ground-strike-inputs-v1' &&
    reply.recording_id === recording.id &&
    reply.archived === false &&
    reply.physically_validated === false &&
    reply.sensor_timing_verified === false &&
    sha(reply.calibration_revision) &&
    Array.isArray(reply.marker_ids) &&
    [4, 5].includes(reply.marker_ids.length) &&
    new Set(reply.marker_ids).size === reply.marker_ids.length &&
    reply.marker_ids.every((id) => typeof id === 'string' && id.length > 0) &&
    Array.isArray(reply.origins) &&
    reply.origins.length === last - first + 1 &&
    reply.origins.every(
      (origin, i) =>
        origin?.recording_id === recording.id &&
        origin.frame_index === first + i &&
        sha(origin.payload_sha256) &&
        origin.payload_sha256 === recording.frames[first + i]?.sha256 &&
        sha(origin.luminance_sha256) &&
        Number.isSafeInteger(origin.delivery_sequence) &&
        origin.delivery_sequence >= 0 &&
        (origin.duplicate_of_index === null ||
          (Number.isSafeInteger(origin.duplicate_of_index) &&
            origin.duplicate_of_index >= 0 &&
            origin.duplicate_of_index < origin.frame_index))
    )
  );
}

function useOriginalImage(recordingId: string, origin?: Origin) {
  const [image, setImage] = useState<{ origin: Origin; uri?: string; error?: string }>();
  useEffect(() => {
    if (!origin) return;
    const controller = new AbortController();
    const index = origin.frame_index;
    let url: string | undefined;
    void (async () => {
      try {
        const response = await setupRequest(
          'continuous-frame',
          { id: recordingId, index, view: 'raw' },
          controller.signal
        );
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        if (blob.type !== 'image/png') throw new Error('The saved original image is not available.');
        url = URL.createObjectURL(blob);
        setImage({ origin, uri: url });
      } catch (failure) {
        if (!controller.signal.aborted)
          setImage({
            origin,
            error: failure instanceof Error ? failure.message : 'Original image could not be opened.',
          });
      }
    })();
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [recordingId, origin]);
  return image?.origin === origin ? image : undefined;
}

export function GuidedGroundStrikeReview({
  recording,
  currentIndex,
  club,
  inputs,
  disabled,
  onReview,
  onInvalidate,
}: {
  recording: ContactRecording;
  currentIndex: number;
  club: GuidedGroundClub;
  inputs: GuidedGroundInputs;
  disabled: boolean;
  onReview: (evidence: object, sourceMesh?: BoundStudioSole) => Promise<void>;
  onInvalidate: () => void;
}) {
  const start = Math.max(0, Math.min(currentIndex, recording.frames.length - 2));
  const [first, setFirst] = useState(String(start));
  const [last, setLast] = useState(String(Math.min(start + 3, recording.frames.length - 1)));
  const [strike, setStrike] = useState<StrikeInputs>();
  const [selected, setSelected] = useState(0);
  const [label, setLabel] = useState('');
  const [marks, setMarks] = useState<Record<number, Record<string, Point>>>({});
  const [reviewed, setReviewed] = useState<Record<number, boolean>>({});
  const [confirmed, setConfirmed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const origin = strike?.origins[selected];
  const image = useOriginalImage(recording.id, origin);
  const frameMarks = origin ? (marks[origin.frame_index] ?? {}) : {};
  const allReviewed = !!strike && strike.origins.every((receipt) => reviewed[receipt.frame_index]);

  function reset() {
    onInvalidate();
    setError('');
    setStrike(undefined);
    setMarks({});
    setReviewed({});
    setConfirmed(false);
    setSelected(0);
  }

  async function prepare() {
    reset();
    setLoading(true);
    try {
      const start = Number(first);
      const end = Number(last);
      if (
        !first.trim() ||
        !last.trim() ||
        !Number.isSafeInteger(start) ||
        !Number.isSafeInteger(end) ||
        start < 0 ||
        end <= start ||
        end >= recording.frames.length ||
        end - start >= 32
      )
        throw new Error('Choose 2–32 consecutive original frames from the open strike recording.');
      const response = await setupRequest('continuous-ground-strike-inputs', {
        id: recording.id,
        strike_window: [start, end],
        club_profile: club,
        metric_setup: club.live_metric_setup,
      });
      const value: unknown = await response.json();
      if (!validStrike(value, recording, start, end))
        throw new Error('Frame receipts do not match the open recording.');
      setLabel(value.marker_ids[0]);
      setStrike(value);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Original strike window unavailable.');
    } finally {
      setLoading(false);
    }
  }

  function edit(points: Record<string, Point>) {
    if (!origin) return;
    onInvalidate();
    const index = origin.frame_index;
    setMarks((all) => ({ ...all, [index]: points }));
    setReviewed((all) => ({ ...all, [index]: false }));
  }

  function markReviewed() {
    if (!origin) return;
    onInvalidate();
    const index = origin.frame_index;
    setReviewed((all) => ({ ...all, [index]: true }));
    if (strike && selected + 1 < strike.origins.length) setSelected(selected + 1);
  }

  function review() {
    if (!strike || !allReviewed || !confirmed || disabled || loading) return;
    const scan = 'file' in inputs.sole ? inputs.sole : undefined;
    const sole = scan?.evidence ?? inputs.sole;
    void onReview(
      {
        id: recording.id,
        board: inputs.board.source,
        address: inputs.address,
        sole,
        strike_window: [strike.origins[0].frame_index, strike.origins.at(-1)!.frame_index],
        club_profile: club,
        metric_setup: club.live_metric_setup,
        marker_measurement_frame_id:
          'protocol' in sole ? sole.protocol.measurement_frame_id : scan?.evidence.measurement_frame_id,
        expected_club_calibration_revision: strike.calibration_revision,
        fixed_camera_and_club_geometry_confirmed: true,
        annotations: strike.origins.map((receipt) => ({
          origin: receipt,
          markers: Object.entries(marks[receipt.frame_index] ?? {}).map(([identity, xy_px]) => ({
            identity,
            xy_px,
            evidence: 'observed',
          })),
        })),
      },
      scan
    );
  }

  const inactive = loading || disabled;
  return (
    <div aria-label="Guided strike observations">
      <p>
        Mark only clearly identified dots on the original frames. Leave missing, blurred or ambiguous dots unmarked.
      </p>
      <div className="impact-controls__fields">
        <label>
          First strike frame{' '}
          <input
            type="number"
            min={0}
            value={first}
            disabled={inactive}
            onChange={(event) => {
              reset();
              setFirst(event.target.value);
            }}
          />
        </label>
        <label>
          Last strike frame{' '}
          <input
            type="number"
            min={1}
            value={last}
            disabled={inactive}
            onChange={(event) => {
              reset();
              setLast(event.target.value);
            }}
          />
        </label>
        <button type="button" disabled={inactive} onClick={() => void prepare()}>
          {loading ? 'Checking originals…' : 'Load strike window'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {strike && origin && (
        <>
          <div className="impact-controls__fields">
            <label>
              Original strike frame{' '}
              <select
                value={selected}
                disabled={inactive}
                onChange={(event) => setSelected(Number(event.target.value))}
              >
                {strike.origins.map((frame, i) => (
                  <option key={frame.frame_index} value={i}>
                    {frame.frame_index}
                    {reviewed[frame.frame_index] ? ' (reviewed)' : ''}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Marker identity{' '}
              <select value={label} disabled={inactive} onChange={(event) => setLabel(event.target.value)}>
                {strike.marker_ids.map((id) => (
                  <option key={id}>{id}</option>
                ))}
              </select>
            </label>
          </div>
          {origin.duplicate_of_index !== null && (
            <p>
              Repeated original: matches frame {origin.duplicate_of_index}. This window cannot support a ground result.
            </p>
          )}
          {image?.error && <p role="alert">{image.error}</p>}
          {image?.uri ? (
            <svg
              role="img"
              aria-label="Mark visible dots on the original strike frame"
              width="640"
              viewBox={`0 0 ${recording.mode.width} ${recording.mode.height}`}
              style={{ display: 'block', maxWidth: '100%', touchAction: 'none', cursor: 'crosshair' }}
              onPointerDown={(event) => {
                if (inactive || origin.duplicate_of_index !== null || event.button !== 0) return;
                event.stopPropagation();
                const transform = event.currentTarget.getScreenCTM();
                if (!transform) return;
                const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
                if (point.x < 0 || point.y < 0 || point.x >= recording.mode.width || point.y >= recording.mode.height)
                  return;
                const next: Record<string, Point> = { ...frameMarks, [label]: [point.x, point.y] };
                edit(next);
                const missing = strike.marker_ids.find((id) => !(id in next));
                if (missing) setLabel(missing);
              }}
            >
              <image href={image.uri} width={recording.mode.width} height={recording.mode.height} />
              {Object.entries(frameMarks).map(([id, [x, y]]) => (
                <g key={id} fill="#e6fc59">
                  <circle cx={x} cy={y} r={3} />
                  <text x={x + 5} y={y - 4} fontSize={12}>
                    {id}
                  </text>
                </g>
              ))}
            </svg>
          ) : (
            !image?.error && <p>Loading original frame…</p>
          )}
          <p>{Object.keys(frameMarks).length} clear dots on this frame. Fewer than four cannot support a pose.</p>
          <div className="impact-controls__fields">
            <button
              type="button"
              disabled={inactive || !frameMarks[label]}
              onClick={() => {
                const next = { ...frameMarks };
                delete next[label];
                edit(next);
              }}
            >
              Remove selected dot
            </button>
            <button type="button" disabled={inactive || !image?.uri} onClick={markReviewed}>
              Finish checking frame
            </button>
          </div>
          <label>
            <input
              type="checkbox"
              checked={confirmed}
              disabled={inactive}
              onChange={(event) => {
                onInvalidate();
                setConfirmed(event.target.checked);
              }}
            />{' '}
            I confirmed that the camera stayed fixed and the sole and marker measurements use the same face coordinate
            frame.
          </label>
          <div className="impact-controls__fields">
            <button type="button" disabled={inactive || !allReviewed || !confirmed} onClick={review}>
              Review guided Ground replay without saving
            </button>
          </div>
        </>
      )}
    </div>
  );
}
