import type { ArchiveAnalytics } from '../components/RealShotHistoryAnalytics';
import type { ShotHistoryFilters } from '../components/RealShotOutcomeHistory';

type Group = ArchiveAnalytics['estimate_groups'][number];
type Series = Pick<
  Group,
  | 'count'
  | 'mean_xy_mm'
  | 'rms_spread_mm'
  | 'mean_radial_distance_mm'
  | 'axis_population_std_mm'
  | 'counts_within_face_origin_mm'
  | 'population_covariance_mm2'
  | 'spread_ellipse'
>;

function series(value: Series) {
  return {
    count: value.count,
    mean_xy_mm: value.mean_xy_mm,
    rms_spread_mm: value.rms_spread_mm,
    mean_radial_distance_mm: value.mean_radial_distance_mm,
    axis_population_std_mm: value.axis_population_std_mm,
    counts_within_face_origin_mm: value.counts_within_face_origin_mm,
    population_covariance_mm2: value.population_covariance_mm2,
    spread_ellipse: value.spread_ellipse,
  };
}

export function archiveAnalyticsExport(report: ArchiveAnalytics, filters?: ShotHistoryFilters) {
  return {
    schema: 'openflight-archive-statistics-export-v1',
    calculation_scope: report.scope,
    filters: {
      player_id: filters?.player_id || null,
      club_id: filters?.club_id || null,
      session_id: filters?.session_id || null,
      date_from: filters?.date_from || null,
      date_to: filters?.date_to || null,
    },
    counts: {
      records: report.counts.records,
      withheld: report.counts.withheld,
      ineligible: report.counts.ineligible,
      repeat_evidence: report.counts.repeat_evidence,
      eligible_estimates: report.counts.eligible_estimates,
    },
    physical_statistics: null,
    physical_statistics_status: report.physical_statistics_status,
    distance_convention: 'projected_face_xy_not_arc_length_or_measured_sweet_spot',
    estimate_group_count: report.estimate_group_count,
    estimate_groups_truncated: report.estimate_groups_truncated,
    estimate_groups: report.estimate_groups.map((group) => ({
      group_id: group.group_id,
      player_name: group.player_name,
      club_name: group.club_name,
      calibration_id: group.calibration_id,
      club_model_id: group.club_model_id,
      geometry_revision: group.geometryRevision,
      recording_source: group.recording_source,
      hypothesis_method: group.hypothesis_method,
      evidence_class: group.evidence_class,
      physically_validated: false,
      ...series(group),
      session_count: group.session_count,
      sessions_truncated: group.sessions_truncated,
      outline_xy_mm: group.outline_xy_mm,
      heatmap: {
        origin_xy_mm: group.heatmap.origin_xy_mm,
        cell_size_xy_mm: group.heatmap.cell_size_xy_mm,
        counts_low_to_high_y: group.heatmap.counts_low_to_high_y,
      },
      sessions: group.sessions.map((session) => ({
        session_id: session.session_id,
        ...series(session),
        counts_low_to_high_y: session.counts_low_to_high_y,
      })),
    })),
  };
}

type CsvValue = string | number | boolean | null | undefined;

function csvField(value: CsvValue) {
  if (value == null) return '';
  if (typeof value !== 'string') return typeof value === 'number' && !Number.isFinite(value) ? '' : String(value);
  // Preserve readable user-entered names without allowing a spreadsheet to interpret them as commands.
  const text = /^[\t\r\n]|^\s*[=+\-@]/.test(value) ? "'" + value : value;
  return '"' + text.replaceAll('"', '""') + '"';
}

export function archiveAnalyticsCsv(snapshot: ReturnType<typeof archiveAnalyticsExport>) {
  const headers = [
    'scope',
    'group_id',
    'session_id',
    'player_name',
    'club_name',
    'calibration_id',
    'club_model_id',
    'geometry_revision',
    'recording_source',
    'hypothesis_method',
    'evidence_class',
    'physically_validated',
    'estimate_count',
    'mean_x_mm',
    'mean_y_mm',
    'rms_spread_mm',
    'mean_projected_origin_distance_mm',
    'count_within_5_mm',
    'count_within_10_mm',
    'count_within_15_mm',
  ];
  const rows = snapshot.estimate_groups.flatMap((group) => {
    const row = (scope: string, sessionId: string | null, summary: Series): CsvValue[] => [
      scope,
      group.group_id,
      sessionId,
      group.player_name,
      group.club_name,
      group.calibration_id,
      group.club_model_id,
      group.geometry_revision,
      group.recording_source,
      group.hypothesis_method,
      group.evidence_class,
      group.physically_validated,
      summary.count,
      ...summary.mean_xy_mm,
      summary.rms_spread_mm,
      summary.mean_radial_distance_mm,
      summary.counts_within_face_origin_mm?.[5],
      summary.counts_within_face_origin_mm?.[10],
      summary.counts_within_face_origin_mm?.[15],
    ];
    return [row('group', null, group), ...group.sessions.map((session) => row('session', session.session_id, session))];
  });
  return [headers, ...rows].map((row) => row.map(csvField).join(',')).join('\r\n') + '\r\n';
}
