import { createHash } from 'node:crypto';
import { expect, test } from '@playwright/test';

const triangle = Buffer.from('v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n');

for (const viewport of [
  { width: 800, height: 400, touch: true },
  { width: 1024, height: 600, touch: false },
]) {
  test.describe(`${viewport.width}×${viewport.height} Club Studio`, () => {
    test.use({ hasTouch: viewport.touch, viewport });

    test('previews a synthetic local mesh, picks a point, and rejects a bad replacement', async ({ page }, info) => {
      await page.goto('/');
      const close = page.getByRole('button', { name: 'Close Select club' });
      if (await close.isVisible()) await close.click();
      await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
      await expect(page.getByLabel('Open local club mesh', { exact: false })).toBeHidden();
      await page.getByText('3D Club Studio (optional)', { exact: true }).click();
      const studio = page.getByLabel('Club Studio', { exact: true });
      const input = studio.getByLabel('Open local club mesh', { exact: false });
      await input.setInputFiles({ name: 'triangle.obj', mimeType: 'model/obj', buffer: triangle });
      const viewportNotice = studio.getByText('Visual preview only.', { exact: false });
      await expect(viewportNotice).toBeVisible();
      await expect(studio.getByText('Source units unknown', { exact: false })).toBeVisible();
      await expect(studio.locator('code')).toHaveText(createHash('sha256').update(triangle).digest('hex'));
      const polygon = studio.locator('polygon');
      const initialOutline = await polygon.getAttribute('points');
      await studio.getByRole('button', { name: 'Rotate right' }).click();
      await expect(polygon).not.toHaveAttribute('points', initialOutline!);
      await studio.getByRole('button', { name: 'Zoom in' }).click();
      await studio.getByRole('button', { name: 'Reset view' }).click();
      await expect(polygon).toHaveAttribute('points', initialOutline!);

      const svg = studio.locator('svg');
      await svg.scrollIntoViewIfNeeded();
      const [x, y] = await svg.evaluate((element) => {
        const polygon = element.querySelector('polygon')!;
        const points = polygon.points;
        const average = [0, 1, 2].reduce(
          (a, i) => [a[0] + points.getItem(i).x / 3, a[1] + points.getItem(i).y / 3],
          [0, 0]
        );
        const centroid = new DOMPoint(average[0], average[1]).matrixTransform(element.getScreenCTM()!);
        return [centroid.x, centroid.y];
      });
      if (viewport.touch) await page.touchscreen.tap(x, y);
      else await page.mouse.click(x, y);
      await expect(studio.getByText('Manual visual pick:', { exact: false })).toBeVisible();
      await studio.screenshot({ path: info.outputPath('synthetic-club-preview.png') });
      await studio.getByRole('button', { name: 'Clear point' }).click();
      await expect(studio.locator('circle')).toHaveCount(0);

      await input.setInputFiles({ name: 'bad.obj', mimeType: 'model/obj', buffer: Buffer.from('bad data') });
      await expect(studio.getByText('Unsupported or invalid static triangle mesh')).toBeVisible();
      await expect(polygon).toHaveCount(0);
    });
  });
}
