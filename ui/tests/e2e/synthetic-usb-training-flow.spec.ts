import { expect, test, type Locator } from '@playwright/test';

async function openDetails(summary: Locator) {
  if (!(await summary.evaluate((node) => (node.parentElement as HTMLDetailsElement).open))) await summary.click();
}

test('simulated USB training recognizes a saved club, rearms, and reopens two registered shots', async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 800, height: 480 });
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const capability = 'synthetic-training-authorization';
  const fixture = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({ headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': capability } })
  );

  async function openTraining() {
    const close = page.getByRole('button', { name: 'Close Select club' });
    if (await close.isVisible()) await close.click();
    const dashboard = page.getByRole('button', { name: 'Open Face Impact dashboard' });
    if (await dashboard.isVisible()) await dashboard.click();
    await openDetails(page.getByText('Continuous Recording and Frame Replay', { exact: true }));
  }

  expect((await fixture('connect')).ok()).toBeTruthy();
  await page.goto('/');
  await openTraining();

  const camera = page.getByLabel('Face Impact camera setup');
  await openDetails(camera.getByText('Camera setup and diagnostics', { exact: true }));
  await expect(camera.getByText('Host arrival only · independent exposure timing unavailable')).toBeVisible();
  await expect
    .poll(async () =>
      page
        .getByLabel('USB camera preview')
        .getByRole('img', { name: /Live USB camera preview/ })
        .evaluateAll((images: HTMLImageElement[]) => images[0]?.naturalWidth)
    )
    .toBe(320);

  const profiles = page.getByLabel('Club marker profiles');
  await openDetails(profiles.getByText('Club marker profiles · four or five dots', { exact: true }));
  await profiles.getByLabel('New player name').fill('Synthetic golfer');
  await profiles.getByRole('button', { name: 'Add player' }).click();
  await expect(profiles.getByLabel('Player or guest').locator('option:checked')).toHaveText('Synthetic golfer');
  await profiles.getByLabel('Club name').fill('Fixture seven iron');
  await profiles.getByRole('button', { name: 'Detect four or five dots' }).click();
  await expect(profiles.getByLabel('Reference pixels', { exact: false })).toHaveValue(
    '110 75\n150 75\n106 105\n154 105'
  );
  await profiles.getByRole('button', { name: 'Save and select club profile' }).click();
  await profiles.getByRole('button', { name: 'New club profile' }).click();
  await profiles.getByRole('button', { name: 'Recognize club from reference' }).click();
  await expect(profiles.getByLabel('Club name')).toHaveValue('Fixture seven iron');

  const live = page.getByLabel('Automatic shot registration');
  await expect(live.getByText('Selected training club: Fixture seven iron')).toBeVisible();
  const start = live.getByRole('button', { name: 'Enable automatic shots' });
  await start.click();
  await expect(start).toBeDisabled();
  await expect(live.getByRole('status')).toContainText('0 saved');
  expect((await fixture('play')).ok()).toBeTruthy();
  await expect(live.getByRole('status')).toContainText('2 saved · 0 skipped by processing', { timeout: 15_000 });
  await expect(live.getByText(/Physical impact withheld/)).toBeVisible();
  await live.getByRole('button', { name: 'Stop automatic shots' }).click();
  await expect(live.getByRole('status')).toContainText('Automatic capture stopped');

  await page.reload();
  await openTraining();
  const history = page.getByLabel('Automatic shot history', { exact: true });
  await openDetails(history.getByText('Automatic shot history', { exact: true }));
  const saved = history.getByLabel('Saved automatic registration');
  await expect(saved.locator('option')).toHaveCount(2);
  await expect(saved.locator('option')).toContainText(['Fixture seven iron', 'Fixture seven iron']);
  const departures: number[] = [];
  const storedRows = [];
  for (const option of await saved.locator('option').all()) {
    const value = await option.getAttribute('value');
    expect(value).toBeTruthy();
    storedRows.push(JSON.parse(value!));
    await saved.selectOption(value!);
    await expect(history.getByText(/Player: Synthetic golfer · Session:/)).toBeVisible();
    await expect(history.getByText(/Status: withheld/)).toBeVisible();
    const bracket = await history.getByText(/Departure bracket:/).innerText();
    expect(bracket).toMatch(/Departure bracket: \d+–\d+ \(frame indices, not sensor time\)/);
    const pair = bracket.match(/(\d+)–(\d+)/);
    const before = Number(pair?.[1]);
    const after = Number(pair?.[2]);
    expect(after).toBe(before + 1);
    departures.push(after);
  }
  expect(storedRows[0][0]).toBe(storedRows[1][0]);
  expect(storedRows[0][1]).not.toBe(storedRows[1][1]);
  expect(Math.abs(departures[0] - departures[1])).toBe(27);
  if (process.env.OPENFLIGHT_TRAINING_FLOW_SCREENSHOT) {
    await history.screenshot({ path: process.env.OPENFLIGHT_TRAINING_FLOW_SCREENSHOT, type: 'jpeg' });
  }

  await page.getByRole('button', { name: 'Refresh recordings' }).click();
  await expect(page.getByLabel('Saved recording').locator('option')).toHaveCount(1);
  await openDetails(page.getByText('Review calibrated contact evidence and metric history', { exact: true }));
  await expect(page.getByText('No saved metric estimates on this page.')).toBeVisible();
  await openDetails(page.getByText('Impact heatmap and session comparison · full archive', { exact: true }));
  await page.getByRole('button', { name: 'Load full archive analytics' }).click();
  await expect(
    page.getByText(/2 matching archive records across all pages: 0 eligible estimate\(s\), 2 withheld/)
  ).toBeVisible();
  await expect(page.getByRole('img', { name: 'Full archive heatmap for selected estimate group' })).toHaveCount(0);
  await expect(page.getByText(/Physical statistics unavailable/)).toBeVisible();
});

test('actual live recorder skips an unnumbered first strike and rearms without restarting the camera', async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  const backend = 'http://127.0.0.1:' + (process.env.OPENFLIGHT_USB_TEST_PORT ?? '8080');
  const fixture = (action: string) =>
    request.post(`${backend}/api/test/usb-training/${action}`, {
      headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
    });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route(/\/api\/(face-impact\/camera-setup\/|camera\/preview\.jpg)/, (route) =>
    route.continue({
      headers: { ...route.request().headers(), 'X-OpenFlight-Physical-Camera': 'synthetic-training-authorization' },
    })
  );
  expect((await fixture('connect')).ok()).toBeTruthy();
  expect((await fixture('hold-address')).ok()).toBeTruthy();
  await page.goto('/');
  const live = page.getByLabel('Automatic shot registration', { exact: true });
  await live.getByRole('button', { name: 'Enable automatic shots' }).click();
  const readiness = page.getByLabel('Live registration and calibration status');
  await expect(readiness).toContainText('Ball stable · ready for a shot');
  expect((await fixture('pause-delivery-through-first-shot')).ok()).toBeTruthy();
  await expect(readiness).toContainText('Waiting for continuous camera delivery before arming');
  await expect(live.getByRole('status')).toContainText('0 saved');

  expect((await fixture('play')).ok()).toBeTruthy();
  await expect(live.getByRole('status')).toContainText('1 saved · 0 skipped by processing', { timeout: 15_000 });
  await live.getByRole('button', { name: 'Stop automatic shots' }).click();
  await expect(live.getByRole('status')).toContainText('1 saved · 0 skipped by processing');
});
