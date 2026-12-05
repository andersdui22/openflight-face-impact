import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { impactDensityBand } from '../utils/realShotMetricHistory';
import { archiveAnalyticsCsv, archiveAnalyticsExport } from '../utils/archiveAnalyticsExport';
import { ArchiveAnalyticsReport, RealShotHistoryAnalytics, type ArchiveAnalytics } from './RealShotHistoryAnalytics';

const result: ArchiveAnalytics = {
  schema: 'openflight-metric-analytics-v1',
  scope: 'all_matching_archive_rows',
  counts: { records: 207, eligible_estimates: 203, withheld: 1, ineligible: 2, repeat_evidence: 1 },
  physical_statistics: null,
  physical_statistics_status: 'no_physically_validated_admission_path',
  estimate_group_count: 2,
  estimate_groups_truncated: true,
  estimate_groups: [
    {
      group_id: 'native',
      player_name: 'Player',
      club_name: 'Seven iron',
      calibration_id: 'lens-cal',
      club_model_id: 'club-face',
      geometryRevision: '1'.repeat(64),
      evidence_class: 'calibrated_input_estimate',
      physically_validated: false,
      recording_source: 'physical_usb_camera',
      hypothesis_method: 'pose_ball_bracket',
      count: 203,
      mean_xy_mm: [3, 1],
      population_covariance_mm2: [
        [2, 0],
        [0, 1],
      ],
      rms_spread_mm: Math.sqrt(3),
      mean_radial_distance_mm: 4.2,
      counts_within_face_origin_mm: { 5: 50, 10: 150, 15: 178 },
      axis_population_std_mm: [Math.sqrt(2), 1],
      spread_ellipse: { semi_axes_mm: [Math.sqrt(2), 1], major_angle_deg: 0 },
      session_count: 2,
      sessions_truncated: true,
      sessions: [
        {
          session_id: 'recent-range',
          count: 1,
          mean_xy_mm: [1, 2],
          population_covariance_mm2: null,
          rms_spread_mm: null,
        },
      ],
      outline_xy_mm: [
        [-5, -4],
        [5, -4],
        [5, 4],
        [-5, 4],
      ],
      heatmap: {
        origin_xy_mm: [-5, -4],
        cell_size_xy_mm: [5, 4],
        counts_low_to_high_y: [
          [55, 50],
          [50, 48],
        ],
      },
    },
  ],
};

