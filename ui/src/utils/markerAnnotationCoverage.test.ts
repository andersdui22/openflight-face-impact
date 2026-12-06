import { describe, expect, it } from 'vitest';
import type { BoardView } from '../components/RealShotBoardAnnotation';
import { markerAnnotationCoverage } from './markerAnnotationCoverage';

const view = (index: number, labels: string[]): BoardView => ({
  index,
  frame_sha256: index.toString(16).repeat(64),
  board_pixels_px: [],
  marker_pixels_px: Object.fromEntries(labels.map((label, position) => [label, [position, 0]])),
});

describe('marker annotation coverage', () => {
  const four = ['A', 'B', 'C', 'D'];
  const five = [...four, 'E'];
  const complete = (labels: string[]) => ({
    fit_views: [0, 1, 2].map((index) => view(index, labels)),
    validation_views: [3, 4].map((index) => view(index, labels)),
  });

  it.each([{ markers: four }, { markers: five }])(
    'allows complete observations without inferring other labels',
    ({ markers }) => {
      const result = markerAnnotationCoverage(complete(markers), new Set());
      expect(result.ready).toBe(true);
      expect(result.markers.map(({ label }) => label)).toEqual(markers);
    }
  );

  it('counts shortages independently and never silently drops a partly reviewed fifth dot', () => {
    const split = complete(four);
    split.fit_views[0] = view(0, five);
    split.validation_views[1] = view(4, ['A', 'B', 'C']);
    const result = markerAnnotationCoverage(split, new Set());
    expect(result.ready).toBe(false);
    expect(result.markers.filter((dot) => dot.fitNeeded || dot.checkNeeded)).toEqual([
      { label: 'D', fit: 3, check: 1, fitNeeded: 0, checkNeeded: 1 },
      { label: 'E', fit: 1, check: 0, fitNeeded: 2, checkNeeded: 2 },
    ]);
  });

  it('cannot count an assisted or repeated check image as independent evidence', () => {
    const split = complete(four);
    expect(markerAnnotationCoverage(split, new Set([split.validation_views[1].frame_sha256])).ready).toBe(false);
    split.validation_views[1] = { ...split.validation_views[1], frame_sha256: split.fit_views[0].frame_sha256 };
    expect(markerAnnotationCoverage(split, new Set()).ready).toBe(false);
    split.validation_views[1] = view(0, four);
    expect(markerAnnotationCoverage(split, new Set()).independent).toBe(false);
  });

  it('requires four or five observed labels even if the frame counts are satisfied', () => {
    expect(markerAnnotationCoverage(complete(['A']), new Set()).ready).toBe(false);
  });
});
