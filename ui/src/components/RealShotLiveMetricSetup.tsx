import { useEffect, useRef, useState, type FormEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ClubMarkerProfile } from './RealShotClubProfiles';
import type { NamedClub } from '../utils/realShotNamedClubStore';
import {
  recordedSurfaceProfileBinding,
  savedRecordedSurfaceReview,
  type RecordedSurfaceReceipt,
} from '../utils/recordedClubSurfaceReceipts';

type Family = 'iron' | 'wedge' | 'driver' | 'wood' | 'hybrid';
type FaceChoice = Exclude<Family, 'hybrid'> | 'hybrid-planar' | 'hybrid-curved';
type Face = {
  surface: 'planar' | 'curved';
  family: Family;
  model_id: string;
  evidence_source: string;
  marker_xy_mm?: number[][];
  marker_xyz_mm?: number[][];
  face_outline_xy_mm: number[][];
  bulge_radius_mm?: number;
  roll_radius_mm?: number;
};

export type LiveMetricMeasurements = {
  face_reference: Face;
  face_handedness?: 'right' | 'left';
  ball_radius_mm: number;
  ball_radius_source: string;
};

export type LiveMetricSetup = LiveMetricMeasurements & {
  schema: 'openflight-live-metric-setup-v1';
  marker_ids_in_face_order: string[];
  reference_marker_ids: string[];
  marker_binding_source: string;
  reference_confirmed: true;
};

function points(raw: string, dimensions: number) {
  return raw
    .trim()
    .split(/[;\n]+/)
    .map((part) => {
      const row = part
        .trim()
        .split(/[,\s]+/)
        .map(Number);
      if (row.length !== dimensions || !row.every(Number.isFinite)) {
        throw new Error('Enter one finite measured point per line.');
      }
      return row;
    });
}

function format(rows?: number[][]) {
  return (Array.isArray(rows) && rows.every(Array.isArray) ? rows : []).map((row) => row.join(', ')).join('\n') ?? '';
}

function candidateGeometry(raw?: string): Partial<Face> {
  try {
    const value = JSON.parse(raw ?? '');
    return value.geometry && typeof value.geometry === 'object' ? value.geometry : {};
  } catch {
    return {};
  }
}

