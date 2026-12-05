import { expect, test } from '@playwright/test';

test('live detection settings are saved separately from replay and freeze for the active run', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const starts: { threshold: number; minimum_area: number; marker_threshold: number }[] = [];
  let running = false;
  await page.route('**/api/face-impact/camera-setup/continuous-live-*', async (route) => {
    if (route.request().url().endsWith('-start')) {
      const { threshold, minimum_area, marker_threshold } = route.request().postDataJSON();
      starts.push({ threshold, minimum_area, marker_threshold });
      running = true;
    } else if (route.request().url().endsWith('-stop')) {
      running = false;
    }
    await route.fulfill({
      json: {
        live: {
          state: running ? 'seeking' : 'stopped',
          detection_settings: starts.at(-1),
          confirmed_count: 0,
          dropped_frames: 0,
          error: null,
          latest_shot: null,
        },
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: ['synthetic-replay'] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: { id: 'synthetic-replay', state: 'complete', frames: [], mode: { width: 640, height: 480 } },
    })
  );
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const go = (group: string) => nav.getByRole('button', { name: group, exact: true }).click();
  async function recordingSettings() {
    await go('Settings');
    await page.getByRole('button', { name: 'Recording & trigger', exact: true }).click();
    const settings = page.getByText('Advanced live detection', { exact: true });
    if (!(await settings.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await settings.click();
  }

  await go('History & replay');
  await page.getByRole('button', { name: 'Replay & recordings', exact: true }).click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption('synthetic-replay');
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await page.getByLabel('Analysis threshold', { exact: true }).fill('170');
  await page.getByLabel('Marker luminance threshold', { exact: true }).fill('60');

  await recordingSettings();
  await page.getByLabel('Live ball luminance threshold').fill('185');
  await page.getByLabel('Live minimum ball area').fill('400');
  await page.getByLabel('Live marker luminance threshold').fill('128');
  await page.getByRole('button', { name: 'Save live detection settings' }).click();
  await expect(page.getByText('Saved for the next automatic recording start.')).toBeVisible();
  if (process.env.OPENFLIGHT_LIVE_DETECTION_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_DETECTION_SCREENSHOT, type: 'jpeg', quality: 72 });
  }

  await go('Live training');
  const start = () => page.getByRole('button', { name: 'Enable automatic shots' }).click();
  const stop = () => page.getByRole('button', { name: 'Stop automatic shots' }).click();
  const active = page.getByLabel('Active live detection settings');
  await start();
  await expect(active).toHaveText('Live detector: ball 185, minimum area 400 px², markers 128.');
  await recordingSettings();
  await page.getByLabel('Live marker luminance threshold').fill('111');
  await page.getByRole('button', { name: 'Save live detection settings' }).click();
  await go('Live training');
  await expect(active).toHaveText('Live detector: ball 185, minimum area 400 px², markers 128.');
  await stop();
  await page.reload();
  await start();
  await expect(active).toHaveText('Live detector: ball 185, minimum area 400 px², markers 111.');
  await stop();
  await recordingSettings();
  await page.getByRole('button', { name: 'Restore live detection defaults' }).click();
  await go('Live training');
  await start();
  await expect(active).toHaveText('Live detector: ball 220, minimum area 200 px², markers 100.');
  expect(starts).toEqual([
    { threshold: 185, minimum_area: 400, marker_threshold: 128 },
    { threshold: 185, minimum_area: 400, marker_threshold: 111 },
    { threshold: 220, minimum_area: 200, marker_threshold: 100 },
  ]);
});
