import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  archivedMetricEstimates,
  comparableSessionSummaries,
  metricHeatCells,
  makeMetricShot,
  metricSummary,
  type MetricProfile,
  type MetricShot,
} from '../utils/realShotMetricHistory';
import { RealShotMetricReview } from './RealShotMetricReview';

const named: MetricProfile = {
  playerId: 'player-a',
  playerName: 'Player A',
  clubId: 'iron-a',
  clubName: 'Seven iron',
  guest: false,
};
const revision = 'a'.repeat(64);

function result(recordingId: string, center: number): MetricShot {
  return {
    status: 'calibrated_input_estimate',
    recording_id: recordingId,
    physically_validated: false,
    calibration_id: 'lens-cal',
    club_model_id: 'face-geometry',
    departure_bracket_indexes: [11, 12],
    outline_xy_mm: [
      [-25, -20],
      [25, -20],
      [25, 20],
      [-25, 20],
    ],
    impact: { x_mm: center, y_mm: 0, radial_mm: center, x_bounds_mm: [center - 1, center + 1], y_bounds_mm: [-1, 1] },
    geometryRevision: revision,
    profile: named,
    savedAt: '2026-12-04T22:43:00.000Z',
  };
}

describe('metric history', () => {
  it('only bins qualified same-revision estimates and never pools session summaries', () => {
    const one = { ...result('1', 3), session_id: 'one' };
    const other = { ...result('2', 4), session_id: 'two' };
    const incompatible = { ...result('3', 3), session_id: 'one', geometryRevision: 'different' };
    const rejected = { ...one, recording_id: '4', status: 'withheld' };
    const rows = [one, other, incompatible, rejected];
    expect(metricHeatCells(one, rows).reduce((sum, cell) => sum + cell.count, 0)).toBe(2);
    expect(comparableSessionSummaries(rows).map((part) => part.stats.count)).toEqual([1, 1, 1]);
  });
  it('can open history without a recording but cannot run an evidence review then', () => {
    const history = renderToString(<RealShotMetricReview />);
    expect(history).toContain('Review calibrated contact evidence and metric history');
    expect(history).not.toContain('Review candidate impact');
  });

  it('only displays estimates and keeps mean/spread separated by player, club and geometry revision', () => {
    const first = result('first', 3);
    const second = result('second', 5);
    const rows = [
      first,
      { ...result('player-b-shot', 22), profile: { ...named, playerId: 'b' } },
      { ...result('different-club', 26), profile: { ...named, clubId: 'wood' } },
      { ...result('new-calibration', 18), geometryRevision: 'b'.repeat(64) },
      { ...result('refused', 5), status: 'insufficient_contact_evidence' },
      { ...result('invalid', 6), physically_validated: true },
      second,
      null,
    ];
    expect(archivedMetricEstimates(rows)).toHaveLength(5);
    expect(metricSummary(archivedMetricEstimates(rows))).toEqual({ count: 2, x: 4, y: 0, rms: 1 });
  });

  it('refuses to display a transient estimate for the wrong recording or claiming validation', () => {
    const shot = result('first', 2);
    expect(() => makeMetricShot({ ...shot, impact: null }, 'first', named)).toThrow('supported estimate');
    expect(() => makeMetricShot({ ...shot, physically_validated: true }, 'first', named)).toThrow('supported estimate');
    expect(() => makeMetricShot(shot, 'second', named)).toThrow('supported estimate');
  });
});
