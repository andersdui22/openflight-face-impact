import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('multi-view calibration requires attached-board confirmation and labels output as a candidate', async ({
  page,
}) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const id = 'a'.repeat(32);
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: { id, frames: [], state: 'complete', mode: { width: 640, height: 480 } },
    })
  );
  const ids = ['heel-top', 'heel-low', 'toe-top', 'toe-low'];
  await page.route('**/api/face-impact/camera-setup/multiview-marker-calibration', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ id, rigid_board_attachment_confirmed: true });
    return route.fulfill({
      json: {
        geometry: {
          marker_ids: ids,
          marker_xyz_board_mm: [
            [12, 8, 3],
            [12, 28, 4],
            [46, 8, 4],
            [46, 28, 3],
          ],
          marker_quality: ids.map((marker_id, index) => ({
            marker_id,
            held_out_max_error_px: 0.42,
            max_ray_angle_deg: 16,
            ...(index === 0 && { board_depth_response_mm_per_px: 2.85 }),
          })),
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
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  const panel = page.getByLabel('Multi-view marker calibration');
  await panel.getByText('Review multi-view marker geometry').click();
  const fit = panel.getByRole('button', { name: 'Fit and check multi-view marker candidate' });
  for (const [label, name] of [
    ['Optics candidate JSON', 'optics.json'],
    ['View annotations JSON', 'observations.json'],
  ]) {
    await panel.getByLabel(label).setInputFiles({
      name,
      mimeType: 'application/json',
      buffer: Buffer.from('{}'),
    });
  }
  await expect(fit).toBeDisabled();
  await panel.getByLabel('The board was rigidly fixed').check();
  await fit.click();
  await expect(panel.getByRole('status')).toContainText('No face origin, surface');
  await expect(panel.getByText(/heel-top: 12.00/)).toContainText('held-out error at most 0.42 px');
  await expect(panel.getByText(/heel-top: 12.00/)).toContainText('board-depth sensitivity 2.85 mm/px');
  await expect(panel.getByText(/heel-low: 12.00/)).not.toContainText('board-depth sensitivity');
  await expect(panel.getByText(/not measure physical accuracy/)).toBeVisible();
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await panel.getByLabel('The board was rigidly fixed').uncheck();
  await expect(panel.getByRole('button', { name: 'Download marker candidate JSON' })).toHaveCount(0);
});
