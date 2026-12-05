import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import type { ArchiveAnalytics } from '../../src/components/RealShotHistoryAnalytics';
import { gotoApp, KIOSK_VIEWPORTS } from './helpers';
import { impactDensityScale } from '../../src/utils/realShotMetricHistory';

test.use({ hasTouch: true });
const summary: ArchiveAnalytics = {
  schema: 'openflight-metric-analytics-v1',
  scope: 'all_matching_archive_rows',
  counts: { records: 207, eligible_estimates: 203, withheld: 1, ineligible: 2, repeat_evidence: 1 },
  physical_statistics: null,
  physical_statistics_status: 'no_physically_validated_admission_path',
  estimate_group_count: 1,
  estimate_groups_truncated: false,
  estimate_groups: [
    {
      group_id: 'synthetic-group',
      player_name: 'Synthetic golfer',
      club_name: 'Fixture seven iron',
      calibration_id: 'fixture-camera',
      club_model_id: 'fixture-face',
      geometryRevision: '1'.repeat(64),
      recording_source: 'synthetic_fixture',
      hypothesis_method: 'pose_ball_bracket',
      evidence_class: 'calibrated_input_estimate',
      physically_validated: false,
      count: 203,
      mean_xy_mm: [3, -1.5],
      population_covariance_mm2: [
        [4, 0.3],
        [0.3, 2.25],
      ],
      rms_spread_mm: 2.5,
      mean_radial_distance_mm: 4.0,
      counts_within_face_origin_mm: { 5: 120, 10: 180, 15: 195 },
      axis_population_std_mm: [2, 1.5],
      spread_ellipse: { semi_axes_mm: [2.012, 1.483], major_angle_deg: 9.46 },
      session_count: 2,
      sessions_truncated: false,
      sessions: [
        {
          session_id: 'fixture-a',
          count: 1,
          mean_xy_mm: [3, 1],
          population_covariance_mm2: null,
          rms_spread_mm: null,
          counts_low_to_high_y: Array.from({ length: 6 }, (_, row) =>
            Array.from({ length: 8 }, (_, col) => Number(row === 3 && col === 4))
          ),
        },
        {
          session_id: 'fixture-b',
          count: 202,
          counts_low_to_high_y: [
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 2, 4, 8, 2, 0, 0],
            [0, 0, 7, 32, 60, 18, 3, 0],
            [0, 0, 2, 16, 33, 12, 1, 0],
            [0, 0, 0, 0, 2, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
          ],
          mean_xy_mm: [3, -1.5],
          population_covariance_mm2: [
            [4, 0.3],
            [0.3, 2.25],
          ],
          rms_spread_mm: 2.5,
        },
      ],
      outline_xy_mm: [
        [-24, -12],
        [24, -12],
        [24, 12],
        [-24, 12],
      ],
      plotted_estimates: {
        points_xy_mm_newest_saved_first: [
          [3.125, -1.725],
          [2.5, 0.12],
        ],
        limit: 2,
        truncated: true,
      },
      heatmap: {
        origin_xy_mm: [-24, -12],
        cell_size_xy_mm: [6, 4],
        counts_low_to_high_y: [
          [0, 0, 0, 0, 0, 0, 0, 0],
          [0, 0, 2, 4, 8, 2, 0, 0],
          [0, 0, 7, 32, 60, 18, 3, 0],
          [0, 0, 2, 16, 34, 12, 1, 0],
          [0, 0, 0, 0, 2, 0, 0, 0],
          [0, 0, 0, 0, 0, 0, 0, 0],
        ],
      },
    },
  ],
};