export function RealShotLiveMetricSetup({
  profile,
  retainedMeasurements,
  reviewedClub,
  disabled,
  onSave,
}: {
  profile: ClubMarkerProfile;
  retainedMeasurements?: LiveMetricMeasurements;
  reviewedClub?: NamedClub;
  disabled: boolean;
  onSave: (setup?: LiveMetricSetup) => void;
}) {
  const prior = profile.live_metric_setup;
  const measurements = prior ?? retainedMeasurements;
  const savedGeometry = measurements?.face_reference ?? candidateGeometry(profile.calibration_json);
  const [availableReview, setAvailableReview] = useState<{ review: RecordedSurfaceReceipt; binding: string }>();
  const [draftReview, setDraftReview] = useState<{ review: RecordedSurfaceReceipt; binding: string }>();
  const formElement = useRef<HTMLFormElement>(null);
  const independentBallInput = useRef<{ radius: string; source: string } | undefined>(undefined);
  const clubBinding = reviewedClub ? recordedSurfaceProfileBinding(reviewedClub) : undefined;
  useEffect(() => {
    if (!reviewedClub) return;
    let active = true;
    void savedRecordedSurfaceReview(reviewedClub)
      .then(({ review }) => {
        if (active)
          setAvailableReview(review?.markerGeometry && clubBinding ? { review, binding: clubBinding } : undefined);
      })
      .catch(() => {
        if (active) setAvailableReview(undefined);
      });
    return () => {
      active = false;
    };
  }, [reviewedClub, clubBinding]);
  const fromReview = draftReview?.review;
  const reviewedGeometry = fromReview?.markerGeometry;
  const geometry =
    fromReview && reviewedGeometry
      ? {
          model_id: savedGeometry.model_id ?? profile.club,
          evidence_source: `Recorded surface review ${fromReview.recordingId}`,
          marker_xyz_mm: reviewedGeometry.markers.map(({ xyzMm }) => xyzMm),
          face_outline_xy_mm: fromReview.preview.outline_xy,
          bulge_radius_mm: reviewedGeometry.bulgeRadiusMm,
          roll_radius_mm: reviewedGeometry.rollRadiusMm,
        }
      : savedGeometry;
  const [faceChoice, setFaceChoice] = useState<FaceChoice>(
    savedGeometry.family === 'hybrid'
      ? savedGeometry.surface === 'curved'
        ? 'hybrid-curved'
        : 'hybrid-planar'
      : (savedGeometry.family ?? (savedGeometry.surface === 'curved' ? 'driver' : 'iron'))
  );
  const [planarMarkerSpace, setPlanarMarkerSpace] = useState(geometry.marker_xyz_mm ? 'xyz' : 'xy');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [referenceOrder, setReferenceOrder] = useState(prior?.reference_marker_ids.join(', ') ?? '');
  const [referenceConfirmed, setReferenceConfirmed] = useState(false);
  const [reviewOrderProposed, setReviewOrderProposed] = useState(false);
  const [manualSlots, setManualSlots] = useState<Partial<Record<number, string>>>({});
  const family: Family = faceChoice === 'hybrid-planar' || faceChoice === 'hybrid-curved' ? 'hybrid' : faceChoice;
  const curved = faceChoice === 'driver' || faceChoice === 'wood' || faceChoice === 'hybrid-curved';
  const measuredMarkerDepth = curved || planarMarkerSpace === 'xyz';
  const markerIds = ['A', 'B', 'C', 'D', 'E'].slice(0, profile.reference_px.length);
  const assigned = referenceOrder.trim().split(/[\s,]+/);
  const validOrder = assigned.length === markerIds.length && markerIds.every((id) => assigned.includes(id));
  const anchors = markerIds.flatMap((_, reference_index) => {
    const marker_id = manualSlots[reference_index];
    return marker_id && marker_id === assigned[reference_index] ? [{ reference_index, marker_id }] : [];
  });

  function changeOrder(order: string) {
    setReferenceOrder(order);
    setReferenceConfirmed(false);
    setReviewOrderProposed(false);
  }

  function changeSlot(index: number, label: string) {
    setManualSlots((slots) => ({ ...slots, [index]: label || undefined }));
    changeOrder(markerIds.map((_, slot) => (slot === index ? label || '-' : assigned[slot] || '-')).join(', '));
  }

  function proposeReviewedOrder() {
    if (!fromReview || !reviewedGeometry || !clubBinding || draftReview?.binding !== clubBinding) return;
    if (reviewedGeometry.markers.length !== markerIds.length) return;
    setManualSlots({});
    // Draft aliases follow the exact already-reviewed image-slot order.
    changeOrder(markerIds.join(', '));
    setReviewOrderProposed(true);
    setError('');
    setNotice('Suggested from the saved reference. Verify every marker against the club before confirming.');
  }

  function loadReviewedGeometry() {
    if (!availableReview || !formElement.current || availableReview.binding !== clubBinding) return;
    const requiredSurface = curved ? 'curved' : 'planar';
    if (availableReview.review.surface !== requiredSurface) {
      setError(`Choose a ${availableReview.review.surface} club face type before loading these measurements.`);
      return;
    }
    keepIndependentBallInput();
    setPlanarMarkerSpace('xyz');
    setManualSlots({});
    changeOrder('');
    setDraftReview({ ...availableReview });
    setError('');
    setNotice('Reviewed measurements loaded into this draft only. Verify each marker before saving.');
  }

  function keepIndependentBallInput() {
    if (!formElement.current) return;
    const fields = new FormData(formElement.current);
    independentBallInput.current = {
      radius: String(fields.get('radius') ?? ''),
      source: String(fields.get('radiusSource') ?? ''),
    };
  }

  function discardReviewedGeometry() {
    keepIndependentBallInput();
    setDraftReview(undefined);
    setPlanarMarkerSpace(savedGeometry.marker_xyz_mm ? 'xyz' : 'xy');
    setManualSlots({});
    changeOrder(prior?.reference_marker_ids.join(', ') ?? '');
    setError('');
    setNotice('Reviewed draft removed. Your saved live setup is unchanged.');
  }

  function setupFromForm(
    form: HTMLFormElement,
    confirmed: boolean
  ): Omit<LiveMetricSetup, 'reference_confirmed'> & { reference_confirmed: boolean } {
    if (draftReview && draftReview.binding !== clubBinding)
      throw new Error('The saved club reference changed. Reopen this club and review the saved geometry.');
    if (fromReview && (curved ? 'curved' : 'planar') !== fromReview.surface)
      throw new Error('Choose a face type that matches the loaded surface review.');
    const fields = new FormData(form);
    const value = (name: string) => String(fields.get(name) ?? '').trim();
    const measuredMarkers =
      reviewedGeometry?.markers.map(({ xyzMm }) => xyzMm) ?? points(value('markers'), measuredMarkerDepth ? 3 : 2);
    if (measuredMarkers.length !== markerIds.length)
      throw new Error('Measured markers must match the saved reference count.');
    const handedness = fromReview?.handedness ?? value('faceHandedness');
    return {
      schema: 'openflight-live-metric-setup-v1' as const,
      face_reference: {
        family,
        surface: curved ? ('curved' as const) : ('planar' as const),
        model_id: value('model'),
        evidence_source: fromReview ? geometry.evidence_source! : value('faceSource'),
        face_outline_xy_mm: fromReview?.preview.outline_xy ?? points(value('outline'), 2),
        ...(measuredMarkerDepth ? { marker_xyz_mm: measuredMarkers } : { marker_xy_mm: measuredMarkers }),
        ...(curved
          ? {
              bulge_radius_mm: reviewedGeometry?.bulgeRadiusMm ?? Number(value('bulge')),
              roll_radius_mm: reviewedGeometry?.rollRadiusMm ?? Number(value('roll')),
            }
          : {}),
      },
      ...(handedness === 'right' || handedness === 'left' ? { face_handedness: handedness } : {}),
      marker_ids_in_face_order: markerIds,
      reference_marker_ids: assigned,
      marker_binding_source:
        value('bindingSource') ||
        (reviewOrderProposed && fromReview && confirmed
          ? `Saved marker review for recording ${fromReview.recordingId}; visually confirmed`
          : ''),
      reference_confirmed: confirmed,
      ball_radius_mm: Number(value('radius')),
      ball_radius_source: value('radiusSource'),
    };
  }

  async function suggest(form: HTMLFormElement) {
    setNotice('');
    setError('');
    setReferenceConfirmed(false);
    setBusy(true);
    try {
      const setup = setupFromForm(form, false);
      if (!setup.face_handedness) throw new Error('Choose the club’s physical handedness first.');
      const response = await setupRequest('live-metric-profile-review', {
        club_profile: profile,
        setup,
        suggest_reference_binding: true,
        ...(anchors.length ? { reference_anchors: anchors } : {}),
      });
      const result = await response.json();
      const labels: unknown = result.reference_marker_ids;
      if (
        result.physically_validated !== false ||
        !Number.isFinite(result.reference_fit_rms_px) ||
        !Array.isArray(labels) ||
        labels.length !== markerIds.length ||
        !markerIds.every((id) => labels.includes(id)) ||
        anchors.some(({ reference_index, marker_id }) => labels[reference_index] !== marker_id)
      )
        throw new Error('No supported automatic marker assignment was returned.');
      changeOrder(labels.join(', '));
      setNotice('Suggested marker identities. Check each label against the club before confirming.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Marker identities could not be suggested.');
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice('');
    setError('');
    setBusy(true);
    try {
      if (!new FormData(event.currentTarget).has('confirmed')) {
        throw new Error('Confirm the measured reference identities first.');
      }
      if (!validOrder) throw new Error('Assign each measured marker exactly once.');
      const setup: LiveMetricSetup = { ...setupFromForm(event.currentTarget, true), reference_confirmed: true };
      const response = await setupRequest('live-metric-profile-review', { club_profile: profile, setup });
      const result = await response.json();
      if (result.physically_validated !== false || !Number.isFinite(result.reference_fit_rms_px)) {
        throw new Error('This reference did not produce a supported software fit.');
      }
      onSave(setup);
      setManualSlots({});
      setNotice(
        `Saved live reference. Image fit ${result.reference_fit_rms_px.toFixed(2)} px; not physical precision.`
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Live measurement setup could not be verified.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Live Face Impact setup">
      <summary>Live Face Impact setup for this club</summary>
      <p>
        Set up once using independently measured club and ball geometry. The app attempts each shot automatically and
        withholds an estimate when the images do not support it.
      </p>
      {retainedMeasurements && !prior && (
        <p>
          Physical measurements were retained. Assign and verify marker identities on this new reference before live
          use.
        </p>
      )}
      {!profile.calibration_json ? (
        <p>First attach and save compatible camera optics for this club.</p>
      ) : (
        <form
          ref={formElement}
          key={fromReview ? 'reviewed-geometry' : 'existing-geometry'}
          onSubmit={(event) => void save(event)}
        >
          {availableReview?.binding === clubBinding && availableReview && !fromReview && (
            <p>
              <button type="button" disabled={disabled || busy} onClick={loadReviewedGeometry}>
                Load saved surface measurements into draft
              </button>{' '}
              This replaces geometry fields in the draft only, not the saved live setup or ball measurements.
            </p>
          )}
          {fromReview && (
            <p>
              <button type="button" disabled={disabled || busy} onClick={discardReviewedGeometry}>
                Discard loaded surface draft
              </button>{' '}
              Reviewed dimensions stay fixed. Only the saved setup is used for live training.
            </p>
          )}
          <fieldset disabled={disabled || busy}>
            <legend>Measured geometry, with origin at face centre</legend>
            <label>
              Physical club handedness{' '}
              <select
                name="faceHandedness"
                disabled={!!fromReview}
                defaultValue={fromReview?.handedness ?? measurements?.face_handedness ?? ''}
              >
                <option value="">Not specified (legacy setup)</option>
                <option value="right">Right-handed club</option>
                <option value="left">Left-handed club</option>
              </select>
            </label>
            <p>Choose the physical club’s handedness, not the camera view or a mirrored graphic.</p>
            <label>
              Live face type{' '}
              <select value={faceChoice} onChange={(event) => setFaceChoice(event.target.value as FaceChoice)}>
                <option value="iron">Iron · planar</option>
                <option value="wedge">Wedge · planar</option>
                <option value="driver">Driver · curved</option>
                <option value="wood">Fairway wood · curved</option>
                <option value="hybrid-planar">Hybrid · measured planar face</option>
                <option value="hybrid-curved">Hybrid · measured curved face</option>
              </select>
            </label>
            <p>
              Use +X toward the toe, +Y toward the crown, and measured +Z outward from the face plane or centre tangent.
            </p>
            <label>
              Live face model ID <input name="model" defaultValue={geometry.model_id ?? profile.club} required />
            </label>
            <label>
              Live face measurement source{' '}
              <input name="faceSource" readOnly={!!fromReview} defaultValue={geometry.evidence_source} required />
            </label>
            <div className="impact-controls__fields">
              {!curved && (
                <label>
                  Planar face marker measurements{' '}
                  <select
                    value={planarMarkerSpace}
                    disabled={!!fromReview}
                    onChange={(event) => {
                      setPlanarMarkerSpace(event.target.value);
                      setReferenceConfirmed(false);
                    }}
                  >
                    <option value="xy">X,Y on face plane</option>
                    <option value="xyz">X,Y,Z with height</option>
                  </select>
                </label>
              )}
              <label>
                Live measured markers A–{markerIds.at(-1)} ({measuredMarkerDepth ? 'X,Y,Z' : 'X,Y'} mm)
                <textarea
                  name="markers"
                  readOnly={!!fromReview}
                  key={curved ? 'curved' : 'planar'}
                  defaultValue={format(
                    curved ? geometry.marker_xyz_mm : (geometry.marker_xyz_mm ?? geometry.marker_xy_mm)
                  )}
                  required
                />
              </label>
              <label>
                Live measured outline (X,Y mm){' '}
                <textarea
                  name="outline"
                  readOnly={!!fromReview}
                  defaultValue={format(geometry.face_outline_xy_mm)}
                  required
                />
              </label>
            </div>
            {!curved && measuredMarkerDepth && (
              <p>Marker height affects pose. The striking surface stays planar; no curvature is inferred.</p>
            )}
            {curved && (
              <>
                <label>
                  Live measured bulge (mm){' '}
                  <input
                    name="bulge"
                    readOnly={!!fromReview}
                    type="number"
                    step="any"
                    min="0.01"
                    defaultValue={geometry.bulge_radius_mm}
                    required
                  />
                </label>
                <label>
                  Live measured roll (mm){' '}
                  <input
                    name="roll"
                    readOnly={!!fromReview}
                    type="number"
                    step="any"
                    min="0.01"
                    defaultValue={geometry.roll_radius_mm}
                    required
                  />
                </label>
              </>
            )}
            <p>Match the measured A–{markerIds.at(-1)} labels to these saved reference positions:</p>
            {reviewedGeometry && (
              <p>
                Draft aliases for the reviewed points:{' '}
                {reviewedGeometry.markers.map(({ markerId }, index) => `${markerIds[index]} = ${markerId}`).join(', ')}.
                No image slot has been assigned by loading this draft.
              </p>
            )}
            {fromReview && draftReview?.binding === clubBinding && (
              <p>
                <button type="button" onClick={proposeReviewedOrder}>
                  Suggest saved reference order
                </button>{' '}
                Uses only the order from the reviewed image reference. It does not confirm the labels.
              </p>
            )}
            <SavedMarkerLayout points={profile.reference_px} />
            <p>
              If you know a marker's physical identity, choose it in the slot menu before asking for a suggestion. Only
              labels you select in these menus count as anchors; saved labels, typed labels and suggestions do not.
            </p>
            <p>
              {anchors.length} manual {anchors.length === 1 ? 'anchor' : 'anchors'} for the next suggestion.
            </p>
            <button
              type="button"
              onClick={(event) => {
                if (event.currentTarget.form) void suggest(event.currentTarget.form);
              }}
            >
              Suggest marker identities
            </button>
            <div className="impact-controls__fields">
              {profile.reference_px.map(([x, y], i) => (
                <label key={i}>
                  Marker for saved slot {i + 1}
                  <select
                    value={markerIds.includes(assigned[i]) ? assigned[i] : ''}
                    onChange={(event) => changeSlot(i, event.target.value)}
                  >
                    <option value="">Unassigned</option>
                    {markerIds.map((id) => (
                      <option key={id} value={id} disabled={assigned.some((label, slot) => slot !== i && label === id)}>
                        Marker {id}
                      </option>
                    ))}
                  </select>
                  <small>
                    X {x.toFixed(1)}, Y {y.toFixed(1)} px
                    {manualSlots[i] && manualSlots[i] === assigned[i] ? ' · Manual anchor' : ''}
                  </small>
                </label>
              ))}
            </div>
            <label>
              Physical labels in saved pixel order{' '}
              <input
                value={referenceOrder}
                onChange={(event) => {
                  setManualSlots({});
                  changeOrder(event.target.value);
                }}
              />
            </label>
            {!validOrder && (
              <p>Assign every physical label once. The image layout alone does not establish identity.</p>
            )}
            <label>
              Live marker identity source{' '}
              <input
                name="bindingSource"
                defaultValue={fromReview ? '' : prior?.marker_binding_source}
                placeholder={reviewOrderProposed ? 'Use the saved review after visual confirmation' : undefined}
                required={!reviewOrderProposed}
              />
            </label>
            <label>
              Live measured ball radius (mm){' '}
              <input
                name="radius"
                type="number"
                min="0.01"
                step="any"
                defaultValue={independentBallInput.current?.radius ?? measurements?.ball_radius_mm}
                required
              />
            </label>
            <label>
              Live ball radius source{' '}
              <input
                name="radiusSource"
                defaultValue={independentBallInput.current?.source ?? measurements?.ball_radius_source}
                required
              />
            </label>
            <label>
              <input
                name="confirmed"
                type="checkbox"
                checked={referenceConfirmed}
                disabled={!validOrder}
                onChange={(event) => setReferenceConfirmed(event.target.checked)}
                required
              />{' '}
              I checked the reference marker identities against the measured face.
            </label>
            <button type="submit" disabled={!validOrder || !referenceConfirmed}>
              Verify and save live setup
            </button>
            {measurements && (
              <button
                type="button"
                onClick={() => {
                  setManualSlots({});
                  onSave();
                }}
              >
                {prior ? 'Remove live metric setup' : 'Remove retained measurements'}
              </button>
            )}
          </fieldset>
        </form>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}

function SavedMarkerLayout({ points }: { points: [number, number][] }) {
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const left = Math.min(...xs);
  const top = Math.min(...ys);
  const spanX = Math.max(...xs) - left;
  const spanY = Math.max(...ys) - top;
  const radius = Math.max(1.5, Math.max(spanX, spanY) * 0.045);
  const margin = 3 * radius;
  return (
    <figure>
      <svg
        role="img"
        aria-label="Saved image-plane marker slots"
        viewBox={`${left - margin} ${top - margin} ${spanX + 2 * margin} ${spanY + 2 * margin}`}
        style={{ display: 'block', width: 'min(100%, 22rem)', height: 'auto', maxHeight: '12rem' }}
      >
        {points.map(([x, y], slot) => (
          <g key={slot}>
            <circle cx={x} cy={y} r={radius} fill="none" stroke="var(--color-accent)" strokeWidth={radius / 3} />
            <text x={x + 1.4 * radius} y={y + 0.6 * radius} fontSize={radius * 1.9} fill="currentColor">
              {slot + 1}
            </text>
          </g>
        ))}
      </svg>
      <figcaption>Saved image layout, X right and Y down. Slots are not physical marker labels.</figcaption>
    </figure>
  );
}
