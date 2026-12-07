import { expect, test } from '@playwright/test';
import { clubBagKey, defaultPlayer } from '../../src/utils/realShotNamedClubStore';

test('desktop reuses the saved native calibration with an independently marked foreground', async ({ page }) => {
  const id = 'a'.repeat(32);
  const revision = 'b'.repeat(64);
  const targetHash = 'c'.repeat(64);
  const mode = { width: 180, height: 120, pixel_format: 'NV12' };
  const namedClub = {
    id: 'native-iron',
    playerId: defaultPlayer.id,
    club: 'Synthetic replay iron',
    camera_identity: 'fixture-native',
    mode,
    reference_px: [
      [20, 20],
      [70, 20],
      [70, 75],
      [20, 75],
    ],
    live_metric_setup: { reference_confirmed: true },
  };
  await page.addInitScript(
    ({ key, player, entry }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      localStorage.setItem(key, JSON.stringify({ players: [player], profiles: [entry] }));
    },
    { key: clubBagKey, player: defaultPlayer, entry: namedClub }
  );
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({ json: { state: 'disabled', enabled: false } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  const target = 6;
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id,
        mode,
        identity: { opened: namedClub.camera_identity, backend: 'media_foundation' },
        state: 'complete',
        source: 'native_camera_diagnostic',
        capture_purpose: 'automatic_shot_window',
        automatic_shot: {
          club_id: namedClub.id,
          replay_departure_bracket_indexes: [6, 7],
          replay_calibration_revision: revision,
        },
        frames: Array.from({ length: 9 }, (_, index) => ({
          index,
          sha256: index === target ? targetHash : 'd'.repeat(64),
          driver_sample: null,
        })),
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-replay-calibration', (route) =>
    route.fulfill({ json: { revision, physically_validated: false } })
  );
  const png =
    'iVBORw0KGgoAAAANSUhEUgAAALQAAAB4CAAAAAB+jIchAAAA7klEQVR42u3cwQmDQBAFUJWUkcJSypQwpaTMnAIhJniQ2eyENxdRBJ+fWcVdcL0u/WpboKGhoaGhoaGhoaGhoaeoy0+uej8846Y9oKGhoaGhoaGhoaFPV/aaQsjXTbRA5/tuTI/OT4di7p7Okvbeugy+Yegicym6ylyJLjMXouvMXuOjgpb0qKAlDQ39x+jsiA7tAQ0NPeHjQ9Kjopb0qKgLk46W7REtezpaDsToiP6iPnsv1ZPqsf8emH8lYMfusebydGZ06emaQek1Dg0NDQ0NDQ0NDQ0NXVKrn5JAQ0NDQ0NDQ0NDQ0NDQ0Mf1wP+vRY1P6x0owAAAABJRU5ErkJggg==';
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({ contentType: 'image/png', body: Buffer.from(png, 'base64') })
  );
  let queries = 0;
  let subpixelQueries = 0;
  let markerQueries = 0;
  await page.route('**/api/face-impact/camera-setup/continuous-native-partial-rim-review', (route) => {
    if (route.request().postDataJSON().operation === 'review_partial_markers') {
      markerQueries++;
      expect(route.request().postDataJSON()).toEqual({
        id,
        club_id: namedClub.id,
        club_profile: namedClub,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        operation: 'review_partial_markers',
      });
      return route.fulfill({
        json: {
          status: 'conditional_partial_marker_review',
          recording_id: id,
          target_frame_index: target,
          target_payload_sha256: targetHash,
          profile_revision: markerQueries === 1 ? 'stale' : revision,
          physically_validated: false,
          sensor_contact_time_known: false,
          archived: false,
          frame_indexes: [5, 6, 7],
          delivery_sequences: [120, 121, 122],
          original_luma_sha256: ['a'.repeat(64), 'b'.repeat(64), 'c'.repeat(64)],
          conditional_marker_ids: ['Heel high', 'Heel low', 'Toe low'],
          observed_pixels_px: [
            [24, 21],
            [31, 76],
            [66.4, 85],
          ],
          phase_sample_span: [0.35, 0.39],
          independent_holdout_errors_px: [0.21, 0.5, 0.58],
        },
      });
    }
    if (route.request().postDataJSON().operation === 'stress_ball_rim') {
      expect(route.request().postDataJSON()).toEqual({
        id,
        club_id: namedClub.id,
        club_profile: namedClub,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        operation: 'stress_ball_rim',
      });
      return route.fulfill({
        json: {
          status: 'conditional_ball_rim_stress',
          recording_id: id,
          target_frame_index: target,
          target_payload_sha256: targetHash,
          profile_revision: revision,
          physically_validated: false,
          sensor_contact_time_known: false,
          archived: false,
          frame_indexes: [6, 7],
          size_shifts: { attempted: 4, supported: 3, largest_supported_shift_mm: 2.45 },
          sector_omissions: { attempted: 8, supported: 7, largest_supported_shift_mm: 0.63 },
        },
      });
    }
    if (route.request().postDataJSON().operation === 'compare_pose_paths') {
      const following = route.request().postDataJSON().pose_neighbor === 'following';
      expect(route.request().postDataJSON()).toEqual({
        id,
        club_id: namedClub.id,
        club_profile: namedClub,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        operation: 'compare_pose_paths',
        ...(following && { pose_neighbor: 'following' }),
      });
      return route.fulfill({
        json: {
          status: 'conditional_pose_path_comparison',
          recording_id: id,
          target_frame_index: target,
          target_payload_sha256: targetHash,
          profile_revision: revision,
          physically_validated: false,
          sensor_contact_time_known: false,
          archived: false,
          frame_indexes: following ? [6, 7, 8] : [5, 6, 7],
          comparison: { baseline: { x_mm: 2, y_mm: 1 }, three_pose: { x_mm: following ? 2.8 : 3.2, y_mm: 1 } },
        },
      });
    }
    if (route.request().postDataJSON().operation === 'compare_subpixel') {
      subpixelQueries++;
      expect(route.request().postDataJSON()).toEqual({
        id,
        club_id: namedClub.id,
        club_profile: namedClub,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        operation: 'compare_subpixel',
        ...(subpixelQueries === 2 && { review_clipped_marker_wings: true }),
      });
      return route.fulfill({
        json: {
          status: 'conditional_subpixel_comparison',
          recording_id: id,
          target_frame_index: target,
          target_payload_sha256: targetHash,
          profile_revision: revision,
          physically_validated: false,
          sensor_contact_time_known: false,
          archived: false,
          frame_indexes: [6, 7],
          comparison: {
            ...(subpixelQueries === 2 && {
              clipped_marker_pose: {
                baseline: { x_mm: 2, y_mm: 1 },
                alternative: { x_mm: 2.23, y_mm: 1 },
                withheld_reason: null,
                clipped_lobes_supported: 1,
              },
            }),
            marker_pose: { baseline: { x_mm: 2, y_mm: 1 }, alternative: { x_mm: 2.4, y_mm: 1 }, withheld_reason: null },
            joint_pose_and_rim: {
              baseline: { x_mm: 2, y_mm: 1 },
              alternative: null,
              withheld_reason: 'Both independent subpixel alternatives must first qualify',
            },
            ball_rim: {
              baseline: { x_mm: 2, y_mm: 1 },
              alternative: null,
              withheld_reason: 'Original ball edge was unclear.',
              sampling_density: {
                frames:
                  subpixelQueries === 2
                    ? []
                    : [
                        {
                          frame_index: 6,
                          original_count: 62,
                          center_delta_mm: 0.73,
                          equal_ray_max_residual_rad: 0.0018,
                          density_balanced_max_residual_rad: 0.0017,
                        },
                        {
                          frame_index: 7,
                          original_count: 59,
                          center_delta_mm: 1.12,
                          equal_ray_max_residual_rad: 0.0015,
                          density_balanced_max_residual_rad: 0.0016,
                        },
                      ],
                physically_validated: false,
                withheld_reason:
                  subpixelQueries === 2 ? 'The alternative exceeds the original maximum residual.' : null,
              },
            },
          },
        },
      });
    }
    if (route.request().postDataJSON().operation === 'suggest_foreground') {
      expect(route.request().postDataJSON()).toEqual({
        id,
        club_id: namedClub.id,
        club_profile: namedClub,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        operation: 'suggest_foreground',
      });
      return route.fulfill({
        json: {
          status: 'foreground_suggestion_only',
          recording_id: id,
          target_frame_index: target,
          target_payload_sha256: targetHash,
          profile_revision: revision,
          physically_validated: false,
          archived: false,
          suggestion: {
            xyxy: [117, 16, 151, 97],
            operator_confirmation_required: true,
            physically_validated: false,
          },
        },
      });
    }
    expect(route.request().postDataJSON()).toEqual({
      id,
      club_id: namedClub.id,
      club_profile: namedClub,
      target_frame_index: target,
      target_payload_sha256: targetHash,
      observed_occlusion_xyxy: [117, 16, 151, 97],
      confirmed_visible_occluder: true,
      ...(queries === 3 && { allow_earlier_address: true }),
    });
    queries += 1;
    return route.fulfill({
      json: {
        status: 'conditional_visible_rim_review',
        recording_id: id,
        target_frame_index: target,
        target_payload_sha256: targetHash,
        profile_revision: queries === 1 ? 'stale' : revision,
        address_frame_indexes: queries < 3 ? [3, 4, 5] : [2, 3, 4],
        physically_validated: false,
        sensor_contact_time_known: false,
        archived: false,
        review: {
          candidate: {
            samples_xy_px: [
              [105, 38],
              [87, 57],
            ],
            subpixel: { edges: [{ interpolated_xy_px: [105, 37.75] }, { interpolated_xy_px: [86.8, 57] }] },
          },
        },
      },
    });
  });
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Replay & recordings' })
    .click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  const panel = page.getByLabel('Calibrated partial rim review');
  await panel.getByText('Review visible ball edge with saved calibration').click();
  const partial = panel.getByLabel('Three-marker Replay review');
  await partial.getByText('Check three visible club markers').click();
  const checkPartial = partial.getByRole('button', { name: 'Check the last stationary frame' });
  await checkPartial.click();
  await expect(partial.getByRole('alert')).toContainText('does not match');
  await expect(partial.getByRole('status')).toHaveCount(0);
  await checkPartial.click();
  await expect(partial.getByRole('status')).toContainText('Original frames 5, 6, 7');
  await expect(partial.getByRole('status').getByRole('listitem')).toHaveCount(3);
  await expect(partial.getByRole('status')).toContainText('Toe low: (66.4, 85.0) px');
  await expect(partial.getByRole('status')).toContainText('No missing dot or physical impact is inferred');
  if (process.env.OPENFLIGHT_PARTIAL_MARKER_SCREENSHOT)
    await partial.screenshot({ path: process.env.OPENFLIGHT_PARTIAL_MARKER_SCREENSHOT, type: 'jpeg' });
  await partial.getByText('Check three visible club markers').click();
  const stress = panel.getByLabel('Ball rim stress comparison');
  await stress.getByText('Stress the original ball rim').click();
  await stress.getByRole('button', { name: 'Run rim stress checks' }).click();
  await expect(stress.getByRole('status')).toContainText('3 of 4 scenarios still qualified');
  await expect(stress.getByRole('status')).toContainText('7 of 8 scenarios still qualified');
  await expect(stress.getByRole('status')).toContainText('not a physical uncertainty bound');
  if (process.env.OPENFLIGHT_RIM_STRESS_SCREENSHOT)
    await stress.screenshot({ path: process.env.OPENFLIGHT_RIM_STRESS_SCREENSHOT, type: 'jpeg' });
  await stress.getByText('Stress the original ball rim').click();
  const paths = panel.getByLabel('Contact pose model comparison');
  await paths.getByText('Compare two and three observed club poses').click();
  await paths.getByRole('button', { name: 'Use earlier pose' }).click();
  await expect(paths.getByRole('status')).toContainText('differ by 1.2 mm');
  await expect(paths.getByRole('status')).toContainText('not a measurement uncertainty bound');
  await paths.getByRole('button', { name: 'Use later pose' }).click();
  await expect(paths.getByRole('status')).toContainText('original frames 6, 7, 8');
  await expect(paths.getByRole('status')).toContainText('differ by 0.8 mm');
  if (process.env.OPENFLIGHT_POSE_PATH_SCREENSHOT) {
    await paths.screenshot({ path: process.env.OPENFLIGHT_POSE_PATH_SCREENSHOT, type: 'jpeg' });
  }
  await paths.getByText('Compare two and three observed club poses').click();
  const subpixel = panel.getByLabel('Native subpixel contact comparison');
  await subpixel.getByText('Compare subpixel marker and ball models').click();
  await subpixel.getByRole('button', { name: 'Compare subpixel models' }).click();
  await expect(subpixel.getByRole('status')).toContainText('Marker lobe fit: Conditional model change 0.40 mm');
  await expect(subpixel.getByRole('status')).toContainText(
    'Ball rim interpolation: Withheld. Original ball edge was unclear.'
  );
  await expect(subpixel.getByRole('status')).toContainText(
    'Marker and rim together: Withheld. Both independent subpixel alternatives must first qualify'
  );
  await expect(subpixel.getByRole('status')).toContainText('Frame 6: estimated ball center changed by 0.73 mm');
  await expect(subpixel.getByRole('status')).toContainText('Frame 7: estimated ball center changed by 1.12 mm');
  await expect(subpixel.getByRole('status')).toContainText('not measured error');
  await expect(subpixel.getByRole('status')).not.toContainText('Marker fit from unsaturated edges');
  if (process.env.OPENFLIGHT_RIM_DENSITY_SCREENSHOT) {
    await subpixel.getByText('This is a difference between two ball models').scrollIntoViewIfNeeded();
    await subpixel.getByRole('status').screenshot({
      path: process.env.OPENFLIGHT_RIM_DENSITY_SCREENSHOT,
      type: 'jpeg',
    });
  }
  await subpixel.getByLabel('Compare unsaturated edges of clipped markers').check();
  await expect(subpixel.getByRole('status')).toHaveCount(0);
  await subpixel.getByRole('button', { name: 'Compare subpixel models' }).click();
  await expect(subpixel.getByRole('status')).toContainText(
    'Marker fit from unsaturated edges: Conditional model change 0.23 mm'
  );
  await expect(subpixel.getByRole('status')).toContainText('Ball rim sampling: Withheld.');
  await expect(subpixel.getByRole('status')).not.toContainText('0.73 mm');
  if (process.env.OPENFLIGHT_NATIVE_SUBPIXEL_SCREENSHOT)
    await subpixel.screenshot({ path: process.env.OPENFLIGHT_NATIVE_SUBPIXEL_SCREENSHOT, type: 'jpeg' });
  await subpixel.getByText('Compare subpixel marker and ball models').click();
  await panel.getByRole('button', { name: 'Load last stationary original' }).click();
  const frame = panel.getByRole('img', { name: /Original frame 6/ });
  await expect(frame).toBeVisible();
  const check = panel.getByRole('button', { name: 'Check visible edge without saving' });
  await expect(check).toBeDisabled();
  await panel.getByRole('button', { name: 'Suggest a foreground box' }).click();
  await expect(panel.getByLabel('Visible foreground box')).toHaveValue('117, 16, 151, 97');
  await expect(panel.getByText('Unconfirmed suggestion.', { exact: false })).toBeVisible();
  await expect(panel.getByLabel('I can see the foreground')).not.toBeChecked();
  await expect(check).toBeDisabled();
  if (process.env.OPENFLIGHT_NATIVE_RIM_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_NATIVE_RIM_SCREENSHOT, type: 'jpeg' });
  }
  await panel.getByLabel('I can see the foreground').check();
  await check.click();
  await expect(panel.getByRole('alert')).toContainText('does not match');
  await expect(frame.getByLabel('Interpolated comparison, not observed pixels')).toHaveCount(0);
  await check.click();
  await expect(panel.getByRole('status')).toContainText('No Face Impact or sensor timing');
  await expect(frame.getByLabel('Interpolated comparison, not observed pixels').locator('circle')).toHaveCount(2);
  const allowEarlier = panel.getByLabel('Try an earlier stationary block');
  await expect(allowEarlier).not.toBeChecked();
  await check.click();
  await expect(panel.getByRole('alert')).toContainText('does not match');
  await expect(frame.getByLabel('Interpolated comparison, not observed pixels')).toHaveCount(0);
  await allowEarlier.check();
  await check.click();
  await expect(panel.getByRole('status')).toContainText('from address frames 2, 3, 4');
  if (process.env.OPENFLIGHT_EARLIER_ADDRESS_SCREENSHOT)
    await panel.screenshot({ path: process.env.OPENFLIGHT_EARLIER_ADDRESS_SCREENSHOT, type: 'jpeg' });
  await panel.getByLabel('Visible foreground box').fill('119, 18, 152, 99');
  await expect(check).toBeDisabled();
  await expect(panel.getByRole('status')).toHaveCount(0);
});

