import { useEffect, useState } from 'react';
import { guestId, observeClubBag, readClubBag } from '../utils/realShotNamedClubStore';
import {
  forgetVisualMesh,
  rememberVisualMesh,
  savedVisualMesh,
  type SavedVisualMesh,
} from '../utils/realShotVisualMeshStore';

export function ClubStudioVisualLibrary({
  model,
  busy,
  onOpen,
}: {
  model?: SavedVisualMesh;
  busy: boolean;
  onOpen: (model: SavedVisualMesh) => Promise<void>;
}) {
  const [bag, setBag] = useState(readClubBag);
  const [id, setId] = useState('');
  const [stored, setStored] = useState<SavedVisualMesh>();
  const [pending, setPending] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');

  useEffect(() => observeClubBag(() => setBag(readClubBag())), []);
  const profiles = bag.profiles.filter(
    (profile) => profile.playerId !== guestId && bag.players.some((player) => player.id === profile.playerId)
  );
  const club = profiles.find((row) => row.id === id);
  const locked = !club || busy || pending;
  async function pick(value: string) {
    setId(value);
    setLoaded(false);
    setStored(undefined);
    setNotice('');
    setFailure('');
    const target = profiles.find((row) => row.id === value);
    if (!target) return;
    setPending(true);
    try {
      const saved = await savedVisualMesh(target);
      setStored(saved);
      setLoaded(true);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : 'Could not load the saved visual file.');
    } finally {
      setPending(false);
    }
  }

  async function store() {
    if (!club || !model || locked) return;
    setPending(true);
    setNotice('');
    setFailure('');
    try {
      await rememberVisualMesh(club, model.file, model.sourceSha256);
      setStored(model);
      setLoaded(true);
      setNotice('Visual copy saved to this club. Calibration is unchanged.');
    } catch (error) {
      setFailure(error instanceof Error ? error.message : 'Could not save this visual file.');
    } finally {
      setPending(false);
    }
  }

  async function remove() {
    if (
      !club ||
      !stored ||
      locked ||
      !window.confirm('Remove this local visual copy? The original file is not changed.')
    )
      return;
    setPending(true);
    setNotice('');
    setFailure('');
    try {
      await forgetVisualMesh(club);
      setStored(undefined);
      setNotice('Local visual copy removed.');
    } catch (error) {
      setFailure(error instanceof Error ? error.message : 'Could not remove this visual file.');
    } finally {
      setPending(false);
    }
  }

  return (
    <details className="club-studio-scale-review" aria-label="Saved local visual models">
      <summary>Saved visual files for named clubs</summary>
      <p>Optional local copies for viewing only. No calibration or model measurement is activated.</p>
      {!profiles.length ? (
        <p>Save a club for a named player first.</p>
      ) : (
        <>
          <label>
            Named club for visual file
            <select
              value={club?.id ?? ''}
              disabled={pending || busy}
              onChange={(event) => void pick(event.target.value)}
            >
              <option value="">Select a saved club</option>
              {profiles.map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {bag.players.find((player) => player.id === profile.playerId)?.name}: {profile.club} ·{' '}
                  {profile.mode.width}×{profile.mode.height} · {profile.camera_identity} ·{' '}
                  {String(profile.mode.pixel_format ?? 'format unknown')} ·{' '}
                  {profile.mode.numerator
                    ? `${profile.mode.numerator}/${profile.mode.denominator} FPS`
                    : `${profile.mode.fps ?? 'rate unknown'}`}
                </option>
              ))}
            </select>
          </label>
          {club && (stored || loaded) && (
            <p>{stored ? `Saved visual file: ${stored.file.name}` : 'No local visual file is saved for this club.'}</p>
          )}
          <button type="button" disabled={locked || !stored} onClick={() => stored && void onOpen(stored)}>
            Open saved visual file
          </button>{' '}
          <button
            type="button"
            disabled={locked || !model || model.sourceSha256 === stored?.sourceSha256}
            onClick={() => void store()}
          >
            {stored ? 'Replace with this opened visual file' : 'Save opened visual file to club'}
          </button>{' '}
          {stored && (
            <button type="button" disabled={locked} onClick={() => void remove()}>
              Remove saved visual copy
            </button>
          )}
          {notice && <p role="status">{notice}</p>}
          {failure && <p role="alert">{failure}</p>}
        </>
      )}
    </details>
  );
}
