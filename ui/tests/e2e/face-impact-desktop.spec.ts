import { expect, test, type Page } from '@playwright/test';

const groups = [
  { id: 'live', label: 'Live training', title: 'Live training' },
  { id: 'stats', label: 'Statistics', title: 'Statistics & heatmaps' },
  { id: 'records', label: 'History & replay', title: 'Shot history', pages: ['history', 'replay'] },
  { id: 'clubs', label: 'My clubs', title: 'Club library', pages: ['clubs', 'studio'] },
  { id: 'players', label: 'Players', title: 'Players' },
  {
    id: 'settings',
    label: 'Settings',
    title: 'Settings',
    pages: ['settings', 'camera', 'vision', 'calibration', 'recording', 'diagnostics'],
  },
] as const;

const titles: Record<string, string> = {
  history: 'Shot history',
  replay: 'Replay & recordings',
  clubs: 'Club library',
  studio: '3D Club Studio',
  settings: 'Settings',
  camera: 'Camera setup',
  vision: 'Image quality & profiles',
  calibration: 'Calibration',
  recording: 'Recording & trigger',
  diagnostics: 'Diagnostics',
};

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

test('desktop has six primary groups, thirteen distinct pages, and accessible focus', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const nav = await openDesktop(page);
  const title = page.getByRole('heading', { level: 1 });
  await expect(title).toHaveText('Live training');
  const graph = page
    .getByLabel('Latest Face Impact', { exact: true })
    .getByRole('img', { name: 'Clubface impact display' });
  await expect(graph).toBeVisible();
  await expect(graph.locator('image')).toHaveAttribute('href', /iron/);
  const graphicBounds = await graph.boundingBox();
  expect(graphicBounds).not.toBeNull();
  expect(graphicBounds!.height).toBeGreaterThan(100);
  expect(graphicBounds!.height).toBeLessThan(800 * 0.26);
  expect(graphicBounds!.y + graphicBounds!.height).toBeLessThanOrEqual(800);
  await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).not.toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Face Impact tools' })).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Dashboard sections' })).toHaveCount(0);
  const firstBounds = await nav.boundingBox();

  const visited = new Set([await title.innerText()]);
  await expect(nav.getByRole('button')).toHaveCount(groups.length);
  const sectionNav = page.getByRole('navigation', { name: 'Face Impact section' });
  for (const group of groups.slice(1)) {
    const button = nav.getByRole('button', { name: group.label, exact: true });
    await expect(button).toHaveAttribute('data-impact-group', group.id);
    await button.click();
    await expect(title).toHaveText(group.title);
    visited.add(group.title);
    await expect(button).toHaveAttribute('aria-current', 'page');
    await expect(nav.locator('[aria-current="page"]')).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
    if ('pages' in group) {
      await expect(sectionNav.getByRole('button')).toHaveCount(group.pages.length);
      for (const id of group.pages) {
        const tab = sectionNav.locator(`[data-impact-page="${id}"]`);
        await tab.click();
        await expect(title).toHaveText(titles[id]);
        await expect(tab).toHaveAttribute('aria-current', 'page');
        await expect(sectionNav.locator('[aria-current="page"]')).toHaveCount(1);
        await expect(button).toHaveAttribute('aria-current', 'page');
        await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
        await expect(page.getByRole('button', { name: 'Scan Windows cameras' })).toHaveCount(id === 'camera' ? 1 : 0);
        visited.add(titles[id]);
      }
    } else {
      await expect(sectionNav).toHaveCount(0);
    }
  }
  expect(visited.size).toBe(13);
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await expect(title).toHaveText('Settings');
  await expect(sectionNav.locator('[data-impact-page="settings"]')).toHaveAttribute('aria-current', 'page');

  const live = nav.getByRole('button', { name: 'Live training', exact: true });
  await live.focus();
  await live.press('Enter');
  await expect(live).toBeFocused();
  await expect(title).toHaveText('Live training');
  await expect(live).toHaveAttribute('aria-current', 'page');
  expect(await nav.boundingBox()).toEqual(firstBounds);
  await live.press('Tab');
  const stats = nav.getByRole('button', { name: 'Statistics', exact: true });
  await expect(stats).toBeFocused();
  await stats.press('Space');
  await expect(title).toHaveText('Statistics & heatmaps');
  await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
});

test.describe('small touch display', () => {
  test.use({ hasTouch: true, viewport: { width: 800, height: 400 } });

  test('taps primary and secondary controls on a compact touch display', async ({ page }) => {
    const nav = await openDesktop(page);
    const title = page.getByRole('heading', { level: 1 });
    const sectionNav = page.getByRole('navigation', { name: 'Face Impact section' });
    await nav.getByRole('button', { name: 'History & replay', exact: true }).tap();
    await expect(title).toHaveText('Shot history');
    await sectionNav.locator('[data-impact-page="replay"]').tap();
    await expect(title).toHaveText('Replay & recordings');
    const before = await nav.boundingBox();
    await nav.getByRole('button', { name: 'Settings', exact: true }).tap();
    await expect(title).toHaveText('Settings');
    await sectionNav.locator('[data-impact-page="diagnostics"]').tap();
    await expect(title).toHaveText('Diagnostics');
    await expect(page.getByRole('button', { name: 'Enable automatic shots' })).toHaveCount(0);
    expect(await nav.boundingBox()).toEqual(before);
    await nav.getByRole('button', { name: 'Live training', exact: true }).tap();
    await expect(title).toHaveText('Live training');
    await expect(sectionNav).toHaveCount(0);
  });
});
