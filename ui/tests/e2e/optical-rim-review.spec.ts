import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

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
  await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
    route.fulfill({ json: { recordings: [id] } })
  );
  await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
    route.fulfill({
      json: {
        id,
        mode,
        state: 'complete',
        frames: hashes.map((sha256, index) => ({ index, sha256, driver_sample: null })),
      },
    })
  );
  const previewRequests: unknown[] = [];
  await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) => {
    previewRequests.push(route.request().postDataJSON());
    return route.fulfill({
      contentType: 'image/png',
      body: Buffer.from(png[route.request().postDataJSON().index], 'base64'),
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
          ...(index === 0 && usePartial ? { occlusion_xyxy: partial.occlusion_xyxy } : {}),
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
