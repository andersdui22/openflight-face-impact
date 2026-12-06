import { expect, test, type Page } from '@playwright/test';

const primary = String.raw`\\?\usb#vid_32e4&pid_9281&mi_00#elp#{capture}\global`;
const secondElp = String.raw`\\?\usb#vid_32e4&pid_9281&mi_00#other-elp#{capture}\global`;
const webcam = String.raw`\\?\usb#vid_046d&pid_082d&mi_00#webcam#{capture}\global`;
const primaryKey = 'openflight.face-impact.camera-identity';
const overheadKey = 'openflight.face-impact.overhead-camera.v1';
const mode1080 = { width: 1920, height: 1080, numerator: 30, denominator: 1, format: 3, pixel_format: 'MJPG' };
const mode720 = { ...mode1080, width: 1280, height: 720, numerator: 60000, denominator: 1001 };
const devices = [
  { identity: primary.toUpperCase(), name: 'Global Shutter Camera' },
  { identity: secondElp, name: 'Second Global Shutter Camera' },
  { identity: webcam, name: 'Overhead webcam' },
].map((row) => ({ ...row, status: 'Media Foundation' }));

async function cameraPanel(page: Page) {
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Camera setup', exact: true })
    .click();
  const panel = page.getByLabel('Optional overhead camera');
  await panel.getByText('Optional overhead camera', { exact: true }).click();
  return panel;
}

test('overhead discovery excludes both ELP devices; mode preference is separate and capture is never touched', async ({
  page,
}) => {
  await page.addInitScript(
    ({ primary, primaryKey }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      localStorage.setItem(primaryKey, primary);
    },
    { primary, primaryKey }
  );
  let active = true;
  let webcamAvailable = true;
  const probes: unknown[] = [];
  const mutations: string[] = [];
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: active
        ? {
            enabled: true,
            state: 'running',
            identity: { opened: primary, selected: primary, status: 'handle_match', backend: 'media_foundation' },
            delivered_size: [640, 480],
          }
        : { enabled: false, state: 'disabled' },
    })
  );
  await page.route('**/api/camera/preview.jpg*', (route) => route.fulfill({ status: 404 }));
  await page.route('**/api/face-impact/camera-setup/inventory', (route) =>
    route.fulfill({ json: { devices: webcamAvailable ? devices : devices.slice(0, 2) } })
  );
  await page.route('**/api/face-impact/camera-setup/modes', (route) => {
    probes.push(route.request().postDataJSON());
    return route.fulfill({ json: { modes: [mode720, mode1080] } });
  });
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/camera-setup\/(start|stop|restore-selected|restore-preferred-elp)$/.test(path)) mutations.push(path);
  });
  const panel = await cameraPanel(page);
  const scan = panel.getByRole('button', { name: 'Scan for overhead camera' });
  await scan.click();
  const role = panel.getByRole('combobox', { name: 'Overhead camera', exact: true });
  await expect(role.getByRole('option')).toHaveText(['None selected', 'Overhead webcam']);
  await role.selectOption(webcam);
  const read = panel.getByRole('button', { name: 'Read advertised overhead modes' });
  await expect(read).toBeDisabled();
  await expect(panel.getByText(/Mode discovery is deferred/)).toBeVisible();
  expect(probes).toEqual([]);

  active = false;
  await expect(read).toBeEnabled({ timeout: 8000 });
  await read.click();
  const mode = panel.getByRole('combobox', { name: 'Advertised overhead mode' });
  await expect(mode.getByRole('option')).toHaveText([
    'Choose and save a mode',
    '1920 × 1080 · 30 FPS · MJPG · preferred for static calibration',
    '1280 × 720 · 59.94 FPS · MJPG',
  ]);
  await mode.selectOption('1920:1080:30:1:3');
  if (process.env.OPENFLIGHT_OVERHEAD_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_OVERHEAD_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  expect(probes).toEqual([{ identity: webcam, activate_physical: true }]);
  expect(
    await page.evaluate(
      ({ primaryKey, overheadKey }) => ({
        primary: localStorage.getItem(primaryKey),
        overhead: JSON.parse(localStorage.getItem(overheadKey) ?? 'null'),
      }),
      { primaryKey, overheadKey }
    )
  ).toEqual({ primary, overhead: { identity: webcam, mode: mode1080 } });

  webcamAvailable = false;
  const reopened = await cameraPanel(page);
  await expect(reopened.getByText(/Saved overhead mode: 1920/)).toBeVisible();
  await reopened.getByRole('button', { name: 'Scan for overhead camera' }).click();
  await expect(reopened.getByText(/Saved overhead camera is unavailable/)).toBeVisible();
  await expect(reopened.getByRole('button', { name: 'Read advertised overhead modes' })).toHaveCount(0);
  expect(probes).toHaveLength(1);
  expect(mutations).toEqual([]);
});

test('inventory remains read-only when the primary identity is unknown', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  let calls = 0;
  let probes = 0;
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({ json: { enabled: false, state: 'disabled' } })
  );
  await page.route('**/api/face-impact/camera-setup/inventory', (route) => {
    calls++;
    return route.fulfill({ json: { devices } });
  });
  await page.route('**/api/face-impact/camera-setup/modes', (route) => {
    probes++;
    return route.fulfill({ json: { modes: [] } });
  });
  const panel = await cameraPanel(page);
  await panel.getByRole('button', { name: 'Scan for overhead camera' }).click();
  await expect.poll(() => calls).toBe(1);
  await expect(panel.getByText(/Choose the primary physical camera first/)).toBeVisible();
  await expect(panel.getByRole('combobox', { name: 'Overhead camera', exact: true })).toHaveCount(0);
  expect(probes).toBe(0);
});
