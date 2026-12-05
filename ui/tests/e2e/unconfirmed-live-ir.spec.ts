import { expect, test } from '@playwright/test';

test('shows faint unsaved events without inflating the desktop training shot count', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        native_mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
        identity: { opened: 'synthetic-faint-event-fixture', backend: 'media_foundation', status: 'handle_match' },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({
      json: {
        live: {
          state: 'seeking',
          confirmed_count: 0,
          unconfirmed_ir_count: 2,
          dropped_frames: 0,
          analysis_backlog_rejections: 1,
          unconfirmed_motion_count: 4,
          latest_shot: null,
        },
      },
    })
  );
  await page.goto('/');
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  const note = live.getByText('2 faint events not saved', { exact: false });
  await expect(note).toBeVisible();
  await expect(page.getByText('Camera connected', { exact: true })).toBeVisible();
  await expect(note).toContainText('0 saved · 0 skipped by processing');
  await expect(note).toContainText('1 shot not saved because analysis was busy');
  await expect(note).toContainText('4 unconfirmed departures not saved');
  await expect(live.getByTestId('live-latest-spot')).toHaveCount(0);
  await expect(live.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['—', '—', '—']);
  if (process.env.OPENFLIGHT_FAINT_EVENT_SCREENSHOT) {
    await note.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_FAINT_EVENT_SCREENSHOT, type: 'jpeg' });
  }
});
