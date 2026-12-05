import { expect, test } from '@playwright/test';

test('loads optional Studio only on entry and keeps the model across menu switches', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const requests: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/RealShotClubStudio(?:[.-]|$)/.test(path)) requests.push(path);
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await expect(page.getByRole('heading', { level: 1, name: 'Live training' })).toBeVisible();
  expect(requests).toEqual([]);

  async function visitStudio() {
    await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: '3D Club Studio' })
      .click();
  }
  await visitStudio();
  await page.getByText('3D Club Studio (optional)', { exact: true }).click();
  const studio = page.getByLabel('Club Studio', { exact: true });
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'triangle.obj',
    mimeType: 'model/obj',
    buffer: Buffer.from('v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n'),
  });
  await expect(studio.getByText('Visual preview only.', { exact: false })).toBeVisible();
  const fingerprint = await studio.locator('code').innerText();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(studio).toBeHidden();
  await visitStudio();
  await expect(studio.locator('code')).toHaveText(fingerprint);
  expect(requests).toHaveLength(1);
  if (process.env.OPENFLIGHT_STUDIO_SCREENSHOT) {
    await studio.getByText('Visual preview only.', { exact: false }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STUDIO_SCREENSHOT });
  }
});

test('keeps the workspace usable if the optional Studio cannot load', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route(/\/RealShotClubStudio(?:[.-]|$)/, (route) => route.abort());
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: '3D Club Studio' })
    .click();
  await expect(page.getByText('3D Club Studio could not open.')).toBeVisible();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toBeVisible();
});
