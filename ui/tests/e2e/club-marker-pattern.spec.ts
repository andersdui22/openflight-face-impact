import { expect, test } from '@playwright/test';

test('club guide checks a 2D reference without saving and discards results on edit', async ({ page }) => {
  const identity = 'fixture-camera';
  const native_mode = { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 };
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
        native_mode,
        identity: { opened: identity, status: 'handle_match', backend: 'media_foundation' },
      },
    })
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'My clubs', exact: true })
    .click();
  const draft = page.getByRole('textbox', { name: /Reference pixels/ });
  const result = page.getByRole('status', { name: 'Reference marker pattern' });
  await draft.fill('100 100\n150 100\n150 140\n100 140');
  await page.getByRole('button', { name: 'Check reference marker pattern' }).click();
  await expect(result).toContainText('assignments are not unique');
  await draft.fill('100 100\n167 107\n146 150\n107 130\n125 103');
  await expect(result).toHaveCount(0);
  await page.getByRole('button', { name: 'Check reference marker pattern' }).click();
  await expect(result).toContainText('5/5 unique assignments');
  await expect(result).toContainText('does not save or validate calibration');
  expect(await page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2'))).toBeNull();
  if (process.env.OPENFLIGHT_CAPTURE_EVIDENCE) {
    await result.screenshot({ path: process.env.OPENFLIGHT_CAPTURE_EVIDENCE, type: 'jpeg', quality: 87 });
  }
});
