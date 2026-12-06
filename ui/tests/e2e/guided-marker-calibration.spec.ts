import { expect, test } from '@playwright/test';

test('guides fitting and independent views without confirming or saving observations automatically', async ({
  page,
}) => {
  const id = 'a'.repeat(32);
  const digest = (index: number) => String(index + 1).repeat(64);
  const fit = [0, 2, 4];
  const checks = [1, 3];
  const requests: number[] = [];
  let wrongReceipt = true;
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
    });
  });
  const reply = (route: import('@playwright/test').Route, json: unknown) => route.fulfill({ json });
  await page.route('**/camera-setup/continuous-status', (route) => reply(route, { recording: null }));
  await page.route('**/camera-setup/continuous-list', (route) => reply(route, { recordings: [id] }));
  await page.route('**/camera-setup/continuous-open', (route) =>
    reply(route, {
      id,
      state: 'complete',
      mode: { width: 640, height: 480 },
      frames: [...fit, ...checks].sort().map((index) => ({ index, host_timestamp_ns: index, sha256: digest(index) })),
    })
  );
  await page.route('**/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/><g fill="#e8e8e8"><circle cx="110" cy="125" r="3"/><circle cx="170" cy="127" r="3"/><circle cx="220" cy="137" r="3"/><circle cx="245" cy="139" r="3"/></g></svg>',
    })
  );
  await page.route('**/camera-setup/multiview-suggest-views', (route) =>
    reply(route, {
      fit_views: fit.map((index) => ({ index, frame_sha256: digest(index) })),
      validation_views: checks.map((index) => ({ index, frame_sha256: digest(index) })),
    })
  );
  await page.route('**/camera-setup/multiview-board-annotation', (route) => {
    const { index } = route.request().postDataJSON() as { index: number };
    requests.push(index);
    return reply(route, {
      index,
      frame_sha256: index === 2 && wrongReceipt ? 'f'.repeat(64) : digest(index),
      image_size: [640, 480],
      requires_orientation_confirmation: true,
      board_choices: [
        {
          origin_px: [160, 150],
          positive_x_corner_px: [480, 150],
          positive_y_corner_px: [160, 350],
          board_pixels_px: [
            [160, 150],
            [480, 150],
            [160, 350],
            [480, 350],
          ],
        },
      ],
    });
  });

  let staleAnchor = true;
  await page.route('**/camera-setup/multiview-marker-anchor-pixels', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      id,
      frame: { index: 0, frame_sha256: digest(0) },
    });
    return reply(route, {
      index: 0,
      frame_sha256: staleAnchor ? digest(4) : digest(0),
      image_size: [640, 480],
      evidence_class: 'visible_candidate_requires_review',
      unlabelled_pixels_px: [
        [110, 125],
        [170, 127],
        [220, 137],
        [245, 139],
      ],
    });
  });

  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'History & Replay' }).click();
  const section = page.getByRole('navigation', { name: 'Face Impact section' });
  await section.getByRole('button', { name: 'Replay & Recordings' }).click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await nav.getByRole('button', { name: 'Settings' }).click();
  await section.getByRole('button', { name: 'Calibration' }).click();
  const review = page.getByLabel('Multi-view marker calibration');
  await review.getByText('Review multi-view marker geometry').click();
  await review.getByLabel('Optics candidate JSON').setInputFiles({
    name: 'synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{}'),
  });
  await review.getByLabel('The board was rigidly fixed').check();
  const annotation = review.getByLabel('Annotate saved calibration frames');
  await annotation.getByText('Annotate saved calibration frames', { exact: true }).click();
  await annotation.getByRole('button', { name: 'Suggest three fitting and two independent check frames' }).click();
  const fitButton = review.getByRole('button', { name: 'Fit and check multi-view marker candidate' });
  const save = annotation.getByRole('button', { name: 'Add annotated frame' });
  const annotate = async (index: number, labels = ['A', 'B', 'C', 'D']) => {
    await expect(annotation.getByText(`Annotation frame: ${index}`)).toBeVisible();
    await expect(save).toBeDisabled();
    await expect(annotation.getByLabel('Board orientation')).toHaveValue('');
    await annotation.getByLabel('Board orientation').selectOption('0');
    await annotation.getByLabel('I confirm the physical board origin').check();
    const image = annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' });
    const findReflections = annotation.getByRole('button', { name: 'Find visible reflections' });
    if (index === 0) {
      await findReflections.click();
      await expect(annotation.getByRole('alert')).toContainText('did not match the selected original frame');
      await expect(save).toBeDisabled();
      staleAnchor = false;
      await findReflections.click();
      await expect(annotation.getByText('4 unlabelled reflections.', { exact: false })).toBeVisible();
      await expect(save).toBeDisabled();
      await annotation.getByRole('button', { name: 'Confirm A at reflection 1', exact: true }).click();
      await expect(annotation.getByRole('button', { name: 'Confirm A at reflection 2', exact: true })).toBeDisabled();
      await annotation.getByLabel('Marker to annotate').selectOption('B');
      await expect(annotation.getByRole('button', { name: 'Confirm B at reflection 1', exact: true })).toBeDisabled();
      if (process.env.OPENFLIGHT_ANCHOR_CANDIDATE_SCREENSHOT) {
        await image.locator('..').screenshot({
          path: process.env.OPENFLIGHT_ANCHOR_CANDIDATE_SCREENSHOT,
          type: 'jpeg',
          quality: 76,
        });
      }
    } else await expect(findReflections).toHaveCount(0);
    for (const [offset, label] of labels.entries()) {
      if (index === 0 && label === 'A') continue;
      await annotation.getByLabel('Marker to annotate').selectOption(label);
      await image.click({ position: { x: 120 + 20 * offset, y: 120 + 10 * (offset % 2) } });
    }
    await save.click();
  };
  if (process.env.OPENFLIGHT_GUIDED_CALIBRATION_SCREENSHOT) {
    await expect(annotation.getByText('Annotation frame: 0')).toBeVisible();
    const plan = annotation.getByRole('group', { name: 'Guided calibration frames' });
    await plan.getByRole('status').evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await plan.screenshot({ path: process.env.OPENFLIGHT_GUIDED_CALIBRATION_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  await annotate(0);
  await expect(annotation.getByRole('alert')).toContainText('did not match the selected frame');
  await expect(annotation.getByText('1 fit frames · 0 held-out frames')).toBeVisible();
  expect(requests).toEqual([0, 2]);
  wrongReceipt = false;
  await annotation.getByRole('button', { name: 'Fit frame 2', exact: true }).click();
  await annotate(2);
  await annotate(4);
  await annotate(1);
  await expect(fitButton).toBeDisabled();
  await annotate(3, ['A', 'B', 'C']);
  await expect(annotation.getByText('3 fit frames · 2 held-out frames')).toBeVisible();
  await expect(annotation.getByText('All five views reviewed. Run the separate fit and check.')).toBeVisible();
  await expect(fitButton).toBeDisabled();
  const evidence = review.getByRole('region', { name: 'Marker evidence before fitting' });
  await expect(evidence.getByText('D: 3 fit · 1 check. Needs 1 more check.')).toBeVisible();
  if (process.env.OPENFLIGHT_MARKER_EVIDENCE_SCREENSHOT) {
    await evidence.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await evidence.screenshot({ path: process.env.OPENFLIGHT_MARKER_EVIDENCE_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  await annotation.getByRole('button', { name: 'Edit frame 3', exact: true }).click();
  await expect(annotation.getByText('Editing the saved observations for frame 3.')).toBeVisible();
  const coordinates = annotation.getByRole('list', { name: 'Clicked marker coordinates' });
  await expect(coordinates.getByRole('listitem')).toHaveCount(3);
  await expect(annotation.getByLabel('Use this frame for')).toHaveValue('validation_views');
  await expect(annotation.getByLabel('Use this frame for')).toBeDisabled();
  await expect(annotation.getByLabel('I confirm the physical board origin')).toBeChecked();
  await expect(fitButton).toBeDisabled();
  await annotation.getByLabel('Marker to annotate').selectOption('D');
  await annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' }).click({
    position: { x: 190, y: 145 },
  });
  await expect(fitButton).toBeDisabled();
  await annotation.getByRole('button', { name: 'Cancel correction' }).click();
  await expect(evidence.getByText('D: 3 fit · 1 check. Needs 1 more check.')).toBeVisible();
  await annotation.getByRole('button', { name: 'Edit frame 3', exact: true }).click();
  await expect(coordinates.getByRole('listitem')).toHaveCount(3);
  await annotation.getByLabel('Marker to annotate').selectOption('D');
  await annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' }).click({
    position: { x: 190, y: 145 },
  });
  await annotation.getByRole('button', { name: 'Save corrected frame' }).click();
  await expect(evidence.getByText('D: 3 fit · 2 check.')).toBeVisible();
  await expect(fitButton).toBeEnabled();
  expect(requests).toEqual([0, 2, 2, 4, 1, 3, 3, 3]);
});
