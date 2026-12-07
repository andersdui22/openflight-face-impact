import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';

test('desktop navigation and club changes keep one synthetic capture and the correct club for each departure', async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1024, height: 600 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const fixture = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  const captureActions: string[] = [];
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  page.on('request', (req) => {
    const action = new URL(req.url()).pathname.split('/').at(-1) ?? '';
    if (
      [
        'continuous-live-start',
        'continuous-live-stop',
        'continuous-live-next-club',
        'restore-selected',
        'disconnect',
      ].includes(action)
    ) {
      captureActions.push(action);
    }
  });
  const camera = async () => {
    const response = await request.get(`${backend}/api/camera/usb/status`);
    expect(response.ok()).toBeTruthy();
    return response.json();
  };

  expect((await fixture('connect')).ok()).toBeTruthy();
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await expect(nav).toBeVisible();
  const go = async (label: string, title = label) => {
    await nav.getByRole('button', { name: label, exact: true }).click();
    await expect(page.getByRole('heading', { name: title, exact: true, level: 1 })).toBeVisible();
  };

  await go('Players');
  await page.getByLabel('New player name').fill('Desktop test golfer');
  await page.getByRole('button', { name: 'Add player' }).click();
  await expect(page.getByLabel('Player or guest').locator('option:checked')).toHaveText('Desktop test golfer');
  await go('My clubs', 'Club library');
  await page.getByLabel('Club name').fill('Desktop seven iron');
  await page.getByRole('button', { name: 'Detect four or five dots' }).click();
  await expect(page.getByLabel('Reference pixels', { exact: false })).toHaveValue('110 75\n150 75\n106 105\n154 105');
  await page.getByRole('button', { name: 'Save and select club profile' }).click();
  const chosenProfile = await page.getByLabel('Profile for this recording').inputValue();
  expect(chosenProfile).toBeTruthy();

  await go('Live training');
  const live = page.getByLabel('Automatic shot registration');
  await expect(live.getByText('Selected training club: Desktop seven iron')).toBeVisible();
  const quickClub = live.getByLabel('Quick club selection');
  await quickClub.selectOption('');
  await expect(live.getByText('No compatible training club selected.')).toBeVisible();
  const finder = live.getByRole('button', { name: 'Recognize training club from camera' });
  const recognition = page.waitForResponse('**/api/face-impact/camera-setup/live-setup-reference');
  await finder.click();
  const match = await recognition;
  expect(match.ok(), await match.text()).toBeTruthy();
  expect(await match.json()).toMatchObject({ recognition: { profile_index: 0 }, physically_validated: false });
  await expect(quickClub).toHaveValue(chosenProfile);
  await expect(live.getByLabel('Club recognition result')).toContainText('Recognized Desktop seven iron');
  await expect(live.getByText('Selected training club: Desktop seven iron')).toBeVisible();
  expect(captureActions).toEqual([]);
  if (process.env.OPENFLIGHT_LIVE_CLUB_FINDER_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_CLUB_FINDER_SCREENSHOT, type: 'jpeg' });
    await page.setViewportSize({ width: 1024, height: 600 });
  }

  const uncertain = () => ({ json: { recognition: null } });
  await page.route('**/api/face-impact/camera-setup/live-setup-reference', (route) => route.fulfill(uncertain()));
  await finder.click();
  await expect(live.getByLabel('Club recognition result')).toContainText('No clear match');
  await expect(quickClub).toHaveValue(chosenProfile);
  await page.unroute('**/api/face-impact/camera-setup/live-setup-reference');

  // A camera response already on its way cannot override a new manual choice at startup.
  const delayedMatch = Promise.withResolvers<void>();
  const receivedCheck = Promise.withResolvers<void>();
  await page.route('**/api/face-impact/camera-setup/live-setup-reference', async (route) => {
    receivedCheck.resolve();
    await delayedMatch.promise;
    await route.fulfill({ json: { recognition: { profile_index: 0 } } });
  });
  await quickClub.selectOption('');
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  await receivedCheck.promise;
  await quickClub.selectOption(chosenProfile);
  delayedMatch.resolve();
  await expect(live.getByText('The active player, camera or club selection changed.', { exact: false })).toBeVisible();
  expect(captureActions).toEqual([]);
  await page.unroute('**/api/face-impact/camera-setup/live-setup-reference');

  // Starting without a manual choice should try the same live recognizer once.
  await quickClub.selectOption('');
  const startRequest = page.waitForRequest('**/api/face-impact/camera-setup/continuous-live-start');
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  expect((await startRequest).postDataJSON()).toMatchObject({
    club_id: chosenProfile,
    club_profile: { club: 'Desktop seven iron' },
  });
  try {
    expect((await fixture('repeat-luma')).ok()).toBeTruthy();
    const lumaWarning = live.getByLabel('Live image quality');
    await expect(lumaWarning).toContainText('The last camera images are identical');
    if (process.env.OPENFLIGHT_LUMA_WARNING_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await lumaWarning.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_LUMA_WARNING_SCREENSHOT, type: 'jpeg' });
      await page.setViewportSize({ width: 1024, height: 600 });
    }
    expect((await fixture('hold-address')).ok()).toBeTruthy();
    await expect(live.getByRole('status')).toContainText('Ball locked');
    await expect(lumaWarning).toHaveCount(0);
    await expect(live.getByRole('status')).toContainText('0 saved');
    await go('My clubs', 'Club library');
    await page.getByRole('button', { name: 'New club profile' }).click();
    await page.getByLabel('Club name').fill('Desktop wedge');
    await page.getByLabel('Reference pixels', { exact: false }).fill('75 55\n106 58\n73 95\n114 104');
    await page.getByRole('button', { name: 'Save and select club profile' }).click();
    const nextProfile = await page.getByLabel('Profile for this recording').inputValue();
    expect(nextProfile).toBeTruthy();
    expect(nextProfile).not.toBe(chosenProfile);
    await go('Live training');
    const findNext = live.getByRole('button', { name: 'Find club for next ball' });
    await expect(live.getByRole('button', { name: 'Use selected club for next ball' })).toBeVisible();
    await expect(finder).toHaveCount(0);
    await page.route('**/api/face-impact/camera-setup/live-setup-reference', (route) => route.fulfill(uncertain()));
    await findNext.click();
    await expect(live.getByLabel('Next club recognition result')).toContainText('No clear match');
    expect(captureActions).toEqual(['continuous-live-start']);
    await page.unroute('**/api/face-impact/camera-setup/live-setup-reference');

    const lateNextMatch = Promise.withResolvers<void>();
    const nextRecognitionStarted = Promise.withResolvers<void>();
    await page.route('**/api/face-impact/camera-setup/live-setup-reference', async (route) => {
      nextRecognitionStarted.resolve();
      await lateNextMatch.promise;
      await route.fulfill({ json: { recognition: { profile_index: 1 } } });
    });
    await findNext.click();
    await nextRecognitionStarted.promise;
    await quickClub.selectOption(chosenProfile);
    lateNextMatch.resolve();
    await expect(
      live.getByText('The active player, camera or club selection changed.', { exact: false })
    ).toBeVisible();
    expect(captureActions).toEqual(['continuous-live-start']);
    await page.unroute('**/api/face-impact/camera-setup/live-setup-reference');

    expect((await fixture('second-club-at-address')).ok()).toBeTruthy();
    // Let the real three-distinct-frame recognizer see the replacement
    // reflectors, without losing the ball already locked to the previous club.
    await expect
      .poll(async () => {
        const prepared = await request.post(`${backend}/api/face-impact/camera-setup/live-setup-reference`, {
          headers: {
            'X-OpenFlight-Camera-Setup': '1',
            'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization',
          },
          data: {},
        });
        return prepared.ok() ? (await prepared.json()).reference_px : null;
      })
      .toEqual([
        [75, 55],
        [106, 58],
        [73, 95],
        [114, 104],
      ]);
    const changed = page.waitForResponse('**/api/face-impact/camera-setup/continuous-live-next-club');
    await findNext.click();
    const change = await changed;
    expect(change.ok(), await change.text()).toBeTruthy();
    expect(await change.json()).toMatchObject({
      live: { armed_club_id: chosenProfile, queued_club_id: nextProfile, confirmed_count: 0 },
    });
    await expect(
      live.getByText('Desktop wedge is queued for the next fresh ball address.', { exact: false })
    ).toBeVisible();
    await expect(quickClub).toHaveValue(nextProfile);
    await expect(live.getByText('Active club · Desktop seven iron', { exact: true })).toBeVisible();
    if (process.env.OPENFLIGHT_NEXT_CLUB_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await findNext.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_NEXT_CLUB_SCREENSHOT, type: 'jpeg' });
      await page.setViewportSize({ width: 1024, height: 600 });
    }
    const before = await camera();
    expect(before.state).toBe('running');
    expect(before.identity.opened).toBe('synthetic-training-camera');
    await go('History & replay', 'Shot history');
    const sectionNav = page.getByRole('navigation', { name: 'Face Impact section' });
    await sectionNav.locator('[data-impact-page="replay"]').click();
    await expect(page.getByRole('heading', { name: 'Replay & recordings', level: 1 })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
    expect((await fixture('play')).ok()).toBeTruthy();

    // Capture must complete with Live off-screen, before visiting it again.
    await expect
      .poll(
        async () => {
          const response = await request.post(`${backend}/api/face-impact/camera-setup/continuous-live-status`, {
            headers: {
              'X-OpenFlight-Camera-Setup': '1',
              'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization',
            },
            data: {},
          });
          return response.ok() ? (await response.json()).live?.confirmed_count : null;
        },
        { timeout: 15_000 }
      )
      .toBe(2);

    const after = await camera();
    expect(after.state).toBe('running');
    expect(after.identity).toEqual(before.identity);
    expect(after.native_mode).toEqual(before.native_mode);
    expect(after.frames_received).toBeGreaterThan(before.frames_received);
    expect(captureActions).toEqual(['continuous-live-start', 'continuous-live-next-club']);

    await go('Players');
    await expect(page.getByLabel('Player or guest').locator('option:checked')).toHaveText('Desktop test golfer');
    await go('My clubs', 'Club library');
    // Recognition for training does not change the club chosen for replay.
    await expect(page.getByLabel('Profile for this recording')).toHaveValue(chosenProfile);
    await go('History & replay', 'Shot history');
    const history = page.getByLabel('Automatic shot history', { exact: true });
    const summary = history.locator(':scope > summary');
    if ((await summary.isVisible()) && !(await history.evaluate((node) => (node as HTMLDetailsElement).open))) {
      await summary.click();
    }
    await history.getByRole('button', { name: 'Refresh shot history' }).click();
    const saved = history.getByLabel('Saved automatic registration');
    await expect(saved.locator('option')).toHaveCount(2);
    await expect(saved.locator('option').filter({ hasText: 'Desktop seven iron' })).toHaveCount(1);
    await expect(saved.locator('option').filter({ hasText: 'Desktop wedge' })).toHaveCount(1);
    const rows = await saved
      .locator('option')
      .evaluateAll((choices: HTMLOptionElement[]) =>
        choices.map((choice) => JSON.parse(choice.value) as [string, string])
      );
    expect(rows[0][0]).toBe(rows[1][0]);
    expect(rows[0][1]).not.toBe(rows[1][1]);
    const departures: Record<string, number> = {};
    for (const row of rows) {
      await saved.selectOption(JSON.stringify(row));
      await expect(history.getByText(/Player: Desktop test golfer · Session:/)).toBeVisible();
      const bracket = history.getByText(/Departure bracket:/);
      await expect(bracket).toBeVisible();
      const [, first, second] = (await bracket.innerText()).match(/(\d+)–(\d+)/)!;
      expect(Number(second)).toEqual(Number(first) + 1);
      const label = (await saved.locator('option:checked').innerText()).includes('Desktop wedge') ? 'next' : 'old';
      departures[label] = Number(second);
    }
    expect(departures.next - departures.old).toBe(27);
    await go('Live training');
    await expect(live.getByRole('status')).toContainText('2 saved · 0 skipped by processing');
    await expect(live.getByText('Selected training club: Desktop wedge')).toBeVisible();
    await expect(live.getByText('Automatic registration is using Desktop wedge.')).toBeVisible();
    await expect(live.getByLabel('Latest Face Impact')).toContainText('Last shot · Desktop wedge');
    if (process.env.OPENFLIGHT_DESKTOP_LIVE_SCREENSHOT) {
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.screenshot({ path: process.env.OPENFLIGHT_DESKTOP_LIVE_SCREENSHOT, type: 'jpeg' });
    }
  } finally {
    await go('Live training');
    const stop = live.getByRole('button', { name: 'Stop automatic shots' });
    if (await stop.isEnabled()) await stop.click();
  }
  await expect(live.getByRole('status')).toContainText('Automatic capture stopped');
});

