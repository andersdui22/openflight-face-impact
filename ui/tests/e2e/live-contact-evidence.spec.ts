import { expect, test } from '@playwright/test';

test('reviews saved departure frame evidence without treating estimates as observations or reporting impact', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const archived = {
    session_id: 'synthetic-evidence-session',
    shot_id: 'older-without-evidence',
    savedAt: '2026-12-05T12:00:00+00:00',
    measurement_status: 'withheld',
    algorithm_version: 'fixture-only',
    source: 'synthetic_camera_setup_fixture',
    player_id: 'default',
    club_id: 'synthetic-iron',
  };
  const reviewed = {
    ...archived,
    shot_id: 'review-departure-evidence',
    failure_reason: 'Fixture withheld Face Impact.',
    measurement_blockers: ['no_observed_optical_ball_rim', 'non_adjacent_departure_frames'],
    departure_bracket_indexes: [40, 42],
    contact_evidence: {
      schema: 'openflight-live-contact-evidence-v1',
      endpoints: [
        {
          frame_index: 40,
          frame_state: 'distinct_original',
          ball_localization: 'dim_ir',
          marker_evidence: { strong_observed: 3, weak_observed: 1, estimated: 1 },
        },
        {
          frame_index: 42,
          frame_state: 'distinct_original',
          ball_localization: 'ambiguous',
          marker_evidence: null,
        },
      ],
      intervening_frames: {
        count: 1,
        truncated: false,
        rows: [
          {
            frame_index: 41,
            frame_state: 'distinct_original',
            ball_localization: 'dim_ir',
            marker_evidence: null,
            optical_review: {
              status: 'withheld',
              track_radius_px: 38,
              address_track_radius_px: 22,
              reason: 'Insufficient independent ball-to-background contrast',
            },
          },
        ],
      },
      metric_profile_ready: true,
      stationary_address_optical_review: { status: 'withheld', reason: 'Departure endpoints must be adjacent' },
    },
  };
  await page.route('**/api/face-impact/camera-setup/continuous-outcome-history', (route) =>
    route.fulfill({
      json: {
        shots: [reviewed, archived],
        has_older: false,
        options: {
          player_id: ['default'],
          club_id: ['synthetic-iron'],
          session_id: [reviewed.session_id],
        },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-status', (route) =>
    route.fulfill({ json: { recording: null } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', (route) =>
    route.fulfill({ json: { live: null } })
  );

  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  const history = page.getByLabel('Automatic shot history', { exact: true });
  const selection = history.getByLabel('Saved automatic registration');
  await selection.selectOption(JSON.stringify([reviewed.session_id, reviewed.shot_id]));
  await expect(history.getByText('Status: withheld. Fixture withheld Face Impact.')).toBeVisible();
  await expect(history.getByText('Departure bracket: 40–42 (frame indices, not sensor time).')).toBeVisible();

  const reason = history.getByLabel('Why Face Impact was withheld', { exact: true });
  await reason.getByText('Why no measured impact point?').click();
  await expect(reason).toContainText('The original images did not verify a usable ball outline.');
  await expect(reason).toContainText('do not bracket contact on adjacent frames');
  await expect(reason).toContainText('does not establish a physical impact measurement');
  if (process.env.OPENFLIGHT_WITHHELD_REASON_SCREENSHOT)
    await reason.screenshot({ path: process.env.OPENFLIGHT_WITHHELD_REASON_SCREENSHOT, type: 'jpeg' });
  const evidence = history.getByLabel('Saved contact evidence', { exact: true });
  const summary = evidence.getByText('Review departure endpoint evidence', { exact: true });
  await expect(summary).toBeVisible();
  await expect(evidence).toHaveJSProperty('open', false);
  await summary.click();
  await expect(evidence).toHaveJSProperty('open', true);
  const frame40 = evidence.locator('dl > div').filter({ hasText: 'Frame 40' });
  const frame42 = evidence.locator('dl > div').filter({ hasText: 'Frame 42' });
  await expect(frame40.getByText('Frame 40', { exact: true })).toBeVisible();
  await expect(frame42.getByText('Frame 42', { exact: true })).toBeVisible();
  await expect(frame40).toContainText('Distinct retained frame · Low-light track hint (dim IR)');
  await expect(frame40).toContainText('3 strong observed · 1 weak observed · 1 estimated');
  await expect(frame42).toContainText('Distinct retained frame · Ambiguous ball localization');
  await expect(frame42).toContainText('No marker evidence available');
  await expect(evidence.getByLabel('Frames between departure endpoints')).toContainText(
    'Frame 41Distinct retained frame · Low-light track hint (dim IR)'
  );
  await expect(evidence).toContainText(
    'Original ball rim not corroborated: Insufficient independent ball-to-background contrast.'
  );
  await expect(evidence).toContainText('Detector patch radius: 38 px (stationary detector radius: 22 px)');
  await expect(evidence).toContainText('Stationary ball rim not corroborated: Departure endpoints must be adjacent.');
  await expect(evidence).toContainText('Unavailable frame evidence does not prove a missing exposure.');
  await expect(evidence).toContainText('A calibration profile was loaded for this attempt.');
  await expect(evidence).toContainText('not a verified ball contour, exposure time or physical contact measurement');
  await expect(history.getByText('Status: withheld. Fixture withheld Face Impact.')).toBeVisible();
  await expect(history).not.toContainText(/\d(?:\.\d+)?\s*mm\b/i);
  if (process.env.OPENFLIGHT_CONTACT_EVIDENCE_SCREENSHOT) {
    await history.screenshot({ path: process.env.OPENFLIGHT_CONTACT_EVIDENCE_SCREENSHOT, type: 'jpeg' });
  }

  await selection.selectOption(JSON.stringify([archived.session_id, archived.shot_id]));
  await expect(evidence).toHaveCount(0);
  await expect(reason).toHaveCount(0);
  await expect(history.getByText('Status: withheld.', { exact: true })).toBeVisible();
  await page.reload();
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'History & replay' })
    .click();
  await selection.selectOption(JSON.stringify([reviewed.session_id, reviewed.shot_id]));
  await reason.getByText('Why no measured impact point?').click();
  await expect(reason).toContainText('The original images did not verify a usable ball outline.');
});
