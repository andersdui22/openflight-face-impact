import { createHash } from 'node:crypto';
import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';

const triangle = Buffer.from('v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n');

async function openStudio(page: Page) {
  await page.goto('/');
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  await expect(page.getByLabel('Open local club mesh', { exact: false })).toBeHidden();
  await page.getByText('3D Club Studio (optional)', { exact: true }).click();
  return page.getByLabel('Club Studio', { exact: true });
}

async function pickOnTriangle(page: Page, svg: Locator, weights: [number, number, number], touch: boolean) {
  await svg.scrollIntoViewIfNeeded();
  const [x, y] = await svg.evaluate((element, barycentric) => {
    const points = element.querySelector('polygon')!.points;
    const [u, v] = barycentric.reduce(
      ([a, b], weight, i) => [a + points.getItem(i).x * weight, b + points.getItem(i).y * weight],
      [0, 0]
    );
    const hit = new DOMPoint(u, v).matrixTransform(element.getScreenCTM()!);
    return [hit.x, hit.y];
  }, weights);
  if (touch) await page.touchscreen.tap(x, y);
  else await page.mouse.click(x, y);
}

test('switches PLY source colors without changing the model or visual picks', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const ply = Buffer.from(
    'ply\nformat ascii 1.0\nelement vertex 6\nproperty float x\nproperty float y\nproperty float z\n' +
      'property uchar red\nproperty uchar green\nproperty uchar blue\nelement face 2\n' +
      'property list uchar int vertex_indices\nend_header\n' +
      '0 0 0 214 126 36\n3 0 0 214 126 36\n0 2 0 214 126 36\n' +
      '0 2 0 28 130 170\n3 0 0 28 130 170\n3 2 0 28 130 170\n3 0 1 2\n3 3 4 5\n'
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'My clubs' })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: '3D Club Studio' })
    .click();
  await page.getByText('3D Club Studio (optional)', { exact: true }).click();
  const studio = page.getByLabel('Club Studio', { exact: true });
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'synthetic-color-swatches.ply',
    mimeType: 'application/octet-stream',
    buffer: ply,
  });
  const svg = studio.locator('svg');
  const face = svg.locator('polygon').first();
  const colors = studio.getByLabel('Show source vertex colors');
  await expect(colors).toBeChecked();
  await expect(face).toHaveAttribute('fill', 'rgb(214, 126, 36)');
  await expect(svg.locator('polygon').nth(1)).toHaveAttribute('fill', 'rgb(28, 130, 170)');
  const points = await face.getAttribute('points');
  await pickOnTriangle(page, svg, [0.35, 0.3, 0.35], false);
  const review = studio.getByRole('region', { name: 'Visual point review' });
  await expect(review.getByRole('button', { name: 'Clear Dot 1' })).toBeVisible();
  const original = await review.innerText();
  await colors.uncheck();
  await expect(face).toHaveAttribute('fill', '#22547e');
  await expect(face).toHaveAttribute('points', points!);
  await expect(review).toHaveText(original, { useInnerText: true });
  await colors.check();
  await expect(face).toHaveAttribute('fill', 'rgb(214, 126, 36)');
  await expect(studio.locator('code')).toHaveText(createHash('sha256').update(ply).digest('hex'));
  if (process.env.OPENFLIGHT_PLY_COLORS_SCREENSHOT) {
    await colors.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_PLY_COLORS_SCREENSHOT, type: 'jpeg' });
  }
});

