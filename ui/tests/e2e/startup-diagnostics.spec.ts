import { expect, test } from '@playwright/test';

test('exports startup diagnostics while disconnected without trying to open a camera', async ({ page }, info) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: {
        workspace: 'desktop',
        backendAvailable: false,
        quit() {},
        exportStartupDiagnostics: async () => 'saved',
      },
    });
  });
  const commands: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/(start|restore-selected|continuous-live-start)$/.test(path)) commands.push(path);
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Diagnostics', exact: true })
    .click();
  const panel = page.getByRole('region', { name: 'Backend startup diagnostics' });
  await expect(page.getByLabel('Server disconnected')).toBeVisible();
  await panel.getByRole('button', { name: 'Export startup diagnostics' }).click();
  await expect(panel.getByRole('status')).toContainText('Startup report saved.');
  expect(commands).toEqual([]);
  await panel.screenshot({ path: info.outputPath('startup-diagnostics.jpg'), type: 'jpeg', quality: 76 });
});

test('shows slow backend progress and scans only after the backend becomes available', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const ready = new URL(location.href).searchParams.has('backendReady');
    Object.defineProperty(window, 'openFlightDesktop', {
      value: {
        workspace: 'desktop',
        backendAvailable: ready,
        quit() {},
        readBackendStartup: async () => ({
          phase: ready ? 'ready' : 'starting',
          elapsedMs: 40_000,
          timeoutMs: 60_000,
          stage: 'server-import-start',
        }),
      },
    });
  });
  let scans = 0;
  await page.route('**/api/face-impact/camera-setup/inventory', (route) => {
    scans++;
    return route.fulfill({
      json: {
        fixture_identity: 'fixture:camera-setup-v1',
        devices: [{ identity: 'synthetic-only', name: 'Synthetic Windows camera', status: 'test fixture' }],
      },
    });
  });
  const camera = async () => {
    await page
      .getByRole('navigation', { name: 'Face Impact navigation' })
      .getByRole('button', { name: 'Settings', exact: true })
      .click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Camera setup', exact: true })
      .click();
  };
  await page.goto('/');
  await expect(page.getByText('Starting backend · 40 / 60 s', { exact: true })).toBeVisible();
  await camera();
  const scan = page.getByRole('button', { name: 'Scan Windows cameras' });
  await expect(scan).toBeDisabled();
  expect(scans).toBe(0);
  if (process.env.OPENFLIGHT_STARTUP_PROGRESS_SCREENSHOT)
    await page.screenshot({ path: process.env.OPENFLIGHT_STARTUP_PROGRESS_SCREENSHOT, type: 'jpeg' });
  await page.goto('/?backendReady=1');
  await camera();
  await expect(scan).toBeEnabled();
  await scan.click();
  await expect(page.getByText('1 Windows camera device(s) found.')).toBeVisible();
  expect(scans).toBe(1);
});
