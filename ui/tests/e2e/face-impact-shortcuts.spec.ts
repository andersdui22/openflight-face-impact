import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('opens the existing Face Impact tools and focuses the chosen section without leaving the dashboard', async ({
  page,
}) => {
  await page.setViewportSize({ width: 800, height: 480 });
  await page.route('**/api/face-impact/camera-setup/continuous-outcome-history', (route) =>
    route.fulfill({ json: { shots: [], options: { player_id: [], club_id: [], session_id: [] }, has_older: false } })
  );
  await gotoApp(page);
  await page.getByRole('button', { name: 'Close Select club' }).click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const tools = page.getByRole('navigation', { name: 'Face Impact tools' });
  if (process.env.OPENFLIGHT_SHORTCUTS_SCREENSHOT) {
    await tools.screenshot({ path: process.env.OPENFLIGHT_SHORTCUTS_SCREENSHOT, type: 'jpeg' });
  }
  for (const [label, summary] of [
    ['Configure Face Impact camera', 'Camera setup and diagnostics'],
    ['Live training, replay and calibration', 'Continuous Recording and Frame Replay'],
    ['3D Club Studio', '3D Club Studio (optional)'],
    ['Saved automatic shots', 'Automatic shot history'],
    ['Face Impact review and analytics', 'Review calibrated contact evidence and metric history'],
  ]) {
    const shortcut = tools.getByRole('button', { name: label, exact: true });
    await shortcut.focus();
    await shortcut.press('Enter');
    const destination = page.getByText(summary, { exact: true });
    await expect(destination).toBeFocused();
    await expect(destination).toBeInViewport();
    expect(await destination.evaluate((node) => (node.parentElement as HTMLDetailsElement).open)).toBe(true);
  }
  await expect(page.getByRole('region', { name: 'Face Impact dashboard' })).toHaveCount(1);
  await expect(page.getByRole('region', { name: 'Camera Preview', exact: true })).toHaveCount(1);
});

test('carries the Studio shortcut focus through a delayed optional module load', async ({ page }) => {
  let loadStudio!: () => void;
  const waitForShortcut = new Promise<void>((resolve) => {
    loadStudio = resolve;
  });
  await page.route(/\/RealShotClubStudio(?:[.-]|$)/, async (route) => {
    await waitForShortcut;
    await route.continue();
  });
  await gotoApp(page);
  await page.getByRole('button', { name: 'Close Select club' }).click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  await expect(page.getByText('Opening 3D Club Studio…')).toBeVisible();
  const shortcut = page
    .getByRole('navigation', { name: 'Face Impact tools' })
    .getByRole('button', { name: '3D Club Studio' });
  await shortcut.press('Enter');
  loadStudio();
  const summary = page.getByText('3D Club Studio (optional)', { exact: true });
  await expect(summary).toBeFocused();
  await expect(summary).toBeInViewport();
  expect(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open)).toBe(true);
  if (process.env.OPENFLIGHT_STUDIO_FOCUS_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_STUDIO_FOCUS_SCREENSHOT });
  }
});
