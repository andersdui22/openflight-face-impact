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
