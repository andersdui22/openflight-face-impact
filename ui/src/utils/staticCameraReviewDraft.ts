export type StaticFrameSelection = {
  recording_id: string;
  index: number;
  frame_sha256: string;
  orientation_choice: number;
};
export type StaticFramePair = {
  primary: StaticFrameSelection;
  secondary: StaticFrameSelection;
  same_static_board_and_order_confirmed: true;
};
export type StaticPairGroups = { fit_pairs: StaticFramePair[]; held_out_pairs: StaticFramePair[] };
type OpticsBinding = { candidate: string; serialized_sha256: string };
export type StaticCameraDraft = {
  version: 1;
  primary: OpticsBinding;
  secondary: OpticsBinding;
  groups: StaticPairGroups;
};

const key = 'openflight.face-impact.static-camera-review-draft.v1';
const digest = /^[a-f0-9]{64}$/;
const maxChars = 16_384;
const isDigest = (value: unknown) => typeof value === 'string' && digest.test(value);

function binding(value: OpticsBinding) {
  return value && isDigest(value.candidate) && isDigest(value.serialized_sha256);
}

function selectedFrame(selection: StaticFrameSelection) {
  return (
    selection &&
    typeof selection.recording_id === 'string' &&
    /^[a-f0-9]{32}$/.test(selection.recording_id) &&
    Number.isSafeInteger(selection.index) &&
    selection.index >= 0 &&
    isDigest(selection.frame_sha256) &&
    Number.isSafeInteger(selection.orientation_choice) &&
    selection.orientation_choice >= 0 &&
    selection.orientation_choice < 8
  );
}

function cleanFrame({ recording_id, index, frame_sha256, orientation_choice }: StaticFrameSelection) {
  return { recording_id, index, frame_sha256, orientation_choice };
}

function cleanPair(pair: StaticFramePair): StaticFramePair {
  return {
    primary: cleanFrame(pair.primary),
    secondary: cleanFrame(pair.secondary),
    same_static_board_and_order_confirmed: true,
  };
}

function reviewDraft(raw: string | null): StaticCameraDraft | null {
  if (!raw || raw.length > maxChars) return null;
  const draft = JSON.parse(raw) as StaticCameraDraft;
  const fit = draft?.groups?.fit_pairs;
  const held = draft?.groups?.held_out_pairs;
  if (
    draft?.version !== 1 ||
    !binding(draft.primary) ||
    !binding(draft.secondary) ||
    draft.primary.candidate === draft.secondary.candidate ||
    !Array.isArray(fit) ||
    !Array.isArray(held) ||
    fit.length < 3 ||
    held.length < 2 ||
    fit.length + held.length > 16
  )
    return null;
  const seen = new Set<string>();
  for (const row of [...fit, ...held]) {
    if (
      row?.same_static_board_and_order_confirmed !== true ||
      !selectedFrame(row.primary) ||
      !selectedFrame(row.secondary)
    )
      return null;
    for (const frame of [row.primary, row.secondary]) {
      const identity = frame.recording_id + ':' + frame.index;
      if (seen.has(identity) || seen.has(frame.frame_sha256)) return null;
      seen.add(identity);
      seen.add(frame.frame_sha256);
    }
  }
  const cleanBinding = ({ candidate, serialized_sha256 }: OpticsBinding) => ({ candidate, serialized_sha256 });
  return {
    version: 1,
    primary: cleanBinding(draft.primary),
    secondary: cleanBinding(draft.secondary),
    groups: { fit_pairs: fit.map(cleanPair), held_out_pairs: held.map(cleanPair) },
  };
}

export function readStaticCameraDraft(): StaticCameraDraft | null {
  try {
    return reviewDraft(window.localStorage.getItem(key));
  } catch {
    return null;
  }
}

export function writeStaticCameraDraft(draft: StaticCameraDraft) {
  const clean = reviewDraft(JSON.stringify(draft));
  if (!clean) throw new Error('The board references could not be saved.');
  window.localStorage.setItem(key, JSON.stringify(clean));
}

export async function bindStaticOptics(candidate: { candidate_sha256: string }): Promise<OpticsBinding> {
  const content = new TextEncoder().encode(JSON.stringify(candidate));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', content));
  return {
    candidate: candidate.candidate_sha256,
    serialized_sha256: Array.from(hash, (byte) => byte.toString(16).padStart(2, '0')).join(''),
  };
}
