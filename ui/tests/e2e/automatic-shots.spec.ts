import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('arms once, displays saved shot status and stops without requesting raw recording', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const commands: string[] = [];
  let active = false;
  await page.route('**/api/face-impact/camera-setup/continuous-live-*', (route) => {
    const action = route.request().url().split('/').at(-1) ?? '';
    if (action === 'continuous-live-start') {
      expect(route.request().postDataJSON()).toMatchObject({ threshold: 220, minimum_area: 200 });
      active = true;
      commands.push(action);
    }
    if (action === 'continuous-live-stop') {
      active = false;
      commands.push(action);
    }
    return route.fulfill({
      json: {
        live: {
          state: active ? 'locked' : 'stopped',
          confirmed_count: active ? 2 : 0,
          dropped_frames: 0,
          error: null,
          latest_shot: active ? { departure_bracket_indexes: [41, 42], failure_reason: 'calibration missing' } : null,
        },
      },
    });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  const panel = page.getByLabel('Automatic shot registration');
  const start = panel.getByRole('button', { name: 'Enable automatic shots' });
  await start.click();
  await expect(start).toBeDisabled();
  await expect(panel.getByRole('status')).toContainText('2 saved');
  await expect(panel.getByText(/Physical impact withheld/)).toContainText('calibration missing');
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await panel.getByRole('button', { name: 'Stop automatic shots' }).click();
  await expect(panel.getByRole('status')).toContainText('Automatic capture stopped');
  expect(commands).toEqual(['continuous-live-start', 'continuous-live-stop']);
});
