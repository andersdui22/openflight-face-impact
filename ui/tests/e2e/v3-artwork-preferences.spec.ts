import { expect, test } from '@playwright/test';

test('persists illustration handedness without changing camera or showing a measurement', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const commands: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/(continuous-live-start|continuous-live-stop|restore-selected|start|stop)$/.test(path)) {
      commands.push(path);
    }
  });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  const art = page
    .getByRole('region', { name: 'Latest Face Impact' })
    .getByRole('img', { name: 'Clubface impact display' });
  await expect(art).toBeVisible();
  await expect(art).toHaveAttribute('data-artwork-side', 'right');
  await nav.getByRole('button', { name: 'Settings', exact: true }).click();
  await expect(page.getByText('CONNECT CAMERA — NOT AVAILABLE')).toHaveCount(0);
  await page.getByLabel('Illustration handedness').selectOption('left');
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(art).toHaveAttribute('data-artwork-side', 'left');
  await expect(page.getByText('No measured impacts yet.', { exact: false })).toBeVisible();
  await page.reload();
  await expect(art).toHaveAttribute('data-artwork-side', 'left');
  await expect(page.getByLabel('Conditional live Face Impact')).toHaveCount(0);
  expect(commands).toEqual([]);
});

test('attributes the illustration and saved result to the captured club, not the current selection', async ({
  page,
}, info) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  const result = {
    status: 'calibrated_input_estimate',
    physically_validated: false,
    sensor_contact_time_known: false,
    outline_xy_mm: [
      [-20, -14],
      [20, -14],
      [20, 14],
      [-20, 14],
    ],
    impact: { x_mm: 6, y_mm: 8, radial_mm: 10, x_bounds_mm: [5, 7], y_bounds_mm: [7, 9] },
  };
  await page.route('**/api/face-impact/camera-setup/continuous-live-status', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    return route.fulfill({
      json: {
        live: {
          state: 'locked',
          confirmed_count: 1,
          dropped_frames: 0,
          error: null,
          armed_club_label: 'Fitted wedge',
          latest_shot: {
            departure_bracket_indexes: [350, 351],
            failure_reason: null,
            club_label: 'Recorded driver',
            live_metric: result,
          },
        },
      },
    });
  });
  await page.goto('/');
  const latest = page.getByRole('region', { name: 'Latest Face Impact' });
  await expect(latest).toContainText('Last shot · Recorded driver');
  await expect(latest.getByRole('img', { name: 'Clubface impact display' })).toHaveAttribute(
    'data-club-art-family',
    'driver'
  );
  await expect(latest).not.toContainText('6.0 mm');
  await latest.getByRole('button', { name: 'Review estimates' }).click();
  await expect(latest).toContainText('6.0 mm');
  await expect(page.getByText('Automatic registration is using Fitted wedge.')).toBeVisible();
  await expect(page.getByText('No compatible training club selected.', { exact: true })).toBeVisible();
  await page.screenshot({ path: info.outputPath('captured-club.jpg'), type: 'jpeg', quality: 72 });
  const nav = page.getByRole('navigation', { name: 'Face Impact navigation' });
  await nav.getByRole('button', { name: 'My clubs', exact: true }).click();
  await nav.getByRole('button', { name: 'Live training', exact: true }).click();
  await expect(latest).toContainText('Last shot · Recorded driver');
});