for (const viewport of KIOSK_VIEWPORTS) {
  test(`metric archive uses applied filters, not the current page (${viewport.width}×${viewport.height})`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await page.route('**/continuous-metric-history', (route) =>
      route.fulfill({
        json: {
          shots: [],
          has_older: false,
          options: {
            player_id: ['fixture-player'],
            club_id: ['fixture-iron'],
            session_id: [],
          },
        },
      })
    );
    await page.route('**/continuous-metric-analytics', (route) => route.fulfill({ json: summary }));
    await gotoApp(page);
    if (await page.getByRole('dialog', { name: 'Select club' }).isVisible()) {
      await page.getByRole('button', { name: 'Close Select club' }).tap();
    }
    await page.getByRole('button', { name: 'OPEN FACE IMPACT DASHBOARD' }).tap();
    await page.getByText('Continuous Recording and Frame Replay', { exact: true }).tap();
    await page.getByText('Review calibrated contact evidence and metric history', { exact: true }).tap();
    await page.getByRole('combobox', { name: /Review player/ }).selectOption('fixture-player');
    const filtersApplied = page.waitForResponse((response) => response.url().endsWith('/continuous-metric-history'));
    await page.getByRole('button', { name: 'Apply review filters' }).tap();
    await filtersApplied;
    await expect(page.getByText('No saved metric estimates on this page.')).toBeVisible();
    await page.getByText('Impact heatmap and session comparison · full archive', { exact: true }).tap();
    const requested = page.waitForRequest((request) => request.url().endsWith('/continuous-metric-analytics'));
    await page.getByRole('button', { name: 'Load full archive analytics' }).tap();
    expect((await requested).postDataJSON()).toEqual({
      filters: {
        player_id: 'fixture-player',
        club_id: '',
        session_id: '',
        date_from: '',
        date_to: '',
      },
    });
    await expect(page.getByText(/207 matching archive records across all pages/)).toBeVisible();
    await expect(page.getByText(/Physical statistics unavailable/)).toBeVisible();
    if (viewport.width === 1024) {
      const exports = page.getByRole('group', { name: 'Export conditional statistics' });
      await expect(exports).toContainText('not recording images or individual shot positions');
      const jsonDownload = page.waitForEvent('download');
      await exports.getByRole('button', { name: 'Download statistics JSON' }).tap();
      const json = await jsonDownload;
      expect(json.suggestedFilename()).toBe('openflight-conditional-archive-statistics-v1.json');
      const parsed = JSON.parse(await readFile((await json.path())!, 'utf8'));
      expect(parsed).toMatchObject({
        schema: 'openflight-archive-statistics-export-v1',
        calculation_scope: 'all_matching_archive_rows',
        filters: { player_id: 'fixture-player', club_id: null },
        physical_statistics: null,
        counts: { eligible_estimates: 203 },
      });
      expect(parsed.estimate_groups[0].heatmap).toEqual(summary.estimate_groups[0].heatmap);
      expect(parsed.estimate_groups[0]).not.toHaveProperty('plotted_estimates');
      const csvDownload = page.waitForEvent('download');
      await exports.getByRole('button', { name: 'Download statistics CSV' }).tap();
      const csv = await csvDownload;
      expect(csv.suggestedFilename()).toBe('openflight-conditional-archive-statistics-v1.csv');
      const csvText = await readFile((await csv.path())!, 'utf8');
      expect(csvText).toContain('"group","synthetic-group",');
      expect(csvText).toContain('"session","synthetic-group","fixture-b"');
      expect(csvText).toContain('"calibrated_input_estimate",false,203');
      if (process.env.OPENFLIGHT_ARCHIVE_EXPORT_SCREENSHOT)
        await exports.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_EXPORT_SCREENSHOT, type: 'jpeg' });
    }
    const heatmap = page.getByRole('img', { name: 'Full archive heatmap for selected estimate group' });
    await expect(heatmap).toBeVisible();
    await expect(heatmap.locator('ellipse')).toHaveCount(1);
    const scale = page.getByRole('list', { name: 'Heatmap concentration scale' });
    await expect(scale.getByRole('listitem')).toHaveCount(4);
    await expect(scale.getByText('Red: over 30%')).toBeVisible();
    await expect(page.getByText('120 / 203 (59.1%)')).toBeVisible();
    await page.getByRole('button', { name: 'Saved positions' }).tap();
    const plot = page.getByRole('img', { name: 'Exact archived conditional impact positions' });
    await expect(plot).toBeVisible();
    await expect(plot.locator('circle')).toHaveCount(3);
    await expect(plot.locator('title').filter({ hasText: 'Newest saved estimate' })).toHaveText(
      'Newest saved estimate · X 3.125, Y -1.725 mm'
    );
    await expect(page.getByText(/Showing 2 newest saved positions of 203/)).toBeVisible();
    if (process.env.OPENFLIGHT_ARCHIVE_POSITIONS_SCREENSHOT && viewport.width === 1024) {
      await plot.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_POSITIONS_SCREENSHOT, type: 'jpeg' });
    }
    await expect(heatmap).toHaveCount(0);
    await page.getByRole('button', { name: 'Heatmap', exact: true }).tap();
    await expect(heatmap).toBeVisible();

    if (process.env.OPENFLIGHT_ARCHIVE_SCREENSHOT && viewport.width === 1024) {
      await heatmap.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_SCREENSHOT, type: 'jpeg' });
    }
    await page.getByRole('combobox', { name: /Compare archived session A/ }).selectOption('fixture-a');
    await expect(page.getByText(/too few estimates for spread/)).toBeVisible();
    const compare = page.getByRole('region', { name: 'Comparable session heatmaps' });
    await expect(compare).toHaveCount(0);
    const selectB = page.getByRole('combobox', { name: /Compare archived session B/ });
    await expect(selectB.locator('option[value="fixture-a"]')).toHaveJSProperty('disabled', true);
    await selectB.selectOption('fixture-b');
    const plotA = compare.getByRole('img', { name: 'Heatmap for comparison session A' });
    const plotB = compare.getByRole('img', { name: 'Heatmap for comparison session B' });
    await expect(plotA).toBeVisible();
    await expect(plotB).toBeVisible();
    await expect(plotA.locator('rect')).toHaveCount(1);
    await expect(plotA.locator('rect')).toHaveAttribute('fill', impactDensityScale[3].color);
    await expect(plotA.locator('rect title')).toContainText('100.0% of session');
    const corresponding = plotB.locator('rect').filter({ hasText: '33 estimate(s)' });
    await expect(corresponding.locator('title')).toContainText('16.3% of session');
    for (const attr of ['x', 'y', 'width', 'height']) {
      expect(await corresponding.getAttribute(attr)).toBe(await plotA.locator('rect').getAttribute(attr));
    }
    await expect(compare.getByText('Same face outline, bin size and colour scale.', { exact: false })).toBeVisible();
    if (process.env.OPENFLIGHT_ARCHIVE_SESSION_SCREENSHOT && viewport.width === 1024) {
      await compare.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_SESSION_SCREENSHOT, type: 'jpeg' });
    }
    await page.getByRole('combobox', { name: /Review club/ }).selectOption('fixture-iron');
    await page.getByRole('button', { name: 'Apply review filters' }).tap();
    await expect(page.getByText(/207 matching archive records across all pages/)).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Download statistics JSON' })).toHaveCount(0);
  });
}

test('desktop statistics distinguishes matching archive records from eligible estimates', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/continuous-metric-history', (route) =>
    route.fulfill({ json: { shots: [], has_older: false, options: { player_id: [], club_id: [], session_id: [] } } })
  );
  await page.route('**/continuous-metric-analytics', (route) => route.fulfill({ json: summary }));
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Statistics', exact: true })
    .click();
  await page.getByText('Impact heatmap and session comparison · full archive', { exact: true }).click();
  await page.getByRole('button', { name: 'Load full archive analytics' }).click();
  const counts = page.getByText(/207 matching archive records across all pages/);
  await expect(counts).toContainText('203 eligible estimate(s), 1 withheld, 2 ineligible, 1 repeat evidence.');
  await expect(page.getByText(/Physical statistics unavailable/)).toBeVisible();
  if (process.env.OPENFLIGHT_ARCHIVE_COUNTS_SCREENSHOT) {
    await counts.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_COUNTS_SCREENSHOT, type: 'jpeg' });
  }
});
