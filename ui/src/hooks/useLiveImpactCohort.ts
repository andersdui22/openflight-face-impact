import { useEffect, useMemo, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { MetricPoint } from '../utils/realShotMetricHistory';

export type LiveImpactCohortEvidence = {
  session_id?: string;
  shot_id?: string;
  player_id?: string;
  club_id?: string;
  calibration_id?: string;
  recording_source?: string;
  measurement_status?: string;
  physically_validated?: boolean;
  live_metric?: {
    status?: string;
    physically_validated?: boolean;
    sensor_contact_time_known?: boolean;
    geometry_revision?: string;
    club_model_id?: string;
    hypothesis_method?: string;
    outline_xy_mm?: MetricPoint[];
  };
};

export type LiveReviewTarget = { session_id: string; shot_id: string; replay_recording_id: string | null };

export type LiveImpactCohort = {
  group_id: string;
  count: number;
  outline_xy_mm: MetricPoint[];
  heatmap: { origin_xy_mm: MetricPoint; cell_size_xy_mm: MetricPoint; counts_low_to_high_y: number[][] };
  plotted_estimates: {
    points_xy_mm_newest_saved_first: MetricPoint[];
    review_targets?: LiveReviewTarget[];
    limit: number;
    truncated: boolean;
  };
};

const method = 'automatic_optical_rim_and_approach_crossing';
const estimate = 'calibrated_input_estimate';
const sha = (v: unknown): v is string => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
const id = (v: unknown): v is string => typeof v === 'string' && v.trim().length > 0;
const record = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);
const point = (v: unknown): v is MetricPoint =>
  Array.isArray(v) && v.length === 2 && v.every((n) => Number.isFinite(n) && Math.abs(n) <= 1e4);
const outline = (v: unknown): v is MetricPoint[] =>
  Array.isArray(v) && v.length >= 3 && v.length <= 32 && v.every(point);

export function liveImpactCohortBinding(latest: LiveImpactCohortEvidence | null | undefined) {
  const metric = latest?.live_metric;
  if (
    !latest ||
    !id(latest.session_id) ||
    !id(latest.shot_id) ||
    !id(latest.player_id) ||
    !id(latest.club_id) ||
    !id(latest.calibration_id) ||
    !metric ||
    !id(metric.club_model_id) ||
    !sha(metric.geometry_revision) ||
    latest.measurement_status !== estimate ||
    latest.physically_validated !== false ||
    metric.status !== estimate ||
    metric.physically_validated !== false ||
    metric.sensor_contact_time_known !== false ||
    metric.hypothesis_method !== method ||
    !outline(metric.outline_xy_mm)
  ) {
    return null;
  }
  const source =
    latest.recording_source === 'media_foundation_live'
      ? 'native_camera_diagnostic'
      : latest.recording_source === 'synthetic_camera_setup_fixture'
        ? latest.recording_source
        : null;
  if (!source) return null;
  return {
    filters: { session_id: latest.session_id, player_id: latest.player_id, club_id: latest.club_id },
    shot: latest.shot_id,
    identity: {
      calibration_id: latest.calibration_id,
      club_model_id: metric.club_model_id,
      geometryRevision: metric.geometry_revision,
      recording_source: source,
      hypothesis_method: method,
    },
    outline: metric.outline_xy_mm,
  };
}

function cross(a: MetricPoint, b: MetricPoint, p: MetricPoint) {
  return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
}

