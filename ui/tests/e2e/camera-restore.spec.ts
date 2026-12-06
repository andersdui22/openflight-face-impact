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
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { backendAvailable: true, preferredCameraStartup: true, quit() {} },
      });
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
  let connectedMode: typeof mode | undefined;
  let openedIdentity = identity.toUpperCase();
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: connectedMode
        ? {
            state: 'running',
            enabled: true,
            native_mode: connectedMode,
            delivered_size: [connectedMode.width, connectedMode.height],
            identity: { opened: openedIdentity, status: 'handle_match', backend: 'media_foundation' },
          }
        : { state: 'disabled', enabled: false },
    })
  );
  let preferredCalls = 0;
  await page.route('**/api/face-impact/camera-setup/restore-preferred-elp', (route) => {
    preferredCalls++;
    return route.fulfill({ json: { state: 'not-found' } });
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
  expect(preferredCalls).toBe(0);
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await setup.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  connectedMode = { ...mode, numerator: 120 };
  await expect(setup.getByText('Camera is delivering images in a different mode.', { exact: false })).toBeVisible({
    timeout: 8000,
  });
  connectedMode = mode;
  await expect(setup.getByText('Saved camera connected. The selected native mode is delivering images.')).toBeVisible({
    timeout: 8000,
  });
  await expect(setup.getByLabel('Camera identity').locator('option:checked')).toHaveText('Saved device · connected');
  openedIdentity = 'different-camera-handle';
  await expect(setup.getByText('The saved camera was not substituted.', { exact: false })).toBeVisible({
    timeout: 8000,
  });
  await setup.getByRole('button', { name: 'Stop physical camera', exact: true }).click();
  await expect(setup.getByText('Camera capture stopped.')).toBeVisible();
  expect(await page.evaluate((name) => localStorage.getItem(`${name}.restore.v1`), key)).toBeNull();
});

test('Windows desktop waits for readiness then requests the unique ELP once and honors Stop', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: {
        workspace: 'desktop',
        backendAvailable: location.search === '?ready',
        preferredCameraStartup: true,
        readBackendStartup: async () => ({
          phase: 'ready',
          elapsedMs: 200,
          timeoutMs: 60000,
          stage: null,
          backendGeneration: Number(sessionStorage.getItem('test-backend-generation') ?? '1'),
        }),
        quit() {},
      },
    });
  });
  const identity = 'fixture-preferred-elp';
  const mode = { width: 640, height: 480, numerator: 10000000, denominator: 47619, format: 2, pixel_format: 'NV12' };
  const key = 'openflight.face-impact.camera-identity.restore.v1';
  let delivering = false;
  const calls: unknown[] = [];
  const restored: unknown[] = [];
  await page.route('**/api/face-impact/camera-setup/restore-preferred-elp', (route) => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({
      json: { state: 'preferred', device: { identity, name: 'Global Shutter Camera', status: 'fixture' }, mode },
    });
  });
  await page.route('**/api/face-impact/camera-setup/restore-selected', (route) => {
    restored.push(route.request().postDataJSON());
    return route.fulfill({ json: { source: identity, auto_reconnect: true } });
  });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: delivering
        ? {
            state: 'running',
            enabled: true,
            delivered_size: [640, 480],
            native_mode: mode,
            identity: { opened: identity, selected: identity, status: 'handle_match', backend: 'media_foundation' },
            driver_controls: { exposure: { reported: -6 }, gain: { reported: 100 } },
            startup_preset_controls: {
              contrast: { requested: 15, reported: 15, state: 'confirmed' },
              brightness: { requested: 0, reported: null, state: 'not_exposed' },
              gamma: { requested: 100, reported: 105, state: 'different' },
              sharpness: { requested: 7, reported: 7, state: 'confirmed' },
            },
          }
        : { state: 'disabled', enabled: false },
    })
  );
  await page.route('**/api/face-impact/camera-setup/stop', (route) => {
    delivering = false;
    return route.fulfill({ json: { stopped: true } });
  });
  async function settings() {
    await page
      .getByRole('navigation', { name: 'Face Impact navigation' })
      .getByRole('button', { name: 'Settings' })
      .click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Camera setup' })
      .click();
  }
  await page.goto('/');
  await settings();
  await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).toBeDisabled();
  expect(calls).toEqual([]);
  await page.goto('/?ready');
  await settings();
  const setup = page.getByLabel('Face Impact camera setup');
  await expect(setup.getByText('Preferred ELP OV9281 requested.', { exact: false })).toBeVisible();
  await expect(setup.getByLabel('Camera identity')).toHaveValue(identity);
  expect(calls).toEqual([{}]);
  expect(await page.evaluate((name) => localStorage.getItem(name), key)).toBeNull();
  await page.evaluate(() => sessionStorage.setItem('test-backend-generation', '2'));
  await expect.poll(() => calls.length).toBe(2);
  delivering = true;
  await expect
    .poll(() => page.evaluate((name) => JSON.parse(localStorage.getItem(name) ?? 'null'), key))
    .toMatchObject({ identity, mode, exposure: -6, gain: 100 });
  await expect(setup.getByText('Saved camera connected.', { exact: false })).toBeVisible();
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  const secondary = page.getByRole('navigation', { name: 'Face Impact section' });
  await secondary.getByRole('button', { name: 'Image quality & profiles' }).click();
  const readback = page.getByRole('group', { name: 'IR profile startup readback' });
  await readback.getByText('IR profile: requested and reported at startup', { exact: true }).click();
  await expect(readback.getByText('Requested 0 · reported unknown · not exposed')).toBeVisible();
  await expect(readback.getByText('Requested 100 · reported 105 · different')).toBeVisible();
  if (process.env.OPENFLIGHT_CAMERA_PRESET_SCREENSHOT) {
    await readback.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_CAMERA_PRESET_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await secondary.getByRole('button', { name: 'Camera setup' }).click();
  await page.evaluate(() => sessionStorage.setItem('test-backend-generation', '3'));
  await expect.poll(() => restored.length).toBe(1);
  expect(restored).toEqual([expect.objectContaining({ identity, mode, exposure: -6, gain: 100 })]);
  await setup.getByRole('button', { name: 'Stop physical camera', exact: true }).click();
  await expect(setup.getByText('Camera capture stopped.')).toBeVisible();
  await page.reload();
  await settings();
  await expect(setup.getByRole('button', { name: 'Scan Windows cameras' })).toBeEnabled();
  expect(calls).toEqual([{}, {}]);
  expect(restored).toHaveLength(1);
});

