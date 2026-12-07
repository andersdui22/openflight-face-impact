import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { clubBagKey } from '../../src/utils/realShotNamedClubStore';

type Point = [number, number];
type GeneratedReplay = {
  board_id: string;
  shot_id: string;
  ground_board_id: string;
  ground_board_endpoints_px: [Point, Point];
  ground_address_id: string;
  ground_address_center_px: Point;
  ground_address_radius_px: number;
  mode: { width: number; height: number };
  board: [number, number, number];
  frames: { markers: Point[]; rim: Point[] }[];
  face: {
    marker_xy_mm?: Point[];
    marker_xyz_mm?: [number, number, number][];
    face_outline_xy_mm: Point[];
    bulge_radius_mm?: number;
    roll_radius_mm?: number;
  };
  phase_hypotheses: number[];
  ball_radius_mm: number;
  contact_xy_mm: Point;
};

async function openDetails(summary: Locator) {
  if (!(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await summary.click();
}

async function exerciseGroundBoard(page: Page, fixture: GeneratedReplay) {
  const panel = page.getByLabel('Ground plane setup preview');
  await openDetails(panel.getByText('Review the hitting surface with a checkerboard', { exact: true }));
  const detectedResponse = page.waitForResponse('**/api/face-impact/camera-setup/multiview-board-annotation');
  await panel.getByRole('button', { name: 'Detect the board on frame 0' }).click();
  const detected = await detectedResponse;
  expect(detected.ok(), await detected.text()).toBeTruthy();
  const annotations = await detected.json();
  const first = fixture.ground_board_endpoints_px[0];
  const last = fixture.ground_board_endpoints_px[1];
  const choiceIndex = annotations.board_choices.findIndex(
    (choice: { origin_px: Point; positive_x_corner_px: Point }) => {
      const near = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 2;
      return near(first, choice.origin_px) && near(last, choice.positive_x_corner_px);
    }
  );
  expect(choiceIndex).toBeGreaterThanOrEqual(0);
  await panel.getByLabel('Physical board orientation').selectOption(String(choiceIndex));
  await panel.getByLabel('Printed board height above surface (mm)').fill('4');
  const review = panel.getByRole('button', { name: 'Review ground plane without saving' });
  await expect(review).toBeDisabled();
  await panel.getByRole('checkbox').check();
  const resultResponse = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-board-plane');
  await review.click();
  const response = await resultResponse;
  expect(response.ok(), await response.text()).toBeTruthy();
  expect(await response.json()).toMatchObject({
    recording_id: fixture.ground_board_id,
    frame_index: 0,
    frame_sha256: annotations.frame_sha256,
    archived: false,
    physically_validated: false,
    board_surface_offset_mm: 4,
  });
  await expect(panel.getByRole('status')).toContainText('No ground contact or low point was calculated');
  const repeatability = panel.getByLabel('Ground reference repeatability');
  await repeatability.getByText('Check the same board axes on other originals').click();
  const check = repeatability.getByRole('button', { name: 'Check ground reference repeatability' });
  await expect(check).toBeDisabled();
  await repeatability.getByRole('checkbox').check();
  const inspectedResult = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-board-plane');
  await check.click();
  const inspected = await inspectedResult;
  expect(inspected.ok(), await inspected.text()).toBeTruthy();
  expect(await inspected.json()).toMatchObject({
    frame_indexes: [0, 1, 2],
    archived: false,
    physically_validated: false,
  });
  await expect(repeatability.getByRole('status')).toContainText('Repeatability is not a physical accuracy bound');
  if (process.env.OPENFLIGHT_GROUND_REPEATABILITY_SCREENSHOT) {
    await repeatability.screenshot({ path: process.env.OPENFLIGHT_GROUND_REPEATABILITY_SCREENSHOT, type: 'jpeg' });
  }
  if (process.env.OPENFLIGHT_GROUND_BOARD_SCREENSHOT) {
    const originalViewport = page.viewportSize()!;
    await page.setViewportSize({ width: 1440, height: 1080 });
    await panel.getByRole('status').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_GROUND_BOARD_SCREENSHOT, type: 'jpeg' });
    await page.setViewportSize(originalViewport);
  }
}

