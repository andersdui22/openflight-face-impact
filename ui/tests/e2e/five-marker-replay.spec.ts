import { expect, test } from '@playwright/test';

test('Replay shows five candidates and does not present estimates as observations', async ({ page }) => {
  const id = 'a'.repeat(32);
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
  await reply('continuous-list', { recordings: [id] });
  await reply('continuous-open', {
    id,
    state: 'complete',
    mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
    frames: [0, 1].map((index) => ({ index, host_timestamp_ns: index * 4800000, driver_sample: null })),
  });
  const positions = [
    [200, 190],
    [288, 180],
    [410, 200],
    [220, 290],
    [380, 303],
  ];
  const observation = {
    state: 'ball_stable',
    marker_candidates: positions,
    marker_tracking: { status: 'ambiguous', tracks: [{ id: 'legacy', observed: true, position_px: [150, 100] }] },
  };
  await page.route('**/api/face-impact/camera-setup/continuous-analyze', (route) => {
    expect(route.request().postDataJSON().marker_count).toBe(5);
    return route.fulfill({
      json: {
        indexed: 2,
        expected_markers: 5,
        frames: [observation, observation],
        real_shot_tracking: {
          evidence_class: 'unverified_image_sequence',
          physically_validated: false,
          sensor_exposure_known: false,
          shots: [
            {
              shot_number: 1,
              coordinate_status: 'unavailable',
              contact_frame_estimate: null,
              local_clubhead: {
                marker_count: 5,
                anchor_index: 0,
                frames: [
                  {
                    index: 0,
                    status: 'matched_partial',
                    positions_px: positions,
                    observed: [true, true, true, true, false],
                    marker_evidence: ['observed', 'observed', 'observed', 'weak_observed', 'estimated'],
                  },
                ],
              },
            },
          ],
        },
      },
    });
  });
  let previewRequested = false;
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) => {
    if (route.request().postDataJSON().view === 'markers') {
      expect(route.request().postDataJSON().marker_count).toBe(5);
      previewRequested = true;
    }
    return route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#222222"/><circle cx="200" cy="190" r="2" fill="#fff"/><circle cx="288" cy="180" r="2" fill="#fff"/><circle cx="410" cy="200" r="2" fill="#fff"/><circle cx="220" cy="290" r="2" fill="#a3a3a3"/></svg>',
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
  await page.getByLabel('Expected markers').selectOption('5');
  await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
  await page.getByLabel('Replay visualization').selectOption('tracking');
  await expect(page.locator('[data-evidence="observed"]')).toHaveCount(3);
  await expect(page.locator('[data-evidence="weak_observed"]')).toHaveCount(1);
  await expect(page.locator('[data-evidence="estimated"] circle')).toHaveAttribute('stroke-dasharray', '3 2');
  await expect(page.getByText('M1–M5 are local profile slots', { exact: false })).toBeVisible();
  await expect(page.getByText('legacy', { exact: true })).toHaveCount(0);
  if (process.env.OPENFLIGHT_FIVE_MARKER_SCREENSHOT)
    await page
      .getByRole('img', { name: 'Recording replay' })
      .locator('..')
      .screenshot({ path: process.env.OPENFLIGHT_FIVE_MARKER_SCREENSHOT, type: 'jpeg' });
  await page.getByRole('button', { name: 'Next frame' }).click();
  await expect(page.getByText('No unambiguous five-dot profile match for this frame.', { exact: false })).toBeVisible();
  await expect(page.locator('[data-profile-slot]')).toHaveCount(0);
  await page.getByLabel('Replay visualization').selectOption('markers');
  await expect.poll(() => previewRequested).toBe(true);
});
