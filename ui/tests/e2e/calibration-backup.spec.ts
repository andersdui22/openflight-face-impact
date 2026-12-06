import { expect, test } from '@playwright/test';

test('reviews a backup locally and only offers its optics to an explicit Club Library draft', async ({ page }) => {
  await page.setViewportSize({ width: 1200, height: 900 });
  const identity = 'fixture-original-elp';
  const mode = { width: 640, height: 480, numerator: 210, denominator: 1, format: 2, pixel_format: 'NV12' };
  const candidate = {
    schema: 'openflight-real-shot-calibration-candidate-v1',
    recording_id: 'backed-up-optics',
    camera_identity: identity,
    mode,
    board: { columns: 8, rows: 6, square_size_mm: 15 },
    candidate_sha256: 'a'.repeat(64),
    optics: {
      camera_matrix: [
        [500, 0, 320],
        [0, 510, 240],
        [0, 0, 1],
      ],
      distortion: [0, 0, 0, 0, 0],
      fit_rms_px: 0.1,
      held_out_rms_px: [0.1, 0.2, 0.3],
    },
    geometry: null,
    physically_validated: false,
    metric_impact_ready: false,
  };
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, preferredCameraStartup: true, quit() {} },
    });
  });
  await page.route('**/camera-setup/restore-preferred-elp', (route) => route.fulfill({ json: { state: 'not-found' } }));
  let activeMode = mode;
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        frames_received: 40,
        native_mode: activeMode,
        delivered_size: [640, 480],
        identity: { opened: identity, selected: identity, status: 'handle_match', backend: 'media_foundation' },
      },
    })
  );
  const readOnly = { archived: false, physically_validated: false, metric_impact_ready: false };
  let requests = 0;
  let writes = 0;
  await page.route('**/camera-setup/calibration-rescue-preview', async (route) => {
    expect(route.request().headers()['x-openflight-camera-setup']).toBe('1');
    const body = route.request().postData() ?? '';
    expect(body).toContain('OpenFlight-Calibration.zip');
    expect(body).not.toContain('synthetic-local-backup');
    requests++;
    if (requests === 1) {
      expect(body).not.toContain('"club_id"');
      return route.fulfill({
        json: {
          ...readOnly,
          optics_status: 'choose_matching_profile',
          choices: [
            { profile: 1, club_id: 'driver', club: 'Driver' },
            { profile: 1, club_id: 'iron', club: 'Iron' },
          ],
        },
      });
    }
    expect(body).toContain('"club_id":"iron"');
    return route.fulfill({
      json: {
        ...readOnly,
        optics_status: 'original_fit_reproduced',
        fit_images: 10,
        validation_images: 3,
        saved_optics_sha256: 'b'.repeat(64),
        optics_candidate_json: JSON.stringify(candidate),
      },
    });
  });
  // These routes modify a draft only after a separate save or new capture.
  await page.route(/\/camera-setup\/(start|stop|continuous-start|club-profile)(?:\?|$)/, (route) => {
    writes++;
    return route.fulfill({ status: 500, json: { error: 'Unexpected write action' } });
  });

  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'Settings' }).click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Calibration' })
    .click();
  const panel = page.getByRole('region', { name: 'Reuse optics from backup' });
  const file = panel.getByLabel('Calibration backup ZIP');
  await file.setInputFiles({
    name: 'synthetic-local-backup.zip',
    mimeType: 'application/zip',
    buffer: Buffer.from('synthetic'),
  });
  const review = panel.getByRole('button', { name: 'Review calibration backup' });
  await review.click();
  await expect(panel.getByLabel('Saved optics profile')).toBeVisible();
  await expect(review).toBeDisabled();
  await panel.getByLabel('Saved optics profile').selectOption({ label: 'Backup profile 1 · Iron' });
  await review.click();
  await expect(panel.getByRole('status')).toContainText('No club geometry was imported');
  if (process.env.OPENFLIGHT_BACKUP_SCREENSHOT) {
    await panel.screenshot({ path: process.env.OPENFLIGHT_BACKUP_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
  expect(writes).toBe(0);
  const localClubs = () => page.evaluate(() => localStorage.getItem('openflight.face-impact.player-club-profiles.v2'));
  const storageBefore = await localClubs();
  await panel.getByRole('button', { name: 'Open Club Library with verified optics' }).click();
  const useDraft = page.getByRole('button', { name: 'Use session optics in this club draft' });
  await expect(useDraft).toBeVisible();
  expect(await localClubs()).toBe(storageBefore);
  await useDraft.click();
  await expect(page.getByText('Optics placed in this draft.', { exact: false })).toBeVisible();
  expect(await localClubs()).toBe(storageBefore);
  activeMode = { ...activeMode, numerator: 120 };
  await expect(useDraft).toHaveCount(0, { timeout: 8000 });
  expect(writes).toBe(0);
});
