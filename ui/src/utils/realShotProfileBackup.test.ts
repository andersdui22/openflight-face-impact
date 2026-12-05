import { describe, expect, it } from 'vitest';
import {
  encodeNamedProfileBackup,
  parseNamedProfileBackup,
  planNamedProfileRestore,
  type ProfileBag,
} from './realShotProfileBackup';

const named = { id: 'alice', name: 'Alice' };
const reference = {
  id: 'iron',
  playerId: named.id,
  club: 'Seven iron',
  camera_identity: 'sample camera identity',
  mode: { width: 640, height: 480, numerator: 210, denominator: 1, pixel_format: 'NV12', format: 2 },
  reference_px: [
    [10, 10],
    [30, 10],
    [10, 30],
    [31, 33],
    [15, 8],
  ] as [number, number][],
  calibration_json: JSON.stringify({ source: 'local only', physically_validated: false }),
};

describe('named profile backup', () => {
  it('round trips the exact camera mode and five-dot reference, never calibration blobs or guest state', () => {
    const text = encodeNamedProfileBackup({
      players: [named, { id: 'guest', name: 'Guest' }],
      profiles: [reference, { ...reference, id: 'guest-iron', playerId: 'guest' }],
    });
    expect(text).not.toMatch(/guest|calibration_json|local only/);
    const backup = parseNamedProfileBackup(text);
    expect(backup.players).toEqual([named]);
    expect(backup.profiles[0]).toEqual({ ...reference, calibration_json: undefined });
    const plan = planNamedProfileRestore({ players: [], profiles: [] }, backup);
    expect(plan.playersToAdd).toBe(1);
    expect(plan.clubsToAdd).toBe(1);
    expect(plan.conflicts).toEqual([]);
  });

  it('is additive and idempotent without dropping local calibration on an identical reference', () => {
    const current: ProfileBag = { players: [named], profiles: [reference] };
    const backup = parseNamedProfileBackup(encodeNamedProfileBackup(current));
    const plan = planNamedProfileRestore(current, {
      ...backup,
      profiles: [
        {
          ...backup.profiles[0],
          mode: {
            denominator: 1,
            numerator: 210,
            pixel_format: 'NV12',
            format: 2,
            height: 480,
            width: 640,
          },
        },
      ],
    });
    expect(plan).toEqual({ next: current, conflicts: [], unchanged: 2, playersToAdd: 0, clubsToAdd: 0 });
    expect(plan.next.profiles[0].calibration_json).toBe(reference.calibration_json);
  });

  it('does not silently rebind an owner or overwrite a colliding club', () => {
    const current: ProfileBag = { players: [named, { id: 'bob', name: 'Bob' }], profiles: [reference] };
    const backup = parseNamedProfileBackup(
      encodeNamedProfileBackup({
        players: [named, { id: 'other-bob', name: 'bob' }],
        profiles: [
          { ...reference, club: 'Different club' },
          { ...reference, id: 'guest-looking-iron', playerId: 'other-bob' },
          { ...reference, id: 'new-driver', club: 'Driver' },
        ],
      })
    );
    const plan = planNamedProfileRestore(current, backup);
    expect(plan.conflicts).toEqual([
      { kind: 'player', id: 'other-bob', cause: 'matching_name' },
      { kind: 'club', id: 'iron', cause: 'different_value' },
      { kind: 'club', id: 'guest-looking-iron', cause: 'owner_conflict' },
    ]);
    expect(plan.clubsToAdd).toBe(1);
    expect(plan.next.profiles[0]).toEqual(reference);
    expect(current.profiles).toEqual([reference]);
  });

  it('rejects cloud/media fields, duplicate or orphan entries, and out-of-mode ranges', () => {
    const backup = parseNamedProfileBackup(encodeNamedProfileBackup({ players: [named], profiles: [reference] }));
    const profile = backup.profiles[0];
    const malformed = [
      { ...backup, benchmark: true },
      { ...backup, players: [named, { ...named, name: 'Imposter' }] },
      { ...backup, profiles: [{ ...profile, playerId: 'missing' }] },
      { ...backup, profiles: [{ ...profile, calibration_json: '{"physically_validated":true}' }] },
      { ...backup, profiles: [{ ...profile, reference_px: [[-1, 2], ...profile.reference_px.slice(1)] }] },
      { ...backup, profiles: [{ ...profile, reference_px: [[10, 30], ...profile.reference_px.slice(1)] }] },
    ];
    for (const item of malformed) expect(() => parseNamedProfileBackup(JSON.stringify(item))).toThrow();
    expect(() => parseNamedProfileBackup(' '.repeat(1024 * 1024 + 1))).toThrow('too large');
  });
});

it('includes named uncalibrated clubs without adding geometry or overwriting calibrated clubs', () => {
  const simple = { id: 'without-reference', playerId: named.id, club: 'Practice wedge' };
  const saved = parseNamedProfileBackup(
    encodeNamedProfileBackup({
      players: [named],
      profiles: [reference],
      uncalibrated: [simple, { ...simple, playerId: 'guest' }],
    })
  );
  expect(saved.uncalibrated).toEqual([simple]);
  const plan = planNamedProfileRestore({ players: [named], profiles: [reference] }, saved);
  expect(plan.next.uncalibrated).toEqual([simple]);
  expect(plan.clubsToAdd).toBe(1);
  expect(planNamedProfileRestore(plan.next, saved).clubsToAdd).toBe(0);
  const colliding = { ...saved, profiles: [], uncalibrated: [{ ...simple, id: reference.id }] };
  expect(planNamedProfileRestore({ players: [named], profiles: [reference] }, colliding).conflicts).toEqual([
    { kind: 'club', id: reference.id, cause: 'different_value' },
  ]);
});

describe('optional catalog fields', () => {
  it('backs up both calibrated and uncalibrated club details without including measurement data', () => {
    const club_details = { manufacturer: 'Example', model: 'Model M', club_type: 'iron' as const, number: '8' };
    const plan = parseNamedProfileBackup(
      encodeNamedProfileBackup({
        players: [named],
        profiles: [{ ...reference, club_details }],
        uncalibrated: [{ id: 'driver', playerId: named.id, club: 'Driver', club_details: { club_type: 'driver' } }],
      })
    );
    expect(plan.profiles[0].club_details).toEqual(club_details);
    expect(plan.uncalibrated?.[0].club_details).toEqual({ club_type: 'driver' });
    expect(plan.profiles[0]).not.toHaveProperty('calibration_json');
    expect(
      parseNamedProfileBackup(
        encodeNamedProfileBackup({
          players: [named],
          profiles: [reference],
        })
      ).profiles[0]
    ).not.toHaveProperty('club_details');
  });
});
