import { expect, test } from '@playwright/test';

test('distinguishes live processing skips from repeated luminance and upstream readout gaps', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const result = {
    state: 'locked',
    confirmed_count: 0,
    dropped_frames: 3,
    latest_shot: null,
    error: null,
    input_diagnostics: {
      offered_frames: 41,
      observed_frames: 38,
      queue_skipped_frames: 3,
      repeated_luma_frames: 10,
      comparable_sequence_pairs: 0,
      unseen_delivery_numbers: 0,
      driver_discontinuities: 0,
      nonforward_sequences: 0,
      interrupted_windows: 2,
      overlapping_departures: 1,
    },
  };
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: result } })
  );
  await page.goto('/');
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  await expect(live.getByRole('status')).toContainText('3 skipped by processing (live queue)');
  await expect(live.getByRole('status')).toContainText('2 interrupted capture windows');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="diagnostics"]').click();
  await page.getByText('Automatic shot input diagnostics', { exact: true }).click();
  const counters = page.getByLabel('Automatic shot input counters');
  await expect(counters.locator('dd')).toHaveText(['41 / 38', '3', '10', 'Not available', '0 / 0', '2 / 1']);
  result.input_diagnostics.comparable_sequence_pairs = 32;
  result.input_diagnostics.unseen_delivery_numbers = 5;
  result.input_diagnostics.driver_discontinuities = 1;
  await expect(counters.locator('dd')).toHaveText(['41 / 38', '3', '10', '5', '1 / 0', '2 / 1']);
  await expect(page.getByText(/Readout sequence numbers are not sensor exposure numbers/)).toBeVisible();
  if (process.env.OPENFLIGHT_DIAGNOSTICS_SCREENSHOT) {
    await counters.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_DIAGNOSTICS_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
});

test('reports apparent ball size instability and clears it when a fresh ball is ready', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const result = {
    state: 'seeking',
    registration_stage: 'ball_size_unstable',
    confirmed_count: 0,
    dropped_frames: 0,
    latest_shot: null,
    error: null,
  };
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: result } })
  );
  await page.goto('/');
  const readiness = page.getByLabel('Live registration and calibration status');
  await expect(readiness).toHaveText('Ball image size is changing · check lighting and reflections');
  if (process.env.OPENFLIGHT_BALL_STABILITY_SCREENSHOT)
    await readiness.screenshot({ path: process.env.OPENFLIGHT_BALL_STABILITY_SCREENSHOT, type: 'jpeg' });
  result.state = 'locked';
  result.registration_stage = 'ready_for_shot';
  await expect(readiness).toHaveText('Ball stable · ready for a shot');
});

test('does not present a locked ball as ready while the camera repeats the same image', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const result = {
    state: 'locked',
    registration_stage: 'ready_for_shot',
    identical_luma_run: 16,
    confirmed_count: 0,
    dropped_frames: 0,
    latest_shot: null,
    error: null,
  };
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: result } })
  );
  await page.goto('/');
  const readiness = page.getByLabel('Live registration and calibration status');
  const warning = page.getByLabel('Live image quality');
  await expect(readiness).toHaveText('Repeated camera image · waiting for new evidence');
  await expect(warning).toContainText('do not provide new ball or club observations');
  if (process.env.OPENFLIGHT_REPEATED_IMAGE_SCREENSHOT)
    await readiness.screenshot({ path: process.env.OPENFLIGHT_REPEATED_IMAGE_SCREENSHOT, type: 'jpeg' });
  result.identical_luma_run = 1;
  await expect(readiness).toHaveText('Ball stable · ready for a shot');
  await expect(warning).toHaveCount(0);
});

test('shows unavailable driver delivery evidence without reporting no camera or stale readiness', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const result = {
    state: 'seeking',
    registration_stage: 'waiting_for_camera_delivery_evidence',
    confirmed_count: 0,
    dropped_frames: 0,
    latest_shot: null,
    error: null,
  };
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: result } })
  );
  await page.goto('/');
  const readiness = page.getByLabel('Live registration and calibration status');
  await expect(readiness).toHaveText('Waiting for continuous camera delivery before arming');
  if (process.env.OPENFLIGHT_DELIVERY_WAIT_SCREENSHOT)
    await readiness.screenshot({ path: process.env.OPENFLIGHT_DELIVERY_WAIT_SCREENSHOT, type: 'jpeg' });
  result.state = 'locked';
  result.registration_stage = 'ready_for_shot';
  await expect(readiness).toHaveText('Ball stable · ready for a shot');
});
