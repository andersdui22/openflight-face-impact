import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const generatedFrame = readFileSync(new URL('./fixtures/v31-preview.jpg', import.meta.url));
const sizes = [
  [1280, 720],
  [1920, 1080],
  [2560, 1440],
  [3840, 2160],
] as const;
const mode = { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 };
const revision = 'a'.repeat(64);
const outline = [
  [-40, -22],
  [-40, 22],
  [40, 22],
  [40, -22],
];
const points = [
  [6, 8],
  [5, 6],
  [0, 0],
  [-4, 3],
  [3, 5],
];
const hypothesis_method = 'automatic_optical_rim_and_approach_crossing';
const identity = 'synthetic-visual-camera';

function syntheticShot(club_label: string, club_id: string, shot_id: string) {
  return {
    session_id: 'visual-session',
    shot_id,
    player_id: 'default',
    club_id,
    calibration_id: 'test-calibration',
    measurement_status: 'calibrated_input_estimate',
    recording_source: 'synthetic_camera_setup_fixture',
    physically_validated: false,
    departure_bracket_indexes: [350, 351],
    failure_reason: null,
    club_label,
    live_metric: {
      status: 'calibrated_input_estimate',
      physically_validated: false,
      sensor_contact_time_known: false,
      hypothesis_method,
      club_model_id: 'visual-model',
      geometry_revision: revision,
      outline_xy_mm: outline,
      impact: {
        x_mm: 6,
        y_mm: 8,
        radial_mm: 10,
        x_bounds_mm: [5, 7],
        y_bounds_mm: [7, 9],
        radial_bounds_mm: [9.3, 10.7],
      },
    },
  };
}