async function seedPreviouslyMeasuredWood(page: Page, fixture: GeneratedReplay) {
  // Start Ground review with the same locally saved measurement a live setup would produce.
  // The actual Ground preparation and analysis routes must independently verify it against the replay.
  const markers = ['A', 'B', 'C', 'D', 'E'];
  await page.evaluate(
    ({ key, setup }) => {
      const bag = JSON.parse(localStorage.getItem(key)!);
      const club = bag.profiles.find((item: { club: string }) => item.club === 'Synthetic calibrated wood');
      if (!club || !club.calibration_json) throw new Error('Missing previously saved club and optics');
      club.live_metric_setup = setup;
      localStorage.setItem(key, JSON.stringify(bag));
    },
    {
      key: clubBagKey,
      setup: {
        schema: 'openflight-live-metric-setup-v1',
        face_reference: fixture.face,
        marker_ids_in_face_order: markers,
        reference_marker_ids: markers,
        marker_binding_source: 'Generated dot identity',
        reference_confirmed: true,
        ball_radius_mm: fixture.ball_radius_mm,
        ball_radius_source: 'Generated sphere radius',
      },
    }
  );
}

async function exerciseGroundSole(page: Page) {
  const panel = page.getByLabel('Measured club sole review');
  await openDetails(panel.getByText('Review measured sole points without a 3D scan', { exact: true }));
  await panel.getByLabel('Common measured face frame').fill('Synthetic shared face axes');
  await panel.getByLabel('Original measurement name').fill('Synthetic primary measurement');
  await panel.getByLabel('Independent repeat name').fill('Synthetic independent measurement');
  await panel.getByLabel('Maximum repeat disagreement (mm)').fill('0,5');
  for (const [index, points] of [
    [0, -8, 0],
    [1, 3, 5],
    [12, 1, 7],
  ].entries()) {
    await panel.getByLabel(`Sole point ${index + 1} name`).fill(`Point ${index + 1}`);
    for (const [axisIndex, axis] of ['X', 'Y', 'Z'].entries()) {
      await panel.getByLabel(`Sole point ${index + 1} primary ${axis} (mm)`).fill(String(points[axisIndex]));
      await panel.getByLabel(`Sole point ${index + 1} repeat ${axis} (mm)`).fill(String(points[axisIndex] + 0.1));
    }
  }
  await panel.getByRole('checkbox').check();
  const response = page.waitForResponse('**/api/face-impact/camera-setup/ground-measured-sole-review');
  await panel.getByRole('button', { name: 'Review sole measurements without saving' }).click();
  const reviewed = await response;
  expect(reviewed.ok(), await reviewed.text()).toBeTruthy();
  expect(await reviewed.json()).toMatchObject({
    point_ids: ['Point 1', 'Point 2', 'Point 3'],
    archived: false,
    physically_validated: false,
  });
  await expect(panel.getByRole('status')).toContainText('Nothing was saved.');
  await panel.getByRole('button', { name: 'Use reviewed sole for Ground replay' }).click();
  if (process.env.OPENFLIGHT_GROUND_SOLE_SCREENSHOT)
    await panel.screenshot({ path: process.env.OPENFLIGHT_GROUND_SOLE_SCREENSHOT, type: 'jpeg' });
}

