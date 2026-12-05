import { expect, test } from '@playwright/test';

test('reviews original saved luma independently of native payload and host cadence', async ({ page }) => {
  const saved = 'a'.repeat(32);
  const second = 'b'.repeat(32);
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const reply = (name: string, value: unknown) =>
    page.route(`**/api/face-impact/camera-setup/${name}`, (route) => route.fulfill({ json: value }));
  await reply('continuous-status', { recording: null });
  await reply('continuous-live-status', { live: null });
  await reply('continuous-list', { recordings: [saved, second] });
  await reply('continuous-analyze', {
    indexed: 5,
    unique_payloads: 5,
    repeated_payloads: 0,
    frames: [],
    real_shot_tracking: {
      evidence_class: 'unverified_image_sequence',
      physically_validated: false,
      sensor_exposure_known: false,
      shots: [],
      luma_frame_counts: { reviewed: 5, unique: 3, repeated: 2, distinct_payloads_with_repeated_luma: 2 },
    },
  });
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id: route.request().postDataJSON().id,
        state: 'complete',
        mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
        frames: Array.from({ length: 60 }, (_, index) => ({
          index,
          host_timestamp_ns: index * 4800000,
          driver_sample: null,
        })),
      },
    })
  );
  let requests = 0;
  let wrongRecording = false;
  await page.route('**/api/face-impact/camera-setup/continuous-luma-window', (route) => {
    const { id, first, last } = route.request().postDataJSON();
    expect(id).toBe(saved);
    expect([first, last]).toEqual(requests++ === 0 ? [0, 8] : [0, 20]);
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-luma-window-v1',
        recording_id: wrongRecording ? second : saved,
        first,
        last,
        frames: last + 1,
        unique_payloads: 7,
        unique_luma_rasters: 2,
        longest_identical_luma_run: [2, 8],
        luma_code_0_or_1_fraction: 0.9875,
        luma_source: 'original_unscaled_luma',
        host_delivery: { rate_per_second: 208.3, median_interval_ms: 4.8, max_interval_ms: 11, zero_intervals: 3 },
        native_timing: {
          sample_clock: null,
          callback_clock: {
            intervals: 8,
            median_interval_ms: 0.46,
            max_interval_ms: 16,
            shared_timestamps: 0,
            nonzero_under_1_ms: 6,
            at_least_10_ms: 2,
          },
        },
        skipped_delivery_numbers: 0,
        sensor_timing_verified: false,
      },
    });
  });
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Replay & recordings' })
    .click();
  const open = async (id: string) => {
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
    await page.getByLabel('Saved recording').selectOption(id);
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  };
  await open(saved);
  const review = page.getByLabel('Original image and delivery review', { exact: true });
  await review.locator('summary').click();
  expect(requests).toBe(0);
  await review.getByRole('button', { name: 'Review frames 0–8' }).click();
  const result = review.getByRole('region', { name: 'Saved image signal results' });
  await expect(result).toContainText('7 of 9');
  await expect(result).toContainText('2 of 9');
  await expect(result).toContainText('Frames 2–8');
  await expect(result).toContainText('98.75%');
  await expect(result).toContainText('208.3 arrivals/s');
  await expect(result).toContainText('Media Foundation sample timestampsUnavailable for these frames');
  await expect(result).toContainText('Native callback arrival timestamps8 intervals · median 0.46 ms');
  await expect(result).toContainText('6 nonzero under 1 ms · 2 at least 10 ms');
  await expect(result).toContainText('None verify exposure timing');
  if (process.env.OPENFLIGHT_RECORDED_LUMA_SCREENSHOT)
    await review.screenshot({ path: process.env.OPENFLIGHT_RECORDED_LUMA_SCREENSHOT, type: 'jpeg' });
  await review.getByLabel('Maximum frames to inspect').selectOption('41');
  await expect(result).toHaveCount(0);
  wrongRecording = true;
  await review.getByRole('button', { name: 'Review frames 0–20' }).click();
  await expect(review.getByRole('alert')).toContainText('did not match the saved frames');
  await open(second);
  await expect(review.getByRole('alert')).toHaveCount(0);
  await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
  await expect(page.getByText('5 indexed · 5 unique · 0 repeated payloads')).toBeVisible();
  const tracking = page.getByRole('region', { name: 'Image-plane shot tracking' });
  await expect(tracking).toContainText('3 distinct luminance images of 5 reviewed');
  await expect(tracking).toContainText('2 identical images did not provide new evidence');
  await expect(tracking).toContainText('2 had different payload bytes despite repeated luminance');
  if (process.env.OPENFLIGHT_REPLAY_LUMA_DEDUP_SCREENSHOT)
    await tracking.screenshot({ path: process.env.OPENFLIGHT_REPLAY_LUMA_DEDUP_SCREENSHOT, type: 'jpeg' });
});
