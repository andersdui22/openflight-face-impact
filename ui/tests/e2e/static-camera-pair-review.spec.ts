import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

test('desktop pairs two independently fitted views without starting a camera or saving a measurement', async ({
  page,
}) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.addInitScript(() =>
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    })
  );
  const [aCal, bCal, aClip, bClip, aBall, bBall] = ['a', 'b', 'c', 'd', 'e', 'f'].map((x) => x.repeat(32));
  const cameras = [
    { camera_identity: 'fixture-elp', mode: { width: 640, height: 480, pixel_format: 'NV12' } },
    { camera_identity: 'fixture-overhead', mode: { width: 960, height: 720, pixel_format: 'MJPG' } },
  ];
  const side = (id: string) => (id === aCal || id === aClip || id === aBall ? 0 : 1);
  const frameHash = (s: number, index: number) => `${s + 1}${index}`.repeat(32);
  const digest = (s: number) => `${s + 8}`.repeat(64);
  const effects: string[] = [];
  let posted: Record<string, unknown> | undefined;
  let rejectOriginal = false;
  let changedOptics = false;
  let reviewCount = 0;
  let fitCount = 0;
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
    route.fulfill({ json: { recordings: [aCal, bCal, aClip, bClip, aBall, bBall] } })
  );
  const catalogues: string[] = [];
  await page.route('**/api/face-impact/camera-setup/static-camera-board-clips', (route) => {
    const { optics_candidate_json: candidate } = route.request().postDataJSON();
    const id = JSON.parse(candidate).camera_identity;
    catalogues.push(id);
    return route.fulfill({ json: { recordings: id === cameras[0].camera_identity ? [aClip] : [bClip] } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
    const { id } = route.request().postDataJSON();
    return route.fulfill({
      json: {
        id,
        mode: cameras[side(id)].mode,
        identity: { opened: cameras[side(id)].camera_identity },
        state: 'complete',
        capture_purpose: [aBall, bBall].includes(id) ? null : 'optics_checkerboard',
        frames: Array.from({ length: 6 }, (_, index) => ({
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
    fitCount++;
    return route.fulfill({
      json: {
        ...cameras[s],
        recording_id: id,
        candidate_sha256: digest(s),
        geometry: null,
        schema: 'openflight-real-shot-calibration-candidate-v1',
        optics: {
          fit_rms_px: changedOptics ? 0.15 : 0.14,
          held_out_rms_px: [0.19, 0.21, 0.22],
          camera_matrix: [
            [700, 0, cameras[s].mode.width / 2],
            [0, 680, cameras[s].mode.height / 2],
            [0, 0, 1],
          ],
          distortion: [0, 0, 0, 0, 0],
        },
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
  const hintRequests: number[][] = [];
  await page.route('**/api/face-impact/camera-setup/static-camera-board-frame', (route) => {
    const { id, exclude_frame_indexes: excluded, optics_candidate_json: candidate } = route.request().postDataJSON();
    expect(id).toBe(aClip);
    expect(JSON.parse(candidate).camera_identity).toBe(cameras[0].camera_identity);
    hintRequests.push(excluded);
    const index = [0, 1, 2, 3, 4].find((item) => !excluded.includes(item))!;
    return route.fulfill({
      json: {
        status: 'visible_board_hint_requires_review',
        recording_id: id,
        index,
        frame_sha256: frameHash(0, index),
        physically_validated: false,
        requires_orientation_confirmation: true,
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/static-camera-pair-review', (route) => {
    posted = route.request().postDataJSON();
    reviewCount++;
    if (rejectOriginal) return route.fulfill({ status: 422, json: { error: 'Original frame hash changed.' } });
    return route.fulfill({
      json: {
        ...(posted?.stationary_ball_check
          ? {
              stationary_ball_check: {
                parallax_deg: 7.83,
                max_center_delta_mm: 3.24,
                shared_center_rim: { supported_by_both: false },
                physically_validated: false,
                eligible_for_live_impact: false,
                exposure_sync_verified: false,
              },
            }
          : {}),
        ...(posted?.include_fit_sensitivity && {
          fit_sensitivity: {
            status: 'assessed',
            attempted: 4,
            supported: 4,
            unresolved_pair_ids: [],
            max_secondary_center_delta_mm: 0.86,
            max_relative_rotation_delta_deg: 0.074,
          },
          holdout_sensitivity: {
            checked_subsets: 4,
            passing_subsets: 3,
            failing_omission_ids: ['static-pair-3'],
          },
        }),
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
  const ballPng = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 640;
    canvas.height = 480;
    const context = canvas.getContext('2d')!;
    context.fillStyle = '#222';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = '#ccc';
    context.beginPath();
    context.arc(246, 322, 59, 0, 2 * Math.PI);
    context.fill();
    return canvas.toDataURL('image/png').split(',')[1];
  });
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/png',
      body: Buffer.from([aBall, bBall].includes(route.request().postDataJSON().id) ? ballPng : boardPng, 'base64'),
    })
  );
  async function fitBothOptics(save = false) {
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
      await expect(form.getByRole('status')).toContainText(changedOptics ? 'Fit RMS 0.15 px' : 'Fit RMS 0.14 px');
      if (save) {
        const saveOptics = form.getByRole('button', { name: 'Save optics for static camera review' });
        if (id === bCal && process.env.OPENFLIGHT_STATIC_OPTICS_SCREENSHOT) {
          await saveOptics.evaluate((element) => element.scrollIntoView({ block: 'center' }));
          await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_OPTICS_SCREENSHOT, type: 'jpeg', quality: 72 });
        }
        await saveOptics.click();
        await expect(form.getByText('Optics saved independently for static review')).toBeVisible();
      }
    }
  }
  await fitBothOptics();

  const panel = page.getByLabel('Static overhead camera review');
  await panel.getByText('Review two fixed cameras', { exact: true }).click();
  await panel.getByLabel('Primary optics').selectOption(digest(0));
  await panel.getByLabel('Overhead optics').selectOption(digest(1));
  await expect(panel.getByLabel('Primary recording').locator('option')).toHaveText([
    'Select a saved checkerboard clip',
    aClip,
  ]);
  await expect(panel.getByLabel('Overhead recording').locator('option')).toHaveText([
    'Select a saved checkerboard clip',
    bClip,
  ]);
  const countPrimaryCatalogues = () => catalogues.filter((id) => id === cameras[0].camera_identity).length;
  const beforeRefresh = countPrimaryCatalogues();
  await panel.getByRole('button', { name: 'Refresh primary clips' }).click();
  await expect.poll(countPrimaryCatalogues).toBe(beforeRefresh + 1);
  await panel.getByLabel('Primary recording').selectOption(aClip);
  await panel.getByLabel('Overhead recording').selectOption(bClip);
  const run = panel.getByRole('button', { name: 'Review static camera geometry' });
  await expect(run).toBeDisabled();
  for (let index = 0; index < 5; index++) {
    await panel.getByLabel('Primary frame', { exact: true }).fill(String(index));
    await panel.getByLabel('Overhead frame', { exact: true }).fill(String(index));
    for (const label of ['Primary', 'Overhead']) {
      const auto = label === 'Primary' && index < 2;
      if (auto) await panel.getByLabel('Primary frame', { exact: true }).fill('4');
      const action = auto ? 'Find unused primary board frame' : `Read ${label.toLowerCase()} board`;
      await panel.getByRole('button', { name: action }).click();
      const order = panel.getByRole('combobox', { name: `${label} board order`, exact: true });
      await expect(order).toHaveValue('');
      if (auto) {
        await expect(panel.getByLabel('Primary frame', { exact: true })).toHaveValue(String(index));
        if (index === 1 && process.env.OPENFLIGHT_STATIC_BOARD_FRAME_SCREENSHOT)
          await panel.getByRole('group', { name: 'Primary', exact: true }).screenshot({
            path: process.env.OPENFLIGHT_STATIC_BOARD_FRAME_SCREENSHOT,
            type: 'jpeg',
          });
      }
      await order.selectOption('0');
    }
    await panel.getByLabel('Board stayed still and its labelled corner order matches').check();
    await panel.getByLabel('Pair use').selectOption(index < 3 ? 'fit_pairs' : 'held_out_pairs');
    await panel.getByRole('button', { name: 'Add static pair' }).click();
  }
  expect(hintRequests).toEqual([[], [0]]);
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
  const measuredSquare = panel.getByLabel('Measured square size for this static board');
  const pitchConfirmation = panel.getByText('I measured the board pitch at its actual print size or screen zoom');
  expect(posted).not.toHaveProperty('board_square_size_mm');
  await measuredSquare.fill('20');
  await expect(run).toBeDisabled();
  await expect(panel.getByText('Worst independent cross-camera RMS:', { exact: false })).toHaveCount(0);
  await pitchConfirmation.click();
  await run.click();
  await expect(panel.getByRole('status')).toContainText('Worst independent cross-camera RMS: 0.210 px');
  expect(posted).toMatchObject({ board_square_size_mm: 20, measured_pitch_confirmed: true });
  const independentPairs = posted?.held_out_pairs;
  const sensitivity = panel.getByLabel('Check sensitivity to individual fitting pairs');
  await expect(sensitivity).toBeDisabled({ timeout: 5000 });
  for (const label of ['Primary', 'Overhead']) {
    await panel.getByLabel(`${label} frame`, { exact: true }).fill('5');
    await panel.getByRole('button', { name: `Read ${label.toLowerCase()} board` }).click();
    await panel.getByRole('combobox', { name: `${label} board order`, exact: true }).selectOption('0');
  }
  await panel.getByLabel('Board stayed still and its labelled corner order matches').check();
  await panel.getByLabel('Pair use').selectOption('fit_pairs');
  await panel.getByRole('button', { name: 'Add static pair' }).click();
  await sensitivity.check();
  await run.click();
  const sensitivityResult = panel.getByLabel('Static fitting-view sensitivity');
  await expect(sensitivityResult).toContainText('4 of 4 subsets');
  await expect(sensitivityResult).toContainText('0.86 mm');
  await expect(sensitivityResult).toContainText('not physical uncertainty or timing');
  await expect(sensitivityResult).toContainText('3 of 4 fitted alternatives passed the same independent board checks');
  await expect(sensitivityResult).toContainText('Independent checks failed when omitting: fit pair 3');
  expect(posted?.held_out_pairs).toEqual(independentPairs);
  expect(posted?.include_fit_sensitivity).toBe(true);
  if (process.env.OPENFLIGHT_STATIC_FIT_SENSITIVITY_SCREENSHOT) {
    await sensitivityResult.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: process.env.OPENFLIGHT_STATIC_FIT_SENSITIVITY_SCREENSHOT,
      type: 'jpeg',
      quality: 72,
    });
  }

  const stationary = panel.getByLabel('Stationary ball depth cross-check');
  await stationary.getByText('Cross-check stationary ball depth', { exact: true }).click();
  const checkButton = stationary.getByRole('button', { name: 'Review stationary ball depth' });
  await expect(checkButton).toBeDisabled();
  for (const [label, id] of [
    ['Primary ball', aBall],
    ['Overhead ball', bBall],
  ]) {
    await stationary.getByLabel(label + ' recording').selectOption(id);
    await stationary.getByRole('button', { name: 'Open ' + label.toLowerCase() + ' frame' }).click();
    const image = stationary.getByRole('img', { name: label + ' original' });
    await image.click({ position: { x: 130, y: 170 } });
    await image.click({ position: { x: 164, y: 170 } });
  }
  await stationary.getByLabel('Measured ball radius').fill('21.35');
  await expect(checkButton).toBeDisabled();
  await stationary.getByLabel('Same ball stayed still').check();
  await checkButton.click();
  await expect(stationary.getByRole('status')).toContainText('Depth proposals differed by at most 3.2 mm');
  await expect(stationary.getByRole('status')).toContainText(
    'The proposed common centre is not supported by both original contours.'
  );
  if (process.env.OPENFLIGHT_STATIC_SHARED_RIM_SCREENSHOT)
    await stationary.getByRole('status').screenshot({
      path: process.env.OPENFLIGHT_STATIC_SHARED_RIM_SCREENSHOT,
      type: 'jpeg',
    });
  expect(posted?.stationary_ball_check).toMatchObject({
    measured_ball_radius_mm: 21.35,
    same_unmoved_ball_confirmed: true,
    primary: { recording_id: aBall, frame_sha256: frameHash(0, 0), index: 0 },
    secondary: { recording_id: bBall, frame_sha256: frameHash(1, 0), index: 0 },
  });
  if (process.env.OPENFLIGHT_STATIC_BALL_SCREENSHOT) {
    await stationary.getByRole('status').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_BALL_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  await stationary.getByLabel('Measured ball radius').fill('');
  await expect(checkButton).toBeDisabled();
  await expect(stationary.getByRole('status')).toHaveCount(0);
  expect(effects).toEqual([]);
  if (process.env.OPENFLIGHT_STATIC_REVIEW_SCREENSHOT) {
    await panel.getByRole('status').first().scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_REVIEW_SCREENSHOT, type: 'jpeg', quality: 82 });
  }
  await panel.getByRole('button', { name: 'Save static review references' }).click();
  await expect(panel.getByText('Saved the reviewed frame references on this computer.')).toBeVisible();
  const saved = await page.evaluate(() =>
    JSON.parse(localStorage.getItem('openflight.face-impact.static-camera-review-draft.v1')!)
  );
  expect(Object.keys(saved).sort()).toEqual(['groups', 'primary', 'secondary', 'version']);
  expect(saved.groups.held_out_pairs).toEqual(posted?.held_out_pairs);
  expect(saved.primary).toMatchObject({
    candidate: digest(0),
    serialized_sha256: expect.stringMatching(/^[a-f0-9]{64}$/),
  });
  await page.reload();
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Calibration' })
    .click();
  await panel.getByText('Review two fixed cameras', { exact: true }).click();
  const resume = panel.getByRole('button', { name: 'Resume saved static review' });
  await resume.click();
  await expect(panel.getByRole('alert')).toContainText('Load the original two saved optics');
  const before = reviewCount;
  changedOptics = true;
  await fitBothOptics();
  await resume.click();
  await expect(panel.getByRole('alert')).toContainText('saved optics no longer match');
  expect(reviewCount).toBe(before);
  changedOptics = false;
  await fitBothOptics(true);
  const backupPanel = page.getByLabel('Static camera optics backup');
  await backupPanel.getByText('Back up static camera optics', { exact: true }).click();
  const download = page.waitForEvent('download');
  await backupPanel.getByRole('button', { name: 'Export static optics backup' }).click();
  const transfer = await download;
  expect(transfer.suggestedFilename()).toBe('OpenFlight-Static-Camera-Optics.json');
  const bytes = await readFile(await transfer.path());
  const file = { name: transfer.suggestedFilename(), mimeType: 'application/json', buffer: bytes };
  const doc = JSON.parse(bytes.toString());
  expect(Object.keys(doc).sort()).toEqual(['optics', 'schema']);
  expect(doc.optics.map((row: { candidate_sha256: string }) => row.candidate_sha256)).toEqual([digest(0), digest(1)]);
  await backupPanel.getByLabel('Preview static optics backup').setInputFiles(file);
  await expect(backupPanel.getByRole('status')).toContainText('0 new optics fits · 2 already saved');
  await expect(backupPanel.getByRole('button', { name: 'Add new static optics fits' })).toBeDisabled();

  // An empty standalone inventory simulates open installation without changing any shot or club data.
  await page.evaluate(() => localStorage.removeItem('openflight.face-impact.static-review-optics.v1'));
  const oldFits = fitCount;
  await page.reload();
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Calibration' })
    .click();
  await backupPanel.getByText('Back up static camera optics', { exact: true }).click();
  const input = backupPanel.getByLabel('Preview static optics backup');
  await input.setInputFiles(file);
  await expect(backupPanel.getByRole('status')).toContainText(
    '2 new optics fits · 0 already saved. No changes written.'
  );
  expect(await page.evaluate(() => localStorage.getItem('openflight.face-impact.static-review-optics.v1'))).toBeNull();
  if (process.env.OPENFLIGHT_STATIC_OPTICS_BACKUP_SCREENSHOT) {
    await backupPanel.getByRole('status').evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_OPTICS_BACKUP_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await backupPanel.getByRole('button', { name: 'Add new static optics fits' }).click();
  await expect(backupPanel.getByRole('status')).toContainText(
    'Added 2 static optics fits without replacing existing data.'
  );
  await panel.getByText('Review two fixed cameras', { exact: true }).click();
  for (const candidate of [digest(0), digest(1)]) {
    await expect(panel.getByLabel('Primary optics').locator(`option[value="${candidate}"]`)).toHaveCount(1);
  }
  await resume.click();
  expect(fitCount).toBe(oldFits);
  expect(reviewCount).toBe(before);
  await expect(panel.getByText('References restored.', { exact: false })).toBeVisible();
  if (process.env.OPENFLIGHT_STATIC_DRAFT_SCREENSHOT) {
    await panel
      .getByText('Review two fixed cameras', { exact: true })
      .evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_STATIC_DRAFT_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await expect(panel.getByText('4 fit pairs · 2 independent check pairs')).toBeVisible();
  await expect(panel.getByText('Worst independent cross-camera RMS:', { exact: false })).toHaveCount(0);
  await expect(run).toBeDisabled();
  await panel.getByText('I measured the board pitch at its actual print size or screen zoom').click();
  await expect(run).toBeDisabled();
  await panel.getByRole('button', { name: 'Confirm saved board pairs had matching order and stillness' }).click();
  expect(reviewCount).toBe(before);
  rejectOriginal = true;
  await run.click();
  await expect(panel.getByRole('alert')).toContainText('Original frame hash changed');
  await expect(panel.getByText('Worst independent cross-camera RMS:', { exact: false })).toHaveCount(0);
  rejectOriginal = false;
  await run.click();
  await expect(panel.getByText('Worst independent cross-camera RMS: 0.210 px', { exact: false })).toBeVisible();
  expect(reviewCount).toBe(before + 2);
  expect(posted?.fit_pairs).toEqual(saved.groups.fit_pairs);
  async function openCalibrationRecording(clip: string) {
    await page
      .getByRole('navigation', { name: 'Face Impact navigation' })
      .getByRole('button', { name: 'History & replay' })
      .click();
    const section = page.getByRole('navigation', { name: 'Face Impact section' });
    await section.getByRole('button', { name: 'Replay & recordings' }).click();
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
    await page.getByLabel('Saved recording').selectOption(clip);
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
    await page.getByRole('button', { name: 'Settings', exact: true }).click();
    await section.getByRole('button', { name: 'Calibration' }).click();
    const review = page.getByLabel('Multi-view marker calibration');
    await review.getByText('Review multi-view marker geometry', { exact: true }).click();
    return review;
  }

  const ownGuide = await openCalibrationRecording(aCal);
  await expect(ownGuide.getByLabel('Optics for this guide only')).toHaveCount(0);
  const primaryGuide = await openCalibrationRecording(aClip);
  const lensChoice = primaryGuide.getByLabel('Optics for this guide only');
  await expect(lensChoice.locator('option')).toHaveCount(2);
  await expect(lensChoice.locator('option').last()).toHaveAttribute('value', digest(0));
  await lensChoice.selectOption(digest(0));
  await primaryGuide.getByText('Annotate saved calibration frames', { exact: true }).click();
  const startGuide = primaryGuide.getByRole('button', { name: 'Use matching saved optics and suggest views' });
  await expect(startGuide).toBeDisabled();
  await primaryGuide.getByText('The board was rigidly fixed to the club throughout all views').click();
  let guidePacket: Record<string, unknown> | undefined;
  await page.route('**/api/face-impact/camera-setup/multiview-suggest-views', async (route) => {
    guidePacket = route.request().postDataJSON();
    return route.fulfill({
      json: {
        fit_views: [0, 1, 2].map((index) => ({ index, frame_sha256: frameHash(0, index) })),
        validation_views: [3, 4].map((index) => ({ index, frame_sha256: frameHash(0, index) })),
      },
    });
  });
  if (process.env.OPENFLIGHT_GUIDE_OPTICS_SCREENSHOT) {
    await lensChoice.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_GUIDE_OPTICS_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await startGuide.click();
  await expect(primaryGuide.getByText('0 of 5 views reviewed')).toBeVisible();
  expect(guidePacket).toMatchObject({
    id: aClip,
    rigid_board_attachment_confirmed: true,
    prefer_visible_marker_anchor: true,
  });
  expect(JSON.parse(String(guidePacket?.optics_candidate_json))).toEqual(doc.optics[0]);
  expect(fitCount).toBe(oldFits);
  expect(effects).toEqual([]);
});
