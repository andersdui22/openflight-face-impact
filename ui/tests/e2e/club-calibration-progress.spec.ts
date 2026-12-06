import { expect, test } from '@playwright/test';
import { createHash } from 'node:crypto';

const identity = 'fixture-camera';
const mode = { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 };
const optics = JSON.stringify({
  schema: 'openflight-real-shot-calibration-candidate-v1',
  camera_identity: identity,
  candidate_sha256: 'a'.repeat(64),
  recording_id: 'optics-test',
  mode,
  geometry: null,
  optics: {
    camera_matrix: [
      [700, 0, 320],
      [0, 701, 240],
      [0, 0, 1],
    ],
    distortion: [0, 0, 0, 0, 0],
    fit_rms_px: 0.1,
    held_out_rms_px: [0.2, 0.3, 0.4],
  },
});
const markerReview = {
  schema: 'openflight-club-marker-geometry-review-v1',
  player_id: 'default',
  club_id: 'driver',
  marker_count: 4,
  evidence_class: 'detached_candidate_review_only',
  tracking_geometry_ready: false,
  metric_impact_ready: false,
  physically_validated: false,
  markers_by_reference_index: [],
};
const club = {
  id: 'driver',
  playerId: 'default',
  club: 'Synthetic driver',
  camera_identity: identity,
  mode,
  reference_px: [
    [1, 1],
    [1, 6],
    [8, 6],
    [8, 1],
  ],
  calibration_json: optics,
  marker_geometry_review: markerReview,
};
const binding = createHash('sha256')
  .update(
    JSON.stringify([
      club.playerId,
      club.id,
      identity,
      Object.entries(mode).sort(([a], [b]) => a.localeCompare(b)),
      club.reference_px,
      optics,
      markerReview,
    ])
  )
  .digest('hex');
const bag = {
  players: [{ id: 'default', name: 'Software test player' }],
  profiles: [
    {
      ...club,
      recorded_surface_reviews: [
        {
          schema: 'openflight-saved-recorded-surface-review-v1',
          profileBindingSha256: binding,
          physicallyValidated: false,
          metricImpactReady: false,
          recordingId: 'b'.repeat(32),
          fitIndexes: [0, 1, 2],
          checkIndexes: [3, 4],
          surface: 'curved',
          handedness: 'right',
          independentSurfaceErrorMm: 0.2,
          independentScaleErrorMm: 0.1,
          preview: {
            outline_xy: [
              [-25, -10],
              [25, -10],
              [25, 10],
              [-25, 10],
            ],
            fit_xy: Array.from({ length: 8 }, (_, i) => [i * 3, 0]),
            check_xy: Array.from({ length: 4 }, (_, i) => [i * 3, 3]),
          },
        },
      ],
    },
  ],
};
const key = 'openflight.face-impact.player-club-profiles.v2';

test('club guide separates saved optics, marker review and independent surface status', async ({ page }) => {
  let opened = identity;
  let activeMode = mode;
  let markerChecks = 0;
  let liveStarts = 0;
  await page.addInitScript(
    ({ bag, key }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      if (!localStorage.getItem(key)) localStorage.setItem(key, JSON.stringify(bag));
    },
    { bag, key }
  );
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        native_mode: activeMode,
        identity: { opened, status: 'handle_match', backend: 'media_foundation' },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-start', (route) => {
    liveStarts++;
    return route.abort();
  });
  await page.route('**/api/face-impact/camera-setup/club-marker-geometry-review-status', (route) => {
    const { profile } = route.request().postDataJSON();
    markerChecks++;
    return route.fulfill({
      json: { matches_profile: JSON.stringify(profile.reference_px) === JSON.stringify(club.reference_px) },
    });
  });

  async function goToClubs() {
    const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
    await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  }
  await page.goto('/');
  await goToClubs();
  const chosen = page.getByLabel('Profile for this recording');
  await chosen.selectOption('driver');
  const progress = page.getByRole('region', { name: 'Club calibration progress' });
  await expect(progress).toContainText('Saved optics match this camera and mode');
  await expect(progress).toContainText('Saved geometry matches this club; review only');
  await expect(progress).toContainText('Saved surface review matches; not used for live measurements');
  await expect(progress).toContainText('independent strike reference');
  if (process.env.OPENFLIGHT_CALIBRATION_STATUS_SCREENSHOT)
    await progress.screenshot({ path: process.env.OPENFLIGHT_CALIBRATION_STATUS_SCREENSHOT, type: 'jpeg' });
  await page.getByText('Club marker geometry review (optional)', { exact: true }).click();
  await expect(page.getByLabel('Club marker geometry review')).toContainText(
    'Saved candidate matches the current profile'
  );
  expect(markerChecks).toBe(1);

  activeMode = { ...mode, numerator: 120 };
  opened = 'other fixture camera';
  await page.reload();
  await goToClubs();
  await page.getByLabel('Saved clubs for a different or disconnected camera').selectOption('driver');
  await expect(progress).toContainText('Saved for another camera or mode');
  await expect(progress).toContainText('Switch back to this club’s saved camera and mode');
  await expect(progress).toContainText('Saved surface review matches');
  const unchanged = await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), key);
  expect(unchanged).toEqual(bag);

  activeMode = mode;
  opened = identity;
  await page.evaluate((key) => {
    const current = JSON.parse(localStorage.getItem(key)!);
    current.profiles[0].reference_px[0][0] = 2;
    localStorage.setItem(key, JSON.stringify(current));
  }, key);
  await page.reload();
  await goToClubs();
  await chosen.selectOption('driver');
  await expect(progress).toContainText('Saved optics match this camera and mode');
  await expect(progress).toContainText('Saved geometry no longer matches');
  await expect(progress).toContainText('Saved surface review is retained but no longer matches');
  await expect(progress).toContainText('Keep the matching camera optics');
  await expect(progress.getByText('Open saved surface review')).toHaveCount(0);
  expect(liveStarts).toBe(0);
});
