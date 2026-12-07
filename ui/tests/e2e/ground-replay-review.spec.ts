import { expect, test } from '@playwright/test';

const selected = 'b'.repeat(32);
const other = 'd'.repeat(32);
const schema = 'openflight-ground-replay-review-v1';

test('keeps unsaved ground crossing and low point distinct and scoped to the open Replay file', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const reply = (name: string, value: unknown) =>
    page.route(`**/api/face-impact/camera-setup/${name}`, (route) => route.fulfill({ json: value }));
  await reply('continuous-status', { recording: null });
  await reply('continuous-live-status', { live: null });
  await reply('continuous-list', { recordings: [selected, other] });
  await reply('continuous-metric-history', { shots: [] });
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id: route.request().postDataJSON().id,
        state: 'complete',
        frames: [],
        mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
        identity: { opened: 'synthetic camera' },
      },
    })
  );
  let requestCount = 0;
  let withholdCrossing = false;
  let withheldReason = 'pose_original_frame_mismatch';
  let includeSamples = true;
  await page.route('**/api/face-impact/camera-setup/continuous-ground-replay-review', (route) => {
    requestCount++;
    expect(route.request().postDataJSON()).toEqual({ id: selected, strike_window: [40, 43] });
    return route.fulfill({
      json: {
        schema,
        recording_id: selected,
        archived: false,
        physically_validated: false,
        result: {
          physically_validated: false,
          sensor_timing_verified: false,
          ...(includeSamples && {
            departure_order: {
              order: withholdCrossing ? 'inconclusive' : 'modeled_crossing_before_departure',
              physically_validated: false,
              sensor_timing_verified: false,
            },
          }),
          analysis: {
            first_contact: withholdCrossing
              ? { status: 'withheld', ball_relative_mm: null, reason: withheldReason }
              : { status: 'estimated', ball_relative_mm: -10, frame_bracket: [40, 41] },
            low_point: { status: 'sampled', ball_relative_mm: 5, sample_frame: 42 },
            ...(includeSamples
              ? {
                  clearance_samples: [
                    { frame_index: 40, clearance_mm: 5, ball_relative_min_mm: -15, ball_relative_max_mm: -12 },
                    { frame_index: 41, clearance_mm: withheldReason.startsWith('rotating') ? 4 : -5, ball_relative_min_mm: -5, ball_relative_max_mm: -5 },
                    { frame_index: 42, clearance_mm: withheldReason.startsWith('rotating') ? 1 : -10, ball_relative_min_mm: 5, ball_relative_max_mm: 5 },
                    { frame_index: 43, clearance_mm: 10, ball_relative_min_mm: 15, ball_relative_max_mm: 15 },
                  ],
                }
              : {}),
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
  const open = async (id: string) => {
    await page.getByRole('button', { name: 'Refresh recordings' }).click();
    await page.getByLabel('Saved recording').selectOption(id);
    await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  };
  await open(selected);

  const review = page.getByLabel('Ground model review', { exact: true });
  await review.getByText('Review Ground Impact and Low Point', { exact: true }).click();
  const run = review.getByRole('button', { name: 'Review ground replay without saving' });
  await expect(run).toBeDisabled();
  const upload = (id: string) =>
    review.getByLabel('Ground replay evidence', { exact: true }).setInputFiles({
      name: 'synthetic-ground-review.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify({ id, strike_window: [40, 43] })),
    });
  await upload(other);
  await run.click();
  await expect(review.getByRole('alert')).toContainText('must name the open strike recording');
  expect(requestCount).toBe(0);
  await upload(selected);
  await run.click();
  const ground = review.getByRole('region', { name: 'Ground Impact', exact: true });
  const low = review.getByRole('region', { name: 'Low Point', exact: true });
  await expect(ground).toContainText('10.0 mm before');
  await expect(ground).toContainText('between frames 40–41');
  await expect(low).toContainText('5.0 mm after');
  await expect(low).toContainText('at frame 42');
  const order = review.getByRole('region', { name: 'Ground model and ball departure' });
  await expect(order).toContainText('modeled sole crossing precedes the detected ball departure');
  await expect(order).toContainText('does not identify which physical contact occurred first');
  const plot = review.getByRole('img', { name: 'Sampled sole height around the stationary ball reference' });
  await expect(plot).toContainText('Estimated first crossing');
  await expect(plot).toContainText('Lowest sampled position');
  await expect(plot.locator('[data-frame]')).toHaveCount(4);
  await expect(plot.locator('[data-frame="40"] line')).toHaveCount(1);
  await expect(plot.locator('[data-frame="41"]')).toContainText('Frame 41: -5.0 mm clearance');
  await expect(review.getByText('No path is inferred between samples;', { exact: false })).toBeVisible();
  await expect(review.getByLabel('Conditional ground model results')).toContainText(
    'Not saved or physically validated'
  );
  if (process.env.OPENFLIGHT_GROUND_REPLAY_SCREENSHOT) {
    await review.screenshot({ path: process.env.OPENFLIGHT_GROUND_REPLAY_SCREENSHOT, type: 'jpeg' });
  }

  withholdCrossing = true;
  await run.click();
  await expect(ground).toContainText('The club observations did not match');
  await expect(ground).not.toContainText('mm');
  await expect(order).toContainText('Inconclusive');
  await expect(plot).not.toContainText('Estimated first crossing');
  await expect(low).toContainText('5.0 mm after');
  withheldReason = 'rotating_sole_path_crosses_between_clear_samples';
  await run.click();
  await expect(ground).toContainText('The sole may pass below the plane between two clear frames.');
  await expect(ground).toContainText('The first crossing could not be established.');
  await expect(plot).not.toContainText('Estimated first crossing');
  await expect(low).toContainText('Lowest sampled club position at frame 42');
  const rotationScreenshot = process.env.OPENFLIGHT_GROUND_ROTATION_SCREENSHOT;
  if (rotationScreenshot) await ground.screenshot({ path: rotationScreenshot, type: 'jpeg' });
  includeSamples = false;
  await run.click();
  await expect(plot).toHaveCount(0);
  await expect(order).toHaveCount(0);
  await expect(review.getByRole('img', { name: 'Modeled positions relative to the ball reference' })).toContainText(
    'Low point'
  );
  await open(other);
  await expect(review.getByLabel('Conditional ground model results')).toHaveCount(0);
  expect(requestCount).toBe(4);
});