test('explicitly retains original shot clips and opens one directly in desktop replay', async ({ page, request }) => {
  await page.setViewportSize({ width: 1200, height: 800 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const log = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  expect((await log('connect')).ok()).toBeTruthy();
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Recording & trigger', exact: true }).click();
  const options = page.getByLabel('Original shot clips');
  await expect(options.getByText('Next start: do not save original clips.')).toBeVisible();
  await options.getByLabel('Clip storage limit per run (MiB)').fill('16');
  await options.getByRole('button', { name: 'Keep clips on next start' }).click();
  await expect(options.getByText('Next start: keep original clips, up to 16 MiB in this run.')).toBeVisible();
  const liveDetection = page.getByText('Advanced live detection', { exact: true });
  if (!(await liveDetection.evaluate((element) => (element.parentElement as HTMLDetailsElement).open))) {
    await liveDetection.click();
  }
  await page.getByLabel('Live ball luminance threshold').fill('217');
  await page.getByLabel('Live minimum ball area').fill('190');
  await page.getByLabel('Live marker luminance threshold').fill('96');
  await page.getByRole('button', { name: 'Save live detection settings' }).click();
  if (process.env.OPENFLIGHT_RETAIN_CLIPS_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_RETAIN_CLIPS_SCREENSHOT, type: 'jpeg', quality: 72 });
  }

  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  const toolbar = live.getByLabel('Latest Face Impact').locator('.live-stage__toolbar');
  await expect(toolbar.getByRole('button', { name: 'Keep original clips' })).toHaveAttribute('aria-pressed', 'true');
  await toolbar.getByRole('button', { name: 'Keep original clips' }).click();
  await expect(toolbar.getByRole('button', { name: 'Keep original clips' })).toHaveAttribute('aria-pressed', 'false');
  await toolbar.getByRole('button', { name: 'Keep original clips' }).click();
  await expect(toolbar.getByRole('button', { name: 'Keep original clips' })).toHaveAttribute('aria-pressed', 'true');
  await toolbar.getByRole('button', { name: 'Shot history' }).click();
  await expect(page.getByRole('heading', { name: 'Shot history', level: 1 })).toBeVisible();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await toolbar.getByRole('button', { name: 'Replay & recordings' }).click();
  await expect(page.getByRole('heading', { name: 'Replay & recordings', level: 1 })).toBeVisible();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  if (process.env.OPENFLIGHT_LIVE_TOOLBAR_SCREENSHOT) {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.screenshot({ path: process.env.OPENFLIGHT_LIVE_TOOLBAR_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  try {
    await expect(live.getByText('Original clip retention is on for this run.')).toBeVisible();
    const diagnostics = live.getByRole('group', { name: 'Export run diagnostics' });
    await diagnostics.getByText('Export data', { exact: true }).click();
    const runDownload = page.waitForEvent('download');
    await diagnostics.getByRole('button', { name: 'Download run diagnostics' }).click();
    const report = await runDownload;
    expect(report.suggestedFilename()).toMatch(/^openflight-run-diagnostics-[a-f0-9]{32}\.json$/);
    const reportData = JSON.parse(await readFile(await report.path(), 'utf8'));
    expect(reportData).toMatchObject({
      schema: 'openflight-live-run-diagnostics-v1',
      source: 'native_camera_diagnostic',
      confirmed_count: 0,
      native_media_included: false,
      sensor_timing_verified: false,
      detection_settings: { threshold: 217, minimum_area: 190, marker_threshold: 96 },
    });
    expect(reportData).not.toHaveProperty('latest_shot');
    expect(reportData).not.toHaveProperty('player_id');
    if (process.env.OPENFLIGHT_RUN_DIAGNOSTICS_SCREENSHOT) {
      await diagnostics.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_RUN_DIAGNOSTICS_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    await diagnostics.getByText('Export data', { exact: true }).click();
    await nav.getByRole('button', { name: 'Settings', exact: true }).click();
    await page.getByRole('button', { name: 'Recording & trigger', exact: true }).click();
    await expect(options.getByText('Next start: do not save original clips.')).toBeVisible();
    await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    expect((await log('hold-address')).ok()).toBeTruthy();
    await expect(live.getByRole('status')).toContainText('Ball locked');
    expect((await log('play')).ok()).toBeTruthy();
    await expect(live.getByRole('status')).toContainText('2 saved', { timeout: 15_000 });
    const withheld = live.getByLabel('Saved shot without a measured impact point');
    await expect(withheld).toContainText('Select a club before your next shot');
    await withheld.getByText('Why no impact point?', { exact: true }).click();
    await expect(withheld.getByText(/This is not a measured contact time/)).toBeVisible();
    if (process.env.OPENFLIGHT_WITHHELD_GUIDANCE_SCREENSHOT) {
      await withheld.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_WITHHELD_GUIDANCE_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    await withheld.getByRole('button', { name: 'Open club library' }).click();
    await expect(page.getByRole('heading', { name: 'Club library', level: 1 })).toBeVisible();
    await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    await expect(live.getByRole('status')).toContainText('2 saved');
    await expect(toolbar.getByLabel('Registered shots')).toHaveText('2 saved');
    await expect(toolbar.getByLabel('Supported impact estimates')).toHaveCount(0);
    await toolbar.getByRole('button', { name: 'Review estimates' }).click();
    await expect(toolbar.getByLabel('Supported impact estimates')).toHaveText('0 impact estimates');
    await expect(live.getByRole('button', { name: 'Stop automatic shots' })).toBeEnabled();
    const data = live.getByLabel('Export latest shot');
    await data.getByText('Export data', { exact: true }).click();
    await data.getByLabel('Include retained originals').check();
    if (process.env.OPENFLIGHT_SESSION_EXPORT_SCREENSHOT) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await toolbar.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: process.env.OPENFLIGHT_SESSION_EXPORT_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    const [downloadedBundle, bundleRequest] = await Promise.all([
      page.waitForEvent('download'),
      page.waitForRequest('**/api/face-impact/camera-setup/continuous-live-session-export'),
      data.getByRole('button', { name: 'Download current session evidence ZIP' }).click(),
    ]);
    expect(bundleRequest.postDataJSON()).toMatchObject({ include_originals: true });
    expect(downloadedBundle.suggestedFilename()).toMatch(/^openflight-session-[a-f0-9]{32}\.zip$/);
    expect((await readFile(await downloadedBundle.path())).subarray(0, 4).toString('hex')).toBe('504b0304');
    const metadataDownload = page.waitForEvent('download');
    await data.getByRole('button', { name: 'Download latest shot metadata' }).click();
    const downloadedMetadata = await metadataDownload;
    expect(downloadedMetadata.suggestedFilename()).toMatch(/^openflight-shot-[a-f0-9]{32}\.json$/);
    expect(JSON.parse(await readFile(await downloadedMetadata.path(), 'utf8'))).toMatchObject({
      schema: 'openflight-latest-shot-export-v1',
      native_media_included: false,
      evidence: { measurement_status: 'withheld', physically_validated: false, x_mm: null, y_mm: null },
    });
    const sessionDownload = page.waitForEvent('download');
    await data.getByRole('button', { name: 'Download current session CSV' }).click();
    const downloadedSession = await sessionDownload;
    expect(downloadedSession.suggestedFilename()).toMatch(/^openflight-session-results-[a-f0-9]{32}\.csv$/);
    const sessionRows = (await readFile(await downloadedSession.path(), 'utf8')).trim().split(/\r?\n/);
    expect(sessionRows).toHaveLength(3);
    expect(sessionRows[0]).toContain('conditional_x_mm');
    expect(
      sessionRows.slice(1).every((row) => row.includes(',withheld,withheld,') && row.endsWith(',not_validated'))
    ).toBe(true);
    if (process.env.OPENFLIGHT_SESSION_CSV_SCREENSHOT) {
      await data.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_SESSION_CSV_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    const zipDownload = page.waitForEvent('download');
    await data.getByRole('button', { name: 'Download original clip ZIP' }).click();
    const downloadedZip = await zipDownload;
    expect(downloadedZip.suggestedFilename()).toMatch(/^face-impact-[a-f0-9]{32}-0-40\.zip$/);
    expect((await readFile(await downloadedZip.path())).subarray(0, 4).toString('hex')).toBe('504b0304');
    await expect(page.getByRole('heading', { name: 'Live training', level: 1 })).toBeVisible();
    if (process.env.OPENFLIGHT_LATEST_EXPORT_SCREENSHOT) {
      await data.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_LATEST_EXPORT_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    const opening = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
    await live.getByRole('button', { name: 'Replay latest original clip' }).click();
    const response = await opening;
    expect(response.ok()).toBeTruthy();
    const manifest = await response.json();
    expect(manifest).toMatchObject({
      physically_validated: false,
      capture_purpose: 'automatic_shot_window',
      state: 'complete',
      automatic_shot: {
        measurement_status: 'withheld',
        detection_settings: { threshold: 217, minimum_area: 190, marker_threshold: 96 },
      },
    });
    expect(manifest.frames).toHaveLength(41);
    const start = manifest.frames[0].live_frame_index;
    for (const [index, frame] of manifest.frames.entries()) {
      expect(frame.index).toBe(index);
      expect(frame.live_frame_index).toBe(start + index);
      expect(frame.sha256).toBe(frame.driver_sample.python_received_sha256);
    }
    await expect(page.getByRole('heading', { name: 'Replay & recordings', level: 1 })).toBeVisible();
    await expect(page.getByLabel('Saved recording')).toHaveValue(manifest.id);
    await expect(page.getByRole('button', { name: 'Export complete ZIP' })).toBeVisible();
    const recorded = page.getByLabel('Original live detection settings', { exact: true });
    await expect(recorded).toContainText('Ball luminance 217 · minimum ball area 190 px² · marker luminance 96');
    await expect(page.getByLabel('Analysis threshold')).toHaveValue('220');
    await recorded.getByRole('button', { name: 'Copy recorded settings to Replay' }).click();
    await expect(page.getByLabel('Analysis threshold')).toHaveValue('217');
    await expect(page.getByLabel('Minimum ball area (px²)')).toHaveValue('190');
    await expect(page.getByLabel('Marker luminance threshold', { exact: true })).toHaveValue('96');
    if (process.env.OPENFLIGHT_REPLAY_SETTINGS_SCREENSHOT) {
      await recorded.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_REPLAY_SETTINGS_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    const replayAnalysis = page.waitForResponse('**/api/face-impact/camera-setup/continuous-analyze');
    await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
    const analyzed = await replayAnalysis;
    expect(analyzed.request().postDataJSON()).toMatchObject({
      id: manifest.id,
      threshold: 217,
      minimum_area: 190,
      marker_threshold: 96,
    });
    expect(analyzed.ok(), await analyzed.text()).toBe(true);
    const rawAnalysisDownload = page.waitForEvent('download');
    const originalCenter = manifest.automatic_shot.replay_departure_bracket_indexes[0];
    const exportWithOriginals = page.getByRole('button', {
      name: `Export analysis with originals around frame ${originalCenter}`,
    });
    if (process.env.OPENFLIGHT_ORIGINAL_ANALYSIS_SCREENSHOT) {
      await exportWithOriginals.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_ORIGINAL_ANALYSIS_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    await exportWithOriginals.click();
    const rawAnalysis = await rawAnalysisDownload;
    expect(rawAnalysis.suggestedFilename()).toBe(`face-impact-${manifest.id}-analysis-originals-${originalCenter}.zip`);
    expect((await readFile(await rawAnalysis.path())).subarray(0, 4).toString('hex')).toBe('504b0304');
    await page.reload();
    await nav.getByRole('button', { name: 'History & replay', exact: true }).click();
    const history = page.getByLabel('Automatic shot history', { exact: true });
    const historyExport = history.getByLabel('Export saved results', { exact: true });
    await historyExport.getByText('Export saved results', { exact: true }).click();
    const selectedDownload = page.waitForEvent('download');
    await historyExport.getByRole('button', { name: 'Download selected shot CSV' }).click();
    const downloadedSelected = await selectedDownload;
    expect(downloadedSelected.suggestedFilename()).toMatch(/^openflight-selected-shots-[a-f0-9]{32}\.csv$/);
    const selectedRows = (await readFile(await downloadedSelected.path(), 'utf8')).trim().split(/\r?\n/);
    expect(selectedRows).toHaveLength(2);
    expect(selectedRows[1]).toContain(manifest.automatic_shot.live_shot_id);
    await historyExport.getByRole('button', { name: 'Add this shot to CSV selection' }).click();
    const registrations = history.getByLabel('Saved automatic registration');
    const chosen = await registrations.inputValue();
    const values = await registrations
      .locator('option')
      .evaluateAll((options: HTMLOptionElement[]) => options.map((option) => option.value));
    const other = values.find((value) => value !== chosen)!;
    await registrations.selectOption(other);
    await historyExport.getByRole('button', { name: 'Add this shot to CSV selection' }).click();
    await expect(historyExport.getByText('2 shots picked for CSV')).toBeVisible();
    const pickedDownload = page.waitForEvent('download');
    await historyExport.getByRole('button', { name: 'Download picked shots CSV' }).click();
    const pickedRows = (await readFile(await (await pickedDownload).path(), 'utf8')).trim().split(/\r?\n/);
    expect(pickedRows).toHaveLength(3);
    for (const value of [chosen, other])
      expect(pickedRows.slice(1).some((row) => row.includes(JSON.parse(value)[1]))).toBe(true);
    await registrations.selectOption(chosen);
    const reopen = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
    const historyReplay = history.getByRole('button', { name: 'Replay original clip for selected shot' });
    await expect(historyReplay).toBeVisible();
    if (process.env.OPENFLIGHT_ARCHIVE_REPLAY_SCREENSHOT) {
      await historyReplay.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_ARCHIVE_REPLAY_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    await historyReplay.click();
    expect((await (await reopen).json()).id).toBe(manifest.id);
    await expect(page.getByLabel('Saved recording')).toHaveValue(manifest.id);
    const [before, after] = manifest.automatic_shot.replay_departure_bracket_indexes;
    await expect(page.getByLabel('Saved departure bracket')).toContainText(`clip frames ${before} → ${after}`);
    await expect(page.getByText(`Frame ${before} · driver`, { exact: false })).toBeVisible();
    const upload = page.getByLabel('Import original frames', { exact: true });
    await expect(upload.getByRole('button', { name: 'Import original recording ZIP' })).toBeDisabled();
    await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    await live.getByRole('button', { name: 'Stop automatic shots' }).click();
    await expect(live.getByRole('status')).toContainText('Automatic capture stopped');
    await nav.getByRole('button', { name: 'History & replay', exact: true }).click();
    await page.getByRole('button', { name: 'Replay & recordings', exact: true }).click();
    await upload.getByLabel('Original OpenFlight recording ZIP').setInputFiles({
      name: downloadedZip.suggestedFilename(),
      mimeType: 'application/zip',
      buffer: await readFile(await downloadedZip.path()),
    });
    const importedResponse = page.waitForResponse('**/api/face-impact/camera-setup/continuous-original-import');
    const importedCopy = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
    await upload.getByRole('button', { name: 'Import original recording ZIP' }).click();
    const imported = await importedResponse;
    expect(imported.status(), await imported.text()).toBe(201);
    const copied = await (await importedCopy).json();
    expect(copied.id).not.toBe(manifest.id);
    expect(copied.import_provenance.source_recording_id).toBe(manifest.id);
    expect(copied.physically_validated).toBe(false);
    expect(copied.frames.map((frame: { sha256: string }) => frame.sha256)).toEqual(
      manifest.frames.map((frame: { sha256: string }) => frame.sha256)
    );
    await expect(upload.getByRole('status')).toContainText('41 original frames verified and opened for Replay.');
    await expect(page.getByLabel('Imported recording provenance')).toContainText('original frames 0–40');
    await expect(page.getByText(`Frame ${before} · original frame ${before}`, { exact: false })).toBeVisible();
    const confirmation = manifest.automatic_shot.replay_confirmation_frame_index;
    expect(copied.automatic_shot.replay_confirmation_frame_index).toBe(confirmation);
    const receipt = page.getByLabel('Saved departure confirmation');
    await expect(receipt).toContainText(`original frame ${confirmation}`);
    await expect(receipt).toContainText('not a measurement of contact time');
    await receipt.getByRole('button', { name: 'Go to saved confirmation' }).click();
    await expect(
      page.getByText(new RegExp(`^Frame ${confirmation} · original frame ${confirmation} · driver`))
    ).toBeVisible();
    if (process.env.OPENFLIGHT_CONFIRMATION_SCREENSHOT)
      await receipt.screenshot({ path: process.env.OPENFLIGHT_CONFIRMATION_SCREENSHOT, type: 'jpeg' });
    if (process.env.OPENFLIGHT_ORIGINAL_IMPORT_SCREENSHOT) {
      await upload.scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_ORIGINAL_IMPORT_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
  } finally {
    await nav.getByRole('button', { name: 'Live training', exact: true }).click();
    if (await live.getByRole('button', { name: 'Stop automatic shots' }).count()) {
      await live.getByRole('button', { name: 'Stop automatic shots' }).click();
    }
  }
});

test('can name and train an uncalibrated club without borrowing measurement geometry', async ({ page, request }) => {
  await page.setViewportSize({ width: 1200, height: 800 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const log = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const headers = { 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' };
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({ headers: { ...route.request().headers(), ...headers } })
  );
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Players', exact: true }).click();
  await page.getByLabel('New player name').fill('Before calibration golfer');
  await page.getByRole('button', { name: 'Add player' }).click();
  await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  await page.getByLabel('Club name').fill('Practice 7-iron');
  await page.getByRole('button', { name: 'Add club without calibration' }).click();
  const draft = page.getByLabel('Clubs without calibration');
  const clubId = await draft.inputValue();
  expect(clubId).toBeTruthy();
  await page.reload();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  const picker = live.getByLabel('Quick club selection');
  await expect(picker.locator('option').filter({ hasText: 'Practice 7-iron' })).toContainText('not calibrated');
  await picker.selectOption(clubId);
  await expect(live.getByText('No matching marker calibration.', { exact: false })).toBeVisible();
  await expect(live.getByRole('button', { name: 'Recognize training club from camera' })).toHaveCount(0);
  if (process.env.OPENFLIGHT_LABEL_ONLY_CLUB_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_LABEL_ONLY_CLUB_SCREENSHOT, type: 'jpeg', quality: 72 });
  }

  expect((await log('connect')).ok()).toBeTruthy();
  await expect
    .poll(async () => {
      const response = await request.get(`${backend}/api/camera/usb/status`);
      return (await response.json()).identity?.status === 'handle_match';
    })
    .toBe(true);
  await expect
    .poll(async () => {
      const response = await request.get(`${backend}/api/camera/usb/status`);
      return (await response.json()).delivered_size;
    })
    .toEqual([320, 200]);
  const started = page.waitForRequest('**/api/face-impact/camera-setup/continuous-live-start');
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  try {
    expect((await started).postDataJSON()).toMatchObject({ club_id: clubId, club_label: 'Practice 7-iron' });
    expect((await started).postDataJSON()).not.toHaveProperty('club_profile');
    expect((await log('hold-address')).ok()).toBeTruthy();
    await expect(live.getByRole('status')).toContainText('Ball locked');
    expect((await log('play')).ok()).toBeTruthy();
    await expect(live.getByRole('status')).toContainText('2 saved', { timeout: 15_000 });
    const status = await request.post(`${backend}/api/face-impact/camera-setup/continuous-live-status`, {
      headers: { ...headers, 'X-OpenFlight-Camera-Setup': '1' },
      data: {},
    });
    expect((await status.json()).live.latest_shot).toMatchObject({
      club_id: clubId,
      club_label: 'Practice 7-iron',
      measurement_status: 'withheld',
      x_mm: null,
      y_mm: null,
      physically_validated: false,
    });
  } finally {
    if (await live.getByRole('button', { name: 'Stop automatic shots' }).count()) {
      await live.getByRole('button', { name: 'Stop automatic shots' }).click();
    }
  }

  await nav.getByRole('button', { name: 'History & replay', exact: true }).click();
  const history = page.getByLabel('Automatic shot history', { exact: true });
  const selectedShot = history.getByLabel('Saved automatic registration');
  await expect(selectedShot.locator('option').filter({ hasText: 'Practice 7-iron' })).toHaveCount(2);

  expect((await log('connect')).ok()).toBeTruthy();
  await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  await draft.selectOption(clubId);
  await page.getByRole('button', { name: 'Detect four or five dots' }).click();
  await page.getByRole('button', { name: 'Save and select club profile' }).click();
  await expect(page.getByLabel('Profile for this recording')).toHaveValue(clubId);
  await expect(draft).toHaveCount(0);
});

test('captures original checkerboard sample views directly from Calibration', async ({ page, request }) => {
  await page.setViewportSize({ width: 1200, height: 800 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const headers = { 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' };
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({ headers: { ...route.request().headers(), ...headers } })
  );
  expect(
    (
      await request.post(`${backend}/api/test/usb-training/connect`, {
        headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
      })
    ).ok()
  ).toBeTruthy();
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Calibration', exact: true }).click();
  const panel = page.getByLabel('Capture checkerboard views');
  await expect(page.getByRole('img', { name: /Live USB camera preview/ })).toBeVisible();
  const start = page.waitForRequest('**/api/face-impact/camera-setup/continuous-start');
  await panel.getByRole('button', { name: 'Capture and keep checkerboard views' }).click();
  expect((await start).postDataJSON()).toEqual({ purpose: 'optics_checkerboard', seconds: 12, countdown: 3 });
  await expect(panel.getByRole('status')).toContainText('Start in');
  if (process.env.OPENFLIGHT_CHECKERBOARD_CAPTURE_SCREENSHOT) {
    await page.screenshot({ path: process.env.OPENFLIGHT_CHECKERBOARD_CAPTURE_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await expect(panel.getByRole('status')).toContainText(/[2-9] original checkerboard sample frames · recording/, {
    timeout: 8000,
  });
  const opened = page.waitForResponse('**/api/face-impact/camera-setup/continuous-open');
  await panel.getByRole('button', { name: 'Stop checkerboard capture' }).click();
  const result = await (await opened).json();
  expect(result).toMatchObject({
    capture_purpose: 'optics_checkerboard',
    sampling: { max_views_per_second: 6, clock: 'application_observation_time' },
    requested_fps: 30,
    physically_validated: false,
  });
  expect(result.frames.length).toBeGreaterThanOrEqual(2);
  expect(result.result.intentionally_unsampled).toBeGreaterThan(0);
  expect(
    result.frames.every(
      (entry: { sha256: string; driver_sample: { python_received_sha256: string } }) =>
        entry.sha256 === entry.driver_sample.python_received_sha256
    )
  ).toBeTruthy();
  const review = await request.post(`${backend}/api/face-impact/camera-setup/continuous-analyze`, {
    headers: { ...headers, 'X-OpenFlight-Camera-Setup': '1' },
    data: { id: result.id, threshold: 220, minimum_area: 200, marker_count: 4 },
  });
  expect(review.status()).toBe(422);
  expect((await review.json()).error).toContain('not impact analysis');
  await expect(panel.getByText('Checkerboard clip open.', { exact: false })).toBeVisible();
  await expect(page.getByText('Prepare camera and clubface calibration', { exact: true })).toBeVisible();
});

test('club library previews and corrects one bound synthetic camera image', async ({ page, request }) => {
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  expect(
    (
      await request.post(`${backend}/api/test/usb-training/connect`, {
        headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
      })
    ).ok()
  ).toBeTruthy();
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  await page.getByLabel('Club name').fill('Synthetic club preview iron');
  const clubPreview = page.getByRole('region', { name: 'Live club calibration' });
  await expect(clubPreview.getByRole('status')).toHaveText('4 marker candidates');
  await expect(clubPreview.locator('[data-marker]')).toHaveCount(4);
  const image = clubPreview.getByRole('img', { name: 'Current club camera frame' });
  await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(320);
  await clubPreview.getByRole('button', { name: 'Freeze club image' }).click();
  const frozen = await image.getAttribute('src');
  const useReviewed = clubPreview.getByRole('button', { name: 'Use reviewed points in club draft' });
  await clubPreview.getByLabel('Marker count for this reference').selectOption('5');
  await expect(useReviewed).toBeDisabled();
  await expect(clubPreview.getByText('Select exactly 5 clearly visible dots.')).toBeVisible();
  const download = page.waitForEvent('download');
  await clubPreview.getByRole('link', { name: 'Download this frozen reference image' }).click();
  const referenceImage = await download;
  expect(referenceImage.suggestedFilename()).toBe('openflight-club-reference.jpg');
  const payload = await readFile((await referenceImage.path())!);
  expect(`data:image/jpeg;base64,${payload.toString('base64')}`).toBe(frozen);
  await clubPreview.getByLabel('Marker count for this reference').selectOption('4');
  await expect(useReviewed).toBeEnabled();
  await clubPreview.getByLabel('Club image zoom').selectOption('2');
  await clubPreview.getByRole('button', { name: 'Remove 4' }).click();
  await expect(clubPreview.getByRole('button', { name: 'Use reviewed points in club draft' })).toBeDisabled();
  await clubPreview.getByRole('button', { name: 'Add next dot' }).click();
  const overlay = clubPreview.getByRole('img', { name: 'Numbered marker candidates' });
  const bounds = await overlay.boundingBox();
  expect(bounds).not.toBeNull();
  await overlay.click({ position: { x: (bounds!.width * 154) / 320, y: (bounds!.height * 105) / 200 } });
  await expect(clubPreview.locator('[data-marker]')).toHaveCount(4);
  await clubPreview.getByRole('button', { name: 'Use reviewed points in club draft' }).click();
  await expect(page.getByLabel('Reference pixels', { exact: false })).toHaveValue(/110 75\n150 75\n106 105\n15/);
  await expect(image).toHaveAttribute('src', frozen!);
  await clubPreview.getByLabel('Club image zoom').selectOption('1');
  if (process.env.OPENFLIGHT_CLUB_PREVIEW_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 1080 });
    await clubPreview.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_CLUB_PREVIEW_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  await clubPreview.getByRole('button', { name: 'Resume live image' }).click();
  await page.getByRole('button', { name: 'Save and select club profile' }).click();
  const progress = page.getByRole('region', { name: 'Club calibration progress' });
  await expect(progress.getByRole('heading', { name: /Synthetic club preview iron/ })).toBeVisible();
  await expect(progress.getByText(/4 saved 2D reference points/i)).toBeVisible();
  await expect(progress.getByText(/no live setup is saved/i)).toBeVisible();
  await expect(progress.getByText(/do not establish physical strike-point accuracy/i)).toBeVisible();
  for (const [width, height] of [
    [1920, 1080],
    [2560, 1440],
    [3840, 2160],
  ]) {
    await page.setViewportSize({ width, height });
    const frame = await clubPreview.getByRole('img', { name: 'Numbered marker candidates' }).boundingBox();
    expect(frame).not.toBeNull();
    expect(frame!.width).toBeLessThan(width);
    expect(frame!.height).toBeLessThan(height / 2);
  }
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(clubPreview).toHaveCount(0);
  const camera = await request.get(`${backend}/api/camera/usb/status`);
  expect(await camera.json()).toMatchObject({ state: 'running', identity: { opened: 'synthetic-training-camera' } });
});
