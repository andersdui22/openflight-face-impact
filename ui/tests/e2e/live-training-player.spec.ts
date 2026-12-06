import { expect, test } from '@playwright/test';

test('Live player picker uses that player’s clubs and cannot change the active run owner', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
    localStorage.setItem(
      'openflight.face-impact.player-club-profiles.v2',
      JSON.stringify({
        players: [
          { id: 'alice', name: 'Alice' },
          { id: 'bob', name: 'Bob' },
        ],
        profiles: [],
        uncalibrated: [
          { id: 'driver', playerId: 'alice', club: 'Alice M3', club_details: { club_type: 'driver' } },
          { id: 'iron', playerId: 'bob', club: 'Bob 8 iron' },
        ],
      })
    );
  });
  let running = false;
  await page.route('**/api/face-impact/camera-setup/continuous-live-*', async (route) => {
    if (route.request().url().endsWith('-start')) {
      expect(route.request().postDataJSON()).toMatchObject({ player_id: 'bob', club_id: 'iron' });
      running = true;
    } else if (route.request().url().endsWith('-stop')) {
      running = false;
    }
    await route.fulfill({
      json: {
        live: {
          state: running ? 'locked' : 'stopped',
          registration_stage: running ? 'ready_for_shot' : 'stopped',
          metric_profile_ready: false,
          unconfirmed_motion_count: running ? 2 : 0,
          player_id: 'bob',
          club_id: 'iron',
          confirmed_count: 0,
          dropped_frames: 0,
          error: null,
          latest_shot: null,
        },
      },
    });
  });
  await page.goto('/');
  const live = page.getByLabel('Automatic shot registration');
  const player = live.getByLabel('Live training player');
  const club = live.getByLabel('Quick club selection');
  await player.selectOption('alice');
  await club.selectOption('driver');
  const face = live.getByRole('img', { name: 'Clubface impact display' });
  await expect(face).toHaveAttribute('data-club-art-family', 'driver');
  if (process.env.OPENFLIGHT_LIVE_PLAYER_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_PLAYER_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await player.selectOption('bob');
  await expect(club).toHaveValue('');
  await expect(club).not.toContainText('Alice M3');
  await club.selectOption('iron');
  await expect(face).toHaveAttribute('data-club-art-family', 'iron');
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  const readiness = live.getByLabel('Live registration and calibration status');
  await expect(readiness).toContainText('Ball stable · ready for a shot');
  await expect(readiness).toContainText('No compatible metric setup');
  await expect(readiness).toContainText('2 analyzed or queued candidates not saved');
  if (process.env.OPENFLIGHT_SHOT_STAGE_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_SHOT_STAGE_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await expect(player).toBeDisabled();
  await expect(club).toBeEnabled();
  await live.getByRole('button', { name: 'Stop automatic shots' }).click();
  await expect(player).toBeEnabled();
});