test('shows an imported confirmation only when its original frame is present', async ({ page }) => {
  const full = '1'.repeat(32);
  const cropped = '2'.repeat(32);
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [full, cropped] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
    const { id } = route.request().postDataJSON();
    return route.fulfill({
      json: {
        id,
        source: 'imported_original_recording',
        state: 'complete',
        mode: { width: 180, height: 120, pixel_format: 'NV12' },
        import_provenance: { original_first_index: 40, original_last_index: id === full ? 43 : 42 },
        automatic_shot: {
          replay_departure_bracket_indexes: [1, 2],
          replay_confirmation_frame_index: 3,
        },
        frames: Array.from({ length: id === full ? 4 : 3 }, (_, index) => ({
          index,
          host_timestamp_ns: 10_000_000 + index,
          original_export_frame_index: 40 + index,
          sha256: String(index + 1).repeat(64),
          driver_sample: null,
        })),
      },
    });
  });
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Replay & recordings' })
    .click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(full);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  const confirmation = page.getByLabel('Saved departure confirmation');
  await expect(confirmation).toContainText('clip frame 3 · original frame 43');
  await expect(confirmation).toContainText('not a measurement of contact time');
  await confirmation.getByRole('button', { name: 'Go to saved confirmation' }).click();
  await expect(page.getByLabel('Timeline')).toHaveValue('3');
  if (process.env.OPENFLIGHT_CONFIRMATION_SCREENSHOT)
    await confirmation.screenshot({ path: process.env.OPENFLIGHT_CONFIRMATION_SCREENSHOT, type: 'jpeg' });
  await page.getByLabel('Saved recording').selectOption(cropped);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await expect(confirmation).toContainText('No original confirmation is available in this clip');
  await expect(confirmation.getByRole('button', { name: 'Go to saved confirmation' })).toHaveCount(0);
  await expect(page.getByLabel('Timeline')).toHaveValue('1');
});