describe('full archive estimate analytics', () => {
  it('is present without a loaded archive or a selected saved estimate', () => {
    const html = renderToString(<RealShotHistoryAnalytics />);
    expect(html).toContain('Load full archive analytics');
    expect(html).toContain('Uses the applied review filters');
    expect(html).not.toContain('0 matching archive reviews');
  });

  it('renders exact counts and conditional group statistics, not a physical claim', () => {
    const html = renderToString(<ArchiveAnalyticsReport report={result} />);
    expect(html).toContain('207<!-- --> matching archive reviews across all pages');
    expect(html).toContain('203<!-- --> estimate(s)');
    expect(html).toContain('repeat evidence');
    expect(html).toContain('RMS spread 1.7 mm');
    expect(html).toContain('mean distance from face origin 4.2 mm');
    expect(html).toContain('X/Y standard deviation 1.4 / 1.0 mm');
    expect(html).toContain('<ellipse');
    expect(html).toContain('not a confidence region');
    expect(html).toContain('covariance XX/XY/YY 2.00 / 0.00 / 1.00 mm²');
    expect(html).toContain('Physical statistics unavailable');
    expect(html).toContain('not measurement uncertainty, accuracy or repeatability');
    expect(html).toContain('group totals are not truncated');
    expect(html).toContain('Full archive heatmap for selected estimate group');
    expect(html).toContain('Red means more estimates, not a poor strike.');
  });

  it('renders exact 5, 10 and 15 mm bands without using the paginated results or heatmap bins', () => {
    const html = renderToString(<ArchiveAnalyticsReport report={result} />);
    expect(html).toContain('Estimate distribution from face origin');
    expect(html).toContain('24.6');
    expect(html).toContain('73.9');
    expect(html).toContain('87.7');
    expect(html).toContain('not arc length on a curved face or a measured sweet spot');
  });

  it('uses fixed positive shares of each compatible group and withholds inconsistent denominators', () => {
    expect(impactDensityBand(0, 100)).toBeUndefined();
    expect(impactDensityBand(101, 100)).toBeUndefined();
    expect(impactDensityBand(1.5, 10)).toBeUndefined();
    expect(impactDensityBand(5, 100)?.label).toMatch(/^Green/);
    expect(impactDensityBand(15, 100)?.label).toMatch(/^Yellow/);
    expect(impactDensityBand(30, 100)?.label).toMatch(/^Orange/);
    expect(impactDensityBand(31, 100)?.label).toMatch(/^Red/);
    const group = { ...result.estimate_groups[0], count: 10 };
    const html = renderToString(<ArchiveAnalyticsReport report={{ ...result, estimate_groups: [group] }} />);
    expect(html).toContain('Heatmap unavailable: bin counts do not match the selected estimate group');
    expect(html).not.toContain('Estimate distribution from face origin');
    expect(html).not.toContain('<svg');
  });

  it('withholds heatmap and inferred precision for an empty compatibility group list', () => {
    const html = renderToString(
      <ArchiveAnalyticsReport
        report={{ ...result, estimate_groups: [], estimate_group_count: 0, estimate_groups_truncated: false }}
      />
    );
    expect(html).toContain('No comparable conditional estimates match the applied review filters');
    expect(html).not.toContain('<svg');
    expect(html).not.toContain('RMS spread');
  });
});

describe('local archive statistics export', () => {
  it('exports applied filters and disclosed limits without any individual shot or frame', () => {
    const group = {
      ...result.estimate_groups[0],
      plotted_estimates: {
        points_xy_mm_newest_saved_first: [[111, 222] as [number, number]],
        limit: 1,
        truncated: true,
      },
      raw_frames: ['private raw raster must not be copied'],
    };
    const exportData = archiveAnalyticsExport(
      { ...result, estimate_groups: [group] },
      {
        player_id: 'chosen-player',
        club_id: '',
        session_id: '',
        date_from: '2026-03-01',
        date_to: '',
      }
    );
    expect(exportData.filters).toEqual({
      player_id: 'chosen-player',
      club_id: null,
      session_id: null,
      date_from: '2026-03-01',
      date_to: null,
    });
    expect(exportData.calculation_scope).toBe('all_matching_archive_rows');
    expect(exportData.estimate_groups_truncated).toBe(true);
    expect(exportData.physical_statistics).toBeNull();
    expect(exportData.estimate_groups[0].physically_validated).toBe(false);
    expect(exportData.estimate_groups[0].heatmap).toEqual(group.heatmap);
    expect(JSON.stringify(exportData)).not.toMatch(/raw.frames|private raw raster|points_xy_mm|plotted_estimates/);
  });

  it('writes separate group/session rows with signed numbers and literal formula-like names', () => {
    const group = {
      ...result.estimate_groups[0],
      player_name: '=SUM("1","2")',
      mean_xy_mm: [3, -1.5] as [number, number],
    };
    const generated = archiveAnalyticsCsv(archiveAnalyticsExport({ ...result, estimate_groups: [group] }));
    expect(generated).toContain('"physically_validated"');
    expect(generated).toContain('"group"');
    expect(generated).toContain('"session"');
    expect(generated).toContain('"\'=SUM(""1"",""2"")"');
    expect(generated).toContain(',"calibrated_input_estimate",false,203,3,-1.5,');
    expect(generated).not.toContain('plotted_estimates');
  });
});
