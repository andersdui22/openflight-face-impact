import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('desktop restores only the explicitly saved identity and native mode, then forgets it on Stop', async ({
  page,
}) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const identity = 'fixture-native-symbolic-link';
  const mode = { width: 640, height: 480, numerator: 210, denominator: 1, format: 2, pixel_format: 'NV12' };
  const key = 'openflight.face-impact.camera-identity';
  const calls: unknown[] = [];
  await page.addInitScript(
    ({ key, identity, mode }) => {
      Object.defineProperty(window, 'openFlightDesktop', { value: { backendAvailable: true, quit() {} } });
      localStorage.setItem(key, identity);
      localStorage.setItem(
        `${key}.restore.v1`,
        JSON.stringify({
          identity,
          mode,
          activate_physical: true,
          exposure_mode: 'manual',
          exposure: -6,
          gain: 100,
          trace_payload: false,
          apply_proposed_profile: true,
        })
      );
    },
    { key, identity, mode }
  );
  await page.route('**/api/face-impact/camera-setup/restore-selected', (route) => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({ json: { source: identity, auto_reconnect: true } });
  });
  await page.route('**/api/face-impact/camera-setup/stop', (route) => route.fulfill({ json: { stopped: true } }));
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  const open = page.getByRole('button', { name: 'Open Face Impact dashboard' });
  if (await open.isVisible()) await open.click();
  const setup = page.getByLabel('Face Impact camera setup');
  await setup.getByText('Camera setup and diagnostics', { exact: true }).click();
  await expect(setup.getByText(/Waiting for the same device/)).toBeVisible();
  expect(calls).toEqual([expect.objectContaining({ identity, mode, exposure: -6, gain: 100 })]);
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await setup.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await setup.getByRole('button', { name: 'Stop physical camera', exact: true }).click();
  await expect(setup.getByText('Camera capture stopped.')).toBeVisible();
  expect(await page.evaluate((name) => localStorage.getItem(`${name}.restore.v1`), key)).toBeNull();
});
