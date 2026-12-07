import { useEffect, useRef, useState } from 'react';
import { RealShotBoardAnnotation, type AnnotationSplit, type FaceLandmarkChoice } from './RealShotBoardAnnotation';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

const landmarks: readonly FaceLandmarkChoice[] = [
  { id: 'centre', label: 'Identifiable face reference centre' },
  { id: 'toe', label: 'Toe reference' },
  { id: 'heel', label: 'Heel reference' },
  { id: 'top', label: 'Topline reference' },
  { id: 'sole', label: 'Sole reference' },
];
const noAssistance = new Set<string>();
type Row = { label: string; xyz_board_mm: [number, number, number]; evidence: { held_out_max_error_px: number } };
type Result = {
  schema: 'openflight-recorded-face-landmarks-review-v1';
  recording_id: string;
  landmarks: Row[];
  face_origin_known: false;
  metric_impact_ready: false;
  physically_validated: false;
};

export function RealShotFaceLandmarkReview({
  recordingId,
  frameIndex,
  optics,
  rigid,
  clubBoardSquareSizeMm,
  disabled,
}: {
  recordingId: string;
  frameIndex: number;
  optics: File | null;
  rigid: boolean;
  clubBoardSquareSizeMm?: number;
  disabled: boolean;
}) {
  const [picked, setPicked] = useState<AnnotationSplit>({ fit_views: [], validation_views: [] });
  const [confirmed, setConfirmed] = useState(false);
  const [working, setWorking] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState('');
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const counts = landmarks.map(({ id, label }) => ({
    id,
    label,
    fit: picked.fit_views.filter((view) => id in view.marker_pixels_px).length,
    check: picked.validation_views.filter((view) => id in view.marker_pixels_px).length,
  }));
  const supported = counts.filter(({ fit, check }) => fit >= 3 && check >= 2).map(({ id }) => id);

  async function review() {
    if (!optics || !supported.length || !confirmed || !rigid) return;
    const controller = new AbortController();
    pending.current = controller;
    setError('');
    setResult(null);
    setWorking(true);
    try {
      if (optics.size > 64 * 1024) throw new Error('Saved optics data exceeds the review limit.');
      const select = (rows: AnnotationSplit['fit_views']) =>
        rows
          .map((row) => ({
            ...row,
            marker_pixels_px: Object.fromEntries(
              Object.entries(row.marker_pixels_px).filter(([id]) => supported.includes(id))
            ),
          }))
          .filter((row) => Object.keys(row.marker_pixels_px).length > 0);
      const payload = {
        id: recordingId,
        optics_candidate_json: await optics.text(),
        ...(clubBoardSquareSizeMm !== undefined && { club_board_square_size_mm: clubBoardSquareSizeMm }),
        rigid_board_attachment_confirmed: true,
        visible_face_landmarks_confirmed: true,
        landmark_ids: supported,
        annotations: { fit_views: select(picked.fit_views), validation_views: select(picked.validation_views) },
      };
      if (new Blob([JSON.stringify(payload)]).size > 120 * 1024)
        throw new Error('Review fewer recorded views at once.');
      const solution = await setupRequest('multiview-face-landmarks', payload, controller.signal).then(
        (response) => response.json() as Promise<Result>
      );
      if (
        solution.schema !== 'openflight-recorded-face-landmarks-review-v1' ||
        solution.recording_id !== recordingId ||
        solution.face_origin_known !== false ||
        solution.metric_impact_ready !== false ||
        solution.physically_validated !== false ||
        !Array.isArray(solution.landmarks) ||
        solution.landmarks.length !== supported.length ||
        solution.landmarks.some(
          (row, index) =>
            row.label !== supported[index] ||
            !Array.isArray(row.xyz_board_mm) ||
            row.xyz_board_mm.length !== 3 ||
            !row.xyz_board_mm.every(Number.isFinite) ||
            !Number.isFinite(row.evidence?.held_out_max_error_px)
        )
      ) {
        throw new Error('The review did not return valid landmarks for this clip.');
      }
      if (!controller.signal.aborted) setResult(solution);
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Face landmark review failed.');
    } finally {
      if (!controller.signal.aborted) setWorking(false);
    }
  }

  return (
    <details aria-label="Review visible face landmarks">
      <summary>Review visible face landmarks</summary>
      <p>
        Use the same board-and-club clip and matching camera optics. Pick identifiable points on the striking face, not
        reflection dots or the hosel. If the centre or an edge is not identifiable, leave it unmarked. A reviewed point
        is not a validated face centre, contour, or impact result.
      </p>
      {!optics && <p>Choose matching camera optics above before marking points.</p>}
      {!rigid && <p>Confirm the board was fixed to the club above before marking points.</p>}
      <RealShotBoardAnnotation
        recordingId={recordingId}
        frameIndex={frameIndex}
        optics={optics}
        clubBoardSquareSizeMm={clubBoardSquareSizeMm}
        annotations={picked}
        rigid={rigid}
        assistedHashes={noAssistance}
        onAssisted={() => {}}
        seedMarkerIds={null}
        faceLandmarks={landmarks}
        disabled={disabled || working || !rigid}
        onChange={(next) => {
          setPicked(next);
          setConfirmed(false);
          setResult(null);
          setError('');
        }}
      />
      <ul aria-label="Face landmark evidence">
        {counts.map(({ id, label, fit, check }) => (
          <li key={id}>
            {label}: {fit}/3 fit, {check}/2 check.{' '}
            {supported.includes(id) ? 'Ready to review.' : 'Withheld: not enough visible original observations.'}
          </li>
        ))}
      </ul>
      <label>
        <input
          type="checkbox"
          checked={confirmed}
          disabled={disabled || working || !optics || !rigid || !supported.length}
          onChange={(event) => {
            setConfirmed(event.target.checked);
            setResult(null);
          }}
        />{' '}
        I marked the same physical landmarks in the fitting and check frames
      </label>
      <button
        type="button"
        disabled={disabled || working || !rigid || !optics || !confirmed || !supported.length}
        onClick={() => void review()}
      >
        {working ? 'Reviewing observed landmarks…' : 'Review only the supported face landmarks'}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <section aria-label="Face landmark review result">
          <p role="status">Review only. No club profile changed and no impact measurement was produced.</p>
          <ul>
            {result.landmarks.map((row) => (
              <li key={row.label}>
                {landmarks.find(({ id }) => id === row.label)?.label}: maximum held-out error{' '}
                {row.evidence.held_out_max_error_px.toFixed(2)} px.
              </li>
            ))}
          </ul>
        </section>
      )}
    </details>
  );
}