test('ambiguous preferred cameras leave manual scanning available', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
    });
  });
  await page.route('**/api/face-impact/camera-setup/restore-preferred-elp', (route) =>
    route.fulfill({ json: { state: 'ambiguous-device' } })
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Camera setup' })
    .click();
  const setup = page.getByLabel('Face Impact camera setup');
  await expect(setup.getByText(/More than one preferred camera or mode matched/)).toBeVisible();
  await expect(setup.getByRole('button', { name: 'Scan Windows cameras' })).toBeEnabled();
});

test('packaged fixture start survives a pending preferred-camera check', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
    });
  });
  let finishDiscovery!: () => void;
  const discovery = new Promise<void>((resolve) => { finishDiscovery = resolve; });
  await page.route('**/api/face-impact/camera-setup/restore-preferred-elp', async (route) => {
    await discovery;
    await route.fulfill({ json: { state: 'not-found' } });
  });
  const starts: unknown[] = [];
  await page.route('**/api/face-impact/camera-setup/start', async (route) => {
    starts.push(route.request().postDataJSON());
    await route.fulfill({ json: { started: true } });
  });
  await page.route('**/api/camera/usb/status', (route) => route.fulfill({
    json: starts.length ? {
      enabled: true,
      state: 'running',
      delivered_size: [320, 200],
      identity: { opened: 'fixture:camera-setup-v1', backend: 'fixture', status: 'fixture_match' },
      capture_diagnostics: { buffer: { history_frames: 20 }, timing: {}, preview: {} },
    } : { enabled: false, state: 'disabled' },
  }));
  await page.goto('/');
  await page.getByRole('navigation', { name: 'Face Impact navigation' }).getByRole('button', { name: 'Settings' }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Camera setup' })
    .click();
  const setup = page.getByLabel('Face Impact camera setup');
  const start = setup.getByRole('button', { name: 'Start or reconnect fixture' });
  await expect(start).toBeDisabled();
  // Native .click() on the disabled button is ignored, as in the old smoke.
  await start.evaluate((button: HTMLButtonElement) => button.click());
  expect(starts).toHaveLength(0);

  const { startPackagedCameraFixture } = await import('../../electron/packagedFixtureStart.js');
  const smoke = page.evaluate(new Function('return (' + startPackagedCameraFixture.toString() + ')({'+
    'findSetup: () => document.querySelector(\'[aria-label="Face Impact camera setup"]\'),'+
    'readStatus: async () => (await fetch("/api/camera/usb/status")).json(),'+
    'pause: () => new Promise(resolve => setTimeout(resolve, 100))'+
    '})') as () => unknown);
  finishDiscovery();
  await expect(smoke).resolves.toMatchObject({
    delivered_size: [320, 200],
    identity: { opened: 'fixture:camera-setup-v1', status: 'fixture_match' },
  });
  expect(starts).toEqual([expect.objectContaining({ identity: 'fixture:camera-setup-v1', activate_physical: false })]);
});
