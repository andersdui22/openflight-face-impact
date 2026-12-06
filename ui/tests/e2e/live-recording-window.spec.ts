import { expect, test } from '@playwright/test';

test('advanced recording window applies at the next start and can be reset', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const starts: unknown[] = [];
  let running = false;
  let window = { pre_frames: 20, post_frames: 20 };
  const state = () => ({
    state: running ? 'seeking' : 'stopped',
    capture_window: window,
    confirmed_count: 0,
    dropped_frames: 0,
    error: null,
    latest_shot: null,
  });
  await page.route('**/api/face-impact/camera-setup/continuous-live-*', async (route) => {
    if (route.request().url().endsWith('-start')) {
      const requested = route.request().postDataJSON().capture_window;
      starts.push(requested ?? null);
      window = requested ?? { pre_frames: 20, post_frames: 20 };
      running = true;
    } else if (route.request().url().endsWith('-stop')) {
      running = false;
    }
    await route.fulfill({ json: { live: state() } });
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="recording"]').click();
  await page.getByText('Advanced automatic recording window', { exact: true }).click();
  await page.getByLabel('Frames before confirmation').fill('12');
  await page.getByLabel('Frames after confirmation').fill('8');
  await page.getByRole('button', { name: 'Use this window' }).click();
  await expect(page.getByText('Next start: 12 before and 8 after confirmation.')).toBeVisible();

  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 12 before and 8 after confirmation.');
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="recording"]').click();
  await page.getByRole('button', { name: 'Use default window' }).click();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 12 before and 8 after confirmation.');
  await page.getByRole('button', { name: 'Stop automatic shots' }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 20 before and 20 after confirmation.');
  expect(starts).toEqual([{ pre_frames: 12, post_frames: 8 }, null]);
});

test('desktop diagnostic starts at 20 plus the trigger, and saved training window survives restart', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await page.goto('/');
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="diagnostics"]').click();
  await expect(page.getByLabel('Frames before trigger')).toHaveValue('20');
  await expect(page.getByLabel('Frames after trigger')).toHaveValue('20');
  if (process.env.OPENFLIGHT_DIAGNOSTIC_WINDOW_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByLabel('Frames before trigger').evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_DIAGNOSTIC_WINDOW_SCREENSHOT, type: 'jpeg', quality: 72 });
  }

  await page.locator('[data-impact-page="recording"]').click();
  await page.getByText('Advanced automatic recording window', { exact: true }).click();
  await expect(page.getByLabel('Frames before confirmation')).toHaveValue('20');
  await expect(page.getByLabel('Frames after confirmation')).toHaveValue('20');
  await page.getByLabel('Frames before confirmation').fill('16');
  await page.getByLabel('Frames after confirmation').fill('24');
  await page.getByRole('button', { name: 'Use this window' }).click();
  await page.reload();
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="recording"]').click();
  await page.getByText('Advanced automatic recording window', { exact: true }).click();
  await expect(page.getByText('Next start: 16 before and 24 after confirmation.')).toBeVisible();
  await expect(page.getByLabel('Frames before confirmation')).toHaveValue('16');
  await page.getByRole('button', { name: 'Use default window' }).click();
  await expect(page.getByLabel('Frames before confirmation')).toHaveValue('20');
  await expect(page.getByLabel('Frames after confirmation')).toHaveValue('20');
});

test('Diagnostics remembers its independent trigger window after restarting', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const openDiagnostics = async () => {
    await page
      .getByRole('navigation', { name: 'Face Impact navigation' })
      .getByRole('button', { name: 'Settings', exact: true })
      .click();
    await page.locator('[data-impact-page="diagnostics"]').click();
  };
  await page.goto('/');
  await openDiagnostics();
  await expect(page.getByLabel('Frames before trigger')).toHaveValue('20');
  await page.getByLabel('Frames before trigger').fill('12');
  await page.getByLabel('Frames after trigger').fill('31');
  await page.getByLabel('Capture purpose').selectOption('golf_diagnostic');
  await page.reload();
  await openDiagnostics();
  await expect(page.getByLabel('Frames before trigger')).toHaveValue('12');
  await expect(page.getByLabel('Frames after trigger')).toHaveValue('31');
  await expect(page.getByLabel('Capture purpose')).toHaveValue('golf_diagnostic');
  await page.getByLabel('Recording window units').selectOption('ms');
  await page.getByLabel('Milliseconds before trigger').fill('120');
  await page.getByLabel('Milliseconds after trigger').fill('90');
  await page.reload();
  await openDiagnostics();
  await expect(page.getByLabel('Milliseconds before trigger')).toHaveValue('120');
  await expect(page.getByLabel('Milliseconds after trigger')).toHaveValue('90');
  await page.getByRole('button', { name: 'Reset diagnostic window' }).click();
  await expect(page.getByLabel('Frames before trigger')).toHaveValue('20');
  await expect(page.getByLabel('Frames after trigger')).toHaveValue('20');
  await page.reload();
  await openDiagnostics();
  await expect(page.getByLabel('Frames before trigger')).toHaveValue('20');
  await expect(page.getByLabel('Frames after trigger')).toHaveValue('20');
});

