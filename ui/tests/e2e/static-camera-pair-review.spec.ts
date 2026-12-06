import { expect, test } from '@playwright/test';

test('desktop pairs two independently fitted views without starting a camera or saving a measurement', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.addInitScript(() =>
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    })
  );
  const [aCal, bCal, aClip, bClip] = ['a', 'b', 'c', 'd'].map((x) => x.repeat(32));
  const cameras = [
    { camera_identity: 'fixture-elp', mode: { width: 640, height: 480, pixel_format: 'NV12' } },
    { camera_identity: 'fixture-overhead', mode: { width: 960, height: 720, pixel_format: 'MJPG' } },
  ];
  const side = (id: string) => (id === aCal || id === aClip ? 0 : 1);
  const frameHash = (s: number, index: number) => `${s + 1}${index}`.repeat(32);
  const digest = (s: number) => `${s + 8}`.repeat(64);
  const effects: string[] = [];
  let posted: Record<string, unknown> | undefined;
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/camera-setup\/(start|stop|restore-selected|continuous-live-start|continuous-live-stop)$/.test(path)) {
      effects.push(path);
    }
  });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({ json: { state: 'disabled', enabled: false } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [aCal, bCal, aClip, bClip] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
    const { id } = route.request().postDataJSON();
    return route.fulfill({
      json: {
        id,
        mode: cameras[side(id)].mode,
        identity: { opened: cameras[side(id)].camera_identity },
        state: 'complete',
        capture_purpose: 'optics_checkerboard',
        frames: Array.from({ length: 5 }, (_, index) => ({
          index,
          host_timestamp_ns: index * 1e6,
          driver_sample: null,
          sha256: frameHash(side(id), index),
        })),
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-calibrate', (route) => {
    const { id } = route.request().postDataJSON();
    const s = side(id);
    return route.fulfill({
      json: {
        ...cameras[s],
        recording_id: id,
        candidate_sha256: digest(s),
        geometry: null,
        schema: 'openflight-real-shot-calibration-candidate-v1',
        optics: { fit_rms_px: 0.14, held_out_rms_px: [0.19, 0.21, 0.22] },
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/multiview-board-annotation', (route) => {
    const { id, index } = route.request().postDataJSON();
    const s = side(id);
    const mode = cameras[s].mode;
    return route.fulfill({
      json: {
        index,
        frame_sha256: frameHash(s, index),
        image_size: [mode.width, mode.height],
        board_choices: [{ origin_px: [100, 145], positive_x_corner_px: [340, 140], positive_y_corner_px: [110, 340] }],
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/static-camera-pair-review', (route) => {
    posted = route.request().postDataJSON();
    return route.fulfill({
      json: {
        held_out: [
          { primary_rms_px: 0.17, secondary_rms_px: 0.18 },
          { primary_rms_px: 0.14, secondary_rms_px: 0.21 },
        ],
        physically_validated: false,
        exposure_sync_verified: false,
        eligible_for_live_impact: false,
      },
    });
  });

  await page.goto('/');
  const boardPng = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 640;
    canvas.height = 480;
    const context = canvas.getContext('2d')!;
    context.fillStyle = '#cccccc';
    context.fillRect(0, 0, canvas.width, canvas.height);
    for (let y = 0; y < 6; y++)
      for (let x = 0; x < 8; x++) {
        context.fillStyle = (x + y) % 2 ? '#f5f5f5' : '#151515';
        context.fillRect(60 + x * 40, 100 + y * 40, 40, 40);
      }
    return canvas.toDataURL('image/png').split(',')[1];
  });
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({ contentType: 'image/png', body: Buffer.from(boardPng, 'base64') })
  );
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Replay & recordings' })
    .click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();

  for (const id of [aCal, bCal]) {
    const main = page.getByRole('navigation', { name: 'Face Impact navigation' });
    await main.getByRole('button', { name: 'History & replay' }).click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Replay & recordings' })
      .click();
    await page.getByLabel('Saved recording').selectOption(id);
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
    await main.getByRole('button', { name: 'Settings', exact: true }).click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Calibration', exact: true })
      .click();
    const form = page.getByLabel('Real-shot calibration candidate');
    await form.getByText('Prepare camera and clubface calibration', { exact: true }).click();
    await form.getByLabel('Inner corner columns').fill('7');
    await form.getByLabel('Inner corner rows').fill('5');
    await form.getByLabel('Measured square (mm)').fill('15');
    await form.getByRole('button', { name: 'Find suitable frames and fit optics' }).click();
    await expect(form.getByRole('status')).toContainText('Fit RMS 0.14 px');
  }

  const panel = page.getByLabel('Static overhead camera review');
  await panel.getByText('Review two fixed cameras', { exact: true }).click();
  await panel.getByLabel('Primary optics').selectOption(digest(0));
  await panel.getByLabel('Overhead optics').selectOption(digest(1));
  await panel.getByLabel('Primary recording').selectOption(aClip);
  await panel.getByLabel('Overhead recording').selectOption(bClip);
  const run = panel.getByRole('button', { name: 'Review static camera geometry' });
  await expect(run).toBeDisabled();
  for (let index = 0; index < 5; index++) {
    await panel.getByLabel('Primary frame', { exact: true }).fill(String(index));
    await panel.getByLabel('Overhead frame', { exact: true }).fill(String(index));
    for (const label of ['Primary', 'Overhead']) {
      await panel.getByRole('button', { name: `Read ${label.toLowerCase()} board` }).click();
      await panel.getByRole('combobox', { name: `${label} board order`, exact: true }).selectOption('0');
    }
    await panel.getByLabel('Board stayed still and its labelled corner order matches').check();
    await panel.getByLabel('Pair use').selectOption(index < 3 ? 'fit_pairs' : 'held_out_pairs');
    await panel.getByRole('button', { name: 'Add static pair' }).click();
  }
  await expect(panel.getByText('3 fit pairs · 2 independent check pairs')).toBeVisible();
  await expect(run).toBeDisabled();
  await panel.getByText('I measured the board pitch at its actual print size or screen zoom').click();
  await run.click();
  await expect(panel.getByRole('status')).toContainText('Worst independent cross-camera RMS: 0.210 px');
  expect(posted).toMatchObject({
    id: aClip,
    secondary_id: bClip,
    measured_pitch_confirmed: true,
    held_out_pairs: [3, 4].map((index) => ({
      primary: { recording_id: aClip, frame_sha256: frameHash(0, index), index, orientation_choice: 0 },
      secondary: { recording_id: bClip, frame_sha256: frameHash(1, index), index, orientation_choice: 0 },
    })),
  });
  expect(effects).toEqual([]);
  if (process.env.OPENFLIGHT_STATIC_REVIEW_SCREENSHOT) {
    await panel.getByRole('status').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_REVIEW_SCREENSHOT, type: 'jpeg', quality: 82 });
  }
});
