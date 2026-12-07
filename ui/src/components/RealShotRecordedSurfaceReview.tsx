import { RecordedSurfaceSamplePreview } from './RecordedSurfaceSamplePreview';
import { isSurfacePreview, type SurfacePreview } from '../utils/recordedSurfacePreview';
import { useEffect, useRef, useState } from 'react';
import { RealShotBoardAnnotation, type AnnotationSplit, type FaceLandmarkChoice } from './RealShotBoardAnnotation';
import { readSurfaceDraft, surfaceDraftKey, surfaceDraftStorage, writeSurfaceDraft } from '../utils/surfaceReviewDraft';
import type { FramePlan } from './RealShotBoardAnnotation';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { recordedSurfaceProfileBinding, saveRecordedSurfaceReview } from '../utils/recordedClubSurfaceReceipts';
import { guestId, observeClubBag, readClubBag } from '../utils/realShotNamedClubStore';

const sequence = (count: number, stem: string, label: string): FaceLandmarkChoice[] =>
  Array.from({ length: count }, (_, index) => ({ id: `${stem}-${index + 1}`, label: `${label} ${index + 1}` }));

const groups = [
  {
    label: 'Axes',
    points: [
      { id: 'centre', label: 'Identifiable face reference centre' },
      { id: 'toe', label: 'Toe direction point' },
      { id: 'top', label: 'Topline direction point' },
    ],
  },
  { label: 'Physical fitting points', points: sequence(8, 'surface', 'Surface fit point') },
  { label: 'Separate physical check points', points: sequence(4, 'check', 'Surface check point') },
  { label: 'Ordered visible perimeter', points: sequence(4, 'edge', 'Ordered perimeter point') },
  {
    label: 'Independent measured span',
    points: [
      { id: 'span-start', label: 'Scale span start' },
      { id: 'span-end', label: 'Scale span end' },
    ],
  },
];
const roles = groups.flatMap(({ points }) => points);
const noAssistance = new Set<string>();
const roleIds = new Set(roles.map(({ id }) => id));

type DraftInputs = {
  observations: AnnotationSplit;
  plan: FramePlan | null;
  surface: string;
  hand: string;
  span: string;
};

type Result = {
  schema: 'openflight-recorded-club-surface-review-v1';
  recording_id: string;
  surface: 'planar' | 'curved';
  physically_validated: false;
  metric_impact_ready: false;
  surface_fit_rms_mm: number;
  independent_surface_check_max_error_mm: number;
  scale_check_error_mm: number;
  bulge_radius_mm?: number | null;
  roll_radius_mm?: number | null;
  max_landmark_check_error_px: number;
  review_preview: SurfacePreview;
  named_club_face_review?: {
    player_id: string;
    club_id: string;
    shared_fit_indexes: number[];
    shared_check_indexes: number[];
    anatomical_marker_positions: { marker_id: string; xyz_face_mm: number[] }[];
    physically_validated: false;
    metric_impact_ready: false;
  };
};

