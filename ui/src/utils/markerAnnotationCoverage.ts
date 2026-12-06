import type { AnnotationSplit } from '../components/RealShotBoardAnnotation';

const minimumFit = 3;
const minimumCheck = 2;

/** Count recorded annotation support only; the solver still validates the geometry. */
export function markerAnnotationCoverage(split: AnnotationSplit, assisted: ReadonlySet<string>) {
  const indexes = new Set<number>();
  const hashes = new Set<string>();
  const counts = new Map<string, { fit: number; check: number }>();
  let independent = true;
  for (const [role, views] of [
    ['fit', split.fit_views],
    ['check', split.validation_views],
  ] as const) {
    for (const view of views) {
      if (
        indexes.has(view.index) ||
        hashes.has(view.frame_sha256) ||
        (role === 'check' && assisted.has(view.frame_sha256))
      ) {
        independent = false;
        continue;
      }
      indexes.add(view.index);
      hashes.add(view.frame_sha256);
      for (const label of Object.keys(view.marker_pixels_px)) {
        const previous = counts.get(label) ?? { fit: 0, check: 0 };
        previous[role]++;
        counts.set(label, previous);
      }
    }
  }
  const markers = [...counts]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([label, count]) => ({
      label,
      ...count,
      fitNeeded: Math.max(0, minimumFit - count.fit),
      checkNeeded: Math.max(0, minimumCheck - count.check),
    }));
  const completeSet = markers.length === 4 || markers.length === 5;
  return {
    independent,
    completeSet,
    ready: independent && completeSet && markers.every(({ fitNeeded, checkNeeded }) => !fitNeeded && !checkNeeded),
    markers,
  };
}
