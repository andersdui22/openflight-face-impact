import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('reviews original address-window directions without promoting to a rim or measurement', async ({ page }, info) => {
  const id = 'a'.repeat(32);
  const mode = { width: 180, height: 120, pixel_format: 'GRAY8' };
  const hashes = ['d', 'e', 'f', 'c'].map((value) => value.repeat(64));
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
  await page.route('**/api/face-impact/camera-setup/continuous-analyze', (route) =>
    route.fulfill({
      json: {
        recording_id: id,
        frames: hashes.map((payload_sha256, index) => ({
          index,
          payload_sha256,
          delivery_sequence_delta: 1,
          state: 'ball_stable',
          marker_candidates: [],
        })),
        indexed: 4,
        unique_payloads: 4,
        repeated_payloads: 0,
        real_shot_tracking: {
          evidence_class: 'unverified_image_sequence',
          physically_validated: false,
          sensor_exposure_known: false,
          shots: [
            {
              shot_number: 1,
              departure_bracket_indexes: [2, 3],
              contact_frame_estimate: null,
              coordinate_status: 'unavailable',
            },
          ],
          frames: hashes.map((_, index) => ({
            index,
            duplicate: false,
            ball_source: 'configured',
            ball: { x: index < 3 ? 105 : 135, y: 57, radius: 19 },
          })),
        },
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
      frame_sha256: hashes.slice(0, 3),
      center_xy_px: [105, 57],
      radius_px: 19,
      stationary_confirmed: true,
    });
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-optical-edge-review-v1',
        recording_id: id,
        frame_indexes: [0, 1, 2],
        frame_sha256: hashes.slice(0, 3),
        status: 'diagnostic_only',
        frame_count: 3,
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
  const proposal = review.getByRole('button', { name: 'Use tracked address proposal (frames 0–2)' });
  await expect(proposal).toHaveCount(0);
  await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
  await proposal.click();
  await expect(review.getByLabel('First address frame')).toHaveValue('0');
  await expect(review.getByLabel('Consecutive frames')).toHaveValue('3');
  await expect(review.getByLabel('Center X (px)')).toHaveValue('105');
  await expect(review.getByLabel('Center Y (px)')).toHaveValue('57');
  await expect(review.getByLabel('Proposal radius (px)')).toHaveValue('19');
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
