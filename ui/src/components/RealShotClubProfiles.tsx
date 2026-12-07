import { FaceImpactDesktopArea, type FaceImpactPage } from './FaceImpactDesktopArea';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { RealShotLiveMetricSetup, type LiveMetricSetup } from './RealShotLiveMetricSetup';
import { RealShotMarkerGeometryReview, type MarkerGeometrySidecar } from './RealShotMarkerGeometryReview';
import { RealShotProfileBackupPanel } from './RealShotProfileBackupPanel';
import { clubTypeChoices, parseClubCatalogDetails, type ClubCatalogDetails } from '../utils/clubCatalogDetails';
import { ClubCalibrationPreview } from './ClubCalibrationPreview';
import { ClubCalibrationProgress } from './ClubCalibrationProgress';
import { ClubMarkerPatternReview } from './ClubMarkerPatternReview';
import { useSavedMarkerReviewStatus } from '../hooks/useSavedMarkerReviewStatus';
import { LiveClubQuickPicker } from './LiveClubQuickPicker';
import type { ProfileBag } from '../utils/realShotProfileBackup';
import type { MetricProfile } from '../utils/realShotMetricHistory';
import { forgetVisualMesh } from '../utils/realShotVisualMeshStore';
import {
  currentScanCandidate,
  defaultPlayer,
  guestId,
  liveSetupAfterProfileEdit,
  observeClubBag,
  readClubBag,
  sameOrderedMarkerReference,
  writeClubBag,
  type NamedClub as Entry,
  type NamedClubBag as Bag,
  type TrainingClub,
} from '../utils/realShotNamedClubStore';

export type ClubMarkerProfile = {
  club: string;
  club_details?: ClubCatalogDetails;
  reference_px: [number, number][];
  camera_identity: string;
  calibration_json?: string;
  live_metric_setup?: LiveMetricSetup;
  mode: Record<string, unknown> & { width: number; height: number };
};

type Session = { playerId: string; profiles: Entry[]; uncalibrated?: TrainingClub[] };
export type LiveClubCandidate = { club: ClubMarkerProfile; profile: MetricProfile };
export type LiveClubCandidates = { cameraKey: string; choices: LiveClubCandidate[] };

type Point = ClubMarkerProfile['reference_px'][number];
const sessionKey = 'openflight.face-impact.active-player.v2';

function checkedBackupAdditions(next: ProfileBag, expected: ProfileBag): Bag {
  const current = readClubBag();
  if (
    JSON.stringify(current) !== JSON.stringify(expected) ||
    JSON.stringify(next.players.slice(0, current.players.length)) !== JSON.stringify(current.players) ||
    JSON.stringify(next.profiles.slice(0, current.profiles.length)) !== JSON.stringify(current.profiles) ||
    JSON.stringify((next.uncalibrated ?? []).slice(0, current.uncalibrated?.length ?? 0)) !==
      JSON.stringify(current.uncalibrated ?? [])
  ) {
    throw new Error('Saved profiles changed. Preview the backup again; existing entries were not replaced.');
  }
  return { ...current, ...next };
}

export function OfflineRealShotProfileBackup({ disabled }: { disabled: boolean }) {
  const [bag, setBag] = useState(readClubBag);
  return (
    <RealShotProfileBackupPanel
      bag={bag}
      readCurrentBag={readClubBag}
      addProfiles={(next, expected) => {
        const updated = checkedBackupAdditions(next, expected);
        writeClubBag(updated);
        setBag(updated);
      }}
      disabled={disabled}
    />
  );
}

function storedSession(): Session {
  try {
    const saved: Session = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null');
    if (saved && typeof saved.playerId === 'string' && Array.isArray(saved.profiles)) return saved;
  } catch {
    // The local feature can be used without access to previous session data.
  }
  return { playerId: defaultPlayer.id, profiles: [] };
}

function sameMode(a: ClubMarkerProfile['mode'], b: ClubMarkerProfile['mode']) {
  return Object.keys(a).length === Object.keys(b).length && Object.keys(a).every((k) => a[k] === b[k]);
}

