import { expect, test, type Page } from '@playwright/test';

async function exerciseMarkerGuide(page: Page, guidedBootstrap: boolean, repair = false, repairDots = false) {
  const id = 'a'.repeat(32);
  const digest = (index: number) => String(index + 1).repeat(64);
  const fit = [0, 2, 4];
  const checks = [1, 3];
  const requests: number[] = [];
  let wrongReceipt = true;
  let bootstrapRequests = 0;
  const extra = guidedBootstrap ? [5] : repair ? [6] : [];
  let failedAnnotations: Record<string, unknown> | null = null;
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
    });
  });
  const reply = (route: import('@playwright/test').Route, json: unknown) => route.fulfill({ json });
  await page.route('**/camera-setup/continuous-status', (route) => reply(route, { recording: null }));
  await page.route('**/camera-setup/continuous-list', (route) => reply(route, { recordings: [id] }));
  await page.route('**/camera-setup/continuous-open', (route) =>
    reply(route, {
      id,
      state: 'complete',
      mode: { width: 640, height: 480 },
      frames: [...fit, ...checks, ...extra]
        .sort()
        .map((index) => ({ index, host_timestamp_ns: index, sha256: digest(index) })),
    })
  );
  await page.route('**/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222"/><g fill="#e8e8e8"><circle cx="110" cy="125" r="3"/><circle cx="170" cy="127" r="3"/><circle cx="220" cy="137" r="3"/><circle cx="245" cy="139" r="3"/></g></svg>',
    })
  );
  await page.route('**/camera-setup/multiview-suggest-views', (route) => {
    const request = route.request().postDataJSON();
    if (repairDots) expect(request.club_board_square_size_mm).toBe(20);
    if (repair && request.recheck_annotations) {
      expect(request.recheck_annotations).toEqual(failedAnnotations);
      expect(request.replace_annotation_index).toBe(repairDots ? 3 : undefined);
      return reply(route, {
        fit_views: fit.map((index) => ({ index, frame_sha256: digest(index) })),
        validation_views: [1, 6].map((index) => ({ index, frame_sha256: digest(index) })),
        retained: { fit_views: fit, validation_views: [1] },
        pose_precheck: {
          board: { columns: 8, rows: 6, square_size_mm: 15 },
          additional_views_needed: 0,
          qualified_frames: 5,
          rejected_views: [{ index: 3, role: 'validation_views', reason: 'Frame 3: checkerboard pose is ambiguous' }],
        },
      });
    }
    expect(request.prefer_visible_marker_anchor).toBe(true);
    return reply(route, {
      fit_views: fit.map((index) => ({ index, frame_sha256: digest(index) })),
      validation_views: checks.map((index) => ({ index, frame_sha256: digest(index) })),
      ...(guidedBootstrap && { supplemental_fit_view: { index: 5, frame_sha256: digest(5) } }),
      ...(guidedBootstrap && {
        fit_anchor_precheck: {
          basis: 'unlabelled_component_hint',
          physically_validated: false,
          status: 'first_fit_hint',
          index: 0,
          candidate_count: 4,
        },
      }),
    });
  });
  await page.route('**/camera-setup/multiview-board-annotation', (route) => {
    const { index, require_marker_board_pose } = route.request().postDataJSON() as {
      index: number;
      require_marker_board_pose: boolean;
    };
    expect(require_marker_board_pose).toBe(true);
    requests.push(index);
    return reply(route, {
      index,
      frame_sha256: index === 2 && wrongReceipt ? 'f'.repeat(64) : digest(index),
      image_size: [640, 480],
      requires_orientation_confirmation: true,
      board_choices: [
        {
          origin_px: [160, 150],
          positive_x_corner_px: [480, 150],
          positive_y_corner_px: [160, 350],
          board_pixels_px: [
            [160, 150],
            [480, 150],
            [160, 350],
            [480, 350],
          ],
        },
      ],
    });
  });

  if (repair) {
    await page.route('**/camera-setup/multiview-marker-calibration', (route) => {
      const request = route.request().postDataJSON();
      failedAnnotations = request.annotations;
      if (repairDots) expect(request.club_board_square_size_mm).toBe(20);
      return route.fulfill({ status: 422, json: { error: 'Frame 3: checkerboard pose is ambiguous' } });
    });
    await page.route('**/camera-setup/continuous-export', (route) => {
      const diagnostics = route.request().postDataJSON().calibration_diagnostics;
      if (repairDots) expect(diagnostics.club_board_square_size_mm).toBe(20);
      expect(diagnostics.before_repair).toEqual({
        annotations: failedAnnotations,
        failure: 'Frame 3: checkerboard pose is ambiguous',
      });
      expect(diagnostics.annotations.validation_views.map((frame: { index: number }) => frame.index)).toEqual([1, 6]);
      return reply(route, { download: '/api/face-impact/camera-setup/continuous-download/test-ticket' });
    });
  }
  await page.route('**/camera-setup/multiview-local-dot-centres', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      id,
      frame: { index: 3, frame_sha256: digest(3) },
    });
    return reply(route, {
      index: 3,
      frame_sha256: digest(3),
      suggested_centres_px: { A: [119.75, 120.125] },
      evidence_class: 'local_original_luma_requires_review',
    });
  });
  let staleAnchor = true;
  await page.route('**/camera-setup/multiview-marker-anchor-pixels', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      id,
      frame: { index: 0, frame_sha256: digest(0) },
    });
    return reply(route, {
      index: 0,
      frame_sha256: staleAnchor ? digest(4) : digest(0),
      image_size: [640, 480],
      evidence_class: 'visible_candidate_requires_review',
      localization_basis: [
        'clipped_luma_wings_subpixel_candidate',
        'component_weighted_centroid',
        'component_weighted_centroid',
        'component_weighted_centroid',
      ],
      unlabelled_pixels_px: [
        [110, 125],
        [170, 127],
        [220, 137],
        [245, 139],
      ],
    });
  });

  await page.route('**/camera-setup/multiview-marker-bootstrap', (route) => {
    bootstrapRequests++;
    const request = route.request().postDataJSON();
    expect(request.anchor).toMatchObject({ index: 0, frame_sha256: digest(0) });
    expect(Object.keys(request.anchor.marker_pixels_px)).toEqual(['A', 'B', 'C', 'D']);
    expect(
      request.target_fit_views.map(({ index, frame_sha256 }: { index: number; frame_sha256: string }) => [
        index,
        frame_sha256,
      ])
    ).toEqual([
      [2, digest(2)],
      [4, digest(4)],
    ]);
    return reply(route, {
      anchor_index: 0,
      anchor_frame_sha256: digest(0),
      physically_validated: false,
      independent_held_out_required: true,
      evidence_class: 'bootstrap_fit_suggestion_requires_review',
      target_frames: [2, 4].map((index) => ({
        index,
        frame_sha256: digest(index),
        candidate_pixels_px: [[110.375, 125.25]],
        localization_basis: ['clipped_luma_wings_subpixel_candidate'],
      })),
      suggested_observations: [2, 4].map((index) => ({
        marker_id: 'A',
        view_id: String(index),
        candidate_index: 0,
        pixel_xy: [110.375, 125.25],
      })),
      abstentions: [['B', 'ambiguous']],
    });
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'History & Replay' }).click();
  const section = page.getByRole('navigation', { name: 'Face Impact section' });
  await section.getByRole('button', { name: 'Replay & Recordings' }).click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await nav.getByRole('button', { name: 'Settings' }).click();
  await section.getByRole('button', { name: 'Calibration' }).click();
  const review = page.getByLabel('Multi-view marker calibration');
  await review.getByText('Review multi-view marker geometry').click();
  await review.getByLabel('Optics candidate JSON').setInputFiles({
    name: 'synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{}'),
  });
  if (repairDots) await review.getByLabel('Measured square size in this club recording').fill('20');
  await review.getByLabel('The board was rigidly fixed').check();
  const annotation = review.getByLabel('Annotate saved calibration frames');
  await annotation.getByText('Annotate saved calibration frames', { exact: true }).click();
  await annotation.getByRole('button', { name: 'Suggest three fitting and two independent check frames' }).click();
  if (guidedBootstrap) {
    await expect(
      annotation.getByText('Start at fit frame 0: 4 possible reflections outside the checkerboard.', { exact: false })
    ).toBeVisible();
    await expect(annotation.getByLabel('Clicked marker coordinates').locator('li')).toHaveCount(0);
    if (process.env.OPENFLIGHT_MARKER_ANCHOR_HINT_SCREENSHOT) {
      await annotation.getByRole('group', { name: 'Guided calibration frames' }).screenshot({
        path: process.env.OPENFLIGHT_MARKER_ANCHOR_HINT_SCREENSHOT,
        type: 'jpeg',
      });
    }
  }
  const fitButton = review.getByRole('button', { name: 'Fit and check multi-view marker candidate' });
  const save = annotation.getByRole('button', { name: 'Add annotated frame' });
  const annotate = async (index: number, labels = ['A', 'B', 'C', 'D']) => {
    await expect(annotation.getByText(`Annotation frame: ${index}`)).toBeVisible();
    await expect(save).toBeDisabled();
    await expect(annotation.getByLabel('Board orientation')).toHaveValue('');
    await annotation.getByLabel('Board orientation').selectOption('0');
    await annotation.getByLabel('I confirm the physical board origin').check();
    const image = annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' });
    const findReflections = annotation.getByRole('button', { name: 'Find visible reflections' });
    if (index === 0 && !guidedBootstrap) {
      await findReflections.click();
      await expect(annotation.getByRole('alert')).toContainText('did not match the selected original frame');
      await expect(save).toBeDisabled();
      staleAnchor = false;
      await findReflections.click();
      await expect(annotation.getByText('4 unlabelled reflections.', { exact: false })).toBeVisible();
      await expect(save).toBeDisabled();
      await annotation
        .getByRole('button', { name: 'Confirm A at reflection 1 (subpixel from unsaturated edges)', exact: true })
        .click();
      await expect(annotation.getByRole('button', { name: 'Confirm A at reflection 2', exact: true })).toBeDisabled();
      await annotation.getByLabel('Marker to annotate').selectOption('B');
      await expect(
        annotation.getByRole('button', {
          name: 'Confirm B at reflection 1 (subpixel from unsaturated edges)',
          exact: true,
        })
      ).toBeDisabled();
      if (process.env.OPENFLIGHT_ANCHOR_CANDIDATE_SCREENSHOT) {
        await annotation.getByLabel('Unlabelled anchor reflections').screenshot({
          path: process.env.OPENFLIGHT_ANCHOR_CANDIDATE_SCREENSHOT,
          type: 'jpeg',
          quality: 76,
        });
      }
    } else if (index !== 0) await expect(findReflections).toHaveCount(0);
    for (const [offset, label] of labels.entries()) {
      if (index === 0 && label === 'A' && !guidedBootstrap) continue;
      await annotation.getByLabel('Marker to annotate').selectOption(label);
      await image.click({ position: { x: 120 + 20 * offset, y: 120 + 10 * (offset % 2) } });
    }
    await save.click();
  };
  if (process.env.OPENFLIGHT_GUIDED_CALIBRATION_SCREENSHOT) {
    await expect(annotation.getByText('Annotation frame: 0')).toBeVisible();
    const plan = annotation.getByRole('group', { name: 'Guided calibration frames' });
    await plan.getByRole('status').evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await plan.screenshot({
      path: process.env.OPENFLIGHT_GUIDED_CALIBRATION_SCREENSHOT,
      type: 'jpeg',
      quality: 76,
    });
  }
  await annotate(0);
  await expect(annotation.getByRole('alert')).toContainText('did not match the selected frame');
  await expect(annotation.getByText('1 fit frames · 0 held-out frames')).toBeVisible();
  expect(requests).toEqual([0, 2]);
  wrongReceipt = false;
  const fitTwo = annotation.getByRole('button', { name: 'Fit frame 2', exact: true });
  await fitTwo.click();
  const bootstrap = annotation.getByLabel('Suggest markers before the first fit');
  await bootstrap.getByText('Suggest markers before the first fit', { exact: true }).click();
  const anchor = bootstrap.getByLabel('First-fit anchor');
  const queue = bootstrap.getByRole('button', { name: 'Queue current frame for fit suggestions' });
  const find = bootstrap.getByRole('button', { name: 'Find first-fit suggestions' });
  if (guidedBootstrap) {
    await anchor.selectOption(digest(0));
    const setAxes = async (index: number) => {
      await expect(annotation.getByText(`Annotation frame: ${index}`)).toBeVisible();
      await annotation.getByLabel('Board orientation').selectOption('0');
      await expect(queue).toBeDisabled();
      await annotation.getByLabel('I confirm the physical board origin').check();
    };
    await setAxes(2);
    await queue.click();
    await expect(find).toBeDisabled();
    await annotation.getByRole('button', { name: 'Check frame 1', exact: true }).click();
    await setAxes(1);
    await expect(queue).toBeDisabled();
    await expect(find).toBeDisabled();
    await annotation.getByRole('button', { name: 'Fit frame 4', exact: true }).click();
    await setAxes(4);
    await queue.click();
    await find.click();
    const confirmation = annotation.getByLabel('Confirm visible first-fit suggestions');
    await expect(confirmation).toBeVisible();
    await expect(annotation.getByLabel('Clicked marker coordinates').locator('li')).toHaveCount(0);
    await expect(save).toBeDisabled();
    if (process.env.OPENFLIGHT_GUIDED_BOOTSTRAP_SCREENSHOT)
      await confirmation.screenshot({ path: process.env.OPENFLIGHT_GUIDED_BOOTSTRAP_SCREENSHOT, type: 'jpeg' });
    await confirmation.getByRole('button', { name: 'Confirm suggested A (subpixel from unsaturated edges)' }).click();
    await expect(annotation.getByLabel('Clicked marker coordinates')).toContainText('A: 110.4, 125.3 px');
    await fitTwo.click();
  } else {
    await expect(anchor.getByRole('option', { name: 'Frame 0', exact: true })).toHaveCount(0);
    await expect(find).toBeDisabled();
  }
  await annotate(2);
  const supplement = annotation.getByRole('button', { name: 'Review additional fit frame 5' });
  if (guidedBootstrap) await expect(supplement).toBeDisabled();
  await annotate(4, guidedBootstrap ? ['A', 'B', 'C'] : undefined);
  await annotate(1);
  await expect(fitButton).toBeDisabled();
  await annotate(3, ['A', 'B', 'C']);
  await expect(annotation.getByText('3 fit frames · 2 held-out frames')).toBeVisible();
  await expect(annotation.getByText('All five views reviewed. Run the separate fit and check.')).toBeVisible();
  await expect(fitButton).toBeDisabled();
  const evidence = review.getByRole('region', { name: 'Marker evidence before fitting' });
  const incompleteD = guidedBootstrap
    ? 'D: 2 fit · 1 check. Needs 1 more fit and 1 more check.'
    : 'D: 3 fit · 1 check. Needs 1 more check.';
  await expect(evidence.getByText(incompleteD)).toBeVisible();
  if (process.env.OPENFLIGHT_MARKER_EVIDENCE_SCREENSHOT) {
    await evidence.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await evidence.screenshot({
      path: process.env.OPENFLIGHT_MARKER_EVIDENCE_SCREENSHOT,
      type: 'jpeg',
      quality: 76,
    });
  }
  await annotation.getByRole('button', { name: 'Edit frame 3', exact: true }).click();
  await expect(annotation.getByText('Editing the saved observations for frame 3.')).toBeVisible();
  const coordinates = annotation.getByRole('list', { name: 'Clicked marker coordinates' });
  await expect(coordinates.getByRole('listitem')).toHaveCount(3);
  await expect(annotation.getByLabel('Use this frame for')).toHaveValue('validation_views');
  await expect(annotation.getByLabel('Use this frame for')).toBeDisabled();
  await expect(annotation.getByLabel('I confirm the physical board origin')).toBeChecked();
  await expect(fitButton).toBeDisabled();
  await annotation.getByLabel('Marker to annotate').selectOption('D');
  await annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' }).click({
    position: { x: 190, y: 145 },
  });
  await expect(fitButton).toBeDisabled();
  await annotation.getByRole('button', { name: 'Cancel correction' }).click();
  await expect(evidence.getByText(incompleteD)).toBeVisible();
  await annotation.getByRole('button', { name: 'Edit frame 3', exact: true }).click();
  await expect(coordinates.getByRole('listitem')).toHaveCount(3);
  await annotation.getByLabel('Marker to annotate').selectOption('D');
  await annotation.getByRole('img', { name: 'Raw saved frame for marker annotation' }).click({
    position: { x: 190, y: 145 },
  });
  if (repairDots) {
    await annotation.getByRole('button', { name: 'Review subpixel dot centres' }).click();
    await expect(annotation.getByText('1 isolated dots refined', { exact: false })).toBeVisible();
    await expect(coordinates).not.toContainText('A: 119.8, 120.1 px');
    if (process.env.OPENFLIGHT_LOCAL_DOT_SCREENSHOT) {
      await annotation.getByLabel('Local dot centre review').screenshot({
        path: process.env.OPENFLIGHT_LOCAL_DOT_SCREENSHOT,
      });
    }
    await annotation.getByRole('button', { name: 'Accept visible cyan dot centres' }).click();
    await expect(coordinates).toContainText('A: 119.8, 120.1 px');
    await expect(annotation.getByLabel('Use this frame for')).toHaveValue('validation_views');
  }
  await annotation.getByRole('button', { name: 'Save corrected frame' }).click();
  if (guidedBootstrap) {
    await expect(evidence.getByText('D: 2 fit · 2 check. Needs 1 more fit.')).toBeVisible();
    await expect(fitButton).toBeDisabled();
    if (process.env.OPENFLIGHT_SUPPLEMENTAL_FIT_SCREENSHOT) {
      await supplement
        .locator('..')
        .screenshot({ path: process.env.OPENFLIGHT_SUPPLEMENTAL_FIT_SCREENSHOT, type: 'jpeg' });
    }
    await supplement.click();
    await expect(annotation.getByLabel('Use this frame for')).toHaveValue('fit_views');
    await expect(annotation.getByLabel('Use this frame for')).toBeDisabled();
    await annotate(5, ['D']);
    await expect(annotation.getByText('4 fit frames · 2 held-out frames')).toBeVisible();
    await expect(supplement).toBeDisabled();
  }
  await expect(evidence.getByText('D: 3 fit · 2 check.')).toBeVisible();
  await expect(fitButton).toBeEnabled();
  expect(requests).toEqual(guidedBootstrap ? [0, 2, 2, 1, 4, 2, 4, 1, 3, 3, 3, 5] : [0, 2, 2, 4, 1, 3, 3, 3]);
  expect(bootstrapRequests).toBe(guidedBootstrap ? 1 : 0);
  if (repair) {
    await fitButton.click();
    await expect(review.getByRole('alert')).toContainText('Frame 3: checkerboard pose is ambiguous');
    await annotation
      .getByRole('button', {
        name: repairDots ? 'Suggest alternative to frame 3' : 'Recheck poses and replace unsuitable frames',
      })
      .click();
    await expect(annotation.getByText('3 fit frames · 1 held-out frames')).toBeVisible();
    await expect(annotation.getByRole('button', { name: 'Check frame 1 (reviewed)' })).toBeDisabled();
    await expect(fitButton).toBeDisabled();
    await annotation.getByText('Board pose exclusions (1)').click();
    await expect(annotation.getByText('Check: Frame 3: checkerboard pose is ambiguous')).toBeVisible();
    await annotate(6);
    await expect(fitButton).toBeEnabled();
    await page.evaluate(() => {
      const click = HTMLAnchorElement.prototype.click;
      HTMLAnchorElement.prototype.click = function () {
        const path = new URL(this.href).pathname;
        if (path.includes('/continuous-download/')) {
          document.body.dataset.testDownloadRoute = path;
          return;
        }
        click.call(this);
      };
    });
    await review.getByRole('button', { name: 'Export calibration diagnostics ZIP' }).click();
    await expect(page.locator('body')).toHaveAttribute(
      'data-test-download-route',
      '/api/face-impact/camera-setup/continuous-download/test-ticket'
    );
  }
}

test('guides fitting and independent views without confirming or saving observations automatically', ({ page }) =>
  exerciseMarkerGuide(page, false));

test('suggests exact marker centers only in planned fitting views after a hand-labelled anchor', ({ page }) =>
  exerciseMarkerGuide(page, true));

test('replaces only the bad held-out frame and exports the prior failed annotations', ({ page }) =>
  exerciseMarkerGuide(page, false, true));

test('reviews local dot centers and preserves other marks when a control image is replaced', ({ page }) =>
  exerciseMarkerGuide(page, false, true, true));
