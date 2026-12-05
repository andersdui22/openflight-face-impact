import { expect, test } from '@playwright/test';

test('can inspect the optical and pose fits of a saved conditional Face Impact result', async ({ page }) => {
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
  const old = {
    session_id: 'synthetic-fit-session',
    shot_id: 'old-shot-without-fit',
    savedAt: '2026-12-05T12:00:00+00:00',
    measurement_status: 'calibrated_input_estimate',
    algorithm_version: 'fixture-only',
    live_metric: {
      status: 'calibrated_input_estimate',
      physically_validated: false,
      sensor_contact_time_known: false,
      outline_xy_mm: [
        [-25, -14],
        [25, -14],
        [25, 14],
        [-25, 14],
      ],
      impact: { x_mm: -3, y_mm: 4, radial_mm: 5, x_bounds_mm: [-3.4, -2.6], y_bounds_mm: [3.8, 4.2] },
    },
  };
  const quality = {
    frame_index: 41,
    strong_observed_dots: 5,
    pose_method: 'nonplanar_ap3p_lm',
    pose_rms_px: 0.23,
    optical_rim_samples: 24,
    optical_rim_threshold_shift_px: 0.4,
    sphere_max_residual_rad: 0.0012,
  };
  const fit = {
    ...old,
    shot_id: 'new-shot-with-fit',
    live_metric: {
      ...old.live_metric,
      departure_bracket_indexes: [41, 42],
      fit_diagnostics: {
        schema: 'openflight-live-face-fit-diagnostics-v1',
        endpoints: [quality, { ...quality, frame_index: 42, strong_observed_dots: 4 }],
        address_rim_support_frame_indexes: [37, 38],
      },
    },
  };
  await reply('continuous-outcome-history', {
    shots: [old, fit],
    has_older: false,
    options: { player_id: [], club_id: [], session_id: [] },
  });
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  const history = page.getByLabel('Automatic shot history', { exact: true });
  const check = history.getByLabel('Face Impact fit checks', { exact: true });
  await check.locator('summary').click();
  await expect(check).toContainText('5 observed dots');
  await expect(check).toContainText('4 observed dots');
  await expect(check).toContainText('0.23 px fit residual');
  await expect(check).toContainText('1.20 mrad');
  await expect(check).toContainText('Address frames 37–38 supported the radius search');
  await expect(check).toContainText('did not replace the two contact endpoint contours');
  await expect(check).toContainText('not impact accuracy or physical validation');
  if (process.env.OPENFLIGHT_FACE_FIT_SCREENSHOT) {
    await check.screenshot({ path: process.env.OPENFLIGHT_FACE_FIT_SCREENSHOT, type: 'jpeg' });
  }
  await history.getByLabel('Saved automatic registration').selectOption(JSON.stringify([old.session_id, old.shot_id]));
  await expect(check).toHaveCount(0);
  await expect(history.getByLabel('Conditional live Face Impact')).toBeVisible();
});
