import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

const key = 'openflight.face-impact.player-club-profiles.v2';
const identity = 'fixture-native';
const mode = { width: 640, height: 480, numerator: 210, denominator: 1, format: 2, pixel_format: 'NV12' };
const defaultPlayer = { id: 'default', name: 'Default player' };
const iron = {
  id: 'iron-7',
  playerId: 'default',
  club: 'Seven iron',
  mode,
  camera_identity: identity,
  reference_px: [
    [210, 170],
    [240, 171],
    [213, 192],
    [245, 193],
  ],
};
const current = { players: [defaultPlayer], profiles: [{ ...iron, calibration_json: '{"test":"preserve me"}' }] };

test('downloads profile references and restores only explicit additive changes in the named bag', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  await page.addInitScript(({ key, current }) => localStorage.setItem(key, JSON.stringify(current)), { key, current });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        native_mode: mode,
        delivered_size: [640, 480],
        identity: { opened: identity, selected: identity, backend: 'media_foundation', status: 'handle_match' },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  const profiles = page.getByLabel('Club marker profiles');
  await profiles.getByText('Club marker profiles · four or five dots', { exact: false }).click();
  const backup = page.getByLabel('Named profile backup and restore', { exact: true });
  await backup.getByText('Named profile backup and restore', { exact: true }).click();

  const pending = page.waitForEvent('download');
  await backup.getByRole('button', { name: 'Export named profiles' }).click();
  const download = await pending;
  expect(download.suggestedFilename()).toBe('openflight-named-profiles-v1.json');
  const bytes = await download.createReadStream();
  let exported = '';
  for await (const chunk of bytes) exported += chunk.toString();
  expect(JSON.parse(exported)).toEqual({
    schema: 'openflight-named-profile-backup-v1',
    players: [defaultPlayer],
    profiles: [iron],
  });

  const restore = {
    schema: 'openflight-named-profile-backup-v1',
    players: [defaultPlayer, { id: 'alice', name: 'Alice' }],
    profiles: [
      { ...iron, club: 'Do not overwrite' },
      { ...iron, id: 'driver', playerId: 'alice', club: 'Driver' },
    ],
  };
  await backup.getByLabel('Choose named profile backup').setInputFiles({
    name: 'backup.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(restore)),
  });
  await backup.getByRole('button', { name: 'Preview profile restore' }).click();
  const preview = backup.getByLabel('Named profile restore preview', { exact: true });
  await expect(preview).toContainText('Adds 1 player profile(s) and 1 club profile(s)');
  await expect(preview).toContainText('1 conflict(s) will be skipped');
  expect(await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), key)).toEqual(current);

  await page.evaluate((key) => {
    const bag = JSON.parse(localStorage.getItem(key)!);
    bag.players.push({ id: 'new-player', name: 'New player while previewing' });
    localStorage.setItem(key, JSON.stringify(bag));
  }, key);
  await preview.getByRole('button', { name: 'Add profiles' }).click();
  await expect(backup.getByRole('status')).toContainText('Review the updated preview');
  expect((await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), key)).profiles).toEqual(
    current.profiles
  );

  if (process.env.OPENFLIGHT_PROFILE_BACKUP_SCREENSHOT) {
    await backup.screenshot({ path: process.env.OPENFLIGHT_PROFILE_BACKUP_SCREENSHOT, type: 'jpeg' });
  }
  await preview.getByRole('button', { name: 'Add profiles' }).click();
  await expect(backup.getByRole('status')).toContainText('Added 1 player profile(s) and 1 club profile(s).');
  const saved = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), key);
  expect(saved.players).toContainEqual({ id: 'alice', name: 'Alice' });
  expect(saved.players).toContainEqual({ id: 'new-player', name: 'New player while previewing' });
  expect(saved.profiles).toEqual([...current.profiles, restore.profiles[1]]);
});

test('offers profile backup in the recording workspace without a camera', async ({ page }) => {
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({ json: { enabled: false, state: 'stopped' } })
  );
  // Other specs can leave a completed recording on the shared backend. This
  // test exercises the branch with neither a live camera nor an open replay.
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  const backup = page.getByLabel('Named profile backup and restore', { exact: true });
  await backup.getByText('Named profile backup and restore', { exact: true }).click();
  await expect(backup.getByRole('button', { name: 'Export named profiles' })).toBeEnabled();
  await expect(page.getByLabel('Club marker profiles', { exact: true })).toHaveCount(0);
});
