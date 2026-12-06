import type { AnnotationSplit, FramePlan } from '../components/RealShotBoardAnnotation';

type Draft = {
  version: 1;
  observations: AnnotationSplit;
  plan: FramePlan | null;
  surface: string;
  hand: string;
  span: string;
};

const prefix = 'openflight.face-impact.surface-review-draft.v1.';
const digestPattern = /^[a-f0-9]{64}$/;
const maxBytes = 120 * 1024;

export function surfaceDraftStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export async function surfaceDraftKey(recordingId: string, optics: File) {
  if (!/^[a-f0-9]{32}$/.test(recordingId) || optics.size < 1 || optics.size > 64 * 1024) return null;
  try {
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', await optics.arrayBuffer()));
    const opticsKey = Array.from(digest, (byte) => byte.toString(16).padStart(2, '0')).join('');
    return prefix + recordingId + '.' + opticsKey;
  } catch {
    return null;
  }
}

function finitePoint(value: unknown): boolean {
  return (
    Array.isArray(value) &&
    value.length === 2 &&
    value.every((axis) => typeof axis === 'number' && Number.isFinite(axis) && axis >= 0 && axis < 8192)
  );
}

function validFrames<T extends { index: number; frame_sha256: string }>(fit: T[], check: T[]) {
  const rows = [...fit, ...check];
  if (
    !rows.every(
      (row) => row && Number.isSafeInteger(row.index) && row.index >= 0 && digestPattern.test(row.frame_sha256)
    )
  )
    return false;
  return (
    new Set(rows.map(({ index }) => index)).size === rows.length &&
    new Set(rows.map(({ frame_sha256 }) => frame_sha256)).size === rows.length
  );
}

export function readSurfaceDraft(storage: Pick<Storage, 'getItem'>, key: string, roles: ReadonlySet<string>) {
  try {
    const raw = storage.getItem(key);
    if (!raw || new TextEncoder().encode(raw).length > maxBytes) return null;
    const value = JSON.parse(raw) as Draft;
    const fit = value?.observations?.fit_views;
    const check = value?.observations?.validation_views;
    if (
      value?.version !== 1 ||
      !Array.isArray(fit) ||
      !Array.isArray(check) ||
      fit.length > 24 ||
      check.length > 24 ||
      !validFrames(fit, check) ||
      !['', 'planar', 'curved'].includes(value.surface) ||
      !['', 'left', 'right'].includes(value.hand) ||
      typeof value.span !== 'string' ||
      value.span.length > 16
    )
      return null;
    for (const row of [...fit, ...check]) {
      if (
        !Array.isArray(row.board_pixels_px) ||
        row.board_pixels_px.length > 400 ||
        !row.board_pixels_px.every(finitePoint) ||
        !row.marker_pixels_px ||
        typeof row.marker_pixels_px !== 'object' ||
        Array.isArray(row.marker_pixels_px) ||
        Object.entries(row.marker_pixels_px).some(([id, point]) => !roles.has(id) || !finitePoint(point))
      )
        return null;
    }
    const plan = value.plan;
    if (
      plan !== null &&
      (!Array.isArray(plan?.fit_views) ||
        !Array.isArray(plan?.validation_views) ||
        plan.fit_views.length !== 3 ||
        plan.validation_views.length !== 2 ||
        !validFrames(plan.fit_views, plan.validation_views))
    )
      return null;
    return {
      version: 1 as const,
      observations: { fit_views: fit, validation_views: check },
      plan,
      surface: value.surface,
      hand: value.hand,
      span: value.span,
    };
  } catch {
    return null;
  }
}

export function writeSurfaceDraft(storage: Pick<Storage, 'setItem'>, key: string, value: Draft) {
  try {
    // Only the original annotations and input choices are saved: never trust
    // earlier confirmations or a previous calculation after reopening a draft.
    const { observations, plan, surface, hand, span } = value;
    const serialized = JSON.stringify({ version: 1, observations, plan, surface, hand, span });
    if (new TextEncoder().encode(serialized).length > maxBytes) return false;
    storage.setItem(key, serialized);
    return true;
  } catch {
    return false;
  }
}