for (const viewport of [
  { width: 800, height: 400, touch: true },
  { width: 1024, height: 600, touch: false },
]) {
  test.describe(`${viewport.width}×${viewport.height} Club Studio`, () => {
    test.use({ hasTouch: viewport.touch, viewport });

    test('labels and reviews mesh points without preserving them across mesh imports', async ({ page }, info) => {
      const studio = await openStudio(page);
      const input = studio.getByLabel('Open local club mesh', { exact: false });
      const source = { name: 'triangle.obj', mimeType: 'model/obj', buffer: triangle };
      await input.setInputFiles(source);
      await expect(studio.getByText('Visual preview only.', { exact: false })).toBeVisible();
      await expect(studio.getByText('Source units unknown', { exact: false })).toBeVisible();
      await expect(studio.locator('code')).toHaveText(createHash('sha256').update(triangle).digest('hex'));

      const svg = studio.locator('svg');
      const polygon = svg.locator('polygon');
      const outline = await polygon.getAttribute('points');
      await studio.getByRole('button', { name: 'Rotate right' }).click();
      await expect(polygon).not.toHaveAttribute('points', outline!);
      await studio.getByRole('button', { name: 'Zoom in' }).click();
      await studio.getByRole('button', { name: 'Reset view' }).click();
      await expect(polygon).toHaveAttribute('points', outline!);

      const layout = studio.getByLabel('Marker layout');
      const label = studio.getByLabel('Point to place');
      const review = studio.getByRole('region', { name: 'Visual point review' });
      await expect(layout).toHaveValue('4');
      await expect(label.getByRole('option', { name: 'Dot 5' })).toHaveCount(0);
      await expect(review).toContainText('0 of 9 points');
      await layout.selectOption('5');
      const names = ['Dot 1', 'Dot 2', 'Dot 3', 'Dot 4', 'Dot 5', 'Face centre', 'Toe edge'];
      for (const [index, name] of names.entries()) {
        await label.selectOption(name);
        const w = 0.25 + index * 0.035;
        await pickOnTriangle(page, svg, [0.7 - w, w, 0.3], viewport.touch);
        await expect(review.getByRole('button', { name: `Clear ${name}` })).toBeVisible();
      }
      await expect(svg.locator('circle')).toHaveCount(7);
      await expect(review).toContainText('7 of 10 points');
      await review.getByRole('button', { name: 'Select Face centre' }).click();
      await expect(label).toHaveValue('Face centre');
      await expect(svg.getByText('Face centre', { exact: true })).toBeVisible();
      const originalText = await review.innerText();
      await studio.getByRole('button', { name: 'Tilt up' }).click();
      await expect(review).toHaveText(originalText, { useInnerText: true });
      await svg.screenshot({ path: info.outputPath('synthetic-club-annotations.png') });

      await label.selectOption('Dot 5');
      await layout.selectOption('4');
      await expect(label).toHaveValue('Dot 1');
      await expect(svg.locator('circle[aria-label="Dot 5 annotation"]')).toHaveCount(0);
      await expect(review).toContainText('6 of 9 points');
      await review.getByRole('button', { name: 'Clear Face centre' }).click();
      await expect(review).toContainText('5 of 9 points');
      await review.getByRole('button', { name: 'Clear all mesh points' }).click();
      await expect(svg.locator('circle')).toHaveCount(0);

      await label.selectOption('Heel edge');
      await pickOnTriangle(page, svg, [0.35, 0.35, 0.3], viewport.touch);
      await expect(review.getByRole('button', { name: 'Clear Heel edge' })).toBeVisible();
      await input.setInputFiles({ name: 'bad.obj', mimeType: 'model/obj', buffer: Buffer.from('bad data') });
      await expect(studio.getByText('Unsupported or invalid static triangle mesh')).toBeVisible();
      await expect(polygon).toHaveCount(0);
      await input.setInputFiles(source);
      await expect(review).toContainText('0 of 9 points');
      await expect(svg.locator('circle')).toHaveCount(0);
    });
  });
}

test('does not allow labelled picking on a sampled mesh preview', async ({ page }) => {
  const studio = await openStudio(page);
  const manyFaces = Buffer.from('v 0 0 0\nv 2 0 0\nv 0 3 0\n' + 'f 1 2 3\n'.repeat(4001));
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'sampled.obj',
    mimeType: 'model/obj',
    buffer: manyFaces,
  });
  await expect(studio.getByText('Reduced preview. Point picking is off for this mesh.')).toBeVisible();
  await expect(studio.getByLabel('Point to place')).toHaveCount(0);
  await pickOnTriangle(page, studio.locator('svg'), [0.35, 0.35, 0.3], false);
  await expect(studio.locator('circle')).toHaveCount(0);
});