for (const [width, height] of sizes) {
  test(`Compact live training visual cases ${width}×${height}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    await page.addInitScript(
      ({ identity, mode }) => {
        Object.defineProperty(window, 'openFlightDesktop', {
          value: { workspace: 'desktop', backendAvailable: true, quit() {} },
        });
        localStorage.setItem(
          'openflight.face-impact.player-club-profiles.v2',
          JSON.stringify({
            players: [{ id: 'default', name: 'Synthetic visual example' }],
            profiles: [
              {
                id: 'iron',
                playerId: 'default',
                club: '7 iron',
                camera_identity: identity,
                mode,
                reference_px: [
                  [1, 1],
                  [9, 1],
                  [1, 8],
                  [9, 8],
                ],
              },
            ],
          })
        );
      },
      { identity, mode }
    );
    await page.route('**/api/camera/usb/status', (route) =>
      route.fulfill({
        json: {
          enabled: true,
          state: 'running',
          native_mode: mode,
          identity: { opened: identity, status: 'handle_match', backend: 'media_foundation' },
        },
      })
    );
    // The latest backend recording belongs to a different camera and native mode.
    // Auto-open it without granting it ownership of the live club selection.
    const olderRecording = {
      id: 'd'.repeat(32),
      state: 'complete',
      identity: { opened: 'synthetic-older-camera' },
      mode: { ...mode, numerator: 120 },
      frames: [],
    };
    let completed = false;
    await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
      route.fulfill({
        json: {
          recording: completed
            ? {
                id: olderRecording.id,
                state: olderRecording.state,
                elapsed_seconds: 1,
                countdown_remaining: 0,
                received: 0,
                written: 0,
                queue_depth: 0,
                queue_capacity: 32,
                rejected: 0,
                estimated_bytes: 0,
                free_bytes_at_start: 100_000_000,
              }
            : null,
        },
      })
    );
    await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
      expect(route.request().postDataJSON()).toEqual({ id: olderRecording.id });
      return route.fulfill({ json: olderRecording });
    });
    await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
      route.fulfill({ json: { recordings: [olderRecording.id] } })
    );
    let latest: ReturnType<typeof syntheticShot> | null = null;
    let withholdLatest = false;
    let includeSavedBlockers = false;
    let showEarlier = false;
    let aggregateRequests = 0;
    await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
      route.request().method() === 'POST'
        ? route.fulfill({
            json: {
              live: {
                state: latest ? 'locked' : 'stopped',
                run_id: latest ? 'visual-run' : undefined,
                dropped_frames: 0,
                confirmed_count: latest ? 5 : 0,
                armed_club_label: latest?.club_label,
                error: null,
                latest_eligible_shot: !withholdLatest || showEarlier ? latest : null,
                latest_shot: withholdLatest
                  ? {
                      ...latest,
                      shot_id: 'withheld-three',
                      live_metric: undefined,
                      measurement_status: 'withheld',
                      failure_reason: 'No usable contact evidence',
                      ...(includeSavedBlockers && { measurement_blockers: ['no_observed_optical_ball_rim'] }),
                    }
                  : latest,
              },
            },
          })
        : route.fallback()
    );
    await page.route('**/api/face-impact/camera-setup/continuous-metric-analytics', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      aggregateRequests++;
      expect(route.request().postDataJSON().filters).toEqual({
        session_id: 'visual-session',
        player_id: 'default',
        club_id: 'driver',
      });
      return route.fulfill({
        json: {
          schema: 'openflight-metric-analytics-v1',
          scope: 'all_matching_archive_rows',
          physical_statistics: null,
          physical_statistics_status: 'no_physically_validated_admission_path',
          estimate_group_count: 1,
          estimate_groups_truncated: false,
          estimate_groups: [
            {
              group_id: 'c'.repeat(64),
              player_id: 'default',
              club_id: 'driver',
              calibration_id: 'test-calibration',
              club_model_id: 'visual-model',
              geometryRevision: revision,
              recording_source: 'synthetic_camera_setup_fixture',
              hypothesis_method,
              evidence_class: 'calibrated_input_estimate',
              physically_validated: false,
              session_count: 1,
              sessions_truncated: false,
              sessions: [{ session_id: 'visual-session', count: 5 }],
              count: 5,
              outline_xy_mm: [...outline].reverse(),
              plotted_estimates: {
                points_xy_mm_newest_saved_first: points,
                limit: 256,
                truncated: false,
                review_targets: points.map((_, index) => ({
                  session_id: 'visual-session',
                  shot_id: `face${index.toString(16).padStart(28, '0')}`,
                  replay_recording_id: index === 1 ? olderRecording.id : null,
                })),
              },
              heatmap: {
                origin_xy_mm: [-40, -22],
                cell_size_xy_mm: [10, 44 / 6],
                counts_low_to_high_y: Array.from({ length: 6 }, (_, i) =>
                  Array.from({ length: 8 }, (_, j) => (i === 3 && j === 4 ? 4 : i === 2 && j === 3 ? 1 : 0))
                ),
              },
            },
          ],
        },
      });
    });
    await page.route(/\/api\/camera\/preview\.jpg\?frame=/, (route) =>
      route.fulfill({ contentType: 'image/jpeg', body: generatedFrame })
    );
    await page.goto('/');
    const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
    const stage = page.getByRole('region', { name: 'Latest Face Impact' });
    const face = stage.getByRole('img', { name: 'Clubface impact display' });
    const quickClub = stage.getByLabel('Quick club selection');
    await quickClub.selectOption('iron');
    completed = true;
    await nav.getByRole('button', { name: 'History & replay', exact: true }).click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Replay & recordings', exact: true })
      .click();
    const savedRecording = page.getByLabel('Saved recording');
    await expect(savedRecording).toBeVisible();
    await expect(savedRecording).toHaveValue(olderRecording.id);
    await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    await expect(quickClub).toHaveValue('iron');
    await expect(quickClub).toBeEnabled();
    await expect(stage).toContainText('7 iron');
    await expect(face).toHaveAttribute('data-club-art-family', 'iron');
    await expect(stage.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['—', '—', '—']);
    const sensitivity = stage.getByLabel('Model sensitivity range');
    await expect(sensitivity).toHaveCount(0);
    const hero = (await face.boundingBox())!;
    expect(hero.width).toBeLessThan(width * 0.5);
    expect(hero.height).toBeLessThan(height * 0.26);
    expect(hero.height).toBeGreaterThan(90);
    const panels = await Promise.all(
      ['Face Impact', 'Swing Path', 'Ground Contact', 'Session Heatmap'].map((name) =>
        stage.getByRole('region', { name, exact: true }).boundingBox()
      )
    );
    for (const panel of panels) {
      expect(panel).not.toBeNull();
      expect(panel!.y + panel!.height).toBeLessThanOrEqual(height);
      expect(Math.abs(panel!.width - panels[0]!.width)).toBeLessThan(2);
      expect(Math.abs(panel!.height - panels[0]!.height)).toBeLessThan(2);
    }
    await expect(stage.getByTestId('live-density')).toHaveCount(0);
    const metrics = (await stage.getByLabel('Latest strike offsets').boundingBox())!;
    expect(metrics.y + metrics.height).toBeLessThanOrEqual(height);
    const start = (await stage.getByRole('button', { name: 'Enable automatic shots' }).boundingBox())!;
    expect(start.y).toBeGreaterThanOrEqual(0);
    expect(start.y + start.height).toBeLessThanOrEqual(height);

    await expect(nav.getByRole('button')).toHaveCount(6);
    await page.screenshot({ path: info.outputPath('01-iron-empty.png') });

    latest = syntheticShot('7 iron', 'iron', 'one');
    const review = stage.getByRole('button', { name: 'Review estimates' });
    await expect(stage.getByRole('region', { name: 'Face Impact', exact: true })).toContainText(
      'No physically validated impact point.'
    );
    await expect(stage.getByRole('region', { name: 'Swing Path' })).toContainText('Inconclusive');
    await expect(stage.getByRole('region', { name: 'Ground Contact' })).toContainText('Inconclusive');
    await expect(stage.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['—', '—', '—']);
    await expect(stage.getByTestId('live-latest-spot')).toHaveCount(0);
    await page.screenshot({ path: info.outputPath('02a-iron-saved-validated-only.png') });
    await review.click();
    await expect(stage.getByTestId('live-latest-spot')).toBeVisible();
    await expect(stage.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['6.0 mm', '8.0 mm', '10.0 mm']);
    await expect(sensitivity).toContainText('X +5.0 to +7.0 mm · Y +7.0 to +9.0 mm · From center 9.3 to 10.7 mm');
    await expect(sensitivity).toContainText('Not a physical uncertainty bound.');
    const metricsWithRange = (await stage.getByLabel('Latest strike offsets').boundingBox())!;
    expect(metricsWithRange.y + metricsWithRange.height).toBeLessThanOrEqual(height);
    await page.screenshot({ path: info.outputPath('02-iron-shot.png') });
    if (width === 1280 && process.env.OPENFLIGHT_LIVE_SENSITIVITY_SCREENSHOT) {
      await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_SENSITIVITY_SCREENSHOT, type: 'jpeg' });
    }
    latest = syntheticShot('Driver', 'driver', 'two');
    await expect(face).toHaveAttribute('data-club-art-family', 'driver');
    await page.screenshot({ path: info.outputPath('03-driver-shot.png') });
    await review.click();
    await expect(stage.getByTestId('live-latest-spot')).toHaveCount(0);
    await page.screenshot({ path: info.outputPath('03a-driver-saved-validated-only.png') });
    await review.click();
    expect(aggregateRequests).toBe(0);
    await stage.getByRole('button', { name: 'Heatmap', exact: true }).click();
    await expect(stage.getByTestId('live-density')).toBeVisible();
    await expect(stage.getByText('Fixed scale', { exact: false })).toBeVisible();
    await page.screenshot({ path: info.outputPath('04-heatmap.png') });
    await stage.getByRole('button', { name: 'All strikes', exact: true }).click();
    await expect(stage.getByTestId('live-strike-cloud').locator('circle')).toHaveCount(points.length);
    await expect(sensitivity).toHaveCount(0);
    expect(aggregateRequests).toBe(1);
    await page.screenshot({ path: info.outputPath('05-all-strikes.png') });
    if (width === 1280) {
      const pick = stage.getByLabel('Strike in this session');
      await pick.selectOption(`face${'0'.repeat(28)}`);
      await expect(stage.getByRole('button', { name: 'Replay selected strike' })).toBeDisabled();
      await expect(stage.getByText('No original clip was kept.', { exact: true })).toBeVisible();
      await pick.selectOption(`face${'0'.repeat(27)}1`);
      await expect(stage.locator('[data-selected-strike="true"]')).toHaveCount(1);
      const opening = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
      if (process.env.OPENFLIGHT_ALL_STRIKES_SCREENSHOT) {
        await page.screenshot({ path: process.env.OPENFLIGHT_ALL_STRIKES_SCREENSHOT, type: 'jpeg', quality: 72 });
      }
      await stage.getByRole('button', { name: 'Replay selected strike' }).click();
      expect((await (await opening).json()).id).toBe(olderRecording.id);
      await expect(page.getByLabel('Saved recording')).toHaveValue(olderRecording.id);
      await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    }
    if (width === 1920) {
      await page.getByRole('button', { name: 'Full screen', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Exit full screen' })).toBeVisible();
      await page.getByRole('button', { name: 'Exit full screen' }).click();
    }
    withholdLatest = true;
    await stage.getByRole('button', { name: 'Latest shot', exact: true }).click();
    await expect(stage.getByText('Shot saved without a supported impact point.', { exact: false })).toBeVisible();
    await expect(stage.getByTestId('live-latest-spot')).toHaveCount(0);
    await expect(sensitivity).toHaveCount(0);
    await expect(stage.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['—', '—', '—']);
    showEarlier = true;
    await expect(
      stage.getByText('Showing the previous eligible impact, not the latest registered shot.')
    ).toBeVisible();
    await expect(stage.getByTestId('live-latest-spot')).toBeVisible();
    await expect(stage.getByLabel('Latest strike offsets').locator('dd')).toHaveText(['6.0 mm', '8.0 mm', '10.0 mm']);
    await expect(stage.getByLabel('Latest shot withholding reason')).toContainText('No usable contact evidence');
    if (width === 1280) {
      includeSavedBlockers = true;
      await expect(stage.getByLabel('Latest shot withholding reason')).toContainText(
        'The original images did not verify a usable ball outline.'
      );
      await expect(stage.getByLabel('Latest shot withholding reason')).not.toContainText('No usable contact evidence');
    }
    if (width === 1280 && process.env.OPENFLIGHT_LATEST_ELIGIBLE_SCREENSHOT) {
      await page.screenshot({ path: process.env.OPENFLIGHT_LATEST_ELIGIBLE_SCREENSHOT, type: 'jpeg' });
    }
    await nav.getByRole('button', { name: 'Settings', exact: true }).click();
    await page
      .getByRole('navigation', { name: 'Face Impact section' })
      .getByRole('button', { name: 'Camera setup', exact: true })
      .click();
    await expect(page.getByRole('heading', { name: 'Camera setup', level: 1 })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).toBeVisible();
    const preview = page.getByRole('img', { name: /Live USB camera preview/ });
    await expect.poll(() => preview.evaluate((image) => (image as HTMLImageElement).naturalWidth)).toBe(320);
    await page.screenshot({ path: info.outputPath('06-camera-setup.png') });
  });
}
