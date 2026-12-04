import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RealShotClubProfiles, type ClubMarkerProfile } from './RealShotClubProfiles';

const mode = { width: 640, height: 480, fps: 210 };
const previous: ClubMarkerProfile = {
  club: 'Legacy 7 iron',
  reference_px: [
    [10, 10],
    [50, 10],
    [10, 30],
    [49, 32],
  ],
  camera_identity: 'test camera',
  mode,
};

function render() {
  return renderToString(
    <RealShotClubProfiles
      cameraIdentity="test camera"
      mode={mode}
      onChange={() => {}}
      onDetectReference={async () => previous.reference_px}
      onRecognizeProfile={async () => null}
    />
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('RealShotClubProfiles', () => {
  it('keeps an existing four-dot profile and presents automatic reference detection', () => {
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => (key.endsWith('club-marker-profiles.v1') ? JSON.stringify([previous]) : null),
    });
    const text = render();
    expect(text).toContain('Legacy 7 iron');
    expect(text).toContain('Default player');
    expect(text).toContain('Detect four or five dots');
    expect(text).toContain('Recognize club from reference');
  });

  it('shows only clubs owned by the active player and compatible with the recording', () => {
    vi.stubGlobal('localStorage', {
      getItem: () =>
        JSON.stringify({
          players: [
            { id: 'alice', name: 'Alice' },
            { id: 'bob', name: 'Bob' },
          ],
          profiles: [
            { ...previous, id: 'a', club: 'Alice driver', playerId: 'alice' },
            { ...previous, id: 'b', club: 'Bob driver', playerId: 'bob' },
            { ...previous, id: 'c', club: 'Bob incompatible', playerId: 'bob', mode: { ...mode, fps: 120 } },
          ],
        }),
    });
    vi.stubGlobal('sessionStorage', { getItem: () => JSON.stringify({ playerId: 'bob', profiles: [] }) });
    const text = render();
    expect(text).toContain('Bob driver');
    expect(text).not.toContain('Alice driver');
    expect(text).not.toContain('Bob incompatible');
  });

  it('loads the temporary guest bag instead of persistent player clubs', () => {
    vi.stubGlobal('localStorage', {
      getItem: () =>
        JSON.stringify({
          players: [{ id: 'alice', name: 'Alice' }],
          profiles: [{ ...previous, id: 'a', club: 'Alice club', playerId: 'alice' }],
        }),
    });
    vi.stubGlobal('sessionStorage', {
      getItem: () =>
        JSON.stringify({
          playerId: 'guest',
          profiles: [{ ...previous, id: 'g', club: 'Guest wedge', playerId: 'guest' }],
        }),
    });
    const text = render();
    expect(text).toContain('Guest wedge');
    expect(text).not.toContain('Alice club');
  });
});
