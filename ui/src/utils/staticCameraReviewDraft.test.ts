import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  bindStaticOptics,
  readStaticCameraDraft,
  writeStaticCameraDraft,
  type StaticCameraDraft,
} from './staticCameraReviewDraft';

const key = 'openflight.face-impact.static-camera-review-draft.v1';
const pair = (index: number) => ({
  primary: { recording_id: 'a'.repeat(32), index, frame_sha256: String(index).repeat(64), orientation_choice: 7 },
  secondary: { recording_id: 'b'.repeat(32), index, frame_sha256: String(index + 5).repeat(64), orientation_choice: 0 },
  same_static_board_and_order_confirmed: true as const,
});
const draft = (): StaticCameraDraft => ({
  version: 1,
  primary: { candidate: '1'.repeat(64), serialized_sha256: '2'.repeat(64) },
  secondary: { candidate: '3'.repeat(64), serialized_sha256: '4'.repeat(64) },
  groups: { fit_pairs: [0, 1, 2].map(pair), held_out_pairs: [3, 4].map(pair) },
});

function useStore(raw: string | null = null) {
  const values = new Map<string, string>(raw === null ? [] : [[key, raw]]);
  vi.stubGlobal('window', {
    localStorage: {
      getItem: (id: string) => values.get(id) ?? null,
      setItem: (id: string, value: string) => values.set(id, value),
    },
  });
  return values;
}

afterEach(() => vi.unstubAllGlobals());

describe('saved static review references', () => {
  it('retains only original references and optics hashes, not the result or renewed confirmations', () => {
    const values = useStore();
    const clean = draft();
    const extra = {
      ...clean,
      result: { physically_validated: true, translation_mm: [5, 6, 8] },
      measured_pitch_confirmed: true,
      primary: { ...clean.primary, raw: 'private raw optics' },
    };
    writeStaticCameraDraft(extra);
    expect(readStaticCameraDraft()).toEqual(clean);
    expect(values.get(key)).toBe(JSON.stringify(clean));
  });

  it.each([
    (row: StaticCameraDraft) => {
      row.groups.held_out_pairs[0].primary.frame_sha256 = row.groups.fit_pairs[0].primary.frame_sha256;
    },
    (row: StaticCameraDraft) => {
      row.groups.held_out_pairs[0].primary.index = row.groups.fit_pairs[0].primary.index;
    },
    (row: StaticCameraDraft) => {
      row.groups.fit_pairs[0].primary.orientation_choice = 8;
    },
    (row: StaticCameraDraft) => {
      row.primary.serialized_sha256 = 'not-a-digest';
    },
    (row: StaticCameraDraft) => {
      row.secondary.candidate = row.primary.candidate;
    },
    (row: StaticCameraDraft) => {
      row.groups.held_out_pairs.pop();
    },
  ])('does not resume a malformed or duplicate evidence packet', (change) => {
    const value = draft();
    change(value);
    useStore(JSON.stringify(value));
    expect(readStaticCameraDraft()).toBeNull();
    expect(() => writeStaticCameraDraft(value)).toThrow('could not be saved');
  });

  it('binds serialized optics content independently of an unchanged candidate label', async () => {
    const input = { candidate_sha256: 'a'.repeat(64), camera_matrix: [[700, 0, 320]] };
    const first = await bindStaticOptics(input);
    expect(await bindStaticOptics(input)).toEqual(first);
    const changed = await bindStaticOptics({ ...input, camera_matrix: [[701, 0, 320]] } as typeof input);
    expect(changed.candidate).toBe(first.candidate);
    expect(changed.serialized_sha256).not.toBe(first.serialized_sha256);
  });
});