export function RealShotRecordedSurfaceReview({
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
  const [configuration, setConfiguration] = useState({
    surface: '',
    hand: '',
    span: '',
    scaleIndependent: false,
    confirmedFace: false,
  });
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [savedNotice, setSavedNotice] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const resultBinding = useRef<string | undefined>(undefined);
  const pending = useRef<AbortController | null>(null);
  const [bag, setBag] = useState(readClubBag);
  const [clubKey, setClubKey] = useState('');
  const [sameClub, setSameClub] = useState(false);
  useEffect(
    () =>
      observeClubBag(() => {
        setBag(readClubBag());
        setSameClub(false);
        setResult(null);
        pending.current?.abort();
        setWorking(false);
      }),
    []
  );
  const named = bag.profiles.filter(
    (club) =>
      bag.players.some((player) => player.id === club.playerId) &&
      club.playerId !== guestId &&
      !!club.calibration_json &&
      !!club.marker_geometry_review &&
      (!club.marker_geometry_review.recording_id || club.marker_geometry_review.recording_id === recordingId)
  );
  const selected = named.find((club) => JSON.stringify([club.playerId, club.id]) === clubKey);
  const savedScale = selected?.marker_geometry_review?.club_board?.square_size_mm;
  const effectiveScale = clubBoardSquareSizeMm ?? savedScale;
  const scaleConflict = savedScale !== undefined && effectiveScale !== savedScale;
  const binding =
    selected && sameClub
      ? {
          player_id: selected.playerId,
          club_id: selected.id,
          profile: {
            club: selected.club,
            camera_identity: selected.camera_identity,
            mode: selected.mode,
            calibration_json: selected.calibration_json,
            reference_px: selected.reference_px,
          },
          marker_review: selected.marker_geometry_review,
          confirmed_same_assembly: true,
        }
      : undefined;

  useEffect(() => () => pending.current?.abort(), []);

  const [draftKey, setDraftKey] = useState<string | null | undefined>();
  const [draftPlan, setDraftPlan] = useState<FramePlan | null>(null);
  const [draftSaved, setDraftSaved] = useState(false);
  const draftInputs = useRef<DraftInputs>({
    observations: { fit_views: [], validation_views: [] },
    plan: null,
    surface: '',
    hand: '',
    span: '',
  });
  useEffect(() => {
    if (!optics) return;
    let active = true;
    void surfaceDraftKey(recordingId, optics).then((key) => {
      if (!active) return;
      const storage = surfaceDraftStorage();
      const previous = key && storage ? readSurfaceDraft(storage, key, roleIds) : null;
      if (previous) {
        draftInputs.current = previous;
        setPicked(previous.observations);
        setDraftPlan(previous.plan);
        setDraftSaved(true);
        setConfiguration({
          surface: previous.surface,
          hand: previous.hand,
          span: previous.span,
          confirmedFace: false,
          scaleIndependent: false,
        });
      }
      setDraftKey(key);
    });
    return () => {
      active = false;
    };
  }, [recordingId, optics]);

  function saveDraft(patch: Partial<DraftInputs>) {
    // The suggested frame plan arrives asynchronously. Merge it with the
    // latest edits, not with values from when its request started.
    const next = { ...draftInputs.current, ...patch };
    draftInputs.current = next;
    if (!draftKey || !(next.observations.fit_views.length || next.observations.validation_views.length || next.plan))
      return;
    const storage = surfaceDraftStorage();
    setDraftSaved(!!storage && writeSurfaceDraft(storage, draftKey, { ...next, version: 1 }));
  }

  const available = roles.filter(
    ({ id }) =>
      picked.fit_views.filter((view) => id in view.marker_pixels_px).length >= 3 &&
      picked.validation_views.filter((view) => id in view.marker_pixels_px).length >= 2
  );
  const measured = Number(configuration.span);
  const ready =
    !!optics &&
    rigid &&
    !disabled &&
    !working &&
    !scaleConflict &&
    available.length === roles.length &&
    (!clubKey || (!!selected && sameClub)) &&
    !!configuration.surface &&
    !!configuration.hand &&
    configuration.confirmedFace &&
    configuration.scaleIndependent &&
    Number.isFinite(measured) &&
    measured >= 8 &&
    measured <= 500;

  function change<K extends keyof typeof configuration>(key: K, value: (typeof configuration)[K]) {
    const next = {
      ...configuration,
      ...(key === 'span' ? { scaleIndependent: false } : {}),
      [key]: value,
    };
    setConfiguration(next);
    if (key === 'surface' || key === 'hand' || key === 'span') saveDraft({ [key]: next[key] });
    setError('');
    setResult(null);
  }

  async function review() {
    if (!ready || !optics) return;
    const controller = new AbortController();
    pending.current = controller;
    setError('');
    setSavedNotice('');
    setResult(null);
    setWorking(true);
    try {
      if (optics.size > 64 * 1024) throw new Error('Saved optics data exceeds the review limit.');
      const payload = {
        id: recordingId,
        optics_candidate_json: await optics.text(),
        ...(effectiveScale !== undefined && { club_board_square_size_mm: effectiveScale }),
        rigid_board_attachment_confirmed: true,
        visible_face_landmarks_confirmed: true,
        strike_side_confirmed: true,
        surface: configuration.surface,
        face_handedness: configuration.hand,
        scale_check: { measured_mm: measured, confirmed_independent: true },
        landmark_ids: roles.map(({ id }) => id),
        annotations: picked,
        ...(binding && { named_club_review: binding }),
      };
      if (new Blob([JSON.stringify(payload)]).size > 120 * 1024)
        throw new Error('Review fewer recorded views at once.');
      const candidate = await setupRequest('multiview-face-surface', payload, controller.signal).then(
        (response) => response.json() as Promise<Result>
      );
      const residuals = [
        candidate.surface_fit_rms_mm,
        candidate.independent_surface_check_max_error_mm,
        candidate.scale_check_error_mm,
        candidate.max_landmark_check_error_px,
      ];
      if (
        candidate.schema !== 'openflight-recorded-club-surface-review-v1' ||
        candidate.recording_id !== recordingId ||
        candidate.physically_validated !== false ||
        candidate.metric_impact_ready !== false ||
        !isSurfacePreview(candidate.review_preview) ||
        residuals.some((value) => !Number.isFinite(value) || value < 0)
      )
        throw new Error('The review did not return valid checks for this clip.');
      const clubResult = candidate.named_club_face_review;
      if (
        !!clubResult !== !!selected ||
        (clubResult &&
          (clubResult.player_id !== selected?.playerId ||
            clubResult.club_id !== selected?.id ||
            clubResult.physically_validated !== false ||
            clubResult.metric_impact_ready !== false ||
            !Array.isArray(clubResult.anatomical_marker_positions) ||
            clubResult.anatomical_marker_positions.length !== selected.reference_px.length))
      )
        throw new Error('The review did not match the selected saved club.');
      if (!controller.signal.aborted) {
        resultBinding.current = selected ? recordedSurfaceProfileBinding(selected) : undefined;
        setResult(candidate);
      }
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Face surface review failed.');
    } finally {
      if (!controller.signal.aborted) setWorking(false);
    }
  }

  async function saveReview() {
    const checked = result?.named_club_face_review;
    const hand = configuration.hand;
    if (
      !selected ||
      !result ||
      !checked ||
      checked.player_id !== selected.playerId ||
      checked.club_id !== selected.id ||
      result.recording_id !== recordingId ||
      !sameClub ||
      working ||
      disabled ||
      (hand !== 'left' && hand !== 'right')
    )
      return;
    if (resultBinding.current !== recordedSurfaceProfileBinding(selected)) {
      setError('The club reference changed. Run the surface review again before saving.');
      return;
    }
    setError('');
    setSavedNotice('');
    setWorking(true);
    try {
      await saveRecordedSurfaceReview(selected, {
        recordingId,
        fitIndexes: checked.shared_fit_indexes,
        checkIndexes: checked.shared_check_indexes,
        surface: result.surface,
        handedness: hand,
        preview: result.review_preview,
        markerGeometry: {
          markers: checked.anatomical_marker_positions.map((row) => ({
            markerId: row.marker_id,
            xyzMm: row.xyz_face_mm,
          })),
          ...(result.surface === 'curved' && {
            bulgeRadiusMm: result.bulge_radius_mm ?? undefined,
            rollRadiusMm: result.roll_radius_mm ?? undefined,
          }),
        },
        independentSurfaceErrorMm: result.independent_surface_check_max_error_mm,
        independentScaleErrorMm: result.scale_check_error_mm,
      });
      setSavedNotice(`Saved a review for ${selected.club}. Live calibration is unchanged.`);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this review.');
    } finally {
      setWorking(false);
    }
  }

  return (
    <details aria-label="Review measured club surface">
      <summary>Review measured club surface</summary>
      <p>
        Use the original clip with the checkerboard rigidly fixed to the club. For every role, identify the same
        physical point in three fitting camera views and two distinct check camera views. The physical surface fitting
        points and the separate physical check points are different locations on the face.
      </p>
      <p>
        Spread surface points across both directions. Pick four identifiable edge points in perimeter order. Do not fill
        a hidden edge or centre. If a point cannot be checked, no face candidate is produced.
      </p>
      {effectiveScale !== undefined && (
        <p>Club clip: {effectiveScale} mm per square. The stored camera optics do not change.</p>
      )}
      {scaleConflict && (
        <p role="alert">Use {savedScale} mm, the same checkerboard scale as the saved marker review.</p>
      )}
      {optics && draftKey === undefined && <p>Opening the recorded surface draft…</p>}
      {draftSaved && <p>Added views are saved locally as a review draft. This does not save a club profile.</p>}
      {(named.length > 0 || clubKey) && (
        <fieldset disabled={disabled || working}>
          <legend>Optional comparison with saved marker geometry</legend>
          <label>
            Compare with saved club
            <select
              value={clubKey}
              onChange={(event) => {
                setClubKey(event.target.value);
                setSameClub(false);
                setResult(null);
                setError('');
              }}
            >
              <option value="">Review surface only</option>
              {clubKey && !selected && (
                <option value={clubKey} disabled>
                  Saved marker review is no longer available
                </option>
              )}
              {named.map((club) => (
                <option key={JSON.stringify([club.playerId, club.id])} value={JSON.stringify([club.playerId, club.id])}>
                  {club.club} · {bag.players.find((player) => player.id === club.playerId)?.name}
                </option>
              ))}
            </select>
          </label>
          {selected && (
            <label>
              <input
                type="checkbox"
                checked={sameClub}
                onChange={(event) => {
                  setSameClub(event.target.checked);
                  setResult(null);
                  setError('');
                }}
              />
              I confirm this is the same physical club and rigid board assembly as in the saved marker review
            </label>
          )}
        </fieldset>
      )}
      <RealShotBoardAnnotation
        key={draftKey ?? 'no-draft-key'}
        initialPlan={draftPlan}
        namedViewReview={binding}
        onPlan={(plan) => {
          setDraftPlan(plan);
          saveDraft({ plan });
        }}
        recordingId={recordingId}
        frameIndex={frameIndex}
        optics={optics}
        clubBoardSquareSizeMm={effectiveScale}
        annotations={picked}
        rigid={rigid}
        assistedHashes={noAssistance}
        onAssisted={() => {}}
        seedMarkerIds={null}
        faceLandmarks={roles}
        annotationHeading="Mark physical surface points in saved frames"
        advanceOnClick
        disabled={disabled || working || !rigid || scaleConflict || (!!optics && draftKey === undefined)}
        onChange={(next) => {
          setPicked(next);
          saveDraft({ observations: next });
          setConfiguration((current) => ({ ...current, confirmedFace: false, scaleIndependent: false }));
          setResult(null);
          setError('');
        }}
      />
      <ul aria-label="Physical surface evidence progress">
        {groups.map(({ label, points }) => {
          const missing = points.filter((point) => !available.includes(point));
          return (
            <li key={label}>
              {label}: {points.length - missing.length}/{points.length} supported.
              {missing.length > 0 && <small> Missing: {missing.map((point) => point.label).join(', ')}.</small>}
            </li>
          );
        })}
      </ul>
      <fieldset disabled={disabled || working || !optics || !rigid || draftKey === undefined}>
        <legend>Independent scale and striking side</legend>
        <label>
          Face surface
          <select value={configuration.surface} onChange={(event) => change('surface', event.target.value)}>
            <option value="">Choose surface</option>
            <option value="planar">Planar</option>
            <option value="curved">Curved</option>
          </select>
        </label>
        <label>
          Actual club hand
          <select value={configuration.hand} onChange={(event) => change('hand', event.target.value)}>
            <option value="">Choose club hand</option>
            <option value="right">Right</option>
            <option value="left">Left</option>
          </select>
        </label>
        <label>
          Independently measured span (mm)
          <input
            type="number"
            min="8"
            max="500"
            step="any"
            value={configuration.span}
            onChange={(event) => change('span', event.target.value)}
          />
        </label>
        <p>
          Measure between the two distinct marked scale points on the fixed assembly. Do not reuse the checkerboard
          pitch.
        </p>
        <label>
          <input
            type="checkbox"
            checked={configuration.scaleIndependent}
            onChange={(event) => change('scaleIndependent', event.target.checked)}
          />
          I measured that separate physical span
        </label>
        <label>
          <input
            type="checkbox"
            checked={configuration.confirmedFace}
            onChange={(event) => change('confirmedFace', event.target.checked)}
          />
          I marked the same physical points across the views and was looking at the striking side
        </label>
      </fieldset>
      <button type="button" disabled={!ready} onClick={() => void review()}>
        {working ? 'Checking surface evidence…' : 'Review the measured surface'}
      </button>
      {error && <p role="alert">{error}</p>}
      {savedNotice && <p role="status">{savedNotice}</p>}
      {result && (
        <section aria-label="Measured surface review result">
          <p role="status">Review candidate only. No club profile changed and no impact measurement was produced.</p>
          <RecordedSurfaceSamplePreview data={result.review_preview} />
          {result.named_club_face_review && selected && (
            <p>
              {selected.club}: compared {result.named_club_face_review.anatomical_marker_positions.length} saved markers
              using matching original views and checkerboard orientation. Review only; no live settings changed.
            </p>
          )}
          {result.named_club_face_review && selected && sameClub && (
            <button type="button" disabled={disabled || working} onClick={() => void saveReview()}>
              Save surface review for this club
            </button>
          )}
          <dl>
            <dt>Physical scale check error</dt>
            <dd>{result.scale_check_error_mm.toFixed(2)} mm</dd>
            <dt>Independent physical surface check error</dt>
            <dd>{result.independent_surface_check_max_error_mm.toFixed(2)} mm</dd>
            <dt>Original camera landmark check error</dt>
            <dd>{result.max_landmark_check_error_px.toFixed(2)} px</dd>
          </dl>
        </section>
      )}
    </details>
  );
}
