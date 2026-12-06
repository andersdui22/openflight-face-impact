import { expect, test } from '@playwright/test';

test('automatically reviews distinct preview frames and applies suggestions only to preview', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  let calls = 0;
  let applied = false;
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        delivered_size: [640, 480],
        native_mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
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
            comparison_scope: 'a'.repeat(64),
            distinct_luma_sha256: (calls < 3 ? ['1', '2', '3', '4'] : ['5', '6', '7', '8']).map((id) => id.repeat(64)),
            sampled_frames: 6,
            unique_frames: 4,
            repeated_sampled_frames: 2,
            host_window_ms: 110,
            dark_frame_count: 0,
            near_ceiling_frame_count: 1,
            unique_round_contour_frames: 4,
            stationary_round_candidate_size: {
              observations: 4,
              median_radius_px: calls < 3 ? 7.6 : 13.1,
              min_radius_px: 7.4,
              max_radius_px: 7.7,
              live_rim_minimum_radius_px: 10,
              relative_to_minimum: 'below',
            },
            optical_rim_precheck:
              calls < 3
                ? { status: 'size_not_consistently_supported', tested: 0 }
                : { status: 'tested', tested: 4, supported: 3, failure_reasons: [] },
            marker_candidate_counts: [null, 4, 4, 5],
            near_ceiling_marker_candidate_counts: calls < 3 ? [null, 0, 2, 1] : [null, 0, 1, 0],
            marker_candidate_luma_ceiling: 250,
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
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Image quality & profiles', exact: true })
    .click();
  const preview = page.getByLabel('USB camera preview');
  await preview.getByText('Software preview controls').click();
  await expect(preview).toContainText('After changing driver settings, wait for new preview images');
  await expect(preview).toContainText('does not verify when the sensor exposed the image');
  expect(calls).toBe(0);
  await preview.getByText('Multi-frame image quality', { exact: true }).click();
  const review = preview.getByLabel('Image quality recommendations');
  await expect(review.getByRole('status')).toContainText('4 distinct luma images');
  await expect(review).toContainText('edge spread: Not enough evidence');
  await expect(review).toContainText('Near-ceiling candidates per distinct image: unavailable, 0, 2, 1.');
  await expect(review).toContainText('Candidate peak raw luma ≥ 250.');
  await expect(review).toContainText("This is a review threshold, not the camera driver's clipping limit.");
  await expect(review).toContainText('These are not confirmed markers.');
  await expect(review).toContainText('Radius 7.6 px across 4 distinct images');
  await expect(review).toContainText('If this is the ball, it appears too small for optical depth estimation.');
  await expect(review).toContainText('Not tested: the stationary candidate was not consistently large enough');
  expect(calls).toBe(1);
  expect(applied).toBe(false);
  if (process.env.OPENFLIGHT_CAMERA_MARKER_CEILING_SCREENSHOT) {
    await review.screenshot({ path: process.env.OPENFLIGHT_CAMERA_MARKER_CEILING_SCREENSHOT, type: 'jpeg' });
  }
  if (process.env.OPENFLIGHT_CAMERA_SMALL_SCREENSHOT) {
    await review.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SMALL_SCREENSHOT, type: 'jpeg' });
  }
  await review.getByRole('button', { name: 'Keep as comparison reference' }).click();
  const comparison = review.getByRole('region', { name: 'Compare preview samples' });
  await expect(comparison.getByRole('table')).toHaveCount(0);
  await comparison.getByLabel('The same stationary ball and scene stayed in view').check();
  await expect(comparison).toContainText('These reviews share raw luminance images');
  await review.getByRole('button', { name: 'Review current image quality' }).click();
  await expect(comparison).toContainText('These reviews share raw luminance images');
  await review.getByRole('button', { name: 'Review current image quality' }).click();
  await expect(comparison.getByRole('row', { name: 'Supported optical rims Not tested 3 / 4' })).toBeVisible();
  const ceiling = comparison.getByRole('row', { name: /Near-ceiling marker candidates/ });
  await expect(ceiling.getByRole('cell')).toHaveText([
    '3 / 13 candidates across 3 images (raw luma ≥ 250)',
    '1 / 13 candidates across 3 images (raw luma ≥ 250)',
  ]);
  await expect(comparison).toContainText('not a measurement of ball identity, exposure, or contact precision');
  if (process.env.OPENFLIGHT_CAMERA_COMPARISON_SCREENSHOT) {
    await comparison.screenshot({ path: process.env.OPENFLIGHT_CAMERA_COMPARISON_SCREENSHOT, type: 'jpeg' });
  }
  await review.getByRole('button', { name: 'Try marker level 180 in preview only' }).click();
  await expect(preview.getByLabel('Frame view')).toHaveValue('marker');
  await expect.poll(() => applied).toBe(true);
  await expect(review.getByRole('button', { name: 'Try marker level 180 in preview only' })).toBeDisabled();

  await page.route('**/api/camera/preview.jpg?*', (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get('quality') !== 'sequence') return route.fallback();
    return route.fulfill({
      json: {
        luma: { median: 70, near_black_fraction: 0.1, near_ceiling_fraction: 0 },
        host_delivery_fps: 196,
        advertised_mode_fps: 210,
        payload_window: null,
        sequence: {
          sampled_frames: 6,
          unique_frames: 4,
          repeated_sampled_frames: 2,
          host_window_ms: null,
          near_ceiling_marker_candidate_counts: [null, null, null, null],
          marker_candidate_luma_ceiling: 250,
          optical_rim_precheck: {
            status: 'tested',
            tested: 4,
            supported: 0,
            failure_reasons: [{ frames: 4, message: 'The ball is too close to the image boundary' }],
          },
        },
        sequence_suggestions: [],
        preview_suggestions: {},
        limitations: 'No inference about sensor exposure.',
      },
    });
  });
  await review.getByRole('button', { name: 'Review current image quality' }).click();
  await expect(review).toContainText('0 of 4 distinct candidate frames supported a rim');
  await expect(review).toContainText('does not confirm ball identity, a moving rim, or contact');
  await expect(review).toContainText('4 frames: The ball is too close to the image boundary');
  await expect(review).not.toContainText('Near-ceiling candidates per distinct image');
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    const note = preview.getByText('After changing driver settings, wait for new preview images', { exact: false });
    await note.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await page.route('**/api/camera/preview.jpg?*', (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get('quality') !== 'sequence') return route.fallback();
    return route.fulfill({
      json: {
        source: 'recent_raw_preview_frames',
        luma: {
          median: 1,
          near_black_fraction: 1,
          near_ceiling_fraction: 0,
          floor_code_fraction: 1,
          mostly_floor_codes: true,
          uniform_code: 1,
        },
        host_delivery_fps: 210,
        advertised_mode_fps: 210,
        payload_window: { frames: 16, unique: 1, repeated: 15 },
        sequence: {
          status: 'insufficient_distinct_frames',
          sampled_frames: 6,
          unique_frames: 1,
          repeated_sampled_frames: 5,
          repeated_luma_kind: 'uniform',
          host_window_ms: 20,
        },
        sequence_suggestions: [],
        preview_suggestions: {},
        limitations: 'No inference about sensor exposure.',
      },
    });
  });
  await review.getByRole('button', { name: 'Review current image quality' }).click();
  await expect(review).toContainText('Latest raw image is uniform at luminance code 1');
  await expect(review).toContainText('This does not establish a frozen camera.');
  await expect(review).toContainText('15 repeated payloads');
  await expect(review).not.toContainText('If this is the ball');
  await expect(review).not.toContainText('Optical ball rim precheck');
  await expect(review).not.toContainText('Near-ceiling candidates per distinct image');
  await expect(review.getByRole('button', { name: 'Try marker level 180 in preview only' })).toHaveCount(0);
});
