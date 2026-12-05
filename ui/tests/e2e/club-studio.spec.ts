import { createHash } from 'node:crypto';
import { expect, test, type Locator, type Page } from '@playwright/test';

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
