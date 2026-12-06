import { createHash } from 'node:crypto';
import { expect, test } from '@playwright/test';

const source = Buffer.from('v 0 0 0\nv 80 0 0\nv 0 80 0\nv 90 0 25\nv 170 0 25\nv 90 80 25\nf 1 2 3\nf 4 5 6\n');
const landmarks = [
  { label: 'Landmark 1', triangle: 0, u: 0.2, v: 0.2 },
  { label: 'Landmark 2', triangle: 0, u: 0.6, v: 0.2 },
  { label: 'Landmark 3', triangle: 0, u: 0.2, v: 0.6 },
  { label: 'Landmark 4', triangle: 1, u: 0.2, v: 0.2 },
  { label: 'Landmark 5', triangle: 1, u: 0.4, v: 0.3 },
  { label: 'Landmark 6', triangle: 1, u: 0.2, v: 0.5 },
  { label: 'Landmark 7', triangle: 0, u: 0.1, v: 0.4 },
];

test('checks current mesh picks against separately measured fit and reserved landmarks', async ({ page }, info) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const profileKey = 'openflight.face-impact.player-club-profiles.v2';
  await page.addInitScript((key) => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
    if (localStorage.getItem(key)) return;
    const profile = {
      id: 'synthetic-driver',
      playerId: 'synthetic-player',
      club: 'Synthetic driver',
      camera_identity: 'fixture-only',
      mode: { width: 640, height: 480 },
      reference_px: [
        [1, 1],
        [6, 2],
        [2, 6],
        [8, 8],
      ],
      calibration_json: 'untouched optics fixture',
      live_metric_setup: {
        schema: 'openflight-live-metric-setup-v1',
        face_reference: {
          family: 'iron',
          surface: 'planar',
          model_id: 'synthetic-only',
          evidence_source: 'synthetic test',
          face_outline_xy_mm: [
            [-25, -10],
            [25, -10],
            [25, 10],
            [-25, 10],
          ],
          marker_xy_mm: [
            [-20, -8],
            [20, -8],
            [20, 8],
            [-20, 8],
          ],
        },
        marker_ids_in_face_order: ['A', 'B', 'C', 'D'],
        reference_marker_ids: ['A', 'B', 'C', 'D'],
        marker_binding_source: 'synthetic test',
        reference_confirmed: true,
        face_handedness: 'right',
        ball_radius_mm: 21.3,
        ball_radius_source: 'synthetic test',
      },
    };
    localStorage.setItem(
      key,
      JSON.stringify({
        players: [{ id: profile.playerId, name: 'Test golfer' }],
        profiles: [profile, { ...profile, id: 'synthetic-iron', club: 'Synthetic iron' }],
      })
    );
  }, profileKey);
  const recordingId = 'c'.repeat(32);
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [recordingId] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id: recordingId,
        state: 'complete',
        frames: [],
        mode: { width: 640, height: 480 },
        identity: { opened: 'fixture-only' },
      },
    })
  );
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const sub = page.getByRole('navigation', { name: 'Face Impact section' });
  const openStudio = async () => {
    await nav.getByRole('button', { name: 'My clubs' }).click();
    await sub.getByRole('button', { name: '3D Club Studio' }).click();
  };
  const openReplay = async () => {
    await nav.getByRole('button', { name: 'History & replay' }).click();
    await sub.getByRole('button', { name: 'Replay & recordings' }).click();
  };
  await openStudio();
  await page.getByText('3D Club Studio (optional)', { exact: true }).click();
  const studio = page.getByLabel('Club Studio', { exact: true });
  const file = studio.getByLabel('Open local club mesh', { exact: false });
  await file.setInputFiles({ name: 'registration.obj', mimeType: 'model/obj', buffer: source });
  await expect(studio.locator('code')).toHaveText(createHash('sha256').update(source).digest('hex'));
  await studio.getByLabel('Show additional measured landmarks').check();
  const svg = studio.getByLabel('Mesh preview');
  const scale = studio.getByLabel('Model scale review', { exact: true });
  await scale.getByText('Review model scale (optional)', { exact: true }).click();
  const review = studio.getByLabel('Measured landmark registration', { exact: true });
  await review.getByText('Review measured landmark registration (optional)', { exact: true }).click();
  await expect(review).toContainText('Complete the separate model scale review');
  for (const point of landmarks) {
    await studio.getByLabel('Point to place').selectOption(point.label);
    await svg.scrollIntoViewIfNeeded();
    const [x, y] = await svg.evaluate((element, p) => {
      const corners = element.querySelectorAll('polygon')[p.triangle].points;
      const weights = [1 - p.u - p.v, p.u, p.v];
      const [x, y] = weights.reduce(
        ([a, b], weight, index) => [a + corners.getItem(index).x * weight, b + corners.getItem(index).y * weight],
        [0, 0]
      );
      const screen = new DOMPoint(x, y).matrixTransform((element as SVGSVGElement).getScreenCTM()!);
      return [screen.x, screen.y];
    }, point);
    await page.mouse.click(x, y);
    await expect(studio.getByRole('button', { name: `Clear ${point.label}` })).toBeVisible();
  }
  await scale.getByLabel('Reference start').selectOption('Landmark 1');
  await scale.getByLabel('Reference end').selectOption('Landmark 2');
  await scale.getByLabel('Check start').selectOption('Landmark 3');
  await scale.getByLabel('Check end').selectOption('Landmark 4');
  await scale.getByLabel('Reference measured length (mm)').fill('64');
  const checkLength = 2 * Math.hypot(90, 32, 25);
  await scale.getByLabel('Check measured length (mm)').fill(String(checkLength));
  const scaleLimit = scale.getByLabel('Check discrepancy limit (mm)');
  await scaleLimit.fill('3');
  await scale.getByLabel(/I entered two independent readings/).check();
  await scale.getByRole('button', { name: 'Check entered scale' }).click();
  await expect(scale.getByText(/Candidate only:/)).toBeVisible();
  await review.getByLabel('Measured face axes').selectOption('right');
  for (const [index, point] of landmarks.entries()) {
    await review.getByLabel(`${point.label} review group`).selectOption(index < 4 ? 'fit' : 'held_out');
    const x = 2 * (90 * point.triangle + 80 * point.u);
    const y = 2 * (80 * point.v);
    const z = 2 * (25 * point.triangle);
    await review.getByLabel(`${point.label} measured X (mm)`).fill(String(y - 4));
    await review.getByLabel(`${point.label} measured Y (mm)`).fill(String(-13 + x));
    await review.getByLabel(`${point.label} measured Z (mm)`).fill(String(22 + z));
  }
  await review.getByLabel('Measured face frame ID').fill('synthetic-face');
  await review.getByLabel('Scale evidence ID').fill('known synthetic fixture spans');
  await review.getByLabel('Fit measurement evidence ID').fill('known synthetic fixture fit');
  await review.getByLabel('Held-out measurement evidence ID').fill('known synthetic reserved spots');
  await review.getByLabel('Registration error limit (mm)').fill('3');
  const confirmation = review.getByLabel(/I independently measured/);
  const submit = review.getByRole('button', { name: 'Check measured registration' });
  await expect(submit).toBeDisabled();
  await confirmation.check();
  await submit.click();
  await expect(review.locator('form').getByRole('status')).toContainText('Conditional registration:');
  if (process.env.OPENFLIGHT_STUDIO_AXES_SCREENSHOT) {
    await review.getByLabel('Measured face axes').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STUDIO_AXES_SCREENSHOT, type: 'jpeg' });
  }
  const sole = review.getByLabel('Registered mesh sole review');
  await sole.getByText('Review the club sole for Ground Impact (optional)', { exact: true }).click();
  const pickSole = sole.getByRole('button', { name: 'Select sole triangles on mesh' });
  const reviewSole = sole.getByRole('button', { name: 'Review selected sole without saving' });
  const consent = sole.getByLabel('I confirm this connected region', { exact: false });
  await expect(reviewSole).toBeDisabled();
  const triangle = async (index: number) => {
    await pickSole.click();
    await svg.scrollIntoViewIfNeeded();
    const [x, y] = await svg.evaluate((element, triangleIndex) => {
      const corners = element.querySelectorAll('polygon')[triangleIndex].points;
      const centre = [0, 1, 2].reduce(
        ([x, y], i) => [x + corners.getItem(i).x / 3, y + corners.getItem(i).y / 3],
        [0, 0]
      );
      const screen = new DOMPoint(...centre).matrixTransform((element as SVGSVGElement).getScreenCTM()!);
      return [screen.x, screen.y];
    }, index);
    await page.mouse.click(x, y);
  };
  await triangle(0);
  await expect(svg.locator('[data-selected-sole]')).toHaveCount(1);
  await expect(sole.getByText('Selected original sole triangles: 1', { exact: false })).toBeVisible();
  await consent.check();
  const reviewResponse = page.waitForResponse('**/api/face-impact/camera-setup/club-studio-sole-review?format=obj');
  await reviewSole.click();
  const checked = await reviewResponse;
  expect(checked.ok(), await checked.text()).toBeTruthy();
  expect(await checked.json()).toMatchObject({
    vertex_count: 3,
    mesh_sha256: createHash('sha256').update(source).digest('hex'),
    measurement_frame_id: 'synthetic-face',
    face_handedness: 'right',
    archived: false,
    physically_validated: false,
  });
  await expect(sole.getByRole('status')).toContainText('No ground result was calculated or saved.');
  if (process.env.OPENFLIGHT_STUDIO_SOLE_SCREENSHOT) {
    await svg.scrollIntoViewIfNeeded();
    await svg.screenshot({ path: process.env.OPENFLIGHT_STUDIO_SOLE_SCREENSHOT, type: 'jpeg' });
  }
  await triangle(1);
  await expect(svg.locator('[data-selected-sole]')).toHaveCount(2);
  await expect(reviewSole).toBeDisabled();
  await consent.check();
  await reviewSole.click();
  await expect(sole.getByRole('alert')).toContainText('edge-connected');
  await review.locator('form').getByRole('status').scrollIntoViewIfNeeded();
  const attachment = review.getByRole('region', { name: 'Save reviewed scan to club' });
  const save = attachment.getByRole('button', { name: 'Save as scan review candidate' });
  await expect(save).toBeDisabled();
  await attachment.getByLabel('Named club for this review').selectOption('synthetic-driver');
  await save.click();
  await expect(attachment.getByRole('status')).toContainText('Candidate saved to this club.');
  await attachment.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath('studio-registration.jpg'), type: 'jpeg', quality: 76 });
  await triangle(1);
  await expect(svg.locator('[data-selected-sole]')).toHaveCount(1);
  await consent.check();
  await reviewSole.click();
  await expect(sole.getByRole('status')).toContainText('No ground result was calculated or saved.');
  const handoff = sole.getByRole('button', { name: 'Use reviewed scan sole for Ground replay' });
  await expect(sole.getByLabel('Named club for Ground replay').locator('option')).toHaveText([
    'Select a saved club',
    'Synthetic driver',
  ]);
  await sole.getByLabel('Named club for Ground replay').selectOption('synthetic-driver');
  await handoff.click();
  await expect(sole).toContainText('Original scan selected for Synthetic driver');
  await openReplay();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(recordingId);
  await page.getByRole('button', { name: 'Open recording' }).click();
  await expect(page.getByText('complete · 0 indexed frames')).toBeVisible();
  await nav.getByRole('button', { name: 'My clubs' }).click();
  await sub.getByRole('button', { name: 'Club library' }).click();
  const profile = page.getByLabel('Profile for this recording');
  await profile.selectOption('synthetic-iron');
  await openReplay();
  const ground = page.getByLabel('Ground model review', { exact: true });
  await ground.locator('summary').first().click();
  await expect(ground).not.toContainText('Original registered scan selected');
  await nav.getByRole('button', { name: 'My clubs' }).click();
  await sub.getByRole('button', { name: 'Club library' }).click();
  await profile.selectOption('synthetic-driver');
  await openReplay();
  await ground.locator('summary').first().click();
  await expect(ground).toContainText('Original registered scan selected');
  if (process.env.OPENFLIGHT_STUDIO_HANDOFF_SCREENSHOT) {
    await ground.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_STUDIO_HANDOFF_SCREENSHOT, type: 'jpeg' });
  }
  await ground.getByRole('button', { name: 'Remove selected scan sole' }).click();
  await expect(ground).not.toContainText('Original registered scan selected');
  await openStudio();
  const measured = review.getByLabel('Landmark 5 measured Z (mm)');
  await measured.fill('88');
  await expect(submit).toBeDisabled();
  await expect(attachment).toHaveCount(0);
  await expect(review.locator('form').getByRole('status')).not.toContainText('Conditional registration:');
  await confirmation.check();
  await submit.click();
  await expect(review.locator('form').getByRole('status')).toContainText('Held-out geometry disagrees');
  await scaleLimit.fill('4');
  await expect(review.locator('form').getByRole('status')).toHaveCount(0);
  await expect(review).toContainText('Complete the separate model scale review');
  await file.setInputFiles({
    name: 'registration2.obj',
    mimeType: 'model/obj',
    buffer: Buffer.concat([source, Buffer.from('# replacement\n')]),
  });
  await expect(studio.getByRole('button', { name: 'Clear Landmark 1' })).toHaveCount(0);

  await page.reload();
  const saved = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), profileKey);
  expect(saved.profiles[0]).toMatchObject({
    id: 'synthetic-driver',
    calibration_json: 'untouched optics fixture',
    studio_registration_candidate: {
      review: {
        mesh_sha256: createHash('sha256').update(source).digest('hex'),
        physically_validated: false,
        metric_impact_ready: false,
      },
    },
  });
  expect(saved.profiles[0].live_metric_setup).toMatchObject({
    ball_radius_mm: 21.3,
    marker_binding_source: 'synthetic test',
  });
  expect(saved.profiles[1].studio_registration_candidate).toBeUndefined();
});