async function exerciseGroundAddress(page: Page, fixture: GeneratedReplay) {
  const panel = page.getByLabel('Ground stationary ball review');
  await openDetails(panel.getByText('Review the stationary ball for Ground Impact', { exact: true }));
  const load = panel.getByRole('button', { name: 'Load original ball frames' });
  await expect(load).toBeDisabled();
  await panel.getByRole('button', { name: 'Select nearest distinct originals' }).click();
  await expect(panel.getByText('Selected originals: 0, 2, 3.')).toBeVisible();
  await load.click();
  await expect(panel.getByRole('img', { name: 'Original stationary-ball frame 3' })).toBeVisible();
  await panel.getByLabel('Frame spacing').selectOption('2');
  await expect(panel.getByRole('img', { name: 'Original stationary-ball frame 3' })).toHaveCount(0);
  await expect(panel.getByText('Selected originals: 0, 2, 4.')).toBeVisible();
  await panel.getByLabel('Frame spacing').selectOption('1');
  await expect(load).toBeDisabled();
  await panel.getByRole('button', { name: 'Select nearest distinct originals' }).click();
  await load.click();
  const original = panel.getByRole('img', { name: 'Original stationary ball frame', exact: true });
  await expect(original).toBeVisible();
  await expect(panel.getByRole('img', { name: 'Original stationary-ball frame 0' })).toBeVisible();
  await expect(panel.getByRole('img', { name: 'Original stationary-ball frame 3' })).toBeVisible();
  const [x, y] = fixture.ground_address_center_px;
  await original.scrollIntoViewIfNeeded();
  const position = (left: number, top: number) =>
    original.evaluate(
      (svg, point) => {
        const rect = svg.getBoundingClientRect();
        const screen = new DOMPoint(...point).matrixTransform((svg as unknown as SVGSVGElement).getScreenCTM()!);
        return { x: screen.x - rect.left, y: screen.y - rect.top };
      },
      [left, top] as Point
    );
  await original.click({ position: await position(x, y) });
  await original.click({ position: await position(x + fixture.ground_address_radius_px, y) });
  const button = panel.getByRole('button', { name: 'Review stationary ball without saving' });
  await panel.getByLabel('Measured ball diameter (mm)').fill(String(fixture.ball_radius_mm * 2));
  await panel.getByLabel('I checked that the ball was stationary').check();
  await expect(button).toBeDisabled();
  await panel.getByLabel('The camera position and optics were unchanged').check();
  const resultPromise = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-address-review');
  await button.click();
  const result = await resultPromise;
  expect(result.ok(), await result.text()).toBeTruthy();
  const optical = await result.json();
  expect(optical).toMatchObject({
    recording_id: fixture.ground_address_id,
    board_recording_id: fixture.ground_board_id,
    frame_indexes: [0, 2, 3],
    physically_validated: false,
    archived: false,
  });
  const status = panel.getByRole('status');
  await expect(status).toContainText('This does not calculate ground contact or low point.');
  if (process.env.OPENFLIGHT_GROUND_ADDRESS_SCREENSHOT) {
    await panel.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_GROUND_ADDRESS_SCREENSHOT, type: 'jpeg' });
  }
  expect(optical).not.toHaveProperty('mat_support_review');
  await panel.getByLabel('The ball rested directly on the same reviewed mat').check();
  await expect(button).toBeDisabled();
  await panel.getByLabel('Mat model comparison limit (mm)').fill('0.001');
  const alternatePromise = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-address-review');
  await button.click();
  const response = await alternatePromise;
  expect(response.ok(), await response.text()).toBeTruthy();
  const submitted = response.request().postDataJSON();
  expect(submitted.mat_support_check).toEqual({ resting_on_reviewed_mat: true, max_disagreement_mm: 0.001 });
  const { mat_support_review: comparison, ...sameOptical } = await response.json();
  expect(sameOptical).toEqual(optical);
  expect(comparison).toMatchObject({ status: 'withheld', physically_validated: false });
  const displayed = panel.getByRole('group', { name: 'Mat-support comparison', exact: true });
  await expect(displayed).toContainText('Mat comparison withheld:');
  await expect(displayed).toContainText('does not change the optical reference or verify contact');
  if (process.env.OPENFLIGHT_MAT_SUPPORT_SCREENSHOT) {
    await displayed.evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await displayed.screenshot({ path: process.env.OPENFLIGHT_MAT_SUPPORT_SCREENSHOT, type: 'jpeg', quality: 76 });
  }
  await panel.getByRole('button', { name: 'Use reviewed ball for Ground replay' }).click();
}

