import { expect, test } from '@playwright/test';
import type { Locator } from '@playwright/test';
import { gotoApp } from './helpers';

async function openDetails(summary: Locator) {
  if (!(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await summary.click();
}

test('reopens two excluded registrations after reload and restores only the selected row', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const outcomes = ['first', 'second'].map((session_id) => ({
    session_id,
    shot_id: 'identical-id',
    savedAt: '2026-12-05T12:00:00+00:00',
    measurement_status: 'withheld',
    algorithm_version: 'synthetic',
    source: 'synthetic_camera_setup_fixture',
    player_id: 'default',
    club_id: 'synthetic-iron',
  }));
  const excludedIds = new Set<string>();
  await page.route('**/api/face-impact/camera-setup/continuous-outcome-history', (route) => {
    const { excluded } = route.request().postDataJSON();
    const shots = outcomes
      .filter((row) => excludedIds.has(row.session_id) === (excluded === true))
      .map((row) => (excluded ? { ...row, excluded_at_utc: row.savedAt } : row));
    return route.fulfill({
      json: {
        shots,
        has_older: false,
        options: {
          player_id: ['default'],
          club_id: ['synthetic-iron'],
          session_id: shots.map((row) => row.session_id),
        },
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-exclude-outcome', (route) => {
    const { session_id: session, shot_id: id, restore } = route.request().postDataJSON();
    expect(outcomes.some((row) => row.session_id === session && row.shot_id === id)).toBe(true);
    if (restore) excludedIds.delete(session);
    else excludedIds.add(session);
    return route.fulfill({ json: { updated: true } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );

  async function openHistory() {
    const close = page.getByRole('button', { name: 'Close Select club' });
    if (await close.isVisible()) await close.click();
    const dashboard = page.getByRole('button', { name: 'Open Face Impact dashboard' });
    if (await dashboard.isVisible()) await dashboard.click();
    await openDetails(page.getByText('Continuous Recording and Frame Replay', { exact: true }));
    const history = page.getByLabel('Automatic shot history', { exact: true });
    await openDetails(history.getByText('Automatic shot history', { exact: true }));
    return history;
  }

  await gotoApp(page);
  let history = await openHistory();
  const mark = history.getByRole('button', { name: 'Mark selected registration as false' });
  await expect(history.getByLabel('Saved automatic registration').locator('option')).toHaveCount(2);
  page.on('dialog', (dialog) => dialog.accept());
  await mark.click();
  await expect(history.getByLabel('Saved automatic registration').locator('option')).toHaveCount(1);
  await mark.click();
  await expect(history.getByText('No saved automatic outcomes match this view.')).toBeVisible();

  await page.reload();
  history = await openHistory();
  await expect(history.getByText('No saved automatic outcomes match this view.')).toBeVisible();
  await history.getByRole('button', { name: 'Excluded registrations', exact: true }).click();
  const select = history.getByLabel('Saved automatic registration');
  await expect(select.locator('option')).toHaveCount(2);
  await select.selectOption(JSON.stringify(['first', 'identical-id']));
  await expect(history.getByText('Excluded:', { exact: false })).toBeVisible();
  if (process.env.OPENFLIGHT_EXCLUDED_HISTORY_SCREENSHOT) {
    await history.screenshot({ path: process.env.OPENFLIGHT_EXCLUDED_HISTORY_SCREENSHOT, type: 'jpeg' });
  }
  await history.getByRole('button', { name: 'Restore selected registration' }).click();
  await expect(select.locator('option')).toHaveCount(1);
  await expect(select).toHaveValue(JSON.stringify(['second', 'identical-id']));
  await history.getByRole('button', { name: 'Included registrations', exact: true }).click();
  await expect(select.locator('option')).toHaveCount(1);
  await expect(select).toHaveValue(JSON.stringify(['first', 'identical-id']));
});
