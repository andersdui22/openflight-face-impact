import { expect, test, type Page } from '@playwright/test';

const sections = [
  'Live training',
  'Shot history',
  'Statistics & heatmaps',
  'Replay & recordings',
  'Camera setup',
  'Image quality & profiles',
  'Calibration',
  'Players',
  'Club library',
  '3D Club Studio',
  'Settings',
  'Diagnostics',
] as const;

async function openDesktop(page: Page) {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await expect(nav).toBeVisible();
  return nav;
}

test('desktop menu has twelve independent pages and keeps keyboard focus and inactive controls hidden', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const nav = await openDesktop(page);
  const title = page.getByRole('heading', { level: 1 });
  await expect(title).toHaveText('Live training');
  const graph = page.getByLabel('Latest Face Impact', { exact: true }).locator('svg');
  await expect(graph).toBeVisible();
  const graphicBounds = await graph.boundingBox();
  expect(graphicBounds).not.toBeNull();
  expect(graphicBounds!.height).toBeGreaterThan(180);
  expect(graphicBounds!.y + graphicBounds!.height).toBeLessThanOrEqual(800);
  await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).not.toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Face Impact tools' })).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Dashboard sections' })).toHaveCount(0);
  const firstBounds = await nav.boundingBox();

  for (const section of sections.slice(1)) {
    const button = nav.getByRole('button', { name: section, exact: true });
    await button.click();
    await expect(title).toHaveText(section);
    await expect(button).toHaveAttribute('aria-current', 'page');
    await expect(nav.locator('[aria-current="page"]')).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Enable automatic shots' })).not.toBeVisible();
    if (section === 'Camera setup') {
      await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).toBeVisible();
    } else {
      await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).not.toBeVisible();
    }
  }

  const live = nav.getByRole('button', { name: 'Live training', exact: true });
  await live.focus();
  await live.press('Enter');
  await expect(live).toBeFocused();
  await expect(title).toHaveText('Live training');
  await expect(live).toHaveAttribute('aria-current', 'page');
  expect(await nav.boundingBox()).toEqual(firstBounds);
  await live.press('Tab');
  const history = nav.getByRole('button', { name: 'Shot history', exact: true });
  await expect(history).toBeFocused();
  await history.press('Space');
  await expect(title).toHaveText('Shot history');
  await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
});

test.describe('small touch display', () => {
  test.use({ hasTouch: true, viewport: { width: 800, height: 400 } });

  test('taps one menu item at a time and scrolls the sidebar without changing page', async ({ page }) => {
    const nav = await openDesktop(page);
    const title = page.getByRole('heading', { level: 1 });
    const first = nav.getByRole('button', { name: 'Replay & recordings', exact: true });
    await first.tap();
    await expect(title).toHaveText('Replay & recordings');
    const before = await nav.evaluate((node) => node.scrollTop);
    const bounds = await nav.boundingBox();
    if (!bounds) throw new Error('Sidebar is not visible');
    const x = Math.round(bounds.x + bounds.width / 2);
    const start = Math.round(bounds.y + bounds.height - 25);
    const cdp = await page.context().newCDPSession(page);
    try {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y: start }] });
      for (let distance = 25; distance <= 125; distance += 25) {
        await cdp.send('Input.dispatchTouchEvent', {
          type: 'touchMove',
          touchPoints: [{ x, y: start - distance }],
        });
      }
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    } finally {
      await cdp.detach();
    }
    await expect.poll(() => nav.evaluate((node) => node.scrollTop)).toBeGreaterThan(before);
    await expect(title).toHaveText('Replay & recordings');
    await nav.evaluate(
      (node) =>
        new Promise<void>((resolve) => {
          let previous = node.scrollTop;
          let stillFrames = 0;
          function waitUntilStill() {
            if (node.scrollTop === previous) stillFrames++;
            else stillFrames = 0;
            previous = node.scrollTop;
            if (stillFrames === 8) resolve();
            else requestAnimationFrame(waitUntilStill);
          }
          requestAnimationFrame(waitUntilStill);
        })
    );
    await nav.getByRole('button', { name: 'Diagnostics', exact: true }).tap();
    await expect(title).toHaveText('Diagnostics');
    await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
  });
});
