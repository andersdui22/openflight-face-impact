import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('keeps reviewed marker geometry separate when recognizing and arming a saved club', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 480 });
  const identity = 'fixture-native';
  const mode = { width: 640, height: 480, numerator: 210, denominator: 1, format: 2, pixel_format: 'NV12' };
  const points = [
    [210, 170],
    [240, 171],
    [213, 192],
    [245, 193],
  ];
  const calibration = '{"schema":"openflight-real-shot-calibration-candidate-v1"}';
  const sidecar = {
    schema: 'openflight-club-marker-geometry-review-v1',
    player_id: 'default',
    club_id: 'iron-7',
    evidence_class: 'detached_candidate_review_only',
    marker_count: 4,
    tracking_geometry_ready: false,
    metric_impact_ready: false,
    physically_validated: false,
    markers_by_reference_index: ['C', 'A', 'D', 'B'].map((marker_id) => ({
      marker_id,
      held_out_view_count: 2,
      held_out_max_error_px: 0.7,
    })),
  };
  let gotProfile = false;
  await page.addInitScript(
    ({ identity, mode, points, calibration }) => {
      if (localStorage.getItem('openflight.face-impact.player-club-profiles.v2')) return;
      localStorage.setItem(
        'openflight.face-impact.player-club-profiles.v2',
        JSON.stringify({
          players: [{ id: 'default', name: 'Default player' }],
          profiles: [
            {
              id: 'iron-7',
              playerId: 'default',
              club: 'Seven iron',
              mode,
              camera_identity: identity,
              reference_px: points,
              calibration_json: calibration,
            },
          ],
        })
      );
    },
    { identity, mode, points, calibration }
  );
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        native_mode: mode,
        delivered_size: [640, 480],
        identity: { opened: identity, selected: identity, backend: 'media_foundation', status: 'handle_match' },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/live-setup-reference', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ profiles: [{ reference_px: points }] });
    return route.fulfill({ json: { reference_px: points, recognition: { profile_index: 0 } } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-start', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      player_id: 'default',
      club_id: 'iron-7',
      club_profile: { club: 'Seven iron', camera_identity: identity, mode },
    });
    expect(route.request().postDataJSON().club_profile.calibration_json).toBe(calibration);
    expect(route.request().postDataJSON().club_profile).not.toHaveProperty('marker_geometry_review');
    gotProfile = true;
    return route.fulfill({ json: { live: { state: 'locked', confirmed_count: 0, dropped_frames: 0 } } });
  });
  let reviewCalls = 0;
  await page.route('**/api/face-impact/camera-setup/club-marker-geometry-review', (route) => {
    reviewCalls += 1;
    expect(route.request().postDataJSON()).toMatchObject({
      player_id: 'default',
      club_id: 'iron-7',
      profile: { camera_identity: identity, mode, reference_px: points, calibration_json: calibration },
      marker_ids_by_reference_index: ['C', 'A', 'D', 'B'],
    });
    return route.fulfill({ json: { sidecar } });
  });
  await page.route('**/api/face-impact/camera-setup/club-marker-geometry-review-status', (route) => {
    const request = route.request().postDataJSON();
    expect(request.sidecar).toEqual(sidecar);
    return route.fulfill({ json: { matches_profile: request.profile.calibration_json === calibration } });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  const profile = page.getByLabel('Club marker profiles');
  await profile.getByText('Club marker profiles · four or five dots', { exact: false }).click();
  await profile.getByRole('button', { name: 'Recognize club from reference' }).click();
  await expect(profile.getByLabel('Club name')).toHaveValue('Seven iron');
  await profile.getByText('Club marker geometry review (optional)', { exact: true }).click();
  const review = profile.getByLabel('Club marker geometry review', { exact: true });
  await review.getByLabel('Multi-view marker geometry candidate').setInputFiles({
    name: 'synthetic-geometry.json',
    mimeType: 'application/json',
    buffer: Buffer.from(
      JSON.stringify({
        schema: 'openflight-real-shot-multiview-marker-candidate-v1',
        geometry: { marker_ids: ['A', 'B', 'C', 'D'] },
      })
    ),
  });
  const store = review.getByRole('button', { name: 'Save marker review to this club' });
  await expect(store).toBeDisabled();
  for (const [i, label] of ['C', 'A', 'D', 'B'].entries()) {
    await review.getByLabel(new RegExp(`Reference dot ${i + 1} `)).selectOption(label);
  }
  await expect(store).toBeDisabled();
  await review.getByLabel('I matched each label to its saved reference dot').check();
  await store.click();
  await expect(review.getByRole('status')).toContainText('Saved candidate matches the current profile');
  await expect(review.getByLabel('Saved reference marker assignments')).toContainText('Reference dot 1: C');
  const readSaved = () =>
    page.evaluate(
      () => JSON.parse(localStorage.getItem('openflight.face-impact.player-club-profiles.v2') ?? '{}').profiles[0]
    );
  expect(await readSaved()).toMatchObject({ calibration_json: calibration, marker_geometry_review: sidecar });
  await profile.getByRole('button', { name: 'New club profile' }).click();
  await profile.getByRole('button', { name: 'Recognize club from reference' }).click();
  await profile.getByText('Club marker geometry review (optional)', { exact: true }).click();
  await expect(review.getByRole('status')).toContainText('Saved candidate matches the current profile');
  expect(reviewCalls).toBe(1);
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await profile.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await page.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect.poll(() => gotProfile).toBe(true);
});
