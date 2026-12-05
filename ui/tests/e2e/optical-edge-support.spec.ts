import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('reviews original address-window directions without promoting to a rim or measurement', async ({ page }, info) => {
  const id = 'a'.repeat(32);
  const mode = { width: 180, height: 120, pixel_format: 'GRAY8' };
  const hashes = ['d'.repeat(64), 'e'.repeat(64)];
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id,
        mode,
        state: 'complete',
        frames: hashes.map((sha256, index) => ({ index, sha256, driver_sample: null })),
      },
    })
  );
  let diagnosticRequests = 0;
  let metricRequests = 0;
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.endsWith('/continuous-impact-review')) metricRequests++;
  });
  await page.route('**/api/face-impact/camera-setup/continuous-optical-edge-review', (route) => {
    diagnosticRequests++;
    expect(route.request().postDataJSON()).toEqual({
      id,
      mode,
      first_index: 0,
      frame_sha256: hashes,
      center_xy_px: [105, 57],
      radius_px: 19,
      stationary_confirmed: true,
    });
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-optical-edge-review-v1',
        recording_id: id,
        frame_indexes: [0, 1],
        frame_sha256: hashes,
        status: 'diagnostic_only',
        frame_count: 2,
        radius_band_px: [16.7, 21.3],
        angular_span_deg: 165,
        max_unknown_gap_deg: 105,
        core_clipped_fraction: 0.07,
        edge_clipped_fraction: 0.02,
        physically_validated: false,
        sensor_contact_time_known: false,
        sectors: Array.from({ length: 24 }, (_, i) => ({
          angle_deg: i * 15,
          observed_frames: 2,
          median_radius_px: 19,
          signed_drop_y: i < 12 ? 44 : 2,
          state: i < 12 ? 'supported' : i < 17 ? 'competing' : 'unknown_dark_gap',
        })),
      },
    });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  await page.getByText('Continuous Recording and Frame Replay', { exact: true }).click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await page.getByText('Review edge visibility at address', { exact: true }).click();
  const review = page.getByLabel('Stationary optical edge diagnostics');
  await review.getByLabel('First address frame').fill('0');
  await review.getByLabel('Consecutive frames').fill('2');
  await review.getByLabel('Center X (px)').fill('105');
  await review.getByLabel('Center Y (px)').fill('57');
  await review.getByLabel('Proposal radius (px)').fill('19');
  const submit = review.getByRole('button', { name: 'Review optical edge support' });
  await submit.click();
  expect(diagnosticRequests).toBe(0);
  await review.getByLabel('The ball is stationary across these frames').check();
  await submit.click();
  await expect(review.getByRole('status')).toContainText('Diagnostic only; no verified rim or depth');
  await expect(review).toContainText('12 of 24 sectors supported');
  await expect(review).toContainText('105°');
  await expect(
    review.getByRole('img', { name: 'Optical edge support by image direction' }).locator('circle')
  ).toHaveCount(25);
  await review.screenshot({ path: info.outputPath('edge-support.jpg'), type: 'jpeg', quality: 76 });
  await review.getByLabel('Proposal radius (px)').fill('20');
  await expect(review.getByRole('status')).toHaveCount(0);
  expect(diagnosticRequests).toBe(1);
  expect(metricRequests).toBe(0);
});