test('candidate originals are an explicit next-run opt-in only', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const starts: unknown[] = [];
  let running = false;
  let diagnostic = false;
  await page.route('**/api/face-impact/camera-setup/continuous-live-*', async (route) => {
    if (route.request().url().endsWith('-start')) {
      const requested = route.request().postDataJSON().diagnostic_limit_mib;
      starts.push(requested ?? null);
      diagnostic = requested !== undefined;
      running = true;
    } else if (route.request().url().endsWith('-stop')) {
      running = false;
    }
    await route.fulfill({
      json: {
        live: {
          state: running ? 'seeking' : 'stopped',
          retain_candidate_diagnostics: diagnostic,
          candidate_diagnostic_count: diagnostic ? 2 : 0,
          confirmed_count: 0,
          dropped_frames: 0,
          error: null,
          latest_shot: null,
        },
      },
    });
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="recording"]').click();
  await page.getByLabel('Diagnostic storage limit per run (MiB)').fill('100');
  await page.getByRole('button', { name: 'Record candidate originals on next start' }).click();
  await expect(page.getByText('Next start: candidate diagnostics limited to 100 MiB.')).toBeVisible();
  if (process.env.OPENFLIGHT_CANDIDATE_OPTIN_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByRole('heading', { name: 'Candidate diagnostics' }).evaluate((el) => el.scrollIntoView());
    await page.screenshot({ path: process.env.OPENFLIGHT_CANDIDATE_OPTIN_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(page.getByText('Candidate diagnostic clips: 2')).toBeVisible();
  await page.getByRole('button', { name: 'Stop automatic shots' }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  expect(starts).toEqual([100, null]);
  await expect(page.getByText('Candidate diagnostic clips: 2')).toHaveCount(0);
});

test('Diagnostics reports work times without conflating them with camera delivery', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({
      json: {
        live: {
          state: 'stopped',
          confirmed_count: 7,
          dropped_frames: 3,
          error: null,
          latest_shot: null,
          input_diagnostics: {
            offered_frames: 700,
            observed_frames: 697,
            queue_skipped_frames: 3,
            repeated_luma_frames: 5,
            comparable_sequence_pairs: 699,
            unseen_delivery_numbers: 0,
            driver_discontinuities: 0,
            nonforward_sequences: 0,
            interrupted_windows: 1,
            overlapping_departures: 0,
          },
          processing_diagnostics: {
            clock: 'process_monotonic_wall',
            detector_queue_peak: 15,
            detector: { samples: 256, mean_ns: 660000, p95_ns: 800000, max_ns: 1200000 },
            analysis_and_save: { samples: 7, mean_ns: 6000000, p95_ns: 11000000, max_ns: 11000000 },
          },
        },
      },
    })
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page.locator('[data-impact-page="diagnostics"]').click();
  await page.getByText('Automatic shot input diagnostics', { exact: true }).click();
  const timings = page.getByLabel('Automatic shot processing timings');
  await expect(timings).toContainText('15 frames');
  await expect(timings).toContainText('256 recent samples · mean 0.66 ms · p95 0.80 ms · maximum 1.20 ms');
  await expect(timings).toContainText('7 recent samples · mean 6.00 ms · p95 11.00 ms · maximum 11.00 ms');
  await expect(
    page.getByText('Readout sequence numbers are not sensor exposure numbers.', { exact: false })
  ).toBeVisible();
  if (process.env.OPENFLIGHT_PERFORMANCE_SCREENSHOT) {
    await timings.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_PERFORMANCE_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
});

test('run diagnostic ZIP includes camera originals only by explicit export choice', async ({ page }) => {
  const run = 'a'.repeat(32);
  const requests: unknown[] = [];
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({
      json: {
        live: {
          run_id: run,
          state: 'stopped',
          confirmed_count: 0,
          dropped_frames: 0,
          error: null,
          latest_shot: null,
          candidate_diagnostic_count: 1,
        },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-diagnostic-bundle', (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { download: '/api/face-impact/camera-setup/continuous-download/test-ticket' } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-download/test-ticket', (route) =>
    route.fulfill({
      headers: {
        'Content-Type': 'application/zip',
        'Content-Disposition': 'attachment; filename="openflight-run-evidence.zip"',
      },
      body: 'fixture',
    })
  );
  await page.goto('/');
  const menu = page.getByLabel('Export run diagnostics');
  await menu.getByText('Export data', { exact: true }).click();
  const checkbox = menu.getByLabel('Include retained shot and candidate originals');
  await expect(checkbox).not.toBeChecked();
  const download = menu.getByRole('button', { name: 'Download diagnostic ZIP', exact: true });
  const first = page.waitForEvent('download');
  await download.click();
  expect((await first).suggestedFilename()).toBe('openflight-run-evidence.zip');
  await checkbox.check();
  if (process.env.OPENFLIGHT_DIAGNOSTIC_BUNDLE_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.screenshot({ path: process.env.OPENFLIGHT_DIAGNOSTIC_BUNDLE_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  const second = page.waitForEvent('download');
  await download.click();
  await second;
  expect(requests).toEqual([
    { run_id: run, include_originals: false, include_session_results: true },
    { run_id: run, include_originals: true, include_session_results: true },
  ]);
});
