import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';
import { clubBagKey, defaultPlayer } from '../../src/utils/realShotNamedClubStore';

test('compares two saved frames without promoting a rim candidate to physical evidence', async ({ page }) => {
  const id = 'd'.repeat(32);
  const mode = { width: 180, height: 120, pixel_format: 'GRAY8' };
  const hashes = ['a'.repeat(64), 'b'.repeat(64)];
  const boxes = [
    [62, 16, 151, 97],
    [65, 16, 154, 97],
  ];
  const png = [
    'iVBORw0KGgoAAAANSUhEUgAAALQAAAB4CAAAAAB+jIchAAAA7klEQVR42u3cwQmDQBAFUJWUkcJSypQwpaTMnAIhJniQ2eyENxdRBJ+fWcVdcL0u/WpboKGhoaGhoaGhoaeoy0+uej8846Y9oKGhoaGhoaGhoaGhoaFPV/aaQsjXTbRA5/tuTI/OT4di7p7Okvbeugy+Yegicym6ylyJLjMXouvMXuOjgpb0qKAlDQ39x+jsiA7tAQ0NPeHjQ9Kjopb0qKgLk46W7REtezpaDsToiP6iPnsv1ZPqsf8emH8lYMfusebydGZ06emaQek1Dg0NDQ0NDQ0NDQ0NXVKrn5JAQ0NDQ0NDQ0NDQ0NDQ0Mf1wP+vRY1P6x0owAAAABJRU5ErkJggg==',
    'iVBORw0KGgoAAAANSUhEUgAAALQAAAB4CAAAAAB+jIchAAAA50lEQVR42u3bwQ3DIAwFUMIcGdQjMHZvvbRJI0qDUZ/PCD19GYiC2PayXtUCDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDf37akNm2fYZ3FgC/ZJwpEe/bYrI3dNtdHvXeYuvJUa38VtJnWfuV9eJ5m51nWnuVTvGO4Jskr7r86hJGhoaum9jaLnQMXCU9oCG/it0DBoj6QExhp6+J+rIiP6gipRJn7uiJEWfyKKkRR/aoiRGH+i++D/tJuAye407lyc9RsyyeXAGDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDX29Hsm9GlGupX+HAAAAAElFTkSuQmCC',
  ];
  const camera = 'synthetic optical replay';
  const club = {
    id: 'synthetic-iron',
    playerId: defaultPlayer.id,
    club: 'Synthetic optical iron',
    camera_identity: camera,
    mode,
    calibration_json: JSON.stringify({
      schema: 'openflight-real-shot-calibration-candidate-v1',
      camera_identity: camera,
      mode,
      recording_id: 'independent-optics',
      candidate_sha256: 'f'.repeat(64),
    }),
    reference_px: [
      [20, 20],
      [70, 20],
      [30, 60],
      [65, 75],
    ],
  };
  await page.addInitScript(
    ({ key, player, entry }) => {
      localStorage.setItem(key, JSON.stringify({ players: [player], profiles: [entry] }));
    },
    { key: clubBagKey, player: defaultPlayer, entry: club }
  );
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  const allHashes = [...hashes, 'c'.repeat(64)];
  await page.route('**/api/face-impact/camera-setup/continuous-analyze', (route) =>
    route.fulfill({
      json: {
        recording_id: id,
        indexed: 3,
        unique_payloads: 3,
        repeated_payloads: 0,
        expected_markers: 4,
        marker_tracking: { reference: null },
        departure_candidate_index: 1,
        frames: allHashes.map((payload_sha256, index) => ({
          index,
          payload_sha256,
          delivery_sequence_delta: 1,
          duplicate_of_index: null,
          state: 'ball_stable',
          marker_candidates: [],
          ball: null,
        })),
        real_shot_tracking: {
          evidence_class: 'unverified_image_sequence',
          physically_validated: false,
          sensor_exposure_known: false,
          frames: allHashes.map((_sha, index) => ({ index, duplicate: false })),
          shots: [
            [0, 1],
            [0, 2],
          ].map((departure_bracket_indexes, index) => ({
            shot_number: index + 1,
            departure_bracket_indexes,
            departure_confirmed_index: 2,
            contact_frame_estimate: null,
            coordinate_status: 'unavailable',
            face_u: null,
            face_v: null,
            x_mm: null,
            y_mm: null,
            physically_validated: false,
          })),
        },
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id,
        mode,
        state: 'complete',
        identity: { opened: camera },
        frames: allHashes.map((sha256, index) => ({ index, sha256, driver_sample: null })),
      },
    })
  );
  const previewRequests: unknown[] = [];
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) => {
    previewRequests.push(route.request().postDataJSON());
    return route.fulfill({
      contentType: 'image/png',
      body: Buffer.from(png[route.request().postDataJSON().index === 0 ? 0 : 1], 'base64'),
    });
  });
  let usePartial = false;
  const partial = {
    center_radius_px: [105, 57, 19],
    occlusion_xyxy: [117, 16, 151, 97],
    confirmed_visible_occluder: true,
  };
  await page.route('**/api/face-impact/camera-setup/continuous-rim-review', (route) => {
    expect(route.request().postDataJSON()).toEqual({
      id,
      mode,
      indexes: [0, 1],
      frame_sha256: hashes,
      independent_roi_xyxy: boxes,
      thresholds: [70, 100, 132],
      radius_range_px: [16, 22],
      clip_level: 230,
      ...(usePartial ? { partial_endpoints: [partial, null] } : {}),
    });
    return route.fulfill({
      json: {
        recording_id: id,
        status: 'pair_withheld',
        physically_validated: false,
        endpoints: hashes.map((sha256, index) => ({
          sha256,
          index,
          roi_xyxy: boxes[index],
          original_png_base64: png[index],
          status:
            index === 0
              ? usePartial
                ? 'partial_candidate_requires_optical_review'
                : 'candidate_requires_optical_review'
              : 'withheld',
          ...(index === 0 && usePartial
            ? {
                occlusion_xyxy: partial.occlusion_xyxy,
                partial_subpixel_comparison: {
                  status: 'interpolated_visible_edges_only',
                  edges: [{ interpolated_xy_px: [105, 37.75] }, { interpolated_xy_px: [86.8, 57] }],
                },
              }
            : {}),
          reason: index === 0 ? null : 'contour touches or crosses image border margin',
          samples_xy_px:
            index === 0
              ? [
                  [105, 38],
                  [87, 57],
                ]
              : [],
        })),
      },
    });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  await page.getByText('Continuous Recording and Frame Replay', { exact: true }).click();
  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await page.getByLabel('Saved recording').selectOption(id);
  await page.getByRole('button', { name: 'Open recording', exact: true }).click();
  await page.getByRole('button', { name: 'Analyze Recording', exact: true }).click();
  await expect(page.getByText('3 indexed · 3 unique · 0 repeated payloads')).toBeVisible();
  await page.getByText('Inspect optical rim candidates', { exact: true }).click();
  const review = page.getByLabel('Diagnostic optical rim review');
  await review.getByLabel('First saved frame').fill('0');
  await review.getByRole('button', { name: 'Load original pair' }).click();
  const original = review.getByRole('img', { name: /Original frame 0/ });
  await original.scrollIntoViewIfNeeded();
  const frame = (await original.boundingBox())!;
  const [x0, y0, x1, y1] = boxes[0];
  await page.mouse.move(frame.x + (frame.width * x1) / 180, frame.y + (frame.height * y1) / 120);
  await page.mouse.down();
  await page.mouse.move(frame.x + (frame.width * x0) / 180, frame.y + (frame.height * y0) / 120);
  await page.mouse.up();
  await expect(review.getByLabel('First frame box X0, Y0, X1, Y1')).toHaveValue(boxes[0].join(', '));
  expect(previewRequests.slice(-2)).toEqual([
    { id, index: 0, view: 'raw' },
    { id, index: 1, view: 'raw' },
  ]);
  await review.getByLabel('Next frame box X0, Y0, X1, Y1').fill(boxes[1].join(', '));
  await review.getByLabel('Three ascending luma levels').fill('70, 100, 132');
  await review.getByLabel('Independent minimum and maximum radius (px)').fill('16, 22');
  await review.getByLabel('Clipping code for the saved raster').fill('230');
  await review.getByRole('button', { name: 'Inspect saved pair' }).click();
  await expect(review.getByRole('status')).toContainText('Pair withheld');
  await expect(review.getByRole('img', { name: /Original frame/ })).toHaveCount(2);
  await expect(review.getByText(/2 candidate raster samples/)).toBeVisible();
  await expect(review.getByText(/contour touches or crosses image border margin/)).toBeVisible();
  usePartial = true;
  await review.getByText('Review visible edges around a known obstruction', { exact: true }).click();
  await review.getByLabel('I can identify the visible obstruction in the first frame').check();
  await review.getByLabel('First frame independent center X, Y, radius (px)').fill('105, 57, 19');
  await review.getByLabel('First frame occlusion box X0, Y0, X1, Y1').fill('117, 16, 151, 97');
  await review.getByRole('button', { name: 'Inspect saved pair' }).click();
  await expect(review.getByText(/2 visible partial rim samples/)).toBeVisible();
  await expect(original.locator('rect[stroke-dasharray]')).toHaveCount(1);
  const interpolated = original.getByLabel('Interpolated comparison, not observed pixels');
  await expect(interpolated.locator('circle')).toHaveCount(2);
  await expect(interpolated.locator('circle').first()).toHaveAttribute('cy', '37.75');
  await expect(review.getByText(/Cyan rings: interpolated visible edges only/)).toBeVisible();
  if (process.env.OPENFLIGHT_PARTIAL_SUBPIXEL_SCREENSHOT) {
    await original.scrollIntoViewIfNeeded();
    await original.screenshot({ path: process.env.OPENFLIGHT_PARTIAL_SUBPIXEL_SCREENSHOT, type: 'jpeg' });
  }
  await review.getByRole('button', { name: 'Show diagnostic hints in contact review' }).click();
  const profiles = page.getByLabel('Club marker profiles');
  await profiles.getByText('Club marker profiles · four or five dots', { exact: true }).click();
  await profiles.getByLabel('Profile for this recording').selectOption({ label: 'Synthetic optical iron · 4 dots' });
  const contact = page.getByLabel('Guided contact review');
  await contact.getByText('Build a contact review from original frames', { exact: true }).click();
  const loadContact = contact.getByRole('button', { name: 'Load original contact frames' });
  const suggestions = contact.getByLabel('Replay departure suggestions');
  await expect(suggestions.getByRole('button')).toHaveCount(1);
  if (process.env.OPENFLIGHT_CONTACT_PAIR_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await contact.locator(':scope > summary').evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_CONTACT_PAIR_SCREENSHOT, type: 'jpeg' });
  }
  await suggestions.getByRole('button', { name: 'Inspect shot 1 · frames 0–1' }).click();
  await expect(contact.getByLabel('Last stationary ball frame')).toHaveValue('0');
  await expect(contact.getByLabel('I verified the transition', { exact: false })).not.toBeChecked();
  const hints = contact.getByLabel('Diagnostic rim hints, not annotations');
  await expect(hints.locator('circle')).toHaveCount(2);
  await expect(hints.locator('circle').first()).toHaveAttribute('cy', '38');
  await expect(contact.getByText('0 markers · 0 rim points', { exact: false })).toHaveCount(2);
  await expect(contact.getByRole('button', { name: 'Review annotated contact without saving' })).toBeDisabled();
  const toggle = contact.getByLabel('Show diagnostic rim hints in green', { exact: false });
  await toggle.uncheck();
  await expect(hints).toHaveCount(0);
  await toggle.check();
  await expect(hints.locator('circle')).toHaveCount(2);
  if (process.env.OPENFLIGHT_FACE_RIM_HINT_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await contact
      .getByRole('img', { name: 'Annotate original frame 0' })
      .evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: process.env.OPENFLIGHT_FACE_RIM_HINT_SCREENSHOT, type: 'jpeg' });
  }
  await contact.getByLabel('Last stationary ball frame').fill('1');
  await loadContact.click();
  await expect(contact.getByRole('img', { name: 'Annotate original frame 2' })).toBeVisible();
  await expect(hints).toHaveCount(0);
  await original.scrollIntoViewIfNeeded();
  await page.screenshot({ path: test.info().outputPath('partial-rim-browser.jpg'), type: 'jpeg', quality: 72 });
  await expect(
    review.getByRole('button', { name: /save|archive/i, exact: false }).filter({
      hasNotText: 'Inspect saved pair',
    })
  ).toHaveCount(0);
  await review.getByLabel('First saved frame').fill('1');
  await expect(review.getByRole('img', { name: /Original frame/ })).toHaveCount(0);
  await expect(review.getByLabel('First frame box X0, Y0, X1, Y1')).toHaveValue('');
  await expect(review.getByLabel('Next frame box X0, Y0, X1, Y1')).toHaveValue('');
  await expect(review.getByLabel('I can identify the visible obstruction in the first frame')).not.toBeChecked();
  await expect(review.getByLabel('First frame independent center X, Y, radius (px)')).toHaveCount(0);
});