test('reviews only confirmed, independently entered synthetic span readings', async ({ page }, info) => {
  const studio = await openStudio(page);
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'triangle.obj',
    mimeType: 'model/obj',
    buffer: triangle,
  });
  await studio.getByText('Review model scale (optional)').click();
  await expect(studio.getByText('Place at least four annotations to enable scale review.')).toBeVisible();
  const weights: [number, number, number][] = [
    [0.5, 0.2, 0.3],
    [0.3, 0.4, 0.3],
    [0.6, 0.2, 0.2],
    [0.4, 0.2, 0.4],
  ];
  for (const [index, point] of weights.entries()) {
    await studio.getByLabel('Point to place').selectOption(`Dot ${index + 1}`);
    await pickOnTriangle(page, studio.locator('svg'), point, false);
    await expect(studio.getByRole('button', { name: `Clear Dot ${index + 1}` })).toBeVisible();
  }
  const review = studio.getByLabel('Model scale review', { exact: true });
  await review.getByLabel('Reference start').selectOption('Dot 1');
  await review.getByLabel('Reference end').selectOption('Dot 2');
  await review.getByLabel('Check start').selectOption('Dot 3');
  await review.getByLabel('Check end').selectOption('Dot 4');
  await review.getByLabel('Reference measured length (mm)').fill('20');
  const checkLength = review.getByLabel('Check measured length (mm)');
  await checkLength.fill('30');
  const tolerance = review.getByLabel('Check discrepancy limit (mm)');
  const confirmation = review.getByRole('checkbox');
  const submit = review.getByRole('button', { name: 'Check entered scale' });
  await expect(tolerance).toHaveValue('');
  await expect(confirmation).toBeDisabled();
  await tolerance.fill('0.75');
  await expect(submit).toBeDisabled();
  await confirmation.check();
  await submit.click();
  await expect(review.getByRole('status')).toContainText('Candidate only:');
  await review.getByRole('status').screenshot({ path: info.outputPath('synthetic-scale-check.png') });
  await checkLength.fill('35');
  await expect(confirmation).not.toBeChecked();
  await expect(review.getByRole('status')).not.toContainText('Candidate only:');
  await confirmation.check();
  await submit.click();
  await expect(review.getByRole('status')).toHaveText('Independent measured span disagrees with model scale');
  await studio.getByRole('button', { name: 'Clear Dot 1' }).click();
  await expect(review.getByRole('status')).toHaveCount(0);
});

