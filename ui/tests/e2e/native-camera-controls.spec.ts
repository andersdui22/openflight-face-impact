import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('reports which previous live controls the driver confirmed after reconnect', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const liveCamera = {
    enabled: true,
    state: 'running',
    delivered_size: [640, 480],
    native_mode: { width: 640, height: 480, numerator: 210, denominator: 1, pixel_format: 'NV12', format: 2 },
    identity: {
      opened: 'synthetic-reconnected',
      selected: 'synthetic-reconnected',
      backend: 'media_foundation',
      status: 'handle_match',
    },
    live_control_restore: { state: 'partial', confirmed: ['exposure'], unconfirmed: ['low_light_compensation'] },
  };
  await page.route('**/api/camera/usb/status', (route) => route.fulfill({ json: liveCamera }));
  await page.route('**/api/camera/preview.jpg?*', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#404040"/><circle cx="245" cy="275" r="13" fill="#ddd"/><text x="20" y="40" fill="#fff">SIMULATED CAMERA PREVIEW</text></svg>',
    })
  );
  const autoControlRequests: unknown[] = [];
  await page.route('**/api/face-impact/camera-setup/native-controls', (route) => {
    autoControlRequests.push(route.request().postDataJSON());
    return route.fulfill({ json: { controls: {}, results: {} } });
  });
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Image quality & profiles' })
    .click();
  const recovery = page.getByLabel('Camera setting recovery');
  await expect(page.getByText('Camera connected', { exact: true })).toBeVisible();
  await expect(recovery).toContainText('Restored and confirmed after reconnect: exposure.');
  await expect(recovery).toContainText('Not confirmed: low light compensation. Read driver controls before training.');
  expect(autoControlRequests).toEqual([]);
  if (process.env.OPENFLIGHT_CAMERA_RECOVERY_SCREENSHOT) {
    await recovery.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_CAMERA_RECOVERY_SCREENSHOT, type: 'jpeg' });
  }
});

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
  await expect(panel.getByRole('button', { name: 'Normal Vision' })).toBeDisabled();
  await expect(panel.getByText(/does not expose automatic exposure/)).toBeVisible();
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

test('keeps tuning presets distinct from driver defaults and reports unconfirmed settings', async ({ page }) => {
  const commands: unknown[] = [];
  let applied: number | null = 2;
  let confirmed = false;
  let exposureMode = 'manual';
  await page.addInitScript(() => {
    localStorage.setItem(
      'openflight.native-camera-controls.preset-camera',
      JSON.stringify({
        'Old driver': { brightness: { mode: 'manual', value: 13 }, gamma: { mode: 'auto' } },
      })
    );
  });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        delivered_size: [640, 480],
        identity: {
          opened: 'preset-camera',
          selected: 'preset-camera',
          backend: 'media_foundation',
          status: 'handle_match',
        },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/native-controls', (route) => {
    const data = route.request().postDataJSON();
    commands.push(data);
    const auto = data.changes.exposure?.mode === 'auto';
    if (auto && confirmed) exposureMode = 'auto';
    if (auto) confirmed = true;
    const change = data.changes.brightness ?? (data.restore_all ? { mode: 'default' } : undefined);
    const requested = change?.mode === 'default' ? 8 : change?.value;
    if (change) applied = change.mode === 'default' ? 8 : requested === 12 ? 10 : null;
    return route.fulfill({
      json: {
        controls: {
          exposure: {
            minimum: -11,
            maximum: -1,
            step: 1,
            default: -6,
            supports_auto: true,
            supports_manual: false,
            reported: exposureMode === 'auto' ? -5 : -6,
            reported_mode: exposureMode,
          },
          brightness: {
            minimum: 0,
            maximum: 20,
            step: 2,
            default: 8,
            supports_auto: false,
            supports_manual: true,
            reported: applied,
            reported_mode: applied === null ? null : 'manual',
          },
        },
        results: {
          ...(change ? { brightness: { requested, requested_mode: change.mode, accepted_by_driver: true } } : {}),
          ...(auto ? { exposure: { requested: -6, requested_mode: 'auto', accepted_by_driver: true } } : {}),
        },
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
  await expect(panel.getByText(/Driver: 2/)).toBeVisible();

  await panel.getByLabel('Saved live profile').selectOption({ label: 'Old driver' });
  await expect(panel.getByRole('alert')).toContainText('brightness: value is outside the driver');
  await expect(panel.getByRole('alert')).toContainText('gamma: not exposed by this driver');
  await expect(panel.getByRole('button', { name: 'Apply live profile' })).toBeDisabled();
  expect(commands).toEqual([{ changes: {}, restore_all: false }]);

  const normal = panel.getByRole('button', { name: 'Normal Vision' });
  await expect(normal).toBeEnabled();
  await expect(panel.getByText(/increase motion blur or reduce image delivery rate/)).toBeVisible();
  await normal.click();
  await expect(panel.getByRole('status')).toContainText('Driver accepted, but readback differs: exposure.');
  expect(commands.at(-1)).toEqual({ changes: { exposure: { mode: 'auto' } }, restore_all: false });
  await normal.click();
  await expect(panel.getByText(/Requested -6 .* confirmed by readback/)).toBeVisible();

  await panel.getByRole('button', { name: 'Balanced Vision' }).click();
  await expect(panel.getByText(/Driver: 8/)).toBeVisible();
  expect(commands.at(-1)).toEqual({ changes: { brightness: { mode: 'default' } }, restore_all: false });

  await panel.getByLabel('Manual brightness').fill('13');
  await expect(panel.getByRole('button', { name: 'Apply value' })).toBeDisabled();
  await panel.getByLabel('Manual brightness').fill('12');
  await panel.getByRole('button', { name: 'Apply value' }).click();
  await expect(panel.getByText(/Driver: 10/)).toBeVisible();
  await expect(panel.getByRole('status')).toContainText('Driver accepted, but readback differs: brightness.');
  await expect(panel.getByText(/Requested 12 .* not confirmed by readback/)).toBeVisible();
  await panel.getByLabel('Manual brightness').fill('14');
  await panel.getByRole('button', { name: 'Apply value' }).click();
  await expect(panel.getByRole('status')).toContainText('Driver accepted, but readback unavailable: brightness.');

  await panel.getByRole('button', { name: 'Restore Factory Defaults' }).click();
  await expect(panel.getByText(/Driver: 8/)).toBeVisible();
  expect(commands.at(-1)).toEqual({ changes: {}, restore_all: true });
});
