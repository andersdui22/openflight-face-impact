import { expect, test } from '@playwright/test';

test('persists illustration handedness without changing camera or showing a measurement', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const commands: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/(continuous-live-start|continuous-live-stop|restore-selected|start|stop)$/.test(path)) {
      commands.push(path);
    }
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const art = page.getByRole('region', { name: 'Latest Face Impact' }).locator('img');
  await expect(art).toBeVisible();
  await expect(art).not.toHaveAttribute('style', /scaleX/);
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await expect(page.getByText('CONNECT CAMERA — NOT AVAILABLE')).toHaveCount(0);
  await page.getByLabel('Illustration handedness').selectOption('left');
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(art).toHaveAttribute('style', /scaleX\(-1\)/);
  await expect(page.getByText('No measured impacts yet')).toBeVisible();
  await page.reload();
  await expect(art).toHaveAttribute('style', /scaleX\(-1\)/);
  await expect(page.getByLabel('Conditional live Face Impact')).toHaveCount(0);
  expect(commands).toEqual([]);
});