function replayProfile(entry: Entry): ClubMarkerProfile {
  return {
    club: entry.club,
    reference_px: entry.reference_px,
    camera_identity: entry.camera_identity,
    mode: entry.mode,
    calibration_json: entry.calibration_json,
    live_metric_setup: entry.live_metric_setup,
  };
}

function parsePoints(text: string, mode: ClubMarkerProfile['mode']): Point[] {
  const tuples = text
    .trim()
    .split(/\n+/)
    .map((line) => line.trim().split(/[ ,]+/).map(Number));
  if (
    ![4, 5].includes(tuples.length) ||
    !tuples.every(
      (p) =>
        p.length === 2 && p.every(Number.isFinite) && p[0] >= 0 && p[0] < mode.width && p[1] >= 0 && p[1] < mode.height
    ) ||
    new Set(tuples.map((p) => p.join(','))).size !== tuples.length
  ) {
    throw new Error('Use four or five distinct X Y points inside the image.');
  }
  return tuples as Point[];
}

function formatPoints(points: Point[]) {
  return points.map((point) => point.join(' ')).join('\n');
}

export function RealShotClubProfiles({
  cameraIdentity,
  mode,
  page,
  onChange,
  onDetectReference,
  liveMarkerThreshold,
  livePreviewPaused = false,
  onOpenCalibration,
  onRecognizeProfile,
  sessionMarkerGeometry,
  sessionOpticsJson,
  quickClubTarget,
  quickPlayerTarget,
  quickClubCamera,
  quickClubId,
  onQuickClubChange,
  onQuickClubRecognize,
  onQuickClubCandidates,
  disabled = false,
}: {
  page?: FaceImpactPage;
  cameraIdentity?: string;
  mode?: ClubMarkerProfile['mode'];
  onChange: (profile: ClubMarkerProfile | null, metricProfile: MetricProfile | null) => void;
  liveMarkerThreshold?: number;
  livePreviewPaused?: boolean;
  onOpenCalibration?: () => void;
  onDetectReference?: () => Promise<Point[]>;
  onRecognizeProfile?: (profiles: ClubMarkerProfile[]) => Promise<number | null>;
  sessionMarkerGeometry?: string | null;
  sessionOpticsJson?: string | null;
  quickClubTarget?: HTMLDivElement | null;
  quickPlayerTarget?: HTMLDivElement | null;
  quickClubCamera?: { identity: string; mode: ClubMarkerProfile['mode'] };
  quickClubId?: string;
  onQuickClubChange?: (profile: ClubMarkerProfile | null, metricProfile: MetricProfile | null) => void;
  onQuickClubRecognize?: (profiles: ClubMarkerProfile[], signal: AbortSignal) => Promise<number | null>;
  onQuickClubCandidates?: (snapshot: LiveClubCandidates | null) => void;
  disabled?: boolean;
}) {
  const [bag, setBag] = useState(readClubBag);
  const [session, setSession] = useState(storedSession);
  const storedDrafts = session.playerId === guestId ? session.uncalibrated : bag.uncalibrated;
  const initialDraft = Array.isArray(storedDrafts)
    ? storedDrafts.find((entry) => entry && entry.id === quickClubId && entry.playerId === session.playerId)
    : undefined;
  const [selected, setSelected] = useState('');
  const [draftClubId, setDraftClubId] = useState(initialDraft?.id ?? '');
  const [club, setClub] = useState(initialDraft?.club ?? '');
  const [details, setDetails] = useState<ClubCatalogDetails>(initialDraft?.club_details ?? {});
  const [points, setPoints] = useState('');
  const [playerName, setPlayerName] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [calibration, setCalibration] = useState<string>();
  const [busy, setBusy] = useState(false);
  const draftRevision = useRef(0);
  useEffect(() => observeClubBag(() => setBag(readClubBag())), []);

  const playerId =
    session.playerId === guestId || bag.players.some((player) => player.id === session.playerId)
      ? session.playerId
      : bag.players[0].id;
  const guest = playerId === guestId;
  const entries = guest ? session.profiles : bag.profiles;
  const drafts = Array.isArray(storedDrafts)
    ? storedDrafts.filter((entry) => entry && typeof entry.id === 'string' && typeof entry.club === 'string')
    : [];
  const playerDrafts = drafts.filter((entry) => entry.playerId === playerId);
  const draftClub = playerDrafts.find((entry) => entry.id === draftClubId);

  const available = entries.filter(
    (entry) =>
      mode && entry.playerId === playerId && entry.camera_identity === cameraIdentity && sameMode(entry.mode, mode)
  );
  const quickAvailable = quickClubCamera
    ? entries.filter(
        (entry) =>
          entry.playerId === playerId &&
          entry.camera_identity === quickClubCamera.identity &&
          sameMode(entry.mode, quickClubCamera.mode)
      )
    : [];
  const quickChoices = [
    ...quickAvailable,
    ...entries.filter((entry) => entry.playerId === playerId && !quickAvailable.includes(entry)),
    ...playerDrafts,
  ];
  function identityFor(entry: TrainingClub): MetricProfile {
    return {
      playerId: entry.playerId,
      playerName:
        entry.playerId === guestId
          ? 'Guest'
          : (bag.players.find((player) => player.id === entry.playerId)?.name ?? defaultPlayer.name),
      clubId: entry.id,
      clubName: entry.club,
      ...(entry.club_details?.club_type && { catalogType: entry.club_details.club_type }),
      guest: entry.playerId === guestId,
    };
  }

  useEffect(() => {
    onQuickClubCandidates?.(
      page === 'live' && quickClubCamera
        ? {
            cameraKey: JSON.stringify([quickClubCamera, playerId]),
            choices: quickAvailable.map((entry) => ({ club: replayProfile(entry), profile: identityFor(entry) })),
          }
        : null
    );
  });

  const current = available.find((entry) => entry.id === selected);
  const catalogSelection = entries.find((entry) => entry.id === selected && entry.playerId === playerId);
  const offlineCatalog = entries.filter((entry) => entry.playerId === playerId && !available.includes(entry));
  const locked = busy || disabled;
  const desktop = page !== undefined;
  const clubsHidden = desktop && page !== 'clubs';
  const reviewProfile = current ? replayProfile(current) : null;
  const scanCandidate = current ? currentScanCandidate(current) : undefined;
  const savedMarkerStatus = useSavedMarkerReviewStatus(
    catalogSelection?.playerId,
    catalogSelection?.id,
    catalogSelection ? replayProfile(catalogSelection) : undefined,
    catalogSelection?.marker_geometry_review,
    !guest && (page === 'clubs' || page === undefined)
  );
  const selectionRevision = draftRevision.current;
  let draftReference: Point[] | undefined;
  if (current) {
    try {
      draftReference = parsePoints(points, current.mode);
    } catch {
      // Invalid drafts cannot reuse a verified binding.
    }
  }
  const reviewDraftChanged =
    !!current &&
    (club.trim() !== current.club ||
      !draftReference ||
      !sameOrderedMarkerReference(draftReference, current.reference_px) ||
      calibration !== current.calibration_json);

  function persistBag(next: Bag) {
    writeClubBag(next);
    setBag(next);
  }

  function persistSession(next: Session) {
    sessionStorage.setItem(sessionKey, JSON.stringify(next));
    setSession(next);
  }

  function select(entry: Entry | null) {
    draftRevision.current += 1;
    setSelected(entry?.id ?? '');
    setDraftClubId('');
    setClub(entry?.club ?? '');
    setDetails(entry?.club_details ?? {});
    setPoints(entry ? formatPoints(entry.reference_px) : '');
    setCalibration(entry?.calibration_json);
    setError('');
    setNotice('');
    onChange(entry ? replayProfile(entry) : null, entry ? identityFor(entry) : null);
  }

  function selectPlayer(id: string) {
    try {
      persistSession({ ...session, playerId: id });
      onQuickClubChange?.(null, null);
      select(null);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not switch player');
    }
  }

  function addPlayer() {
    try {
      const name = playerName.trim();
      if (!name || name.length > 80) throw new Error('Enter a player name.');
      if (
        name.toLowerCase() === 'guest' ||
        bag.players.some((player) => player.name.toLowerCase() === name.toLowerCase())
      ) {
        throw new Error('Choose a different player name.');
      }
      const player = { id: crypto.randomUUID(), name };
      persistBag({ ...bag, players: [...bag.players, player] });
      setPlayerName('');
      selectPlayer(player.id);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not add this player');
    }
  }

  function persistProfiles(profiles: Entry[]) {
    if (guest) persistSession({ ...session, profiles });
    else persistBag({ ...bag, profiles });
  }

  function selectDraft(entry: TrainingClub) {
    select(null);
    setDraftClubId(entry.id);
    setClub(entry.club);
    setDetails(entry.club_details ?? {});
    onQuickClubChange?.(null, identityFor(entry));
  }

  function saveUncalibrated() {
    try {
      const name = club.trim();
      if (!name || name.length > 80) throw new Error('Enter a club name.');
      if (
        [...entries, ...playerDrafts].some(
          (entry) =>
            entry.playerId === playerId && entry.id !== draftClubId && entry.club.toLowerCase() === name.toLowerCase()
        )
      )
        throw new Error('This player already has a club with that name.');
      const entry = {
        id: draftClub?.id ?? crypto.randomUUID(),
        playerId,
        club: name,
        club_details: parseClubCatalogDetails(details),
      };
      const next = [...drafts.filter((item) => item.id !== entry.id), entry];
      if (guest) persistSession({ ...session, uncalibrated: next });
      else persistBag({ ...bag, uncalibrated: next });
      selectDraft(entry);
      setNotice('Club saved without calibration. Select it in Live training to label your shots.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this club');
    }
  }

  function saveCatalogDetails(entry: Entry) {
    try {
      const updated = { ...entry, club_details: parseClubCatalogDetails(details) };
      if (guest) persistProfiles(entries.map((item) => (item.id === entry.id ? updated : item)));
      else {
        const latest = readClubBag();
        const saved = latest.profiles.find((item) => item.id === entry.id && item.playerId === playerId);
        if (!saved || JSON.stringify(saved) !== JSON.stringify(entry))
          throw new Error('The saved club changed. Select it again before updating its details.');
        persistBag({ ...latest, profiles: latest.profiles.map((item) => (item === saved ? updated : item)) });
      }
      setDetails(updated.club_details ?? {});
      setError('');
      setNotice('Club details saved. The calibration was not changed.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this club’s details.');
    }
  }

  function removeUncalibrated(entry: TrainingClub) {
    if (!window.confirm(`Delete “${entry.club}” from this player's bag? Saved shots will be kept.`)) return;
    try {
      const next = drafts.filter((item) => item.id !== entry.id);
      if (guest) persistSession({ ...session, uncalibrated: next });
      else persistBag({ ...bag, uncalibrated: next });
      if (quickClubId === entry.id) onQuickClubChange?.(null, null);
      select(null);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not remove this club');
    }
  }

  function persistReview(snapshot: Entry, sidecar: MarkerGeometrySidecar | undefined) {
    const latest = readClubBag();
    const previous = latest.profiles.find((item) => item.id === snapshot.id && item.playerId === snapshot.playerId);
    if (!previous || JSON.stringify(previous) !== JSON.stringify(snapshot)) {
      throw new Error('This saved club profile changed. Select it again before attaching marker geometry.');
    }
    persistBag({
      ...latest,
      profiles: latest.profiles.map((item) =>
        item === previous
          ? { ...item, marker_geometry_review: sidecar, studio_registration_candidate: undefined }
          : item
      ),
    });
  }

  function save() {
    try {
      if (!cameraIdentity || !mode) throw new Error('Choose a camera and native mode before saving a club.');
      const name = club.trim();
      if (!name || name.length > 80) throw new Error('Enter a club name.');
      if (available.some((entry) => entry.id !== selected && entry.club.toLowerCase() === name.toLowerCase())) {
        throw new Error('This player already has a club with that name for this camera and mode.');
      }
      const result: Entry = {
        club: name,
        club_details: parseClubCatalogDetails(details),
        id: current?.id ?? draftClub?.id ?? crypto.randomUUID(),
        playerId,
        reference_px: parsePoints(points, mode),
        camera_identity: cameraIdentity,
        mode,
        calibration_json: calibration,
        marker_geometry_review: current?.marker_geometry_review,
        recorded_surface_reviews: current?.recorded_surface_reviews,
        studio_registration_candidate: reviewDraftChanged ? undefined : current?.studio_registration_candidate,
        ...liveSetupAfterProfileEdit(current, reviewDraftChanged),
      };
      const updatedProfiles = current
        ? entries.map((entry) => (entry.id === current.id ? result : entry))
        : [...entries, result];
      if (draftClub) {
        const uncalibrated = drafts.filter((entry) => entry.id !== draftClub.id);
        if (guest) persistSession({ ...session, profiles: updatedProfiles, uncalibrated });
        else persistBag({ ...bag, profiles: updatedProfiles, uncalibrated });
      } else {
        persistProfiles(updatedProfiles);
      }
      select(result);
      setNotice(guest ? 'Club saved for this guest session.' : 'Club saved for this player.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this club profile');
    }
  }

  function remove() {
    if (!current) return;
    const addition = guest ? '' : ' Any saved local visual copy will be removed; the original scan is not changed.';
    if (!window.confirm(`Delete “${current.club}” from this player's bag?${addition}`)) return;
    try {
      persistProfiles(entries.filter((entry) => entry.id !== selected));
      if (current.id === quickClubId) onQuickClubChange?.(null, null);
      select(null);
      setNotice('Club profile deleted.');
      if (!guest) {
        void forgetVisualMesh(current).catch(() => {
          setError('Club deleted, but the saved local visual copy could not be removed.');
        });
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not delete the club profile');
    }
  }

  async function detect() {
    if (!onDetectReference || !mode) return;
    const revision = draftRevision.current;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const reference = formatPoints(await onDetectReference());
      if (revision !== draftRevision.current) return;
      parsePoints(reference, mode);
      setPoints(reference);
      setNotice(`${reference.split('\n').length} dots detected. Save the reference to this club.`);
    } catch (failure) {
      if (revision === draftRevision.current)
        setError(failure instanceof Error ? failure.message : 'Dot detection failed');
    } finally {
      setBusy(false);
    }
  }

  async function recognize() {
    if (!onRecognizeProfile || !available.length) return;
    const revision = draftRevision.current;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const match = await onRecognizeProfile(available.map(replayProfile));
      if (revision !== draftRevision.current) return;
      if (match === null) {
        setNotice('No unambiguous match. The selected club was not changed.');
      } else if (Number.isInteger(match) && match >= 0 && match < available.length) {
        const profile = available[match];
        select(profile);
        setNotice(`Recognized ${profile.club} for this player.`);
      } else {
        throw new Error('The club match did not identify an available profile.');
      }
    } catch (failure) {
      if (revision === draftRevision.current)
        setError(failure instanceof Error ? failure.message : 'Club recognition failed');
    } finally {
      setBusy(false);
    }
  }

  const panel = (
    <details
      aria-label="Club marker profiles"
      open={desktop ? true : undefined}
      hidden={desktop && page !== 'players' && page !== 'clubs'}
    >
      <summary hidden={desktop}>Club marker profiles · four or five dots</summary>
      <FaceImpactDesktopArea page={page} area="players">
        <p>Saved players have separate bags. Guest profiles last until the app window is closed.</p>
        <label>
          Player or guest
          <select value={playerId} disabled={locked} onChange={(event) => selectPlayer(event.target.value)}>
            {bag.players.map((player) => (
              <option key={player.id} value={player.id}>
                {player.name}
              </option>
            ))}
            <option value={guestId}>Guest</option>
          </select>
        </label>
        <label>
          New player name{' '}
          <input
            maxLength={80}
            disabled={locked}
            value={playerName}
            onChange={(event) => setPlayerName(event.target.value)}
          />
        </label>
        <button disabled={locked || !playerName.trim()} onClick={addPlayer}>
          Add player
        </button>
      </FaceImpactDesktopArea>
      {desktop && !mode && !clubsHidden && (
        <p>Connect a camera or open a recording before setting up a club reference.</p>
      )}
      <label hidden={clubsHidden || !mode}>
        Profile for this recording
        <select
          value={selected}
          disabled={locked}
          onChange={(event) => select(available.find((entry) => entry.id === event.target.value) ?? null)}
        >
          <option value="">Automatic four-dot tracking</option>
          {available.map((entry) => (
            <option key={entry.id} value={entry.id}>
              {entry.club} · {entry.reference_px.length} dots
            </option>
          ))}
        </select>
      </label>
      {onRecognizeProfile && (
        <button hidden={clubsHidden} disabled={locked || available.length === 0} onClick={() => void recognize()}>
          Recognize club from reference
        </button>
      )}
      {current && (
        <FaceImpactDesktopArea page={page} area="clubs">
          <button disabled={locked} onClick={() => select(null)}>
            New club profile
          </button>
          <button disabled={locked} onClick={remove}>
            Delete selected club
          </button>
        </FaceImpactDesktopArea>
      )}
      {desktop && !clubsHidden && offlineCatalog.length > 0 && (
        <label>
          Saved clubs for a different or disconnected camera
          <select
            value={catalogSelection && !current ? catalogSelection.id : ''}
            disabled={locked}
            onChange={(event) => {
              const entry = offlineCatalog.find((item) => item.id === event.target.value);
              select(null);
              if (!entry) return;
              setSelected(entry.id);
              setClub(entry.club);
              setDetails(entry.club_details ?? {});
            }}
          >
            <option value="">Select a saved club</option>
            {offlineCatalog.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.club}
              </option>
            ))}
          </select>
        </label>
      )}
      <label hidden={clubsHidden || (!mode && !desktop)}>
        Club name{' '}
        <input
          maxLength={80}
          disabled={locked || (!!catalogSelection && !current)}
          value={club}
          onChange={(event) => setClub(event.target.value)}
        />
      </label>
      {desktop && !clubsHidden && (
        <fieldset className="impact-controls__fields">
          <legend>Club details (optional)</legend>
          <label>
            Manufacturer
            <input
              maxLength={60}
              disabled={locked}
              value={details.manufacturer ?? ''}
              onChange={(event) => setDetails({ ...details, manufacturer: event.target.value })}
            />
          </label>
          <label>
            Model
            <input
              maxLength={80}
              disabled={locked}
              value={details.model ?? ''}
              onChange={(event) => setDetails({ ...details, model: event.target.value })}
            />
          </label>
          <label>
            Club type
            <select
              aria-label="Club type"
              disabled={locked}
              value={details.club_type ?? ''}
              onChange={(event) =>
                setDetails({
                  ...details,
                  club_type: (event.target.value || undefined) as ClubCatalogDetails['club_type'],
                })
              }
            >
              <option value="">Not specified</option>
              {Object.entries(clubTypeChoices).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Club number or loft label
            <input
              maxLength={12}
              disabled={locked}
              value={details.number ?? ''}
              onChange={(event) => setDetails({ ...details, number: event.target.value })}
            />
          </label>
          <p>These details describe the club. They do not set its measured geometry.</p>
          {catalogSelection && (
            <button type="button" disabled={locked} onClick={() => saveCatalogDetails(catalogSelection)}>
              Save club details
            </button>
          )}
        </fieldset>
      )}
      {desktop && !catalogSelection && !clubsHidden && (
        <button type="button" disabled={locked || !club.trim()} onClick={saveUncalibrated}>
          {draftClub ? 'Save uncalibrated club name' : 'Add club without calibration'}
        </button>
      )}
      {desktop && !clubsHidden && playerDrafts.length > 0 && (
        <div className="impact-controls__fields">
          <label>
            Clubs without calibration
            <select
              value={draftClub?.id ?? ''}
              disabled={locked}
              onChange={(event) => {
                const entry = playerDrafts.find((item) => item.id === event.target.value);
                if (entry) selectDraft(entry);
                else select(null);
              }}
            >
              <option value="">Select a club</option>
              {playerDrafts.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.club}
                </option>
              ))}
            </select>
          </label>
          {draftClub && (
            <button type="button" disabled={locked} onClick={() => removeUncalibrated(draftClub)}>
              Delete uncalibrated club
            </button>
          )}
        </div>
      )}
      {(page === 'clubs' || (page === undefined && catalogSelection)) && (
        <ClubCalibrationProgress
          club={catalogSelection}
          activeIdentity={cameraIdentity}
          activeMode={mode}
          allClubs={entries}
          marker={savedMarkerStatus}
          unsaved={reviewDraftChanged}
          onOpenCalibration={onOpenCalibration}
          locked={locked}
        />
      )}
      {page === 'clubs' && mode && cameraIdentity && liveMarkerThreshold !== undefined && (
        <ClubCalibrationPreview
          key={JSON.stringify([playerId, selected, draftClubId, cameraIdentity, mode])}
          identity={cameraIdentity}
          mode={mode}
          threshold={liveMarkerThreshold}
          savedCount={current?.reference_px.length}
          disabled={locked || livePreviewPaused}
          onUse={(reviewed) => {
            try {
              const reference = formatPoints(reviewed);
              parsePoints(reference, mode);
              setNotice('Reviewed 2D points are in the club draft. Save the club to keep them.');
              setPoints(reference);
              setError('');
            } catch (failure) {
              setError(failure instanceof Error ? failure.message : 'Could not use these points.');
            }
          }}
        />
      )}
      <p hidden={clubsHidden || !mode}>
        Show all dots clearly on a head-on reference view. Replay does not require every dot to be visible.
      </p>
      {onDetectReference && (
        <button hidden={clubsHidden} disabled={locked} onClick={() => void detect()}>
          {busy ? 'Detecting dots…' : current ? 'Detect dots again for this club' : 'Detect four or five dots'}
        </button>
      )}
      <label hidden={clubsHidden || !mode}>
        Reference pixels, one X Y pair per line{' '}
        <textarea disabled={locked} value={points} onChange={(event) => setPoints(event.target.value)} />
      </label>
      {!clubsHidden && mode && (
        <ClubMarkerPatternReview
          key={JSON.stringify([playerId, selected, draftClubId, cameraIdentity, mode, club, points])}
          disabled={locked || !points.trim()}
          readReference={() => ({
            club: club.trim() || 'Draft marker reference',
            width: mode.width,
            height: mode.height,
            reference_px: parsePoints(points, mode),
          })}
        />
      )}
      <label hidden={clubsHidden || !mode}>
        Camera and measured club geometry candidate (optional JSON)
        <input
          disabled={locked}
          type="file"
          accept=".json,application/json"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (!file || !mode) return;
            const revision = draftRevision.current;
            setBusy(true);
            void (async () => {
              try {
                if (file.size > 64 * 1024) throw new Error('Choose a candidate file up to 64 KiB.');
                const raw = await file.text();
                const data = JSON.parse(raw);
                if (revision !== draftRevision.current) return;
                if (
                  data?.schema !== 'openflight-real-shot-calibration-candidate-v1' ||
                  data.camera_identity !== cameraIdentity ||
                  !data.mode ||
                  !sameMode(data.mode, mode)
                ) {
                  throw new Error('Use a calibration candidate for the same camera and native mode.');
                }
                setCalibration(raw);
                setError('');
              } catch (failure) {
                if (revision === draftRevision.current) {
                  setError(failure instanceof Error ? failure.message : 'Could not load calibration candidate');
                }
              } finally {
                setBusy(false);
              }
            })();
          }}
        />
      </label>
      {!calibration && sessionOpticsJson && (
        <button
          type="button"
          hidden={clubsHidden}
          disabled={locked}
          onClick={() => {
            setCalibration(sessionOpticsJson);
            setNotice('Optics placed in this draft. Save the club before attaching marker geometry.');
          }}
        >
          Use session optics in this club draft
        </button>
      )}
      {calibration && (
        <button hidden={clubsHidden} disabled={locked} onClick={() => setCalibration(undefined)}>
          Remove attached candidate from profile draft
        </button>
      )}
      <button hidden={clubsHidden || !mode} disabled={locked || !club.trim() || !points.trim()} onClick={save}>
        {current ? 'Save changes to this club' : 'Save and select club profile'}
      </button>
      <FaceImpactDesktopArea page={page} area="clubs">
        {scanCandidate && <p>Saved 3D scan review: candidate only. Not used for live measurements.</p>}
        {!guest && current && reviewProfile && (
          <RealShotMarkerGeometryReview
            key={`${current.playerId}/${current.id}`}
            playerId={current.playerId}
            clubId={current.id}
            profile={reviewProfile}
            stored={current.marker_geometry_review}
            savedStatus={savedMarkerStatus}
            sessionCandidate={sessionMarkerGeometry}
            disabled={locked || reviewDraftChanged}
            onSave={(sidecar) => persistReview(current, sidecar)}
          />
        )}
        {!guest && current && reviewProfile && (
          <RealShotLiveMetricSetup
            key={JSON.stringify([
              current.playerId,
              current.id,
              current.club,
              current.reference_px,
              current.calibration_json,
            ])}
            profile={reviewProfile}
            retainedMeasurements={current.retained_live_measurements}
            reviewedClub={current}
            disabled={locked || reviewDraftChanged}
            onSave={(setup) => {
              const latest = readClubBag();
              const previous = latest.profiles.find(
                (item) => item.id === current.id && item.playerId === current.playerId
              );
              if (!previous || JSON.stringify(previous) !== JSON.stringify(current)) {
                throw new Error('This club profile changed before the live setup could be saved.');
              }
              const next = {
                ...previous,
                live_metric_setup: setup,
                retained_live_measurements: undefined,
                studio_registration_candidate: undefined,
              };
              persistBag({ ...latest, profiles: latest.profiles.map((item) => (item === previous ? next : item)) });
              if (draftRevision.current === selectionRevision) select(next);
            }}
          />
        )}
        {!guest && current && reviewDraftChanged && (
          <p>Save this club draft before opening marker geometry for review.</p>
        )}
      </FaceImpactDesktopArea>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      <p hidden={clubsHidden || !mode}>
        Image reference only. For a metric face model, use separately measured club geometry.
      </p>
      <FaceImpactDesktopArea page={page} area="players">
        <RealShotProfileBackupPanel
          bag={bag}
          readCurrentBag={readClubBag}
          addProfiles={(next, expected) => persistBag(checkedBackupAdditions(next, expected))}
          disabled={locked}
        />
      </FaceImpactDesktopArea>
    </details>
  );

  return (
    <>
      {page === 'live' &&
        quickPlayerTarget &&
        createPortal(
          <label>
            <span aria-hidden="true">Player</span>{' '}
            <select
              aria-label="Live training player"
              value={playerId}
              disabled={locked || livePreviewPaused}
              onChange={(event) => selectPlayer(event.target.value)}
            >
              {bag.players.map((player) => (
                <option key={player.id} value={player.id}>
                  {player.name}
                </option>
              ))}
              <option value={guestId}>Guest</option>
            </select>
          </label>,
          quickPlayerTarget
        )}
      {page === 'live' &&
        quickClubTarget &&
        createPortal(
          <LiveClubQuickPicker
            key={JSON.stringify([
              playerId,
              quickClubCamera,
              quickAvailable.map((entry) => [entry.id, entry.reference_px]),
              quickChoices.map(({ id, club }) => [id, club]),
            ])}
            choices={quickChoices.map((entry) => ({
              ...entry,
              labelOnly: !quickAvailable.some((candidate) => candidate.id === entry.id),
            }))}
            recognitionChoices={quickAvailable}
            selected={quickClubId}
            disabled={locked}
            onSelect={(id) => {
              const compatible = quickAvailable.find((item) => item.id === id);
              const entry = quickChoices.find((item) => item.id === id);
              onQuickClubChange?.(compatible ? replayProfile(compatible) : null, entry ? identityFor(entry) : null);
              if (compatible && available.some((item) => item.id === compatible.id)) select(compatible);
            }}
            recognize={
              onQuickClubRecognize
                ? (signal) => onQuickClubRecognize(quickAvailable.map(replayProfile), signal)
                : undefined
            }
          />,
          quickClubTarget
        )}
      {panel}
    </>
  );
}
