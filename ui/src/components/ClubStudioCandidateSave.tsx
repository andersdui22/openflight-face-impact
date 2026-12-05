import { useEffect, useState } from 'react';
import {
  currentScanCandidate,
  guestId,
  observeClubBag,
  readClubBag,
  saveRegistrationCandidate,
  type NamedClub,
  type RegistrationReview,
} from '../utils/realShotNamedClubStore';

export function ClubStudioCandidateSave({ input, review }: { input: string; review: RegistrationReview }) {
  const [bag, setBag] = useState(readClubBag);
  const [chosen, setChosen] = useState<NamedClub>();
  const [message, setMessage] = useState<{ text: string; error: boolean }>();
  useEffect(() => observeClubBag(() => setBag(readClubBag())), []);
  const profiles = bag.profiles.filter(
    (profile) => profile.playerId !== guestId && bag.players.some((player) => player.id === profile.playerId)
  );

  if (!profiles.length) return <p>Save a club for a named player before attaching this review.</p>;

  const selected = profiles.find((profile) => profile.id === chosen?.id && profile.playerId === chosen.playerId);
  const snapshotUnchanged = !!selected && JSON.stringify(selected) === JSON.stringify(chosen);
  const saved = selected ? currentScanCandidate(selected, review.mesh_sha256) : undefined;
  const replaces = !!selected?.studio_registration_candidate;
  return (
    <section aria-label="Save reviewed scan to club">
      <label className="club-studio-label">
        Named club for this review
        <select
          value={snapshotUnchanged ? selected?.id : ''}
          onChange={(event) => {
            setChosen(profiles.find((profile) => profile.id === event.target.value));
            setMessage(undefined);
          }}
        >
          <option value="">Select a saved club</option>
          {profiles.map((profile) => (
            <option key={profile.id} value={profile.id}>
              {bag.players.find((player) => player.id === profile.playerId)?.name}: {profile.club} ·{' '}
              {profile.mode.width}×{profile.mode.height} · {profile.camera_identity}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={!snapshotUnchanged || saved?.reviewedInput === input}
        onClick={() => {
          if (!selected || !snapshotUnchanged) return;
          try {
            saveRegistrationCandidate(selected, input, review);
            setChosen(undefined);
            setMessage({ text: 'Candidate saved to this club. Live measurements are unchanged.', error: false });
          } catch (error) {
            setMessage({ text: error instanceof Error ? error.message : 'Could not save this review.', error: true });
          }
        }}
      >
        {replaces && saved?.reviewedInput !== input ? 'Replace saved scan review' : 'Save as scan review candidate'}
      </button>
      {message && <p role={message.error ? 'alert' : 'status'}>{message.text}</p>}
      {saved?.reviewedInput === input && <p>This exact review is already saved to this club.</p>}
    </section>
  );
}
