import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('adjusts driver controls and saves and removes a per-camera profile', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const commands: unknown[] = [];
  let value = 8;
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
  await page.route('**/api/face-impact/camera-setup/native-controls', (route) => {
    const data = route.request().postDataJSON();
    commands.push(data);
    const change = data.changes.brightness;
    if (change) value = change.mode === 'default' ? 8 : change.value;
    return route.fulfill({
      json: {
        controls: {
          brightness: {
            minimum: 0,
            maximum: 20,
            step: 2,
            default: 8,
            supports_auto: false,
            supports_manual: true,
            reported: value,
            reported_mode: 'manual',
          },
        },
        results: change
          ? { brightness: { requested: value, requested_mode: change.mode, accepted_by_driver: true } }
          : {},
      },
    });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  await page.getByText('Camera setup and diagnostics', { exact: true }).click();
  const panel = page.getByLabel('Live driver controls');
  await panel.getByText('Live camera controls and profiles').click();
  await expect(panel.getByText(/Driver: 8/)).toBeVisible();
  await panel.getByLabel('Manual brightness').fill('12');
  await panel.getByRole('button', { name: 'Apply value' }).click();
  await expect(panel.getByText(/Requested 12/)).toBeVisible();
  await expect(panel.getByText(/Driver: 12/)).toBeVisible();
  await panel.getByLabel('Live profile name').fill('Indoor');
  await panel.getByRole('button', { name: 'Save live profile' }).click();
  await panel.getByRole('button', { name: 'Reset this control' }).click();
  await expect(panel.getByText(/Driver: 8/)).toBeVisible();
  await panel.getByRole('button', { name: 'Apply live profile' }).click();
  await expect(panel.getByText(/Driver: 12/)).toBeVisible();
  await panel.getByRole('button', { name: 'Delete live profile' }).click();
  await expect(panel.getByRole('button', { name: 'Apply live profile' })).toBeDisabled();
  expect(commands).toContainEqual({ changes: { brightness: { mode: 'default' } }, restore_all: false });
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
});
