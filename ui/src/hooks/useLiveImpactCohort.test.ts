import { describe, expect, it } from 'vitest';
import { liveImpactCohortBinding, selectLiveImpactCohort, type LiveImpactCohortEvidence } from './useLiveImpactCohort';

const revision = 'a'.repeat(64);
const groupId = 'c'.repeat(64);
const latest: LiveImpactCohortEvidence = {
  session_id: 'current-session',
  shot_id: 'most-recent-shot',
  player_id: 'player-ID',
  club_id: 'club-ID',
  calibration_id: 'calibration-ID',
  measurement_status: 'calibrated_input_estimate',
  physically_validated: false,
  recording_source: 'media_foundation_live',
  live_metric: {
    status: 'calibrated_input_estimate',
    physically_validated: false,
    sensor_contact_time_known: false,
    hypothesis_method: 'automatic_optical_rim_and_approach_crossing',
    club_model_id: 'model-ID',
    geometry_revision: revision,
    outline_xy_mm: [
      [-40, -30],
      [-40, 30],
      [40, 30],
      [40, -30],
    ],
  },
};

const binding = liveImpactCohortBinding(latest)!;
const fixture = () => ({
  schema: 'openflight-metric-analytics-v1',
  scope: 'all_matching_archive_rows',
  physical_statistics: null,
  physical_statistics_status: 'no_physically_validated_admission_path',
  estimate_group_count: 1,
  estimate_groups_truncated: false,
  estimate_groups: [
    {
      group_id: groupId,
      player_id: binding.filters.player_id,
      club_id: binding.filters.club_id,
      ...binding.identity,
      evidence_class: 'calibrated_input_estimate',
      physically_validated: false,
      session_count: 1,
      sessions_truncated: false,
      sessions: [{ session_id: binding.filters.session_id, count: 260 }],
      count: 260,
      outline_xy_mm: [...binding.outline].reverse(),
      heatmap: {
        origin_xy_mm: [-40, -30],
        cell_size_xy_mm: [10, 10],
        counts_low_to_high_y: Array.from({ length: 6 }, (_row, index) =>
          Array.from({ length: 8 }, (_column, column) => (index === 3 && column === 4 ? 260 : 0))
        ),
      },
      plotted_estimates: {
        points_xy_mm_newest_saved_first: Array.from({ length: 256 }, () => [0.1257, 0.9481]),
        limit: 256,
        truncated: true,
      },
    },
  ],
});

describe('saved live impact cohort contract', () => {
  it('uses committed identity, not display names or the active settings', () => {
    expect(binding.filters).toEqual({ session_id: 'current-session', player_id: 'player-ID', club_id: 'club-ID' });
    expect(binding.identity.recording_source).toBe('native_camera_diagnostic');
    expect(
      liveImpactCohortBinding({ ...latest, recording_source: 'synthetic_camera_setup_fixture' })?.identity
        .recording_source
    ).toBe('synthetic_camera_setup_fixture');
    expect(liveImpactCohortBinding({ ...latest, recording_source: undefined })).toBeNull();
    expect(liveImpactCohortBinding({ ...latest, shot_id: undefined })).toBeNull();
    expect(liveImpactCohortBinding({ ...latest, measurement_status: 'withheld' })).toBeNull();
    expect(
      liveImpactCohortBinding({ ...latest, live_metric: { ...latest.live_metric, physically_validated: true } })
    ).toBeNull();
  });

  it('retains the calibrated outline, original point precision and full heatmap counts despite the point cap', () => {
    const report = fixture();
    const group = selectLiveImpactCohort(report, binding);
    expect(group?.count).toBe(260);
    expect(group?.plotted_estimates).toEqual(report.estimate_groups[0].plotted_estimates);
    expect(group?.heatmap).toEqual(report.estimate_groups[0].heatmap);
    expect(group?.outline_xy_mm).toEqual([...binding.outline].reverse());
  });

  it.each([
    ['calibration_id', 'wrong'],
    ['club_model_id', 'different-model'],
    ['geometryRevision', 'b'.repeat(64)],
    ['player_id', 'someone-else'],
    ['club_id', 'other-club'],
    ['recording_source', 'synthetic_camera_setup_fixture'],
    ['hypothesis_method', 'independent_3d_hypotheses'],
  ])('does not silently substitute mismatching %s', (field, value) => {
    const report = fixture();
    Object.assign(report.estimate_groups[0], { [field]: value });
    expect(selectLiveImpactCohort(report, binding)).toBeNull();
  });

  it('rejects mixed sessions, duplicate matching groups, invalid scope and omitted groups', () => {
    const mixed = fixture();
    mixed.estimate_groups[0].sessions[0].session_id = 'stale-session';
    expect(() => selectLiveImpactCohort(mixed, binding)).toThrow();
    const duplicate = fixture();
    duplicate.estimate_groups.push(duplicate.estimate_groups[0]);
    duplicate.estimate_group_count = 2;
    expect(() => selectLiveImpactCohort(duplicate, binding)).toThrow();
    expect(() => selectLiveImpactCohort({ ...fixture(), scope: 'current_page' }, binding)).toThrow();
    expect(() => selectLiveImpactCohort({ ...fixture(), estimate_groups_truncated: true }, binding)).toThrow();
  });

  it('rejects malformed, incompatible or incomplete plot data', () => {
    const outlineMismatch = fixture();
    outlineMismatch.estimate_groups[0].outline_xy_mm[0] = [41, -30];
    expect(() => selectLiveImpactCohort(outlineMismatch, binding)).toThrow();
    const outOfBounds = fixture();
    outOfBounds.estimate_groups[0].plotted_estimates.points_xy_mm_newest_saved_first[0] = [41, 0];
    expect(() => selectLiveImpactCohort(outOfBounds, binding)).toThrow();
    const incomplete = fixture();
    incomplete.estimate_groups[0].heatmap.counts_low_to_high_y[3][4] = 256;
    expect(() => selectLiveImpactCohort(incomplete, binding)).toThrow();
    const cap = fixture();
    cap.estimate_groups[0].plotted_estimates.truncated = false;
    expect(() => selectLiveImpactCohort(cap, binding)).toThrow();
  });
});
