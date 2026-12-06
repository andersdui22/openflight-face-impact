type Point = [number, number];

export type SurfacePreview = { outline_xy: Point[]; fit_xy: Point[]; check_xy: Point[] };

export function isSurfacePreview(value: unknown): value is SurfacePreview {
  if (!value || typeof value !== 'object') return false;
  const { outline_xy, fit_xy, check_xy } = value as SurfacePreview;
  const valid = (points: unknown, length: number) =>
    Array.isArray(points) &&
    points.length === length &&
    points.every(
      (point) =>
        Array.isArray(point) &&
        point.length === 2 &&
        point.every(
          (coordinate) => typeof coordinate === 'number' && Number.isFinite(coordinate) && Math.abs(coordinate) <= 5000
        )
    );
  return valid(outline_xy, 4) && valid(fit_xy, 8) && valid(check_xy, 4);
}
