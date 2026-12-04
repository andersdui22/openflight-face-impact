import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('recognizes a compatible club before opening any recording and binds it when arming', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const identity = 'fixture-native';
  const mode = { width: 640, height: 480, numerator: 210, denominator: 1, format: 2, pixel_format: 'NV12' };
  const points = [
    [210, 170],
    [240, 171],
    [213, 192],
    [245, 193],
  ];
  let gotProfile = false;
  await page.addInitScript(
    ({ identity, mode, points }) =>
      localStorage.setItem(
        'openflight.face-impact.player-club-profiles.v2',
        JSON.stringify({
          players: [{ id: 'default', name: 'Default player' }],
          profiles: [
            {
              id: 'iron-7',
              playerId: 'default',
              club: 'Seven iron',
              mode,
              camera_identity: identity,
              reference_px: points,
            },
          ],
        })
      ),
    { identity, mode, points }
  );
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
  await page.route('**/api/face-impact/camera-setup/live-setup-reference', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ profiles: [{ reference_px: points }] });
    return route.fulfill({ json: { reference_px: points, recognition: { profile_index: 0 } } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-start', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      player_id: 'default',
      club_id: 'iron-7',
      club_profile: { club: 'Seven iron', camera_identity: identity, mode },
    });
    gotProfile = true;
    return route.fulfill({ json: { live: { state: 'locked', confirmed_count: 0, dropped_frames: 0 } } });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  const profile = page.getByLabel('Club marker profiles');
  await profile.getByText('Club marker profiles · four or five dots', { exact: false }).click();
  await profile.getByRole('button', { name: 'Recognize club from reference' }).click();
  await expect(profile.getByLabel('Club name')).toHaveValue('Seven iron');
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await profile.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect.poll(() => gotProfile).toBe(true);
});
