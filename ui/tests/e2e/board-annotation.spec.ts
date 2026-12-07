import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('keeps first-fit and later marker suggestions separate from clicked and held-out observations', async ({
  page,
}) => {
  test.setTimeout(75_000);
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
        frames: Array.from({ length: 6 }, (_, index) => ({
          index,
          host_timestamp_ns: 10 + index,
          driver_sample: null,
        })),
        state: 'complete',
        mode: { width: 640, height: 480 },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/><rect x="140" y="130" width="360" height="240" fill="#555"/><path d="M317 260h8v8h-8z M336 255h8v8h-8z M321 285h8v8h-8z M343 289h8v8h-8z" fill="#eee"/></svg>',
    })
  );
  const origin = [160, 150];
  const right = [480, 150];
  const bottom = [160, 350];
  await page.route('**/api/face-impact/camera-setup/multiview-board-annotation', (route) => {
    const { index } = route.request().postDataJSON() as { index: number };
    expect(route.request().postDataJSON()).toEqual({ id, index, optics_candidate_json: '{}' });
    return route.fulfill({
      json: {
        index,
        frame_sha256: (index + 1).toString(16).repeat(64),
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
  await page.route('**/api/face-impact/camera-setup/multiview-marker-calibration', (route) => {
    const { annotations } = route.request().postDataJSON();
    expect(annotations.fit_views).toHaveLength(3);
    expect(annotations.validation_views).toHaveLength(2);
    return route.fulfill({
      json: { geometry: { marker_ids: ['A', 'B', 'C', 'D'], marker_quality: [] }, physically_validated: false },
    });
  });
  let requestedInitial = 0;
  await page.route('**/api/face-impact/camera-setup/multiview-marker-bootstrap', (route) => {
    requestedInitial++;
    const data = route.request().postDataJSON();
    expect(data).toMatchObject({
      id,
      anchor: { index: 0, frame_sha256: '1'.repeat(64) },
      rigid_board_attachment_confirmed: true,
      target_fit_views: [
        { index: 1, frame_sha256: '2'.repeat(64) },
        { index: 2, frame_sha256: '3'.repeat(64) },
      ],
    });
    expect(data).not.toHaveProperty('validation_views');
    expect(data.target_fit_views[0]).not.toHaveProperty('marker_pixels_px');
    return route.fulfill({
      json: {
        anchor_index: 0,
        anchor_frame_sha256: '1'.repeat(64),
        physically_validated: false,
        independent_held_out_required: true,
        evidence_class: 'bootstrap_fit_suggestion_requires_review',
        target_frames: [
          { index: 1, frame_sha256: '2'.repeat(64), candidate_pixels_px: [[321, 264]] },
          {
            index: 2,
            frame_sha256: '3'.repeat(64),
            candidate_pixels_px: [[321.37, 264.42]],
            localization_basis: ['original_luma_subpixel_candidate'],
          },
        ],
        suggested_observations: [
          { marker_id: 'A', view_id: '1', candidate_index: 0, pixel_xy: [321, 264] },
          { marker_id: 'A', view_id: '2', candidate_index: 0, pixel_xy: [321.37, 264.42] },
        ],
        abstentions: [['B', 'ambiguous']],
      },
    });
  });
  let requestedSuggestions = 0;
  await page.route('**/api/face-impact/camera-setup/multiview-marker-correspondence', (route) => {
    requestedSuggestions++;
    expect(route.request().postDataJSON()).toMatchObject({
      id,
      anchor_index: 0,
      rigid_board_attachment_confirmed: true,
      target: { index: 5, frame_sha256: '6'.repeat(64), board_pixels_px: [origin, right, bottom, [480, 350]] },
    });
    return route.fulfill({
      json: {
        frame_sha256: '6'.repeat(64),
        matches: [{ marker_id: 'A', candidate_index: 0, pixel_xy: [321.37, 264.42] }],
        localization_basis: ['original_luma_subpixel_candidate'],
        abstentions: [
          ['B', 'ambiguous'],
          ['C', 'missing'],
          ['D', 'missing'],
        ],
        physically_validated: false,
        evidence_class: 'suggested_correspondence_requires_review',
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
  async function clickImage(x: number, y: number) {
    await raw.scrollIntoViewIfNeeded();
    const bounds = await raw.boundingBox();
    if (!bounds) throw new Error('No raw image dimensions');
    await raw.click({ position: { x: (bounds.width * x) / 640, y: (bounds.height * y) / 480 } });
  }
  await clickImage(321, 264);
  await expect(editor.getByLabel('Clicked marker coordinates')).toContainText('A:');
  await add.click();
  await expect(editor.getByText('1 fit frames · 0 held-out frames')).toBeVisible();
  await expect(panel.getByLabel('Evidence source')).toHaveValue('collected');
  await detect.click();
  await expect(editor.getByText('This recorded payload is already in one of the two splits.')).toBeVisible();
  await expect(add).toBeDisabled();
  await editor.getByRole('button', { name: 'Remove frame 0' }).click();
  await expect(editor.getByText('0 fit frames · 0 held-out frames')).toBeVisible();

  const next = page.getByRole('button', { name: 'Next frame', exact: true });
  const previous = page.getByRole('button', { name: 'Previous frame', exact: true });
  await panel.getByLabel('The board was rigidly fixed to the club throughout all views').check();
  await editor.getByText('Suggest markers before the first fit', { exact: true }).click();
  const initial = editor.getByLabel('Suggest markers before the first fit');
  const runFirst = initial.getByRole('button', { name: 'Find first-fit suggestions' });
  const queue = initial.getByRole('button', { name: 'Queue current frame for fit suggestions' });
  const fit = panel.getByRole('button', { name: 'Fit and check multi-view marker candidate' });
  for (let index = 0; index < 5; index++) {
    if (index > 0) await page.getByRole('button', { name: 'Next frame', exact: true }).click();
    await editor.getByRole('button', { name: `Detect board on replay frame ${index}` }).click();
    await editor.getByLabel('Board orientation').selectOption('0');
    await confirm.check();
    await editor.getByLabel('Use this frame for').selectOption(index < 3 ? 'fit_views' : 'validation_views');
    for (const [label, x, y] of [
      ['A', 321, 264],
      ['B', 340, 259],
      ['C', 325, 289],
      ['D', 347, 293],
    ] as const) {
      await editor.getByLabel('Marker to annotate').selectOption(label);
      await clickImage(x, y);
    }
    await add.click();
    if (index !== 0) continue;
    await initial.getByLabel('First-fit anchor').selectOption('1'.repeat(64));
    await expect(runFirst).toBeDisabled();
    for (const target of [1, 2]) {
      await next.click();
      await editor.getByRole('button', { name: `Detect board on replay frame ${target}` }).click();
      await editor.getByLabel('Board orientation').selectOption('0');
      await expect(queue).toBeDisabled();
      await confirm.check();
      await queue.click();
      await expect(queue).toBeDisabled();
    }
    await runFirst.click();
    await expect(editor.getByRole('status')).toContainText('Suggested matches: 1 · 3 unresolved');
    await expect(editor.getByRole('option', { name: 'Held-out validation' })).toHaveAttribute('disabled', '');
    await expect(editor.getByLabel('Clicked marker coordinates').locator('li')).toHaveCount(0);
    await expect(add).toBeDisabled();
    await expect(fit).toBeDisabled();
    const proposal = editor.getByRole('button', { name: 'Confirm suggested A (subpixel candidate)' });
    await proposal.click();
    await expect(editor.getByLabel('Clicked marker coordinates')).toContainText('A: 321.4, 264.4 px');
    await expect(proposal).toBeDisabled();
    await expect(editor.getByRole('option', { name: 'Held-out validation' })).toHaveAttribute('disabled', '');
    if (process.env.OPENFLIGHT_FIRST_FIT_SCREENSHOT) {
      await page.setViewportSize({ width: 1024, height: 900 });
      await editor.getByLabel('Confirm visible first-fit suggestions').screenshot({
        path: process.env.OPENFLIGHT_FIRST_FIT_SCREENSHOT,
        type: 'jpeg',
      });
      await page.setViewportSize({ width: 800, height: 480 });
    }
    await editor.getByRole('button', { name: 'Remove marker A' }).click();
    await expect(editor.getByLabel('Clicked marker coordinates').locator('li')).toHaveCount(0);
    // The same payload may not be reclassified by importing annotations during this review.
    await panel.getByLabel('View annotations JSON').setInputFiles({
      name: 'recording-review.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify({ fit_views: [], validation_views: [{ frame_sha256: '2'.repeat(64) }] })),
    });
    await fit.click();
    await expect(panel.getByRole('alert')).toContainText('model-assisted view from this review');
    await panel.getByLabel('Evidence source').selectOption('collected');
    await previous.click();
    await previous.click();
  }
  expect(requestedInitial).toBe(1);
  await panel.getByRole('button', { name: 'Fit and check multi-view marker candidate' }).click();
  await expect(panel.getByText(/4 candidate markers/)).toBeVisible();
  await page.getByRole('button', { name: 'Next frame', exact: true }).click();
  await editor.getByRole('button', { name: 'Detect board on replay frame 5' }).click();
  await editor.getByLabel('Board orientation').selectOption('0');
  await editor.getByLabel('Confirmed marker anchor').selectOption('1'.repeat(64));
  const suggest = editor.getByRole('button', { name: 'Suggest marker identities' });
  await expect(suggest).toBeDisabled();
  await confirm.check();
  await suggest.click();
  await expect(editor.getByRole('status')).toContainText('Suggested matches: 1 · 3 unresolved');
  await expect(editor.getByLabel('Clicked marker coordinates').locator('li')).toHaveCount(0);
  await expect(add).toBeDisabled();
  await expect(editor.getByLabel('Use this frame for')).toHaveValue('fit_views');
  await expect(editor.getByRole('option', { name: 'Held-out validation' })).toHaveAttribute('disabled', '');
  await expect(editor.getByText('This reviewed frame is not independent held-out evidence.')).toBeVisible();
  const targetReview = editor.getByLabel('Confirm visible marker matches');
  const useCenter = targetReview.getByRole('button', { name: 'Confirm visible A (subpixel candidate)' });
  await expect(useCenter).toBeEnabled();
  if (process.env.OPENFLIGHT_TARGET_SUBPIXEL_SCREENSHOT)
    await targetReview.screenshot({ path: process.env.OPENFLIGHT_TARGET_SUBPIXEL_SCREENSHOT, type: 'jpeg' });
  await useCenter.click();
  const coordinates = editor.getByLabel('Clicked marker coordinates');
  await expect(coordinates).toContainText('A: 321.4, 264.4 px');
  await expect(useCenter).toBeDisabled();
  await editor.getByRole('button', { name: 'Remove marker A' }).click();
  await expect(coordinates.locator('li')).toHaveCount(0);
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await page.setViewportSize({ width: 1024, height: 900 });
    await raw.locator('..').screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
    await page.setViewportSize({ width: 800, height: 480 });
  }
  await editor.getByRole('button', { name: 'Detect board on replay frame 5' }).click();
  await editor.getByLabel('Board orientation').selectOption('0');
  await confirm.check();
  await expect(editor.getByText('This reviewed frame is not independent held-out evidence.')).toBeVisible();
  await clickImage(322, 263);
  await expect(editor.getByLabel('Clicked marker coordinates')).toContainText('A:');
  await add.click();
  await expect(editor.getByText('4 fit frames · 2 held-out frames')).toBeVisible();
  expect(requestedSuggestions).toBe(1);
});
