import { expect, test } from '@playwright/test';

test('fits optics with automatic frame selection and reuses it with a matching recording only', async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 800, height: 480 });
  const first = 'a'.repeat(32);
  const same = 'b'.repeat(32);
  const other = 'c'.repeat(32);
  const identity = 'fixture-camera';
  const mode = { width: 640, height: 480, format: 2, numerator: 210, denominator: 1, pixel_format: 'NV12' };
  const frame = { index: 0, host_timestamp_ns: 10, driver_sample: null };
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [first, same, other] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
    const { id } = route.request().postDataJSON();
    return route.fulfill({
      json: {
        id,
        frames: [frame],
        state: 'complete',
        identity: { opened: identity },
        mode: id === other ? { ...mode, numerator: 120 } : mode,
      },
    });
  });
  const candidate = {
    schema: 'openflight-real-shot-calibration-candidate-v1',
    candidate_sha256: 'a'.repeat(64),
    recording_id: first,
    camera_identity: identity,
    mode,
    board: { columns: 8, rows: 6, square_size_mm: 15 },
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
    view_selection: {
      fit_frame_indexes: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
      validation_frame_indexes: [10, 11, 12],
      sampled_frame_count: 21,
    },
  };
  await page.route('**/api/face-impact/camera-setup/continuous-calibrate', (route) => {
    expect(route.request().postDataJSON()).toEqual({
      id: first,
      columns: 8,
      rows: 6,
      square_size_mm: 15,
      auto_select_views: true,
    });
    return route.fulfill({ json: candidate });
  });
  await page.goto('/');
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const summary = page.getByText('Continuous Recording and Frame Replay', { exact: true });
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  const select = page.getByLabel('Saved recording');
  async function open(id: string) {
    await select.selectOption(id);
    const req = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
    await req;
  }
  await open(first);
  const optics = page.getByLabel('Real-shot calibration candidate');
  await optics.getByText('Prepare camera and clubface calibration', { exact: true }).click();
  await optics.getByLabel('Inner corner columns').fill('8');
  await optics.getByLabel('Inner corner rows').fill('6');
  await optics.getByLabel('Measured square').fill('15');
  await optics.getByRole('button', { name: 'Find suitable frames and fit optics' }).click();
  await expect(optics.getByText(/Sampled 21 views/)).toContainText('Held-out frames: 10, 11, 12');
  await expect(optics.getByRole('status')).toContainText('physical impact are not validated');
  if (process.env.OPENFLIGHT_CAMERA_SCREENSHOT) {
    await optics.screenshot({ path: process.env.OPENFLIGHT_CAMERA_SCREENSHOT, type: 'jpeg' });
  }
  await open(same);
  const scale = page.getByText('Scale a planar dot reference with a measured board', { exact: true });
  const activeOptics = page.getByLabel('Real-shot calibration candidate');
  await activeOptics.getByText('Prepare camera and clubface calibration', { exact: true }).click();
  await scale.click();
  await expect(
    activeOptics.getByText('Reuses compatible saved or newly fitted camera optics', { exact: false })
  ).toBeVisible();
  await activeOptics.getByLabel('Board frame index').fill('0');
  await activeOptics.getByLabel('I physically placed the dots', { exact: false }).check();
  await page.route('**/api/face-impact/camera-setup/continuous-setup-reference', (route) => {
    const payload = route.request().postDataJSON();
    expect(JSON.parse(payload.scale_calibration_json).recording_id).toBe(first);
    expect(payload.id).toBe(same);
    return route.fulfill({
      json: {
        planar_scale: {
          marker_xy_mm: [
            [1, 2],
            [4, 2],
            [1, 6],
            [4, 6],
          ],
          validation_rms_mm: 0.1,
        },
      },
    });
  });
  await activeOptics.getByRole('button', { name: 'Estimate planar marker scale' }).click();
  await expect(activeOptics.getByRole('status')).toContainText('Not a calibrated face center');
  const multi = page.getByLabel('Multi-view marker calibration');
  await multi.getByText('Review multi-view marker geometry').click();
  await multi.getByRole('button', { name: 'Use matching camera optics' }).click();
  await expect(multi.getByLabel('Evidence source')).toHaveValue('collected');
  await expect(multi.getByLabel('Club calibration evidence progress')).toContainText('0 fit views');
  await multi.getByText('Annotate saved calibration frames', { exact: true }).click();
  await expect(multi.getByRole('button', { name: 'Detect board on replay frame 0' })).toBeEnabled();
  await open(other);
  await expect(multi.getByRole('button', { name: 'Use matching camera optics', includeHidden: true })).toHaveCount(0);
  await page.evaluate((saved) => {
    localStorage.setItem(
      'openflight.face-impact.player-club-profiles.v2',
      JSON.stringify({
        players: [{ id: 'default', name: 'Default player' }],
        profiles: [
          {
            id: 'fixture-club',
            playerId: 'default',
            club: 'Fixture iron',
            camera_identity: saved.camera_identity,
            mode: saved.mode,
            calibration_json: JSON.stringify(saved),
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
  }, candidate);
  await page.reload();
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await open(same);
  await multi.getByText('Review multi-view marker geometry').click();
  await multi.getByRole('button', { name: 'Use matching camera optics' }).click();
  await expect(multi.getByLabel('Evidence source')).toHaveValue('collected');
  await open(other);
  await expect(multi.getByRole('button', { name: 'Use matching camera optics', includeHidden: true })).toHaveCount(0);
  let reusedNamedFrames = 0;
  await page.route('**/api/face-impact/camera-setup/multiview-suggest-views', (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.id).toBe(same);
    expect(payload.rigid_board_attachment_confirmed).toBe(true);
    expect(payload.club_board_square_size_mm).toBe(20);
    expect(JSON.parse(payload.optics_candidate_json).recording_id).toBe(first);
    if (payload.named_club_review) {
      expect(payload.include_board_receipts).toBe(true);
      expect(payload.named_club_review).toMatchObject({
        player_id: 'sample-player',
        club_id: 'sample-driver',
        confirmed_same_assembly: true,
        marker_review: { recording_id: same },
      });
      reusedNamedFrames++;
    }
    const frames = [0, 1, 2, 3, 4].map((index) => ({
      index,
      frame_sha256: String(index).repeat(64),
      ...(payload.named_club_review && { ordered_board_pixels_sha256: 'a'.repeat(64) }),
    }));
    return route.fulfill({
      json: {
        fit_views: frames.slice(0, 3),
        validation_views: frames.slice(3),
        physically_validated: false,
        ...(!payload.named_club_review && {
          board_direction_precheck: {
            basis: 'unconfirmed_board_center_only',
            status: 'more_sideways_separation_needed',
            physically_validated: false,
          },
        }),
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/multiview-board-annotation', (route) => {
    const { index, ordered_board_pixels_sha256: order, club_board_square_size_mm } = route.request().postDataJSON();
    expect(club_board_square_size_mm).toBe(20);
    return route.fulfill({
      json: {
        index,
        frame_sha256: String(index).repeat(64),
        requires_orientation_confirmation: true,
        ...(order && { matched_board_orientation: 0 }),
        image_size: [640, 480],
        board_choices: [
          {
            board_pixels_px: [[10, 10]],
            origin_px: [10, 10],
            positive_x_corner_px: [90, 10],
            positive_y_corner_px: [10, 90],
          },
        ],
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/png',
      body: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jAm0AAAAASUVORK5CYII=',
        'base64'
      ),
    })
  );
  await open(same);
  await multi.getByText('Review multi-view marker geometry').click();
  await multi.getByRole('button', { name: 'Use matching camera optics' }).click();
  await multi.getByLabel('The board was rigidly fixed').check();
  await multi.getByText('Annotate saved calibration frames', { exact: true }).click();
  await multi.getByLabel('Measured square size in this club recording').fill('20');
  await multi.getByRole('button', { name: 'Suggest three fitting and two independent check frames' }).click();
  const plan = multi.getByRole('group', { name: 'Guided calibration frames', exact: true });
  await expect(plan.getByRole('status')).toContainText('move the club and attached board sideways together');
  await expect(plan.getByRole('button', { name: /Fit frame/ })).toHaveCount(3);
  await expect(plan.getByRole('button', { name: /Check frame/ })).toHaveCount(2);
  await plan.getByRole('button', { name: 'Check frame 3', exact: true }).click();
  await expect(multi.getByLabel('Use this frame for')).toHaveValue('validation_views');
  await expect(multi.getByLabel('Use this frame for')).toBeDisabled();
  await expect(multi.getByText('Independent check frame:', { exact: false })).toBeVisible();
  await expect(multi.getByRole('button', { name: 'Suggest marker identities', exact: true })).toHaveCount(0);
  if (process.env.OPENFLIGHT_GUIDED_SCREENSHOT) {
    await plan.screenshot({ path: process.env.OPENFLIGHT_GUIDED_SCREENSHOT, type: 'jpeg' });
  }
  await page.route('**/api/face-impact/camera-setup/multiview-face-landmarks', (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.id).toBe(same);
    expect(payload.visible_face_landmarks_confirmed).toBe(true);
    expect(payload.club_board_square_size_mm).toBe(20);
    expect(payload.landmark_ids).toEqual(['toe']);
    expect(payload.annotations.fit_views.map((row: { index: number }) => row.index)).toEqual([0, 1, 2]);
    expect(payload.annotations.validation_views.map((row: { index: number }) => row.index)).toEqual([3, 4]);
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-face-landmarks-review-v1',
        recording_id: same,
        face_origin_known: false,
        metric_impact_ready: false,
        physically_validated: false,
        landmarks: [{ label: 'toe', xyz_board_mm: [80, 5, 6], evidence: { held_out_max_error_px: 0.1 } }],
      },
    });
  });
  const face = multi.getByLabel('Review visible face landmarks', { exact: true });
  await face.getByText('Review visible face landmarks', { exact: true }).click();
  await face.getByText('Mark face landmarks in saved frames', { exact: true }).click();
  const review = face.getByRole('button', { name: 'Review only the supported face landmarks' });
  await expect(review).toBeDisabled();
  await face.getByRole('button', { name: 'Suggest three fitting and two independent check frames' }).click();
  const facePlan = face.getByRole('group', { name: 'Guided calibration frames', exact: true });
  for (const [index, role] of [
    [0, 'Fit'],
    [1, 'Fit'],
    [2, 'Fit'],
    [3, 'Check'],
    [4, 'Check'],
  ] as const) {
    await facePlan.getByRole('button', { name: `${role} frame ${index}`, exact: true }).click();
    await face.getByLabel('Board orientation').selectOption('0');
    await face.getByLabel('I confirm the physical board origin and both axes').check();
    await face.getByLabel('Face landmark to mark').selectOption('toe');
    const photo = face.getByRole('img', { name: 'Raw saved frame for face landmark annotation' });
    await photo.click({ position: { x: 120, y: 120 } });
    await face.getByRole('button', { name: 'Add annotated frame' }).click();
    await expect(facePlan.getByRole('button', { name: `${role} frame ${index} (reviewed)` })).toBeDisabled();
  }
  await expect(face.getByLabel('Face landmark evidence')).toContainText(
    'Toe reference: 3/3 fit, 2/2 check. Ready to review.'
  );
  await expect(face.getByLabel('Face landmark evidence')).toContainText(
    'Identifiable face reference centre: 0/3 fit, 0/2 check. Withheld'
  );
  await expect(review).toBeDisabled();
  await face.getByLabel('I marked the same physical landmarks in the fitting and check frames').check();
  await review.click();
  const result = face.getByLabel('Face landmark review result');
  await expect(result).toContainText('Toe reference: maximum held-out error 0.10 px.');
  await expect(result).toContainText('No club profile changed');
  await expect(result).not.toContainText('centre');
  if (process.env.OPENFLIGHT_FACE_LANDMARK_SCREENSHOT) {
    await face.getByLabel('Face landmark evidence').screenshot({
      path: process.env.OPENFLIGHT_FACE_LANDMARK_SCREENSHOT,
      type: 'jpeg',
    });
  }
  await face.getByRole('button', { name: 'Remove frame 4', exact: true }).click();
  await expect(result).toHaveCount(0);
  await expect(review).toBeDisabled();
  let includeMeasuredCurvature = false;
  await page.route('**/api/face-impact/camera-setup/multiview-face-surface', (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.id).toBe(same);
    expect(payload.strike_side_confirmed).toBe(true);
    expect(payload.club_board_square_size_mm).toBe(20);
    expect(payload.landmark_ids).toHaveLength(21);
    expect(payload.landmark_ids.slice(3, 11)).toEqual(Array.from({ length: 8 }, (_, i) => `surface-${i + 1}`));
    expect(payload.landmark_ids.slice(11, 15)).toEqual(Array.from({ length: 4 }, (_, i) => `check-${i + 1}`));
    expect(payload.annotations.fit_views).toHaveLength(3);
    expect(payload.annotations.validation_views).toHaveLength(2);
    expect(payload.scale_check).toEqual({ measured_mm: 35, confirmed_independent: true });
    if (payload.named_club_review) {
      expect(payload.named_club_review).toMatchObject({
        player_id: 'sample-player',
        club_id: 'sample-driver',
        confirmed_same_assembly: true,
        profile: { camera_identity: identity, mode },
        marker_review: { recording_id: same },
      });
    }
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-club-surface-review-v1',
        surface: 'curved',
        ...(includeMeasuredCurvature && { bulge_radius_mm: 255, roll_radius_mm: 280 }),
        review_preview: {
          outline_xy: [
            [-40, -25],
            [40, -25],
            [40, 25],
            [-40, 25],
          ],
          fit_xy: [
            [-34, -20],
            [-12, -20],
            [12, -20],
            [34, -20],
            [-34, 20],
            [-12, 20],
            [12, 20],
            [34, 20],
          ],
          check_xy: [
            [-19, -11],
            [19, 9],
            [-22, 16],
            [22, -16],
          ],
        },
        recording_id: same,
        physically_validated: false,
        metric_impact_ready: false,
        scale_check_error_mm: 0.1,
        surface_fit_rms_mm: 0.2,
        independent_surface_check_max_error_mm: 0.3,
        max_landmark_check_error_px: 0.4,
        ...(payload.named_club_review && {
          named_club_face_review: {
            player_id: 'sample-player',
            club_id: 'sample-driver',
            shared_fit_indexes: [0, 1, 2],
            shared_check_indexes: [3, 4],
            physically_validated: false,
            metric_impact_ready: false,
            anatomical_marker_positions: Array.from({ length: 4 }, (_, i) => ({
              marker_id: `marker-${i}`,
              xyz_face_mm: [i * 3, 10, 0],
            })),
          },
        }),
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/multiview-face-fit-proposal', (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.id).toBe(same);
    expect(payload.source).toEqual({ index: 0, frame_sha256: '0'.repeat(64) });
    expect(payload.target).toEqual({ index: 1, frame_sha256: '1'.repeat(64) });
    expect(payload.confirmed_source_observation).toBe(true);
    expect(payload.club_board_square_size_mm).toBe(20);
    expect(Object.keys(payload.observed_points)).toEqual(Array.from({ length: 8 }, (_, i) => `surface-${i + 1}`));
    return route.fulfill({
      json: {
        schema: 'openflight-recorded-surface-fit-proposal-v1',
        recording_id: same,
        source: payload.source,
        target: payload.target,
        evidence_class: 'suggested_correspondence_requires_review',
        physically_validated: false,
        observation_saved: false,
        proposals: Object.keys(payload.observed_points).map((landmark_id) => ({
          landmark_id,
          pixel_xy: landmark_id === 'surface-1' ? [260, 200] : null,
        })),
      },
    });
  });
  const surface = multi.getByLabel('Review measured club surface', { exact: true });
  await surface.getByText('Review measured club surface', { exact: true }).click();
  await surface.getByText('Mark physical surface points in saved frames', { exact: true }).click();
  const surfaceReview = surface.getByRole('button', { name: 'Review the measured surface' });
  await expect(surfaceReview).toBeDisabled();
  await expect(surface.getByText('Club clip: 20 mm per square')).toBeVisible();
  if (process.env.OPENFLIGHT_SCALE_SCREENSHOT) {
    await surface.screenshot({ path: process.env.OPENFLIGHT_SCALE_SCREENSHOT });
  }
  const clubBag = await page.evaluate(
    ({ identity, mode, candidate, same }) => {
      const raw = JSON.stringify({
        players: [{ id: 'sample-player', name: 'Software test player' }],
        profiles: [
          {
            id: 'sample-driver',
            playerId: 'sample-player',
            club: 'Synthetic driver',
            camera_identity: identity,
            mode,
            calibration_json: JSON.stringify(candidate),
            reference_px: [
              [1, 1],
              [1, 6],
              [8, 6],
              [8, 1],
            ],
            marker_geometry_review: {
              recording_id: same,
              club_board: { columns: 8, rows: 6, square_size_mm: 20 },
              markers_by_reference_index: Array.from({ length: 4 }, (_, i) => ({ marker_id: `marker-${i}` })),
            },
          },
        ],
      });
      localStorage.setItem('openflight.face-impact.player-club-profiles.v2', raw);
      window.dispatchEvent(new Event('openflight:named-club-bag-changed'));
      return raw;
    },
    { identity, mode, candidate, same }
  );
  await surface
    .getByLabel('Compare with saved club')
    .selectOption({ label: 'Synthetic driver · Software test player' });
  await expect(surface.getByRole('button', { name: 'Use saved club review frames' })).toHaveCount(0);
  await surface.getByLabel('I confirm this is the same physical club', { exact: false }).check();
  await surface.getByRole('button', { name: 'Use saved club review frames' }).click();
  await expect(surface.getByRole('button', { name: 'Fit frame 0', exact: true })).toBeVisible();
  expect(reusedNamedFrames).toBe(1);
  if (process.env.OPENFLIGHT_REUSED_VIEWS_SCREENSHOT) {
    await surface
      .getByRole('group', { name: 'Guided calibration frames', exact: true })
      .screenshot({ path: process.env.OPENFLIGHT_REUSED_VIEWS_SCREENSHOT, type: 'jpeg' });
  }
  await expect(surface.getByLabel('Physical surface evidence progress')).toContainText('Physical fitting points: 0/8');
  const surfaceFrames = surface.getByRole('group', { name: 'Guided calibration frames', exact: true });
  for (const [index, use] of [
    [0, 'Fit'],
    [1, 'Fit'],
    [2, 'Fit'],
    [3, 'Check'],
    [4, 'Check'],
  ] as const) {
    await surfaceFrames.getByRole('button', { name: `${use} frame ${index}`, exact: true }).click();
    await expect(surface.getByLabel('Board orientation')).toHaveValue('0');
    await expect(surface.getByLabel('I confirm the physical board origin and both axes')).not.toBeChecked();
    await surface.getByLabel('Board orientation').selectOption('0');
    await surface.getByLabel('I confirm the physical board origin and both axes').check();
    const photo = surface.getByRole('img', { name: 'Raw saved frame for face landmark annotation' });
    const propose = surface.getByRole('button', { name: 'Suggest visible fitting points' });
    if (index === 1) {
      await propose.click();
      const suggestions = surface.getByLabel('Fitting point suggestions');
      await expect(suggestions).toContainText('1 suggested · 7 withheld');
      await expect(surface.getByLabel('Clicked landmark coordinates').locator('li')).toHaveCount(0);
      await expect(surface.getByRole('button', { name: 'Add annotated frame' })).toBeDisabled();
      if (process.env.OPENFLIGHT_FIT_PROPOSAL_SCREENSHOT) {
        await suggestions.screenshot({ path: process.env.OPENFLIGHT_FIT_PROPOSAL_SCREENSHOT, type: 'jpeg' });
      }
      await suggestions.getByRole('button', { name: 'Confirm visible surface-1' }).click();
      await expect(surface.getByLabel('Clicked landmark coordinates')).toContainText('surface-1: 260.0, 200.0 px');
    }
    if (index === 0 || use === 'Check') await expect(propose).toHaveCount(0);
    for (let point = 0; point < (index === 1 ? 20 : 21); point++) {
      await photo.click({ position: { x: 120 + point * 3, y: 120 + 8 * Math.floor(point / 4) } });
    }
    await surface.getByRole('button', { name: 'Add annotated frame' }).click();
  }
  await surface.getByLabel('Compare with saved club').selectOption({ label: 'Review surface only' });
  await expect(surface.getByLabel('Physical surface evidence progress')).toContainText('Physical fitting points: 8/8');
  await expect(surface.getByLabel('Physical surface evidence progress')).toContainText(
    'Separate physical check points: 4/4'
  );
  await surface.getByRole('combobox', { name: 'Face surface', exact: true }).selectOption('curved');
  await surface.getByRole('combobox', { name: 'Actual club hand', exact: true }).selectOption('right');
  await surface.getByLabel('Independently measured span (mm)').fill('35');
  await surface.getByLabel('I marked the same physical points', { exact: false }).check();
  await expect(surfaceReview).toBeDisabled();
  await surface.getByLabel('I measured that separate physical span').check();
  await surfaceReview.click();
  const surfaceResult = surface.getByLabel('Measured surface review result');
  await expect(surfaceResult).toContainText('Review candidate only');
  await expect(surfaceResult.getByRole('img', { name: 'Observed surface sample preview' })).toBeVisible();
  await expect(surfaceResult).toContainText('not a verified sweet spot');
  if (process.env.OPENFLIGHT_FACE_SURFACE_SCREENSHOT) {
    await surfaceResult.screenshot({ path: process.env.OPENFLIGHT_FACE_SURFACE_SCREENSHOT, type: 'jpeg' });
  }
  await surface
    .getByLabel('Compare with saved club')
    .selectOption({ label: 'Synthetic driver · Software test player' });
  await expect(surfaceReview).toBeDisabled();
  await surface.getByLabel('I confirm this is the same physical club', { exact: false }).check();
  await surfaceReview.click();
  await expect(surfaceResult).toContainText('Synthetic driver: compared 4 saved markers');
  expect(await page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2'))).toBe(
    clubBag
  );
  if (process.env.OPENFLIGHT_NAMED_SURFACE_SCREENSHOT) {
    await surfaceResult.screenshot({ path: process.env.OPENFLIGHT_NAMED_SURFACE_SCREENSHOT, type: 'jpeg' });
  }
  await surfaceResult.getByRole('button', { name: 'Save surface review for this club' }).click();
  await expect(surface.getByRole('alert')).toHaveText('Review the exact original fitting and independent views again.');
  expect(await page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2'))).toBe(
    clubBag
  );
  includeMeasuredCurvature = true;
  await surfaceReview.click();
  await expect(surfaceResult).toContainText('Synthetic driver: compared 4 saved markers');
  await surfaceResult.getByRole('button', { name: 'Save surface review for this club' }).click();
  const savedNotice = surface.getByText('Saved a review for Synthetic driver. Live calibration is unchanged.');
  await expect(savedNotice).toBeVisible();
  if (process.env.OPENFLIGHT_SAVED_SURFACE_SCREENSHOT) {
    await savedNotice.screenshot({ path: process.env.OPENFLIGHT_SAVED_SURFACE_SCREENSHOT, type: 'jpeg' });
  }
  const savedBag = await page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2')!);
  const { recorded_surface_reviews: savedReviews, ...untouched } = JSON.parse(savedBag).profiles[0];
  expect(untouched).toEqual(JSON.parse(clubBag).profiles[0]);
  expect(savedReviews).toMatchObject([
    {
      recordingId: same,
      physicallyValidated: false,
      metricImpactReady: false,
      markerGeometry: {
        bulgeRadiusMm: 255,
        rollRadiusMm: 280,
        markers: Array.from({ length: 4 }, (_, i) => ({ markerId: `marker-${i}`, xyzMm: [i * 3, 10, 0] })),
      },
    },
  ]);
  await surface.getByLabel('I confirm this is the same physical club', { exact: false }).check();
  await surfaceReview.click();
  await expect(surfaceResult).toContainText('Synthetic driver: compared 4 saved markers');
  await page.evaluate((raw) => {
    localStorage.setItem(
      'openflight.face-impact.player-club-profiles.v2',
      JSON.stringify({ ...JSON.parse(raw), profiles: [] })
    );
    window.dispatchEvent(new Event('openflight:named-club-bag-changed'));
  }, clubBag);
  await expect(surfaceResult).toHaveCount(0);
  await expect(surfaceReview).toBeDisabled();
  await surface.getByLabel('Compare with saved club').selectOption({ label: 'Review surface only' });
  await expect(surfaceReview).toBeEnabled();
  await page.evaluate((raw) => {
    localStorage.setItem('openflight.face-impact.player-club-profiles.v2', raw);
    window.dispatchEvent(new Event('openflight:named-club-bag-changed'));
  }, savedBag);
  await surface.getByLabel('Independently measured span (mm)').fill('34');
  await expect(surfaceResult).toHaveCount(0);
  await expect(surface.getByLabel('I measured that separate physical span')).not.toBeChecked();
  await expect(surfaceReview).toBeDisabled();
  await expect(surface.getByText('Added views are saved locally as a review draft.', { exact: false })).toBeVisible();
  await page.reload();
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  if (!(await summary.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) await summary.click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await open(same);
  await multi.getByText('Review multi-view marker geometry').click();
  await multi.getByRole('button', { name: 'Use matching camera optics' }).click();
  await multi.getByLabel('The board was rigidly fixed').check();
  await surface.getByText('Review measured club surface', { exact: true }).click();
  await expect(surface.getByLabel('Physical surface evidence progress')).toContainText('Physical fitting points: 8/8');
  await expect(surface.getByLabel('Independently measured span (mm)')).toHaveValue('34');
  await expect(surface.getByLabel('I measured that separate physical span')).not.toBeChecked();
  await expect(surface.getByLabel('I marked the same physical points', { exact: false })).not.toBeChecked();
  await expect(surfaceResult).toHaveCount(0);
  await surface.getByText('Mark physical surface points in saved frames', { exact: true }).click();
  await expect(surfaceFrames.getByRole('button', { name: 'Check frame 4 (reviewed)' })).toBeDisabled();
  if (process.env.OPENFLIGHT_FACE_DRAFT_SCREENSHOT) {
    await surface.getByLabel('Physical surface evidence progress').screenshot({
      path: process.env.OPENFLIGHT_FACE_DRAFT_SCREENSHOT,
      type: 'jpeg',
    });
  }
});