async function reviewSyntheticStudioFace(page: Page, info: TestInfo, rightHanded: boolean) {
  const studio = await openStudio(page);
  const mesh = Buffer.from('v -40 -40 0\nv 60 -40 0\nv -40 60 0\nf 1 2 3\n');
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'planar-face.obj',
    mimeType: 'model/obj',
    buffer: mesh,
  });
  const svg = studio.locator('svg');
  const pick = (x: number, y: number) => {
    const u = (x + 40) / 100;
    const v = (y + 40) / 100;
    return pickOnTriangle(page, svg, [1 - u - v, u, v], false);
  };
  await studio.getByLabel('Show face candidate picking').check();
  await studio.getByRole('button', { name: 'Confirm strike side faces me' }).click();
  const axes: [string, number, number][] = [
    ['Face centre', 0, 0],
    ['Toe edge', rightHanded ? -8 : 8, 0],
    ['Top edge', 0, 8],
    ['Dot 1', -12, -8],
    ['Dot 2', -2, -8],
    ['Dot 3', -16, -7],
    ['Dot 4', -16, 3],
  ];
  for (const [label, x, y] of axes) {
    await studio.getByLabel('Point to place').selectOption(label);
    await pick(x, y);
    await expect(studio.getByRole('button', { name: `Clear ${label}` })).toBeVisible();
  }
  const mode = studio.getByLabel('Mesh pick mode');
  await mode.selectOption('fit');
  for (const x of [-19, -11, -3, 5]) {
    for (const y of [-14, -4]) await pick(x, y);
  }
  await expect(studio.getByText('Fit points: 8', { exact: true })).toBeVisible();
  await mode.selectOption('heldOut');
  for (const x of [-15, -5]) {
    for (const y of [4, 12]) await pick(x, y);
  }
  await expect(studio.getByText('Held-out points: 4', { exact: true })).toBeVisible();

  await studio.getByText('Review model scale (optional)').click();
  const scale = studio.getByLabel('Model scale review', { exact: true });
  await scale.getByLabel('Reference start').selectOption('Dot 1');
  await scale.getByLabel('Reference end').selectOption('Dot 2');
  await scale.getByLabel('Check start').selectOption('Dot 3');
  await scale.getByLabel('Check end').selectOption('Dot 4');
  await scale.getByLabel('Reference measured length (mm)').fill('20');
  await scale.getByLabel('Check measured length (mm)').fill('20');
  await scale.getByLabel('Check discrepancy limit (mm)').fill('0.75');
  await scale.getByLabel('I entered two independent readings', { exact: false }).check();
  await scale.getByRole('button', { name: 'Check entered scale' }).click();
  await expect(scale.getByText('Candidate only:', { exact: false })).toBeVisible();
  await scale.getByText('Review face axes and surface (optional)').click();

  const face = studio.getByLabel('Face candidate review', { exact: true });
  const submit = face.getByRole('button', { name: 'Check face candidate' });
  await face.getByLabel('Face surface').selectOption('planar');
  if (rightHanded) await face.getByLabel('Physical club handedness').selectOption('right');
  await expect(submit).toBeDisabled();
  await face.getByRole('checkbox').check();
  await submit.click();
  await expect(face.getByText('Model-only candidate: planar.', { exact: false })).toBeVisible();
  await expect(face.getByText('8 fit points, 4 separate held-out points from this same mesh.')).toBeVisible();
  await expect(face.getByText('Candidate bulge radius', { exact: false })).toHaveCount(0);
  await face.getByRole('status').screenshot({ path: info.outputPath('synthetic-planar-face-candidate.png') });

  const outline = face.getByRole('region', { name: 'Face outline review' });
  const checkOutline = outline.getByRole('button', { name: 'Check candidate outline' });
  await expect(checkOutline).toBeDisabled();
  await mode.selectOption('outline');
  await pick(-26, -20);
  await pick(6.5, 12.8);
  await pick(6.5, -20);
  await pick(-26, 12.8);
  await checkOutline.click();
  await expect(outline.getByText('Pick a convex, non-crossing perimeter', { exact: false })).toBeVisible();
  await studio.getByRole('button', { name: 'Clear outline points' }).click();

  await pick(-26, -20);
  await pick(6.5, -20);
  await pick(6.5, 12.8);
  await pick(-26, 12.8);
  await expect(studio.getByText('Outline points: 4', { exact: true })).toBeVisible();
  await expect(svg.getByLabel('Manually picked outline preview')).toBeVisible();
  await svg.screenshot({ path: info.outputPath('synthetic-face-outline-preview.png') });
  await checkOutline.click();
  await expect(outline.getByText('Model-only outline candidate (planar)', { exact: false })).toBeVisible();
  await expect(outline.getByText('Not a physical measurement or registered club boundary.')).toBeVisible();
  await expect(outline.locator('code')).toHaveText(createHash('sha256').update(mesh).digest('hex'));
  await outline.locator('[aria-live]').screenshot({ path: info.outputPath('synthetic-face-outline-result.png') });
  await studio.getByRole('button', { name: 'Undo outline point' }).click();
  await expect(outline.getByText('Model-only outline candidate (planar)', { exact: false })).toHaveCount(0);
  await expect(checkOutline).toBeDisabled();

  await studio.getByRole('button', { name: 'Undo held-out point' }).click();
  await expect(face.getByText('Model-only candidate: planar.', { exact: false })).toHaveCount(0);
  await expect(submit).toBeDisabled();
}

for (const rightHanded of [false, true]) {
  const shape = rightHanded ? 'right-handed' : 'legacy';
  test(`reviews a synthetic ${shape} face using disjoint fit and held-out surface points`, ({ page }, info) =>
    reviewSyntheticStudioFace(page, info, rightHanded));
}

