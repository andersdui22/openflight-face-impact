import { expect, test } from '@playwright/test';

test('starts the desktop guide with one matching saved optics fit without writing a profile', async ({ page }) => {
  const identity = 'fixture-original-elp';
  const fitId = 'a'.repeat(32);
  const clip = 'b'.repeat(32);
  const incompatible = 'c'.repeat(32);
  const mode = { width: 640, height: 480, format: 2, numerator: 210, denominator: 1, pixel_format: 'NV12' };
  const expected = {
    schema: 'openflight-real-shot-calibration-candidate-v1',
    candidate_sha256: 'a'.repeat(64),
    recording_id: fitId,
    camera_identity: identity,
    mode,
    geometry: null,
    optics: {
      camera_matrix: [
        [700, 0, 320],
        [0, 701, 240],
        [0, 0, 1],
      ],
      distortion: [0.01, 0, 0, 0, 0],
      fit_rms_px: 0.1,
      held_out_rms_px: [0.2, 0.3, 0.4],
    },
  };
  const storageKey = 'openflight.face-impact.player-club-profiles.v2';
  await page.addInitScript(
    ({ key, candidate }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
      });
      if (localStorage.getItem(key)) return;
      localStorage.setItem(
        key,
        JSON.stringify({
          players: [{ id: 'default', name: 'Default player' }],
          profiles: [
            {
              id: 'fixture-club',
              playerId: 'default',
              club: 'Fixture iron',
              camera_identity: candidate.camera_identity,
              mode: candidate.mode,
              calibration_json: JSON.stringify(candidate),
              reference_px: [
                [1, 2],
                [4, 2],
                [2, 6],
                [5, 7],
              ],
            },
          ],
        })
      );
    },
    { key: storageKey, candidate: expected }
  );

  const hash = (index: number) => String(index + 1).repeat(64);
  let plans = 0;
  let loads = 0;
  await page.route('**/camera-setup/continuous-status', (route) => route.fulfill({ json: { recording: null } }));
  await page.route('**/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [fitId, clip, incompatible] } })
  );
  await page.route('**/camera-setup/continuous-open', (route) => {
    const { id } = route.request().postDataJSON();
    return route.fulfill({
      json: {
        id,
        state: 'complete',
        identity: { opened: identity },
        mode: id === incompatible ? { ...mode, numerator: 120 } : mode,
        frames: Array.from({ length: 5 }, (_, index) => ({ index, host_timestamp_ns: index, sha256: hash(index) })),
      },
    });
  });
  await page.route('**/camera-setup/multiview-suggest-views', (route) => {
    plans++;
    const value = route.request().postDataJSON();
    expect(value.id).toBe(clip);
    expect(value.rigid_board_attachment_confirmed).toBe(true);
    expect(JSON.parse(value.optics_candidate_json)).toEqual(expected);
    const frame = (index: number) => ({ index, frame_sha256: hash(index) });
    return route.fulfill({ json: { fit_views: [0, 1, 2].map(frame), validation_views: [3, 4].map(frame) } });
  });
  await page.route('**/camera-setup/multiview-board-annotation', (route) => {
    loads++;
    const value = route.request().postDataJSON();
    expect(value.id).toBe(clip);
    expect(value.index).toBe(0);
    expect(JSON.parse(value.optics_candidate_json)).toEqual(expected);
    return route.fulfill({
      json: {
        index: 0,
        frame_sha256: hash(0),
        requires_orientation_confirmation: true,
        image_size: [640, 480],
        board_choices: [
          {
            board_pixels_px: [
              [160, 150],
              [480, 150],
              [160, 350],
              [480, 350],
            ],
            origin_px: [160, 150],
            positive_x_corner_px: [480, 150],
            positive_y_corner_px: [160, 350],
          },
        ],
      },
    });
  });
  await page.route('**/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/></svg>',
    })
  );

  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const section = page.getByRole('navigation', { name: 'Face Impact section' });
  async function openCalibration(id: string) {
    await nav.getByRole('button', { name: 'History & Replay' }).click();
    await section.getByRole('button', { name: 'Replay & Recordings' }).click();
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
    await page.getByLabel('Saved recording').selectOption(id);
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
    await nav.getByRole('button', { name: 'Settings' }).click();
    await section.getByRole('button', { name: 'Calibration' }).click();
    const review = page.getByLabel('Multi-view marker calibration');
    await review.getByText('Review multi-view marker geometry').click();
    await review.getByText('Annotate saved calibration frames', { exact: true }).click();
    return review;
  }
  await page.goto('/');
  const storage = () => page.evaluate((key) => localStorage.getItem(key), storageKey);
  const before = await storage();
  const quickStartName = 'Use matching saved optics and suggest views';
  const review = await openCalibration(clip);
  const start = review.getByRole('button', { name: quickStartName });
  await expect(start).toBeDisabled();
  await review.getByLabel('The board was rigidly fixed').check();
  await expect(start).toBeEnabled();
  expect(plans).toBe(0);
  if (process.env.OPENFLIGHT_SAVED_GUIDE_SCREENSHOT) {
    const offer = review.getByRole('group', { name: 'Start guide with saved optics' });
    await offer.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await offer.screenshot({ path: process.env.OPENFLIGHT_SAVED_GUIDE_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  await start.click();
  await expect(review.getByText('Annotation frame: 0')).toBeVisible();
  await expect(review.getByLabel('Evidence source')).toHaveValue('collected');
  await expect(review.getByLabel('I confirm the physical board origin')).not.toBeChecked();
  await expect(review.getByRole('button', { name: 'Fit and check multi-view marker candidate' })).toBeDisabled();
  expect(plans).toBe(1);
  expect(loads).toBe(1);
  expect(await storage()).toBe(before);
  for (const id of [incompatible, fitId]) {
    const unavailable = await openCalibration(id);
    await expect(unavailable.getByRole('button', { name: quickStartName })).toHaveCount(0);
  }

  await page.evaluate(
    ({ key, candidate }) => {
      const saved = JSON.parse(localStorage.getItem(key)!);
      const alternate = { ...candidate, candidate_sha256: 'b'.repeat(64), recording_id: 'd'.repeat(32) };
      saved.profiles.push({ ...saved.profiles[0], id: 'second-club', calibration_json: JSON.stringify(alternate) });
      localStorage.setItem(key, JSON.stringify(saved));
    },
    { key: storageKey, candidate: expected }
  );
  await page.reload();
  const ambiguous = await openCalibration(clip);
  await expect(ambiguous.getByRole('button', { name: quickStartName })).toHaveCount(0);
  expect(plans).toBe(1);
});
