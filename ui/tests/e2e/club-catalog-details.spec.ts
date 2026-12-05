import { expect, test } from '@playwright/test';

const calibration = JSON.stringify({ fixture: 'opaque saved optics' });
const reference = [
  [110, 75],
  [150, 75],
  [106, 105],
  [154, 105],
];

test('club details can be edited without camera access or changing saved calibration', async ({ page }) => {
  await page.addInitScript(
    ({ calibration, reference }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      const key = 'openflight.face-impact.player-club-profiles.v2';
      if (!localStorage.getItem(key))
        localStorage.setItem(
          key,
          JSON.stringify({
            players: [{ id: 'default', name: 'Example player' }],
            profiles: [
              {
                id: 'loaded-8i',
                playerId: 'default',
                club: 'Example 8 iron',
                reference_px: reference,
                camera_identity: 'previous-device',
                mode: { width: 640, height: 480 },
                calibration_json: calibration,
              },
            ],
          })
        );
    },
    { calibration, reference }
  );
  async function openLibrary() {
    await page
      .getByRole('navigation', { name: 'Face Impact navigation' })
      .getByRole('button', { name: 'My clubs', exact: true })
      .click();
    await expect(page.getByRole('heading', { name: 'Club library', level: 1 })).toBeVisible();
  }
  await page.goto('/');
  await openLibrary();
  await page.getByLabel('Saved clubs for a different or disconnected camera').selectOption('loaded-8i');
  await page.getByLabel('Manufacturer', { exact: true }).fill('Example');
  await page.getByLabel('Model', { exact: true }).fill('Model M');
  await page.getByLabel('Club type', { exact: true }).selectOption('iron');
  await page.getByLabel('Club number or loft label').fill('8');
  await page.getByRole('button', { name: 'Save club details', exact: true }).click();
  await expect(page.getByText('Club details saved. The calibration was not changed.')).toBeVisible();
  await page.reload();
  await openLibrary();
  await page.getByLabel('Saved clubs for a different or disconnected camera').selectOption('loaded-8i');
  await expect(page.getByLabel('Manufacturer', { exact: true })).toHaveValue('Example');
  await expect(page.getByLabel('Club type', { exact: true })).toHaveValue('iron');
  const saved = await page.evaluate(
    () => JSON.parse(localStorage.getItem('openflight.face-impact.player-club-profiles.v2')!).profiles[0]
  );
  expect(saved).toMatchObject({
    calibration_json: calibration,
    reference_px: reference,
    club_details: { manufacturer: 'Example', model: 'Model M', club_type: 'iron', number: '8' },
  });
  if (process.env.OPENFLIGHT_CLUB_DETAILS_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.getByText('Club details (optional)').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_CLUB_DETAILS_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
});
