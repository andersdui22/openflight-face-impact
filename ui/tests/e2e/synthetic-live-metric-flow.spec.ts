import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';

async function openDetails(summary: Locator) {
  if (!(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await summary.click();
}

async function checkMeasuredProfile(
  page: Page,
  request: APIRequestContext,
  family: 'wood' | 'hybrid-curved' | 'iron-xyz',
  checkReferenceEdit = false
) {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 800, height: 480 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const fixture = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  const connected = await fixture('connect-metric');
  expect(connected.ok()).toBeTruthy();
  const { club, setup } = await connected.json();
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );

  const showTraining = async () => {
    const close = page.getByRole('button', { name: 'Close Select club' });
    const dashboard = page.getByRole('button', { name: 'Open Face Impact dashboard' });
    const replay = page.getByText('Continuous Recording and Frame Replay', { exact: true });
    await expect(close.or(dashboard).or(replay).filter({ visible: true }).first()).toBeVisible();
    if (await close.isVisible()) await close.click();
    await expect(dashboard.or(replay).filter({ visible: true }).first()).toBeVisible();
    if (await dashboard.isVisible()) await dashboard.click();
    await openDetails(replay);
  };

  await page.goto('/');
  await showTraining();
  const profiles = page.getByLabel('Club marker profiles');
  await openDetails(profiles.getByText('Club marker profiles · four or five dots', { exact: true }));
  await profiles.getByLabel('New player name').fill('Synthetic measured player');
  await profiles.getByRole('button', { name: 'Add player' }).click();
  const clubLabel = family === 'iron-xyz' ? 'Synthetic measured iron' : 'Synthetic measured wood';
  await profiles.getByLabel('Club name').fill(clubLabel);
  await profiles
    .getByLabel('Reference pixels')
    .fill(club.reference_px.map((point: number[]) => point.join(' ')).join('\n'));
  await profiles.getByLabel('Camera and measured club geometry candidate').setInputFiles({
    name: 'generated-wood-optics.json',
    mimeType: 'application/json',
    buffer: Buffer.from(club.calibration_json),
  });
  await expect(profiles.getByRole('button', { name: 'Remove attached candidate' })).toBeVisible();
  await profiles.getByRole('button', { name: 'Save and select club profile' }).click();

  const ready = page.getByLabel('Live Face Impact setup');
  await openDetails(ready.getByText('Live Face Impact setup for this club', { exact: true }));
  const planarWithRaisedMarkers = family === 'iron-xyz';
  await ready.getByLabel('Live face type').selectOption(planarWithRaisedMarkers ? 'iron' : family);
  if (planarWithRaisedMarkers) await ready.getByLabel('Planar face marker measurements').selectOption('xyz');
  const handedness = ready.getByLabel('Physical club handedness');
  await expect(handedness).toHaveValue('');
  if (checkReferenceEdit) await handedness.selectOption('left');
  const labels = ['A', 'B', 'C', 'D', 'E'];
  const { face_reference: face } = setup;
  const inputs = {
    'Live face measurement source': face.evidence_source,
    'Live measured markers': face.marker_xyz_mm.map((point: number[]) => point.join(', ')).join('\n'),
    'Live measured outline': face.face_outline_xy_mm.map((point: number[]) => point.join(', ')).join('\n'),
    ...(!planarWithRaisedMarkers && {
      'Live measured bulge': String(face.bulge_radius_mm),
      'Live measured roll': String(face.roll_radius_mm),
    }),
    'Live marker identity source': setup.marker_binding_source,
    'Live measured ball radius': String(setup.ball_radius_mm),
    'Live ball radius source': setup.ball_radius_source,
  };
  for (const [label, value] of Object.entries(inputs)) await ready.getByLabel(label).fill(value as string);
  await expect(ready.getByRole('img', { name: 'Saved image-plane marker slots' })).toBeVisible();
  const saveSetup = ready.getByRole('button', { name: 'Verify and save live setup' });
  await expect(saveSetup).toBeDisabled();
  const orderedLabels = setup.reference_marker_ids.map(
    (id: string) => labels[setup.marker_ids_in_face_order.indexOf(id)]
  );
  if (checkReferenceEdit) {
    const clubBag = () => page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2'));
    const savedBeforeSuggestion = await clubBag();
    const suggest = async () => {
      const requested = page.waitForRequest(
        (req) =>
          req.url().endsWith('/live-metric-profile-review') && req.postDataJSON()?.suggest_reference_binding === true
      );
      await ready.getByRole('button', { name: 'Suggest marker identities' }).click();
      const requestBody = (await requested).postDataJSON();
      await expect(ready.getByRole('status')).toContainText('Suggested marker identities');
      await expect(ready.getByRole('checkbox')).not.toBeChecked();
      await expect(saveSetup).toBeDisabled();
      expect(await clubBag()).toBe(savedBeforeSuggestion);
      return requestBody;
    };
    expect(await suggest()).not.toHaveProperty('reference_anchors');
    await expect(ready.getByText('0 manual anchors for the next suggestion.')).toBeVisible();

    const anchorSlot = ready.getByLabel('Marker for saved slot 1');
    await anchorSlot.selectOption('');
    await anchorSlot.selectOption(orderedLabels[0]);
    await expect(ready.getByText('1 manual anchor for the next suggestion.')).toBeVisible();
    const expectedAnchors = [{ reference_index: 0, marker_id: orderedLabels[0] }];
    expect((await suggest()).reference_anchors).toEqual(expectedAnchors);
    expect((await suggest()).reference_anchors).toEqual(expectedAnchors);
    if (process.env.OPENFLIGHT_ANCHORED_BINDING_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await ready
        .getByText('1 manual anchor for the next suggestion.')
        .evaluate((node) => node.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: process.env.OPENFLIGHT_ANCHORED_BINDING_SCREENSHOT, type: 'jpeg', quality: 78 });
    }

    await ready.getByLabel('Physical labels in saved pixel order').fill(orderedLabels.join(' '));
    await expect(ready.getByText('0 manual anchors for the next suggestion.')).toBeVisible();
    expect(await suggest()).not.toHaveProperty('reference_anchors');
  } else {
    for (const [index, label] of orderedLabels.entries()) {
      await ready.getByLabel(`Marker for saved slot ${index + 1}`).selectOption(label);
    }
  }
  await expect(ready.getByLabel('Physical labels in saved pixel order')).toHaveValue(orderedLabels.join(', '));
  await ready.getByRole('checkbox').check();
  const firstSlot = ready.getByLabel('Marker for saved slot 1');
  await firstSlot.selectOption('');
  await expect(saveSetup).toBeDisabled();
  await firstSlot.selectOption(orderedLabels[0]);
  await expect(ready.getByRole('checkbox')).not.toBeChecked();
  await ready.getByRole('checkbox').check();
  if (process.env.OPENFLIGHT_VISUAL_BINDING_SCREENSHOT) {
    await ready.getByRole('img', { name: 'Saved image-plane marker slots' }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_VISUAL_BINDING_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  if (family === 'hybrid-curved' && process.env.OPENFLIGHT_HYBRID_SETUP_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await ready.getByLabel('Live face type').evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_HYBRID_SETUP_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await saveSetup.click();
  await expect(ready.getByRole('status')).toContainText('Saved live reference');

  if (planarWithRaisedMarkers) {
    // This fixture checks the setup transport, not the physical shape of a wood.
    const saved = await page.evaluate(() =>
      JSON.parse(localStorage.getItem('openflight.face-impact.player-club-profiles.v2')!)
    );
    const geometry = saved.profiles.find((item: { live_metric_setup?: unknown }) => item.live_metric_setup)
      .live_metric_setup.face_reference;
    expect(geometry).toMatchObject({ surface: 'planar', family: 'iron', marker_xyz_mm: face.marker_xyz_mm });
    expect(geometry).not.toHaveProperty('marker_xy_mm');
    expect(geometry).not.toHaveProperty('bulge_radius_mm');
    await page.reload();
    await showTraining();
    await openDetails(profiles.getByText('Club marker profiles · four or five dots', { exact: true }));
    await profiles.getByLabel('Player or guest').selectOption({ label: 'Synthetic measured player' });
    await profiles
      .getByLabel('Profile for this recording')
      .selectOption({ label: `${clubLabel} · ${club.reference_px.length} dots` });
    await openDetails(ready.getByText('Live Face Impact setup for this club', { exact: true }));
    await expect(ready.getByLabel('Planar face marker measurements')).toHaveValue('xyz');
    await expect(ready.getByLabel('Live measured markers')).toHaveValue(inputs['Live measured markers']);
    if (process.env.OPENFLIGHT_PLANAR_3D_SETUP_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await ready.getByLabel('Planar face marker measurements').scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_PLANAR_3D_SETUP_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    return;
  }

  if (checkReferenceEdit) {
    // Whitespace is not a new ordered reference; changing a slot is.
    const pixels = profiles.getByLabel('Reference pixels');
    const saveClub = profiles.getByRole('button', { name: 'Save changes to this club' });
    const reference = club.reference_px as number[][];
    await pixels.fill(reference.map((point) => point.join(', ')).join('\n'));
    await saveClub.click();
    await openDetails(ready.getByText('Live Face Impact setup for this club', { exact: true }));
    await expect(ready.getByLabel('Physical labels in saved pixel order')).toHaveValue(orderedLabels.join(', '));
    await pixels.fill(
      [...reference]
        .reverse()
        .map((point) => point.join(' '))
        .join('\n')
    );
    await saveClub.click();
    await openDetails(ready.getByText('Live Face Impact setup for this club', { exact: true }));
    await expect(ready.getByText(/Physical measurements were retained/)).toBeVisible();
    await expect(ready.getByLabel('Physical labels in saved pixel order')).toHaveValue('');
    await expect(handedness).toHaveValue('left');
    await expect(ready.getByLabel('Live measured markers')).toHaveValue(inputs['Live measured markers']);
    await expect(saveSetup).toBeDisabled();
    if (process.env.OPENFLIGHT_RETENTION_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await ready
        .getByText(/Physical measurements were retained/)
        .evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: process.env.OPENFLIGHT_RETENTION_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    return;
  }

  const live = page.getByLabel('Automatic shot registration');
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(live.getByRole('status')).toContainText('Ball locked');
  expect((await fixture('play')).ok()).toBeTruthy();
  await expect(live.getByRole('status')).toContainText('1 saved', { timeout: 15_000 });
  await expect(live.getByLabel('Conditional live Face Impact')).toBeVisible();
  const status = await request.post(`${backend}/api/face-impact/camera-setup/continuous-live-status`, {
    headers: {
      'X-OpenFlight-Camera-Setup': '1',
      'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization',
    },
    data: {},
  });
  expect(await status.json()).toMatchObject({
    live: { confirmed_count: 1, supported_impact_count: 1, latest_shot: { physically_validated: false } },
  });
  await live.getByRole('button', { name: 'Stop automatic shots' }).click();
  await expect(live.getByRole('status')).toContainText('Automatic capture stopped');

  await page.reload();
  await showTraining();
  const history = page.getByLabel('Automatic shot history', { exact: true });
  await openDetails(history.getByText('Automatic shot history', { exact: true }));
  await expect(history.getByLabel('Conditional live Face Impact')).toBeVisible();
  await openDetails(page.getByText('Review calibrated contact evidence and metric history', { exact: true }));
  await openDetails(page.getByText('Impact heatmap and session comparison · full archive', { exact: true }));
  await page.getByRole('button', { name: 'Load full archive analytics' }).click();
  await expect(page.getByText(/1 matching archive records across all pages: 1 eligible estimate/)).toBeVisible();
  await expect(page.getByText(/Physical statistics unavailable/)).toBeVisible();
  await expect(page.getByRole('img', { name: 'Full archive heatmap for selected estimate group' })).toBeVisible();
  if (process.env.OPENFLIGHT_LIVE_METRIC_SCREENSHOT) {
    await history.getByLabel('Conditional live Face Impact').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_METRIC_SCREENSHOT });
  }
}

test('suggests marker labels and retains unbound measured geometry after changing the reference', async ({
  page,
  request,
}) => {
  await checkMeasuredProfile(page, request, 'wood', true);
});

test('saves and shows a conditional live wood result and includes it in archive heatmaps', async ({
  page,
  request,
}) => {
  await checkMeasuredProfile(page, request, 'wood');
});

test('saves an explicitly curved hybrid without assuming its geometry', async ({ page, request }) => {
  await checkMeasuredProfile(page, request, 'hybrid-curved');
});

test('retains explicit marker depth in a planar live setup after reopen', async ({ page, request }) => {
  await checkMeasuredProfile(page, request, 'iron-xyz');
});

test('desktop replay reloads the exact club calibration and rejects a later edit', async ({ page, request }) => {
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const fixture = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  const result = await fixture('connect-metric');
  expect(result.ok()).toBeTruthy();
  const { club, setup } = await result.json();
  const key = 'openflight.face-impact.player-club-profiles.v2';
  await page.addInitScript(
    ({ key, club, setup }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      if (!localStorage.getItem(key)) {
        localStorage.setItem(
          key,
          JSON.stringify({
            players: [{ id: 'default', name: 'Synthetic player' }],
            profiles: [{ ...club, id: 'fixture-wood', playerId: 'default', live_metric_setup: setup }],
          })
        );
      }
    },
    { key, club, setup }
  );
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  await live.getByLabel('Quick club selection').selectOption('fixture-wood');
  await live.getByRole('button', { name: 'Keep original clips' }).click();
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  await expect(live.getByRole('status')).toContainText('Ball locked');
  expect((await fixture('play')).ok()).toBeTruthy();
  await expect(live.getByRole('status')).toContainText('1 saved', { timeout: 15_000 });
  await expect(live.getByLabel('Supported impact estimates')).toHaveCount(0);
  await live.getByRole('button', { name: 'Review estimates' }).click();
  await expect(live.getByLabel('Supported impact estimates')).toHaveText('1 impact estimates');
  await live.getByRole('button', { name: 'Stop automatic shots' }).click();
  await live.getByRole('button', { name: 'Replay latest original clip' }).click();
  const notice = page.getByLabel('Original Replay calibration');
  await expect(notice).toContainText('Original saved calibration loaded');
  await expect(notice).toContainText('does not validate physical accuracy');
  if (process.env.OPENFLIGHT_REPLAY_CALIBRATION_SCREENSHOT) {
    await notice.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_REPLAY_CALIBRATION_SCREENSHOT, type: 'jpeg', quality: 72 });
  }

  await page.evaluate((storage) => {
    const bag = JSON.parse(localStorage.getItem(storage)!);
    bag.profiles[0].live_metric_setup.ball_radius_mm += 0.01;
    localStorage.setItem(storage, JSON.stringify(bag));
  }, key);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await expect(notice).toContainText('The saved calibration no longer matches this recording. No substitute was used.');
});

test('loads a bound surface review as a draft without assigning markers or changing the ball', async ({
  page,
  request,
}) => {
  const { createHash } = await import('node:crypto');
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const connected = await request.post(`${backend}/api/test/usb-training/connect-metric`, {
    headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
  });
  expect(connected.ok()).toBeTruthy();
  const { club, setup } = await connected.json();
  const { face_reference: face } = setup;
  const markers = setup.reference_marker_ids.map((markerId: string) => ({
    markerId,
    xyzMm: face.marker_xyz_mm[setup.marker_ids_in_face_order.indexOf(markerId)],
  }));
  const profile = {
    ...club,
    id: 'named',
    playerId: 'default',
    marker_geometry_review: {
      schema: 'openflight-club-marker-geometry-review-v1',
      player_id: 'default',
      club_id: 'named',
      marker_count: markers.length,
      evidence_class: 'detached_candidate_review_only',
      tracking_geometry_ready: false,
      metric_impact_ready: false,
      physically_validated: false,
      markers_by_reference_index: markers.map(({ markerId }: { markerId: string }) => ({
        marker_id: markerId,
        held_out_view_count: 2,
        held_out_max_error_px: 0.2,
      })),
    },
  };
  const profileBindingSha256 = createHash('sha256')
    .update(
      JSON.stringify([
        profile.playerId,
        profile.id,
        profile.camera_identity,
        Object.entries(profile.mode).sort(([a], [b]) => a.localeCompare(b)),
        profile.reference_px,
        profile.calibration_json,
        profile.marker_geometry_review,
      ])
    )
    .digest('hex');
  const receipt = {
    schema: 'openflight-saved-recorded-surface-review-v1',
    profileBindingSha256,
    physicallyValidated: false,
    metricImpactReady: false,
    recordingId: 'a'.repeat(32),
    fitIndexes: [1, 2, 3],
    checkIndexes: [4, 5],
    surface: 'planar',
    handedness: 'left',
    preview: {
      outline_xy: face.face_outline_xy_mm,
      fit_xy: Array.from({ length: 8 }, (_, i) => [i * 3, 0]),
      check_xy: Array.from({ length: 4 }, (_, i) => [i * 3, 3]),
    },
    markerGeometry: { markers },
    independentSurfaceErrorMm: 0.2,
    independentScaleErrorMm: 0.1,
  };
  await page.addInitScript(
    ({ profile, receipt }) => {
      Object.defineProperty(window, 'openFlightDesktop', {
        value: { workspace: 'desktop', backendAvailable: true, quit() {} },
      });
      localStorage.setItem(
        'openflight.face-impact.player-club-profiles.v2',
        JSON.stringify({
          players: [{ id: 'default', name: 'Synthetic player' }],
          profiles: [{ ...profile, recorded_surface_reviews: [receipt] }],
        })
      );
    },
    { profile, receipt }
  );
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await page.getByRole('button', { name: 'My clubs', exact: true }).click();
  await page.getByLabel('Profile for this recording').selectOption('named');
  const setupPanel = page.getByLabel('Live Face Impact setup', { exact: true });
  await openDetails(setupPanel.getByText('Live Face Impact setup for this club', { exact: true }));
  await setupPanel.getByLabel('Live face type').selectOption('iron');
  await setupPanel.getByLabel('Live measured ball radius (mm)').fill('21.35');
  await setupPanel.getByLabel('Live ball radius source').fill('Separately measured fixture ball');
  await setupPanel.getByRole('button', { name: 'Load saved surface measurements into draft' }).click();
  await expect(setupPanel.getByRole('status')).toContainText('this draft only');
  await expect(setupPanel.getByLabel('Physical labels in saved pixel order')).toHaveValue('');
  await expect(setupPanel.getByLabel('Live measured ball radius (mm)')).toHaveValue('21.35');
  await expect(setupPanel.getByLabel('Live ball radius source')).toHaveValue('Separately measured fixture ball');
  await expect(setupPanel.getByLabel('Live measured markers')).toHaveValue(
    markers.map(({ xyzMm }: { xyzMm: number[] }) => xyzMm.join(', ')).join('\n')
  );
  await expect(setupPanel.getByRole('button', { name: 'Verify and save live setup' })).toBeDisabled();
  const current = () =>
    page.evaluate(
      () => JSON.parse(localStorage.getItem('openflight.face-impact.player-club-profiles.v2')!).profiles[0]
    );
  expect(await current()).not.toHaveProperty('live_metric_setup');
  if (process.env.OPENFLIGHT_SAVED_SURFACE_DRAFT_SCREENSHOT) {
    await setupPanel.getByRole('button', { name: 'Discard loaded surface draft' }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_SAVED_SURFACE_DRAFT_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await setupPanel.getByRole('button', { name: 'Discard loaded surface draft' }).click();
  await expect(setupPanel.getByLabel('Live measured ball radius (mm)')).toHaveValue('21.35');
  expect(await current()).not.toHaveProperty('live_metric_setup');

  await setupPanel.getByRole('button', { name: 'Load saved surface measurements into draft' }).click();
  const proposed = setupPanel.getByRole('button', { name: 'Suggest saved reference order' });
  await expect(proposed).toBeVisible({ timeout: 5000 });
  await proposed.click();
  const order = ['A', 'B', 'C', 'D', 'E'].slice(0, markers.length).join(', ');
  await expect(setupPanel.getByLabel('Physical labels in saved pixel order')).toHaveValue(order);
  await expect(setupPanel.getByRole('checkbox')).not.toBeChecked();
  const source = setupPanel.getByLabel('Live marker identity source');
  await expect(source).not.toHaveAttribute('required', '');
  await expect(setupPanel.getByText('0 manual anchors for the next suggestion.')).toBeVisible();
  expect(await current()).not.toHaveProperty('live_metric_setup');
  if (process.env.OPENFLIGHT_REVIEWED_SLOT_SCREENSHOT) {
    await proposed.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_REVIEWED_SLOT_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await setupPanel.getByLabel('Marker for saved slot 1').selectOption('');
  await expect(source).toHaveAttribute('required', '');
  await proposed.click();
  await setupPanel.getByRole('checkbox').check();
  await setupPanel.getByRole('button', { name: 'Verify and save live setup' }).click();
  await expect(setupPanel.getByRole('status')).toContainText('Saved live reference');
  expect((await current()).live_metric_setup).toMatchObject({
    face_reference: { surface: 'planar', marker_xyz_mm: markers.map(({ xyzMm }: { xyzMm: number[] }) => xyzMm) },
    ball_radius_mm: 21.35,
    ball_radius_source: 'Separately measured fixture ball',
    marker_binding_source: `Saved marker review for recording ${receipt.recordingId}; visually confirmed`,
    reference_confirmed: true,
  });
});