async function exerciseGuidedReplay(page: Page, request: APIRequestContext, family: 'iron' | 'wood') {
  await page.setViewportSize({ width: 800, height: 480 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const seeded = await request.post(`${backend}/api/test/synthetic-guided-replay`, {
    headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    data: { family },
  });
  expect(seeded.ok()).toBeTruthy();
  const fixture = (await seeded.json()) as GeneratedReplay;
  await page.route(/\/api\/face-impact\/camera-setup\//, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-guided-authorization' },
    })
  );

  const enterReplay = async () => {
    const close = page.getByRole('button', { name: 'Close Select club' });
    const dashboard = page.getByRole('button', { name: 'Open Face Impact dashboard' });
    const replay = page.getByText('Continuous Recording and Frame Replay', { exact: true });
    await expect(close.or(dashboard).or(replay).filter({ visible: true }).first()).toBeVisible();
    if (await close.isVisible()) await close.click();
    await expect(dashboard.or(replay).filter({ visible: true }).first()).toBeVisible();
    if (await dashboard.isVisible()) await dashboard.click();
    await openDetails(replay);
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
  };
  const open = async (id: string) => {
    await page.getByLabel('Saved recording').selectOption(id);
    const response = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
    expect((await response).ok()).toBeTruthy();
  };

  await page.goto('/');
  await enterReplay();
  await open(fixture.board_id);
  const optics = page.getByLabel('Real-shot calibration candidate');
  await openDetails(optics.getByText('Prepare camera and clubface calibration', { exact: true }));
  for (const [label, value] of ['Inner corner columns', 'Inner corner rows', 'Measured square (mm)'].map(
    (label, i) => [label, fixture.board[i]] as const
  )) {
    await optics.getByLabel(label).fill(String(value));
  }
  await optics.getByLabel('Fit frame indexes').fill('0,1,2,3,4,5,6,7,8,9');
  await optics.getByLabel('Held-out frame indexes').fill('10,11,12');
  const fitResponse = page.waitForResponse('**/api/face-impact/camera-setup/continuous-calibrate');
  await optics.getByRole('button', { name: 'Fit calibration candidate' }).click();
  const fit = await fitResponse;
  expect(fit.ok(), await fit.text()).toBeTruthy();
  const fitted = await fit.json();
  expect(fitted.recording_id).toBe(fixture.board_id);
  expect(fitted.physically_validated).toBe(false);
  expect(fitted.fit_images.map((row: { index: number }) => row.index)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  expect(fitted.validation_images.map((row: { index: number }) => row.index)).toEqual([10, 11, 12]);
  expect(Math.max(...fitted.optics.held_out_rms_px)).toBeLessThan(0.6);
  await openDetails(optics.getByText('Review the saved checkerboard views', { exact: true }));
  const viewPicker = optics.getByLabel('Checkerboard source frame');
  for (const index of [0, 11]) {
    const savedFrame = page.waitForResponse(
      (response) =>
        response.url().endsWith('/continuous-frame') &&
        JSON.stringify(response.request().postDataJSON()) ===
          JSON.stringify({ id: fixture.board_id, index, view: 'raw' })
    );
    await viewPicker.selectOption(String(index));
    expect((await savedFrame).ok()).toBe(true);
    const preview = optics.getByRole('img', { name: `Original checkerboard frame ${index}` });
    await expect(preview).toBeVisible();
    await expect.poll(() => preview.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(640);
  }
  await expect(viewPicker.locator('option:checked')).toHaveText(
    `Held-out frame 11 · ${fitted.optics.held_out_rms_px[1].toFixed(2)} px RMS`
  );
  if (process.env.OPENFLIGHT_OPTICS_REVIEW_SCREENSHOT && family === 'iron') {
    await optics.screenshot({ path: process.env.OPENFLIGHT_OPTICS_REVIEW_SCREENSHOT, type: 'jpeg' });
  }

  const profile = page.getByLabel('Club marker profiles');
  const profilePanel = profile.getByText('Club marker profiles · four or five dots', { exact: true });
  await openDetails(profilePanel);
  await profile.getByLabel('Club name').fill('Synthetic calibrated ' + family);
  await profile.getByLabel('Reference pixels').fill(fixture.frames[0].markers.map((p) => p.join(' ')).join('\n'));
  await profile.getByRole('button', { name: 'Use session optics in this club draft' }).click();
  await profile.getByRole('button', { name: 'Save and select club profile' }).click();
  await expect(profile.getByLabel('Profile for this recording').locator('option:checked')).toContainText(
    'Synthetic calibrated ' + family
  );

  if (family === 'wood') await seedPreviouslyMeasuredWood(page, fixture);
  await page.reload();
  await enterReplay();
  await open(fixture.shot_id);
  await openDetails(profilePanel);
  await profile
    .getByLabel('Profile for this recording')
    .selectOption({ label: 'Synthetic calibrated ' + family + (family === 'wood' ? ' · 5 dots' : ' · 4 dots') });
  const review = page.getByLabel('Guided contact review');
  await openDetails(review.getByText('Build a contact review from original frames', { exact: true }));
  await expect(review).toContainText('Saved optics from Synthetic calibrated ' + family);
  if (family === 'wood') {
    await expect(review.getByLabel('Geometry source')).toHaveValue('saved');
    await expect(review.getByLabel('Saved geometry used for this review')).toContainText('5 measured markers');
    await expect(review.getByLabel('Measured marker centers')).toHaveCount(0);
  } else {
    await expect(review.getByLabel('Geometry source')).toHaveCount(0);
    await review.getByLabel('Club and face type').selectOption(family);
  }
  await review.getByLabel('Last stationary ball frame').fill('0');
  await review.getByRole('button', { name: 'Load original contact frames' }).click();

  const fields = {
    ...(family === 'iron'
      ? {
          'Calibration ID': 'generated-checkerboard',
          'Face model ID': 'generated-iron',
          'Independent face measurement source': 'Independent virtual face geometry',
          'Measured marker centers': fixture.face.marker_xy_mm!.map((point) => point.join(',')).join('; '),
          'Measured face outline': fixture.face.face_outline_xy_mm.map((point) => point.join(',')).join('; '),
          'Marker identity evidence': 'Synthetic renderer dot identity',
          'Ball radius in mm': String(fixture.ball_radius_mm),
          'Independent ball radius source': 'Virtual sphere radius',
        }
      : {}),
    'Contact fractions (nominal first, then alternatives from 0 to 1)': fixture.phase_hypotheses.join(', '),
    'Independent basis': 'Generated phase hypotheses',
    'Tangency tolerance in mm': '1',
    'Maximum spread in mm': '2',
  };
  for (const [label, value] of Object.entries(fields)) await review.getByLabel(label).fill(value);

  for (const [index, { markers, rim }] of fixture.frames.entries()) {
    const preview = review.getByRole('img', { name: `Annotate original frame ${index}` });
    await preview.scrollIntoViewIfNeeded();
    const raster = (await preview.boundingBox())!;
    for (const [j, [x, y]] of [...markers, ...rim].entries()) {
      if (j === markers.length) await review.getByLabel('Point type for frame ' + index).selectOption('rim');
      await preview.click({
        position: { x: (x * raster.width) / fixture.mode.width, y: (y * raster.height) / fixture.mode.height },
      });
    }
  }
  await review.getByLabel('I verified the transition', { exact: false }).check();
  if (family === 'wood') await review.getByLabel('Check sensitivity to one-pixel annotation shifts').check();
  const impactResponse = page.waitForResponse('**/api/face-impact/camera-setup/continuous-impact-draft-review');
  await review.getByRole('button', { name: 'Review annotated contact without saving' }).click();
  const impact = await impactResponse;
  expect(impact.ok(), await impact.text()).toBeTruthy();
  const result = await impact.json();
  const submitted = impact.request().postDataJSON();
  expect(JSON.parse(submitted.optics_candidate_json)).toEqual(fitted);
  expect(submitted.face_reference).toMatchObject({ family, surface: family === 'wood' ? 'curved' : 'planar' });
  if (family === 'wood') {
    expect(submitted.face_reference).toEqual(fixture.face);
    expect(submitted.calibration_id).toEqual('optics-' + fitted.candidate_sha256);
    expect(submitted.ball_radius_mm).toEqual(fixture.ball_radius_mm);
    expect(submitted.marker_binding_source).toEqual('Generated dot identity');
    expect(submitted.face_reference.marker_xyz_mm).toEqual(fixture.face.marker_xyz_mm);
    expect(submitted.face_reference.bulge_radius_mm).toBe(fixture.face.bulge_radius_mm);
    expect(submitted.face_reference.roll_radius_mm).toBe(fixture.face.roll_radius_mm);
    expect(submitted.marker_ids_in_face_order).toHaveLength(5);
    expect(Object.keys(submitted.annotations[1].marker_xy_px_by_id)).toHaveLength(4);
  }
  expect(result.frame_sha256).toEqual(submitted.annotations.map((row: { frame_sha256: string }) => row.frame_sha256));
  expect(result).toMatchObject({
    recording_id: fixture.shot_id,
    departure_bracket_indexes: [0, 1],
    status: 'calibrated_input_estimate',
    archived: false,
    physically_validated: false,
    sensor_contact_time_known: false,
  });
  expect(Math.abs(result.impact.x_mm - fixture.contact_xy_mm[0])).toBeLessThan(1);
  expect(Math.abs(result.impact.y_mm - fixture.contact_xy_mm[1])).toBeLessThan(1);
  expect(result.impact.x_bounds_mm[0]).toBeLessThan(result.impact.x_bounds_mm[1]);
  await expect(review.getByRole('status')).toContainText('not saved or physically validated');
  await expect(review.getByRole('img', { name: 'Estimated clubface impact and uncertainty bounds' })).toBeVisible();
  const sensitivity = review.getByLabel('One-pixel sensitivity', { exact: true });
  if (family === 'wood') {
    expect(result.pixel_sensitivity).toMatchObject({
      step_px: 1,
      physically_validated: false,
      groups: {
        single_marker_shift: { attempted: 36 },
        ball_rim_translation: { attempted: 8 },
        ball_rim_radial: { attempted: 4 },
        common_marker_rim_translation: { attempted: 8 },
        opposing_marker_rim_translation: { attempted: 8 },
      },
    });
    expect(result.pixel_sensitivity.groups.ball_rim_translation.supported).toBeGreaterThan(0);
    await expect(sensitivity).toContainText('Whole ball rim shifted');
    await expect(sensitivity).toContainText('Ball rim expanded or shrunk');
    await expect(sensitivity).toContainText('Markers and ball rim shifted together');
    await expect(sensitivity).toContainText('Markers and ball rim shifted in opposite directions');
    await expect(sensitivity).toContainText('not a physical uncertainty bound');
    if (process.env.OPENFLIGHT_GUIDED_REAL_SCREENSHOT)
      await sensitivity.screenshot({ path: process.env.OPENFLIGHT_GUIDED_REAL_SCREENSHOT, type: 'jpeg' });
    await review.getByLabel('Geometry source').selectOption('manual');
    await expect(review.getByLabel('Measured marker centers')).toBeVisible();
    await expect(review.getByRole('status')).toHaveCount(0);
    await expect(review.getByRole('button', { name: 'Review annotated contact without saving' })).toBeDisabled();
    await review.getByLabel('Geometry source').selectOption('saved');
    await expect(review.getByText('0 markers · 0 rim points', { exact: false })).toHaveCount(2);
  } else {
    expect(result.pixel_sensitivity).toBeUndefined();
    await expect(sensitivity).toHaveCount(0);
  }

  const stale = await request.post(`${backend}/api/face-impact/camera-setup/continuous-impact-draft-review`, {
    headers: {
      'X-OpenFlight-Physical-Camera': 'synthetic-guided-authorization',
      'X-OpenFlight-Camera-Setup': '1',
    },
    data: {
      ...submitted,
      annotations: [{ ...submitted.annotations[0], frame_sha256: '0'.repeat(64) }, submitted.annotations[1]],
    },
  });
  expect(stale.status()).toBe(422);
  expect((await stale.json()).error).toContain('frame hashes');
  await openDetails(page.getByText('Review calibrated contact evidence and metric history', { exact: true }));
  await expect(page.getByText('No saved metric estimates on this page.')).toBeVisible();
  const history = await request.post(`${backend}/api/face-impact/camera-setup/continuous-metric-history`, {
    headers: {
      'X-OpenFlight-Physical-Camera': 'synthetic-guided-authorization',
      'X-OpenFlight-Camera-Setup': '1',
    },
    data: {},
  });
  expect(history.ok()).toBeTruthy();
  expect((await history.json()).shots).toEqual([]);
  if (family === 'wood') {
    await page.setViewportSize({ width: 1440, height: 1080 });
    await page.addInitScript(() => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
    });
    await page.reload();
    const desktopNav = page.getByRole('navigation', { name: 'Face Impact navigation' });
    const sectionNav = page.getByRole('navigation', { name: 'Face Impact section' });
    await desktopNav.getByRole('button', { name: 'History & replay' }).click();
    await sectionNav.getByRole('button', { name: 'Replay & recordings' }).click();
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
    await open(fixture.ground_board_id);
    await desktopNav.getByRole('button', { name: 'My clubs' }).click();
    await profile
      .getByLabel('Profile for this recording')
      .selectOption({ label: 'Synthetic calibrated wood · 5 dots' });
    await desktopNav.getByRole('button', { name: 'Settings', exact: true }).click();
    await sectionNav.getByRole('button', { name: 'Calibration', exact: true }).click();
    await exerciseGroundBoard(page, fixture);
    await exerciseGroundSole(page);
    await page.getByRole('button', { name: 'Use reviewed board for stationary ball' }).click();
    await desktopNav.getByRole('button', { name: 'History & replay' }).click();
    await sectionNav.getByRole('button', { name: 'Replay & recordings' }).click();
    await open(fixture.ground_address_id);
    await page.getByRole('button', { name: 'Next frame' }).click();
    await page.getByRole('button', { name: 'Next frame' }).click();
    await desktopNav.getByRole('button', { name: 'Settings', exact: true }).click();
    await sectionNav.getByRole('button', { name: 'Calibration', exact: true }).click();
    await exerciseGroundAddress(page, fixture);
    await desktopNav.getByRole('button', { name: 'History & replay' }).click();
    await sectionNav.getByRole('button', { name: 'Replay & recordings' }).click();
    await open(fixture.shot_id);
    await desktopNav.getByRole('button', { name: 'My clubs' }).click();
    await profile
      .getByLabel('Profile for this recording')
      .selectOption({ label: 'Synthetic calibrated wood · 5 dots' });
    await desktopNav.getByRole('button', { name: 'History & replay' }).click();
    await sectionNav.getByRole('button', { name: 'Replay & recordings' }).click();

    const ground = page.getByLabel('Ground model review', { exact: true });
    await openDetails(ground.getByText('Review Ground Impact and Low Point', { exact: true }));
    await expect(ground.getByLabel('Ground replay preparation').getByRole('listitem')).toHaveText([
      'Ground board: Ready',
      'Stationary ball: Ready',
      'Measured sole for selected club: Ready',
      'Compatible club and optics: Ready',
    ]);
    const prepared = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-strike-inputs');
    await ground.getByRole('button', { name: 'Load strike window' }).click();
    const origins = await prepared;
    expect(origins.ok(), await origins.text()).toBeTruthy();
    const receipt = await origins.json();
    expect(receipt.marker_ids).toEqual(['A', 'B', 'C', 'D', 'E']);
    const run = ground.getByRole('button', { name: 'Review guided Ground replay without saving' });
    const frame = ground.getByRole('img', { name: 'Mark visible dots on the original strike frame' });
    await expect(run).toBeDisabled();
    for (let i = 0; i < 2; i++) {
      await expect(frame).toBeVisible();
      await frame.scrollIntoViewIfNeeded();
      const bounds = (await frame.boundingBox())!;
      // Deliberately leave two identities unmarked to prove abstention instead of guessing.
      for (const [markerIndex, [x, y]] of fixture.frames[i].markers.slice(0, 3).entries()) {
        await ground.getByLabel('Marker identity').selectOption(receipt.marker_ids[markerIndex]);
        await frame.click({
          position: { x: (x * bounds.width) / fixture.mode.width, y: (y * bounds.height) / fixture.mode.height },
        });
      }
      await expect(ground.getByText('3 clear dots on this frame.', { exact: false })).toBeVisible();
      await ground.getByRole('button', { name: 'Finish checking frame' }).click();
    }
    await expect(run).toBeDisabled();
    await ground.getByRole('checkbox').check();
    const submittedGround = page.waitForResponse('**/api/face-impact/camera-setup/continuous-ground-replay-review');
    await run.click();
    const groundResponse = await submittedGround;
    expect(groundResponse.ok(), await groundResponse.text()).toBeTruthy();
    const sent = groundResponse.request().postDataJSON();
    expect(sent.annotations.map((row: { origin: unknown }) => row.origin)).toEqual(receipt.origins);
    expect(sent.expected_club_calibration_revision).toEqual(receipt.calibration_revision);
    expect(await groundResponse.json()).toMatchObject({
      archived: false,
      physically_validated: false,
      result: {
        sensor_timing_verified: false,
        analysis: { first_contact: { status: 'withheld' }, low_point: { status: 'withheld' } },
      },
    });
    await expect(ground.getByLabel('Conditional ground model results')).toContainText(
      'Not saved or physically validated'
    );
    if (process.env.OPENFLIGHT_GUIDED_GROUND_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 1280 });
      await ground
        .getByLabel('Guided strike observations')
        .evaluate((node) => node.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: process.env.OPENFLIGHT_GUIDED_GROUND_SCREENSHOT, type: 'jpeg' });
    }
  }
}

for (const family of ['iron', 'wood'] as const) {
  test(
    'fits actual optics and reviews ' + family + ' contact through Flask after reopening a saved club',
    async ({ page, request }) => {
      test.setTimeout(60_000);
      await exerciseGuidedReplay(page, request, family);
    }
  );
}
