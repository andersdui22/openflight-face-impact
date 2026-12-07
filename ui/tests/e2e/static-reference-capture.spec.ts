import { expect, test } from '@playwright/test';

const elp = String.raw`\\?\usb#vid_32e4&pid_9281#simulated`;
const overhead = String.raw`\\?\usb#vid_abcd&pid_0001#simulated`;
const mode = { width: 640, height: 480, format: 2, numerator: 210, denominator: 1, pixel_format: 'NV12' };
const webMode = { ...mode, width: 1920, height: 1080, numerator: 30, format: 3, pixel_format: 'MJPG' };
const green = { ok: true, reasons: [], corners_px: Array.from({ length: 54 }, (_, i) => [i, i]) };
const red = { ok: false, reasons: ['All 54 inner corners must be visible.'] };

test('capture a stationary native pair, replace one bad frame and download a ZIP', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
    localStorage.setItem('openflight.face-impact.camera-identity.preferred-opt-out.v1', 'true');
  });
  const calls: Record<string, unknown>[] = [];
  const liveCalls: string[] = [];
  page.on('request', (request) => {
    if (
      /\/camera-setup\/(start|stop|restore-selected|continuous-live-start|continuous-live-stop)$/.test(request.url())
    ) {
      liveCalls.push(request.url());
    }
  });
  const api = '**/api/face-impact/camera-setup';
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({ json: { state: 'disabled', enabled: false } })
  );
  await page.route(`${api}/inventory`, (route) =>
    route.fulfill({
      json: {
        devices: [
          { identity: elp, name: 'ELP' },
          { identity: overhead, name: 'Ceiling' },
        ],
      },
    })
  );
  await page.route(`${api}/modes`, (route) =>
    route.fulfill({ json: { modes: [route.request().postDataJSON().identity === elp ? mode : webMode] } })
  );
  await page.route(`${api}/static-reference-status`, (route) => route.fulfill({ json: { pairs: {}, cameras: null } }));
  await page.route(`${api}/static-reference-capture`, (route) => {
    const data = route.request().postDataJSON();
    calls.push(data);
    return route.fulfill({
      json: { reference_id: 'REF-001', frames: { elp: green, overhead: data.role ? green : red } },
    });
  });
  await page.route(`${api}/static-reference-export`, (route) =>
    route.fulfill({ contentType: 'application/zip', body: 'download fixture' })
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Camera setup', exact: true })
    .click();
  const panel = page.getByLabel('Stationary multicamera calibration');
  await panel.getByText('Stationary multicamera calibration', { exact: true }).click();
  await panel.getByRole('button', { name: 'Find reference cameras' }).click();
  const capture = panel.getByRole('button', { name: 'Capture reference pair' });
  await expect(capture).toBeDisabled();
  await expect(panel.getByText('1920 × 1080 native pixels saved')).toBeVisible();
  const fixed = panel.getByRole('checkbox', { name: /keep the iPad still/ });
  await fixed.check();
  await capture.click();
  const pair = panel.getByRole('region', { name: 'REF-001' });
  await expect(pair.getByText(/Overhead camera: Red/)).toBeVisible();
  await expect(pair.getByText(/ELP OV9281: Green/)).toBeVisible();
  await expect(fixed).toBeChecked();
  page.once('dialog', (dialog) => void dialog.accept());
  await pair.getByRole('button', { name: 'Retake Overhead camera only' }).click();
  await expect(pair.getByText(/Overhead camera: Green/)).toBeVisible();
  const download = page.waitForEvent('download');
  await panel.getByRole('button', { name: 'Export reference ZIP' }).click();
  expect((await download).suggestedFilename()).toBe('OpenFlight_Multikamera_Referencer.zip');
  expect(calls).toHaveLength(2);
  expect(calls[0].cameras).toEqual({ elp: { identity: elp, mode }, overhead: { identity: overhead, mode: webMode } });
  expect(calls[1]).toMatchObject({ reference_id: 'REF-001', role: 'overhead', stationary_confirmed: true });
  expect(liveCalls).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('stationary-reference-wizard.png'), fullPage: true });
});
