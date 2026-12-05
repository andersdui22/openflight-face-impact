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
  await page.locator('[data-impact-page="diagnostics"]').click();
  await page.getByText('Advanced automatic recording window', { exact: true }).click();
  await page.getByLabel('Frames before confirmation').fill('12');
  await page.getByLabel('Frames after confirmation').fill('8');
  await page.getByRole('button', { name: 'Use this window' }).click();
  await expect(page.getByText('Next start: 12 before and 8 after confirmation.')).toBeVisible();

  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 12 before and 8 after confirmation.');
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.locator('[data-impact-page="diagnostics"]').click();
  await page.getByRole('button', { name: 'Use default window' }).click();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 12 before and 8 after confirmation.');
  await page.getByRole('button', { name: 'Stop automatic shots' }).click();
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(page.getByLabel('Active recording window')).toHaveText('Window: 20 before and 20 after confirmation.');
  expect(starts).toEqual([{ pre_frames: 12, post_frames: 8 }, null]);
});
