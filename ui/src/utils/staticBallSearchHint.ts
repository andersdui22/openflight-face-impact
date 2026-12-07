type Point = [number, number];
export type StaticBallHint = { center: Point; radiusPx: number };
type Mode = Record<string, string | number | boolean> & { width: number; height: number };

export function staticBallHintKey(identity: unknown, mode: unknown): string | undefined {
  if (typeof identity !== 'string' || !identity.trim() || !mode || typeof mode !== 'object' || Array.isArray(mode))
    return undefined;
  const entries = Object.entries(mode);
  const m = mode as Mode;
  if (
    !Number.isInteger(m.width) ||
    !Number.isInteger(m.height) ||
    m.width < 80 ||
    m.height < 80 ||
    entries.some(([, val]) => !['boolean', 'string', 'number'].includes(typeof val))
  )
    return undefined;
  return 'openflight.face-impact.stationary-search.v1.' + JSON.stringify([identity, entries.sort()]);
}

function valid(value: unknown, [width, height]: Point): value is StaticBallHint {
  if (!value || typeof value !== 'object') return false;
  const { center, radiusPx } = value as Partial<StaticBallHint>;
  return (
    Array.isArray(center) &&
    center.length === 2 &&
    center.every(Number.isFinite) &&
    typeof radiusPx === 'number' &&
    Number.isFinite(radiusPx) &&
    radiusPx >= 10 &&
    radiusPx <= Math.min(width, height) / 4 &&
    center[0] - radiusPx >= 0 &&
    center[1] - radiusPx >= 0 &&
    center[0] + radiusPx < width &&
    center[1] + radiusPx < height
  );
}

export function readStaticBallHint(key: string | undefined, size: Point): StaticBallHint | undefined {
  if (!key) return undefined;
  try {
    const candidate: unknown = JSON.parse(localStorage.getItem(key) ?? 'null');
    return valid(candidate, size) ? candidate : undefined;
  } catch {
    return undefined;
  }
}

export function writeStaticBallHint(key: string | undefined, size: Point, hint: StaticBallHint) {
  if (!key || !valid(hint, size)) return;
  // This is a local search hint, not a measured location or calibration receipt.
  try {
    localStorage.setItem(key, JSON.stringify({ center: hint.center, radiusPx: hint.radiusPx }));
  } catch {
    // An unavailable browser store must not prevent in-frame manual selection.
  }
}