test('keeps only an explicit local visual copy per named club and reopens its exact bytes', async ({ page }, info) => {
  const profileKey = 'openflight.face-impact.player-club-profiles.v2';
  await page.addInitScript((key) => {
    if (localStorage.getItem(key)) return;
    const profile = {
      id: 'driver',
      playerId: 'player-a',
      club: 'Driver',
      camera_identity: 'test camera',
      mode: { width: 640, height: 480, fps: 210, pixel_format: 'NV12' },
      reference_px: [
        [1, 1],
        [40, 2],
        [3, 35],
        [42, 37],
      ],
      calibration_json: 'test optics remains unchanged',
    };
    localStorage.setItem(
      key,
      JSON.stringify({
        players: [
          { id: 'player-a', name: 'Test golfer A' },
          { id: 'player-b', name: 'Test golfer B' },
        ],
        profiles: [profile, { ...profile, playerId: 'player-b', id: 'other-driver' }],
      })
    );
  }, profileKey);
  let studio = await openStudio(page);
  let library = studio.getByLabel('Saved local visual models');
  await library.getByText('Saved visual files for named clubs', { exact: true }).click();
  let club = library.getByLabel('Named club for visual file');
  await club.selectOption('driver');
  await expect(library).toContainText('No local visual file is saved');
  const before = await page.evaluate((key) => localStorage.getItem(key), profileKey);
  await studio.getByLabel('Open local club mesh', { exact: false }).setInputFiles({
    name: 'synthetic-visual-driver.obj',
    mimeType: 'model/obj',
    buffer: triangle,
  });
  const sha256 = createHash('sha256').update(triangle).digest('hex');
  await expect(studio.locator('code')).toHaveText(sha256);
  await library.getByRole('button', { name: 'Save opened visual file to club' }).click();
  await expect(library.getByRole('status')).toContainText('Visual copy saved to this club.');
  await club.selectOption('other-driver');
  await expect(library).toContainText('No local visual file is saved');
  await expect(library.getByRole('button', { name: 'Open saved visual file' })).toBeDisabled();

  studio = await openStudio(page);
  library = studio.getByLabel('Saved local visual models');
  await library.getByText('Saved visual files for named clubs', { exact: true }).click();
  club = library.getByLabel('Named club for visual file');
  await expect(studio.locator('code')).toHaveCount(0);
  await club.selectOption('driver');
  await expect(library).toContainText('Saved visual file: synthetic-visual-driver.obj');
  await library.getByRole('button', { name: 'Open saved visual file' }).click();
  await expect(studio.locator('code')).toHaveText(sha256);
  await expect(studio.getByLabel('Visual point review')).toContainText('0 of 9 points');
  await library.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath('studio-visual-library.jpg'), type: 'jpeg', quality: 72 });

  // Simulate inconsistent local storage, not a change to the original fixture file.
  await page.evaluate(async () => {
    await new Promise<void>((resolve, reject) => {
      const open = indexedDB.open('openflight.local-visual-club-mesh', 1);
      open.onerror = () => reject(open.error);
      open.onsuccess = () => {
        const db = open.result;
        const transaction = db.transaction('visual-meshes', 'readwrite');
        const store = transaction.objectStore('visual-meshes');
        const key = ['player-a', 'driver'];
        const row = store.get(key);
        row.onsuccess = () => store.put({ ...row.result, sourceSha256: 'a'.repeat(64) }, key);
        transaction.oncomplete = () => {
          db.close();
          resolve();
        };
        transaction.onabort = () => reject(transaction.error);
      };
    });
  });
  await club.selectOption('other-driver');
  await expect(library).toContainText('No local visual file is saved');
  await club.selectOption('driver');
  await library.getByRole('button', { name: 'Open saved visual file' }).click();
  await expect(studio.getByText('Saved bytes no longer match their source identity.', { exact: false })).toBeVisible();
  await expect(studio.locator('code')).toHaveCount(0);

  page.once('dialog', (dialog) => void dialog.accept());
  await library.getByRole('button', { name: 'Remove saved visual copy' }).click();
  await expect(library.getByRole('status')).toContainText('Local visual copy removed.');
  await expect(library.getByRole('button', { name: 'Open saved visual file' })).toBeDisabled();
  expect(await page.evaluate((key) => localStorage.getItem(key), profileKey)).toBe(before);
});