function validatePlots(
  group: Record<string, unknown>,
  expectedOutline: MetricPoint[],
  sessionId: string
): LiveImpactCohort {
  const polygon = group.outline_xy_mm;
  const count = group.count;
  const heat = group.heatmap;
  const positions = group.plotted_estimates;
  if (
    !sha(group.group_id) ||
    !outline(polygon) ||
    polygon.length !== expectedOutline.length ||
    ![expectedOutline, [...expectedOutline].reverse()].some((vertices) =>
      vertices.every(([x, y], i) => polygon[i][0] === x && polygon[i][1] === y)
    ) ||
    typeof count !== 'number' ||
    !Number.isSafeInteger(count) ||
    count < 1 ||
    !record(heat) ||
    !record(positions)
  )
    throw new Error('Invalid saved estimate plot.');
  const inside = (p: MetricPoint) => polygon.every((a, i) => cross(a, polygon[(i + 1) % polygon.length], p) > 1e-8);
  const low = [Math.min(...polygon.map(([x]) => x)), Math.min(...polygon.map(([, y]) => y))];
  const high = [Math.max(...polygon.map(([x]) => x)), Math.max(...polygon.map(([, y]) => y))];
  const origin = heat.origin_xy_mm;
  const cell = heat.cell_size_xy_mm;
  const bins = heat.counts_low_to_high_y;
  const limit = positions.limit;
  const points = positions.points_xy_mm_newest_saved_first;
  if (
    !inside([0, 0]) ||
    !polygon.every((a, i) =>
      polygon.every(
        (p, j) => i === j || (i + 1) % polygon.length === j || cross(a, polygon[(i + 1) % polygon.length], p) > 1e-8
      )
    ) ||
    !point(origin) ||
    !point(cell) ||
    !Array.isArray(bins) ||
    bins.length !== 6 ||
    !bins.every(
      (row) => Array.isArray(row) && row.length === 8 && row.every((bin) => Number.isSafeInteger(bin) && bin >= 0)
    ) ||
    [...Array(2).keys()].some(
      (i) => origin[i] !== low[i] || cell[i] <= 0 || Math.abs(cell[i] * (i === 0 ? 8 : 6) - (high[i] - low[i])) > 1e-8
    ) ||
    bins.flat().reduce((sum, bin) => sum + bin, 0) !== count ||
    typeof limit !== 'number' ||
    !Number.isSafeInteger(limit) ||
    limit < 1 ||
    limit > 256 ||
    positions.truncated !== count > limit ||
    !Array.isArray(points) ||
    points.length !== Math.min(count, limit) ||
    !points.every((p) => point(p) && inside(p))
  )
    throw new Error('Invalid saved estimate plot bounds or counts.');
  const review = positions.review_targets;
  const uuid = (value: unknown) => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
  let targets: LiveReviewTarget[] | undefined;
  if (review !== undefined) {
    if (
      !Array.isArray(review) ||
      review.length !== points.length ||
      !review.every(
        (row) =>
          record(row) &&
          row.session_id === sessionId &&
          uuid(row.shot_id) &&
          (row.replay_recording_id === null || uuid(row.replay_recording_id))
      ) ||
      new Set(review.map((row) => row.shot_id)).size !== review.length
    )
      throw new Error('Review targets do not match the saved estimates.');
    targets = review as LiveReviewTarget[];
  }
  return {
    group_id: group.group_id,
    count,
    outline_xy_mm: polygon,
    heatmap: { origin_xy_mm: origin, cell_size_xy_mm: cell, counts_low_to_high_y: bins },
    plotted_estimates: {
      points_xy_mm_newest_saved_first: points,
      ...(targets && { review_targets: targets }),
      limit,
      truncated: count > limit,
    },
  };
}

export function selectLiveImpactCohort(
  result: unknown,
  target: NonNullable<ReturnType<typeof liveImpactCohortBinding>>
): LiveImpactCohort | null {
  if (
    !record(result) ||
    result.schema !== 'openflight-metric-analytics-v1' ||
    result.scope !== 'all_matching_archive_rows' ||
    result.physical_statistics !== null ||
    result.physical_statistics_status !== 'no_physically_validated_admission_path' ||
    !Array.isArray(result.estimate_groups) ||
    result.estimate_groups.length > 24 ||
    result.estimate_groups.length !== result.estimate_group_count ||
    result.estimate_groups_truncated !== false
  )
    throw new Error('Incomplete or unsupported saved estimate analytics.');
  const groups = result.estimate_groups.filter(
    (group) =>
      record(group) &&
      group.player_id === target.filters.player_id &&
      group.club_id === target.filters.club_id &&
      Object.entries(target.identity).every(([key, value]) => group[key] === value)
  );
  if (groups.length === 0) return null;
  const [group] = groups as Record<string, unknown>[];
  if (
    groups.length !== 1 ||
    group.evidence_class !== estimate ||
    group.physically_validated !== false ||
    group.session_count !== 1 ||
    group.sessions_truncated !== false ||
    !Array.isArray(group.sessions) ||
    group.sessions.length !== 1 ||
    !record(group.sessions[0]) ||
    group.sessions[0].session_id !== target.filters.session_id ||
    group.sessions[0].count !== group.count
  )
    throw new Error('Saved estimates do not match one compatible live-session group.');
  return validatePlots(group, target.outline, target.filters.session_id);
}

type Result = { group: LiveImpactCohort | null; pending: boolean; error: string | null };
const empty: Result = { group: null, pending: false, error: null };

export function useLiveImpactCohort(
  mode: 'latest' | 'shots' | 'heatmap',
  latest: LiveImpactCohortEvidence | null | undefined
): Result {
  const target = mode !== 'latest' ? liveImpactCohortBinding(latest) : null;
  // Poll responses are fresh objects; the exact committed shot and compatibility identity drive requests.
  const key = target ? JSON.stringify(target) : null;
  const request = useMemo(() => (key ? { key } : null), [key]);
  const [settled, setSettled] = useState<{ request: NonNullable<typeof request>; result: Result }>();
  useEffect(() => {
    if (!request) return;
    const controller = new AbortController();
    const requested: NonNullable<ReturnType<typeof liveImpactCohortBinding>> = JSON.parse(request.key);
    void (async () => {
      try {
        const response = await setupRequest(
          'continuous-metric-analytics',
          { filters: requested.filters },
          controller.signal
        );
        const group = selectLiveImpactCohort(await response.json(), requested);
        if (!controller.signal.aborted) setSettled({ request, result: { ...empty, group } });
      } catch {
        if (!controller.signal.aborted)
          setSettled({ request, result: { ...empty, error: 'Compatible saved estimates could not be read.' } });
      }
    })();
    return () => controller.abort();
  }, [request]);
  if (!request) return empty;
  return settled?.request === request ? settled.result : { ...empty, pending: true };
}
