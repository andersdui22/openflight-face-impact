import { expect, test } from '@playwright/test';
import type { Locator } from '@playwright/test';
import { gotoApp } from './helpers';

async function openDetails(summary: Locator) {
  if (!(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await summary.click();
}

test('exports one selected session and adds foreign metadata only after explicit review', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const session = 'a'.repeat(32);
  const timestamp = '2026-12-05T12:00:00+00:00';
  const row = {
    session_id: session,
    shot_id: 'b'.repeat(32),
    saved_at_utc: timestamp,
    excluded_at_utc: timestamp,
    measurement_status: 'withheld',
    algorithm_version: 'synthetic',
    source: 'synthetic_camera_setup_fixture',
    player_id: 'default',
    club_id: 'synthetic-iron',
    calibration_id: null,
  };
  const file = { schema: 'openflight-live-history-transfer-v1', outcomes: [row] };
  const receipt = { preview_sha256: 'e'.repeat(64), adds: 1, unchanged: 0, local_exists: 0, conflicts: 0, excluded: 1 };
  let added = false;
  const selected = { ...row, shot_id: 'f'.repeat(32), savedAt: timestamp };
  await page.route('**/api/face-impact/camera-setup/continuous-outcome-history', (route) =>
    route.fulfill({
      json: {
        shots: [selected],
        has_older: false,
        options: { player_id: ['default'], club_id: ['synthetic-iron'], session_id: [session] },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/history-transfer-export', (route) => {
    expect(route.request().postDataJSON().filters.session_id).toBe(session);
    return route.fulfill({ json: file });
  });
  await page.route('**/api/face-impact/camera-setup/history-transfer-preview', (route) => {
    expect(route.request().postDataJSON()).toEqual({ backup: file });
    return route.fulfill({ json: receipt });
  });
  await page.route('**/api/face-impact/camera-setup/history-transfer-restore', (route) => {
    expect(route.request().postDataJSON()).toEqual({ backup: file, preview_sha256: receipt.preview_sha256 });
    added = true;
    return route.fulfill({ json: { ...receipt, added: 1 } });
  });
  await page.route('**/api/face-impact/camera-setup/history-transfer-list', (route) =>
    route.fulfill({ json: { outcomes: added ? [row] : [], has_older: false } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );

  async function openTransfer() {
    const close = page.getByRole('button', { name: 'Close Select club' });
    if (await close.isVisible()) await close.click();
    const dashboard = page.getByRole('button', { name: 'Open Face Impact dashboard' });
    if (await dashboard.isVisible()) await dashboard.click();
    await openDetails(page.getByText('Continuous Recording and Frame Replay', { exact: true }));
    await openDetails(page.getByText('Automatic shot history', { exact: true }));
    const history = page.getByLabel('Automatic shot history transfer', { exact: true });
    await openDetails(history.getByText('Automatic shot history transfer', { exact: true }));
    return history;
  }

  await gotoApp(page);
  let transfer = await openTransfer();
  const pending = page.waitForEvent('download');
  await transfer.getByRole('button', { name: 'Export selected session metadata' }).click();
  const downloaded = await pending;
  expect(downloaded.suggestedFilename()).toBe('openflight-automatic-shot-history-v1.json');
  let content = '';
  for await (const chunk of await downloaded.createReadStream()) content += chunk.toString();
  expect(JSON.parse(content)).toEqual(file);

  await transfer.getByLabel('Choose automatic-shot history backup').setInputFiles({
    name: 'history.json',
    mimeType: 'application/json',
    buffer: Buffer.from(content),
  });
  await transfer.getByRole('button', { name: 'Preview history restore' }).click();
  await expect(transfer.getByLabel('History restore preview')).toContainText('Adds 1 metadata record(s)');
  expect(added).toBe(false);
  await transfer.getByRole('button', { name: 'Add unverified history' }).click();
  await expect(transfer.getByRole('status')).toContainText('Added 1 unverified history record(s)');
  await expect(transfer.getByText('Excluded at source:', { exact: false }).last()).toBeVisible();
  if (process.env.OPENFLIGHT_TRANSFER_SCREENSHOT) {
    await transfer.screenshot({ path: process.env.OPENFLIGHT_TRANSFER_SCREENSHOT, type: 'jpeg' });
  }

  await page.reload();
  transfer = await openTransfer();
  await transfer.getByRole('button', { name: 'Reopen imported history' }).click();
  await expect(transfer.getByLabel('Imported history records')).toContainText('never used as a local shot');
  await expect(transfer.getByLabel('Imported outcome')).toHaveValue(JSON.stringify([session, row.shot_id]));
  expect(await page.getByLabel('Saved automatic registration').locator('option').count()).toBe(1);
});
