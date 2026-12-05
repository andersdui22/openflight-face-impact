import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('automatically reviews distinct preview frames and applies suggestions only to preview', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  let calls = 0;
  let applied = false;
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        delivered_size: [640, 480],
        identity: {
          opened: 'synthetic-camera',
          selected: 'synthetic-camera',
          backend: 'media_foundation',
          status: 'handle_match',
        },
      },
    })
  );
  await page.route('**/api/camera/preview.jpg?*', (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get('quality') === 'sequence') {
      calls++;
      return route.fulfill({
        json: {
          source: 'recent_raw_preview_frames',
          luma: { median: 70, near_black_fraction: 0.1, near_ceiling_fraction: 0.05 },
          host_delivery_fps: 196,
          advertised_mode_fps: 210,
          payload_window: null,
          sequence: {
            status: 'diagnostic',
            sampled_frames: 6,
            unique_frames: 4,
            repeated_sampled_frames: 2,
            host_window_ms: 110,
            dark_frame_count: 0,
            near_ceiling_frame_count: 1,
            unique_round_contour_frames: 4,
            marker_candidate_counts: [null, 4, 4, 5],
            marker_local_contrast_median: 64,
            face_outline_candidate_frames: 3,
            temporal_noise_proxy: { median_pair_p90_abs_delta_luma: 2, eligible_pairs: 2 },
            edge_spread_proxy: null,
          },
          sequence_suggestions: ['Compare more continuous light without extending exposure.'],
          preview_suggestions: { marker_level: 180 },
          limitations: 'Edge spread is not a physical exposure measurement.',
        },
      });
    }
    if (params.get('view') === 'marker' && params.get('marker_level') === '180') applied = true;
    return route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/><circle cx="330" cy="275" r="13" fill="#eee"/></svg>',
    });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const preview = page.getByLabel('USB camera preview');
  await preview.getByText('Software preview controls').click();
  expect(calls).toBe(0);
  await preview.getByText('Multi-frame image quality', { exact: true }).click();
  const review = preview.getByLabel('Image quality recommendations');
  await expect(review.getByRole('status')).toContainText('4 distinct luma images');
  await expect(review).toContainText('edge spread: Not enough evidence');
  expect(calls).toBe(1);
  expect(applied).toBe(false);
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await review.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await review.getByRole('button', { name: 'Try marker level 180 in preview only' }).click();
  await expect(preview.getByLabel('Frame view')).toHaveValue('marker');
  await expect.poll(() => applied).toBe(true);
  await expect(review.getByRole('button', { name: 'Try marker level 180 in preview only' })).toBeDisabled();
});
