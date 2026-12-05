import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('annotates a hash-bound replay frame with explicit board orientation and a measured dot', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const id = 'a'.repeat(32);
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id,
        frames: [{ index: 0, host_timestamp_ns: 10, driver_sample: null }],
        state: 'complete',
        mode: { width: 640, height: 480 },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/><rect x="140" y="130" width="360" height="240" fill="#555"/><circle cx="330" cy="275" r="8" fill="#eee"/></svg>',
    })
  );
  const origin = [160, 150];
  const right = [480, 150];
  const bottom = [160, 350];
  await page.route('**/api/face-impact/camera-setup/multiview-board-annotation', (route) => {
    expect(route.request().postDataJSON()).toEqual({ id, index: 0, optics_candidate_json: '{}' });
    return route.fulfill({
      json: {
        index: 0,
        frame_sha256: 'b'.repeat(64),
        image_size: [640, 480],
        requires_orientation_confirmation: true,
        board_choices: [
          {
            origin_px: origin,
            positive_x_corner_px: right,
            positive_y_corner_px: bottom,
            board_pixels_px: [origin, right, bottom, [480, 350]],
          },
        ],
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
  await panel.getByLabel('Optics candidate JSON').setInputFiles({
    name: 'optics.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{}'),
  });
  const editor = panel.getByLabel('Annotate saved calibration frames');
  await editor.getByText('Annotate saved calibration frames', { exact: true }).click();
  const detect = editor.getByRole('button', { name: 'Detect board on replay frame 0' });
  await detect.click();
  const confirm = editor.getByLabel('I confirm the physical board origin and both axes');
  const add = editor.getByRole('button', { name: 'Add annotated frame' });
  await expect(confirm).toBeDisabled();
  await editor.getByLabel('Board orientation').selectOption('0');
  await confirm.check();
  await expect(add).toBeDisabled();
  const raw = editor.getByRole('img', { name: 'Raw saved frame for marker annotation' });
  await raw.scrollIntoViewIfNeeded();
  const bounds = await raw.boundingBox();
  if (!bounds) throw new Error('No raw image dimensions');
  await raw.click({ position: { x: (bounds.width * 330) / 640, y: (bounds.height * 275) / 480 } });
  await expect(editor.getByLabel('Clicked marker coordinates')).toContainText('A:');
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await editor.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await add.click();
  await expect(editor.getByText('1 fit frames · 0 held-out frames')).toBeVisible();
  await expect(panel.getByLabel('Evidence source')).toHaveValue('collected');
  await detect.click();
  await expect(editor.getByText('This recorded payload is already in one of the two splits.')).toBeVisible();
  await expect(add).toBeDisabled();
  await editor.getByRole('button', { name: 'Remove frame 0' }).click();
  await expect(editor.getByText('0 fit frames · 0 held-out frames')).toBeVisible();
});
