import { expect, test } from '@playwright/test';

test('leaving Replay stops image requests while live monitoring continues', async ({ page }) => {
  const id = 'a'.repeat(32);
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const reply = (name: string, value: unknown) =>
    page.route(`**/api/face-impact/camera-setup/${name}`, (route) => route.fulfill({ json: value }));
  await reply('continuous-status', { recording: null });
  await reply('continuous-outcome-history', { shots: [], options: { player_id: [], club_id: [], session_id: [] } });
  await reply('continuous-list', { recordings: [id] });
  await reply('continuous-open', {
    id,
    state: 'complete',
    mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
    frames: Array.from({ length: 64 }, (_, index) => ({
      index,
      host_timestamp_ns: (index === 61 ? 60 : index) * 190_000_000,
      driver_sample: index === 62 ? { discontinuity: true } : null,
    })),
  });
  const images: number[] = [];
  let livePolls = 0;
  let liveStopRequests = 0;
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) => {
    livePolls++;
    return route.fulfill({ json: { live: null } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-live-stop', (route) => {
    liveStopRequests++;
    return route.fulfill({ json: { live: null } });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) => {
    images.push(route.request().postDataJSON().index);
    return route.fulfill({
      contentType: 'image/svg+xml',
      body:
        '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480">' +
        '<rect width="640" height="480" fill="#222222"/><circle cx="345" cy="275" r="13" fill="#b3b3b3"/>' +
        '<path d="M296 236h6v6h-6zM309 239h6v6h-6zM299 252h6v6h-6zM314 254h6v6h-6z" fill="#ffffff"/></svg>',
    });
  });

  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const section = page.getByRole('navigation', { name: 'Face Impact section' });
  const goReplay = async () => {
    await nav.getByRole('button', { name: 'History & replay' }).click();
    await section.getByRole('button', { name: 'Replay & recordings' }).click();
  };
  await goReplay();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await expect.poll(() => images.length).toBe(1);
  await page.getByRole('button', { name: 'Play replay' }).click();
  await expect.poll(() => images.length).toBeGreaterThanOrEqual(3);
  await nav.getByRole('button', { name: 'Live training' }).click();
  const stoppedAt = images.length;
  const liveAt = livePolls;
  await expect.poll(() => livePolls).toBeGreaterThan(liveAt + 1);
  expect(images.length).toBe(stoppedAt);
  expect(liveStopRequests).toBe(0);

  const heldIndex = images[stoppedAt - 1];
  await goReplay();
  await expect(page.getByRole('button', { name: 'Play replay' })).toBeVisible();
  await expect(page.getByLabel('Timeline')).toHaveValue(String(heldIndex));
  await expect.poll(() => images.length).toBe(stoppedAt + 1);
  if (process.env.OPENFLIGHT_REPLAY_VISIBILITY_SCREENSHOT) {
    await page.getByLabel('Timeline').scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_REPLAY_VISIBILITY_SCREENSHOT, type: 'jpeg' });
  }

  await page.getByRole('button', { name: 'Play replay' }).click();
  await expect.poll(() => images.at(-1)).toBeGreaterThan(heldIndex);

  const timeline = page.getByLabel('Timeline');
  await timeline.focus();
  await timeline.press('End');
  await timeline.press('ArrowLeft');
  await timeline.press('ArrowLeft');
  await timeline.press('ArrowLeft');
  await expect(timeline).toHaveValue('60');
  const timing = page.getByLabel('Replay timing status');
  await expect(timing).toContainText('No positive delivery interval is recorded here');
  await expect(page.getByRole('button', { name: 'Play replay' })).toBeDisabled();
  await page.getByRole('button', { name: 'Next frame' }).click();
  await expect(timing).toContainText('A delivery gap is marked here');
  await page.getByRole('button', { name: 'Previous frame' }).click();
  await expect(timeline).toHaveValue('60');
  await expect.poll(() => images.at(-1)).toBe(60);
  if (process.env.OPENFLIGHT_REPLAY_TIMING_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await timing.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_REPLAY_TIMING_SCREENSHOT, type: 'jpeg' });
  }
  const resumeAt = images.length;
  await page.getByLabel('Playback timing').selectOption('fixed');
  await expect(timing).toContainText('not recorded timing');
  await page.getByRole('button', { name: 'Play replay' }).click();
  await expect(page.getByRole('button', { name: 'Replay from start' })).toBeEnabled();
  await expect.poll(() => images.at(-1)).toBe(63);
  expect(images.slice(resumeAt)).toEqual([61, 62, 63]);
  await expect(timeline).toHaveValue('63');
  const restartAt = images.length;
  await page.getByRole('button', { name: 'Replay from start' }).click();
  await expect.poll(() => images[restartAt]).toBe(0);
});

test('candidate Replay keeps the operator label separate from the detector decision', async ({ page }) => {
  const id = 'a'.repeat(32);
  const queuedId = 'b'.repeat(32);
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  let review: { classification: string } | null = null;
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id, queuedId] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) => {
    const requested = route.request().postDataJSON().id;
    const queued = requested === queuedId;
    return route.fulfill({
      json: {
        id: requested,
        state: 'complete',
        mode: { width: 640, height: 480, pixel_format: 'NV12' },
        capture_purpose: 'automatic_candidate_diagnostic',
        candidate_diagnostic: {
          decision: queued ? 'not_analyzed' : 'accepted',
          reason: queued ? 'analysis_queue_busy' : 'departure_confirmed',
        },
        candidate_review: queued ? null : review,
        frames: Array.from({ length: 4 }, (_, index) => ({
          index,
          host_timestamp_ns: index * 6_000_000,
          driver_sample: null,
        })),
      },
    });
  });
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#252525"/><circle cx="310" cy="248" r="13" fill="#ddd"/></svg>',
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-candidate-review', (route) => {
    expect(route.request().postDataJSON()).toEqual({ id, classification: 'false_trigger' });
    review = { classification: 'false_trigger' };
    return route.fulfill({ json: { candidate_review: review } });
  });
  async function openClip() {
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
  }
  await page.goto('/');
  await openClip();
  const status = page.getByRole('region', { name: 'Candidate diagnostic review' });
  await expect(status).toContainText('Detector: Accepted');
  await status.getByRole('button', { name: 'False trigger' }).click();
  await expect(status).toContainText('Operator: False trigger');
  await expect(status).toContainText('Detector: Accepted');
  await page.reload();
  await openClip();
  await expect(status).toContainText('Operator: False trigger');
  await expect(status).toContainText('Detector: Accepted');
  await page.getByLabel('Saved recording').selectOption(queuedId);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await expect(status).toContainText('Detector: Not analyzed');
  await expect(status).toContainText('Operator: Not reviewed');
  await expect(status.getByRole('button', { name: 'Export candidate ZIP' })).toBeVisible();
  if (process.env.OPENFLIGHT_CANDIDATE_REVIEW_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await status.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_CANDIDATE_REVIEW_SCREENSHOT, type: 'jpeg', quality: 72 });
  }
});
