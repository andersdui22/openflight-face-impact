import { expect, test } from '@playwright/test';

for (const count of [4, 5] as const) {
  test(`Replay shows ${count}-dot profile evidence without presenting estimates as observations`, async ({ page }) => {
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
      frames: [0, 1, 2].map((index) => ({ index, host_timestamp_ns: index * 4800000, driver_sample: null })),
    });
    const positions = [
      [200, 190],
      [288, 180],
      [410, 200],
      [220, 290],
      [380, 303],
    ].slice(0, count);
    const evidence =
      count === 4
        ? ['observed', 'observed', 'weak_observed', 'estimated']
        : ['observed', 'observed', 'observed', 'weak_observed', 'estimated'];
    const reacquiredEvidence = positions.map((_, slot) => (count === 5 && slot === 4 ? 'estimated' : 'observed'));
    const observation = {
      state: 'ball_stable',
      marker_candidates: positions,
      marker_tracking: { status: 'ambiguous', tracks: [{ id: 'legacy', observed: true, position_px: [150, 100] }] },
    };
    await page.route('**/api/face-impact/camera-setup/continuous-analyze', (route) => {
      expect(route.request().postDataJSON().marker_count).toBe(count);
      return route.fulfill({
        json: {
          indexed: 3,
          expected_markers: count,
          frames: [observation, observation, observation],
          real_shot_tracking: {
            evidence_class: 'unverified_image_sequence',
            physically_validated: false,
            sensor_exposure_known: false,
            shots: [
              ...(count === 4 ? [{
                shot_number: 2,
                coordinate_status: 'unavailable',
                contact_frame_estimate: null,
                departure_bracket_indexes: [6, 7],
                contact_pose_2d: { estimate: null, withheld_reason: 'nonconsecutive_native_deliveries' },
              }] : []),
              {
                shot_number: 1,
                coordinate_status: 'unavailable',
                contact_frame_estimate: null,
                departure_bracket_indexes: [1, 2],
                contact_pose_2d: { estimate: null },
                local_clubhead: {
                  marker_count: count,
                  angle_reference: 'club_profile',
                  anchor_index: 0,
                  frames: [
                    {
                      index: 0,
                      status: 'matched_partial',
                      positions_px: positions,
                      observed: evidence.map((state) => state !== 'estimated'),
                      marker_evidence: evidence,
                      image_plane_center_px: [295, 220],
                      angle_relative_to_anchor_deg: 22,
                    },
                    {
                      index: 1,
                      status: 'ambiguous',
                      marker_assignment_reason: 'conflicting_continuity',
                      positions_px: [],
                      observed: [],
                      image_plane_center_px: null,
                      angle_relative_to_anchor_deg: null,
                    },
                    {
                      index: 2,
                      status: count === 5 ? 'matched_partial' : 'matched_full',
                      positions_px: positions,
                      observed: reacquiredEvidence.map((state) => state === 'observed'),
                      marker_evidence: reacquiredEvidence,
                      image_plane_center_px: [303, 221],
                      angle_relative_to_anchor_deg: 87,
                      candidate_policy: 'club_profile_geometric_reacquisition',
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
        expect(route.request().postDataJSON().marker_count).toBe(count);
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
    await page.getByLabel('Expected markers').selectOption(String(count));
    await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
    const tracking = page.getByRole('region', { name: 'Image-plane shot tracking' });
    await expect(tracking).toContainText('Frame 1: nearby independent marker matches disagree');
    await expect(tracking).toContainText('Frame 2: markers found again as a separate observation');
    await expect(tracking).toContainText('The club pose was not interpolated across this departure interval');
    if (count === 4) {
      const withheld = tracking.getByRole('article').filter({ hasText: 'departure bracket 6–7' });
      await expect(withheld).toContainText('The camera delivery sequence does not establish adjacent images');
      await expect(withheld).not.toContainText('estimated contact frame');
      const path = process.env.OPENFLIGHT_DELIVERY_GAP_SCREENSHOT;
      if (path) await withheld.screenshot({ path, type: 'jpeg' });
    }
    if (count === 5 && process.env.OPENFLIGHT_REACQUISITION_SCREENSHOT)
      await tracking.screenshot({ path: process.env.OPENFLIGHT_REACQUISITION_SCREENSHOT, type: 'jpeg' });
    await page.getByLabel('Replay visualization').selectOption('tracking');
    await expect(page.locator('[data-evidence="observed"]')).toHaveCount(count - 2);
    await expect(page.locator('[data-evidence="weak_observed"]')).toHaveCount(1);
    await expect(page.locator('[data-evidence="estimated"] circle')).toHaveAttribute('stroke-dasharray', '3 2');
    await expect(page.getByText(`M1–M${count} are local profile slots`, { exact: false })).toBeVisible();
    await expect(page.getByText('legacy', { exact: true })).toHaveCount(0);
    await expect(page.locator('[data-image-plane-pose]')).toHaveCount(0);
    await page.getByLabel('Show image-plane club pose').check();
    await expect(page.locator('[data-image-plane-pose]')).toHaveCount(count === 5 ? 1 : 0);
    const screenshot =
      count === 4 ? process.env.OPENFLIGHT_FOUR_MARKER_SCREENSHOT : process.env.OPENFLIGHT_FIVE_MARKER_SCREENSHOT;
    if (screenshot)
      await page
        .getByRole('img', { name: 'Recording replay' })
        .locator('..')
        .screenshot({ path: screenshot, type: 'jpeg' });
    await page.getByRole('button', { name: 'Next frame' }).click();
    const name = count === 4 ? 'four-dot' : 'five-dot';
    await expect(
      page.getByText(`No unambiguous ${name} profile match for this frame.`, { exact: false })
    ).toBeVisible();
    await expect(page.locator('[data-profile-slot]')).toHaveCount(0);
    await expect(page.locator('[data-image-plane-pose]')).toHaveCount(0);
    await page.getByRole('button', { name: 'Next frame' }).click();
    await expect(page.locator('[data-image-plane-pose]')).toHaveCount(1);
    await expect(page.getByText(/does not establish a continuous contact pose/)).toBeVisible();
    await expect(
      page.getByText(
        count === 5 ? /Pattern re-identified from 4 observed dots/ : /Pattern re-identified from all 4 observed dots/
      )
    ).toBeVisible();
    await expect(page.locator('[data-evidence="observed"]')).toHaveCount(4);
    await expect(page.locator('[data-evidence="estimated"]')).toHaveCount(count === 5 ? 1 : 0);
    if (count === 5 && process.env.OPENFLIGHT_REPLAY_POSE_SCREENSHOT) {
      await page.getByText(/does not establish a continuous contact pose/).scrollIntoViewIfNeeded();
      await page.screenshot({ path: process.env.OPENFLIGHT_REPLAY_POSE_SCREENSHOT, type: 'jpeg', quality: 72 });
    }
    await page.getByLabel('Replay visualization').selectOption('markers');
    await expect.poll(() => previewRequested).toBe(true);
  });
}
