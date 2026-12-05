import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

test('configures the diagnostic camera and exports buffered host-timed frames', async ({ page }, info) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const setup = page.getByLabel('Face Impact camera setup');
  await setup.getByText('Camera setup and diagnostics').click();
  await setup.getByLabel('Requested resolution').selectOption('640x400');
  await setup.getByLabel('Exposure (driver units)').fill('-6');
  await setup.getByLabel('Gain (driver units)').fill('10');
  await setup.getByLabel('Frames before trigger').fill('18');
  await setup.getByLabel('Frames after trigger').fill('20');
  await setup.getByLabel('Capture purpose').selectOption('checkerboard');
  await setup.getByRole('button', { name: 'Start or reconnect fixture' }).click();
  try {
    await expect(setup.getByText('fixture · fixture_match')).toBeVisible({ timeout: 11000 });
    await expect(setup.getByText('640 × 400', { exact: true })).toBeVisible({ timeout: 11000 });
    await expect(setup.getByText('Host arrival only · independent exposure timing unavailable')).toBeVisible();
    const preview = page.getByLabel('USB camera preview');
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toBeVisible();
    const liveImage = preview.getByRole('img', { name: /Live USB camera preview/ });
    await preview.getByLabel('View scale').selectOption('pixels');
    await expect(liveImage).toHaveCSS('width', '640px');
    await expect(liveImage).toHaveCSS('height', '400px');
    await preview.getByRole('button', { name: 'Toggle fullscreen preview' }).click();
    await expect
      .poll(() => page.evaluate(() => document.fullscreenElement?.getAttribute('aria-label')))
      .toBe('USB camera preview');
    await preview.getByRole('button', { name: 'Toggle fullscreen preview' }).click();
    await preview.getByLabel('View scale').selectOption('fit');
    await preview.getByText('Software preview controls').click();
    await preview.getByLabel('Preview rendering').selectOption('enhanced');
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toHaveCSS('filter', /brightness/);
    await preview.getByLabel('Preview rendering').selectOption('auto');
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toHaveCSS('filter', /brightness/);
    await preview.getByRole('button', { name: 'Reset Preview Settings' }).click();
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toHaveCSS('filter', 'none');
    await preview.getByText('Software preview controls').click();
    await preview.getByText('Source image quality').click();
    await expect(preview.getByRole('img', { name: 'Source luminance histogram' })).toBeVisible();
    await preview.getByText('Source image quality').click();
    await preview.getByRole('button', { name: 'Pause preview' }).click();
    await expect(preview.getByText('Preview paused · capture active')).toBeVisible();
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toHaveCount(0);
    await expect(preview.locator('canvas')).toBeVisible();
    const [recording, request] = await Promise.all([
      page.waitForEvent('download'),
      page.waitForRequest('**/api/face-impact/camera-setup/record'),
      setup.getByRole('button', { name: 'Record and export diagnostic' }).click(),
    ]);
    expect(request.postDataJSON().preview_state).toBe('paused');
    expect(recording.suggestedFilename()).toBe('face-impact-diagnostic.zip');
    await expect(setup.getByText('Diagnostic capture exported', { exact: false })).toBeVisible();
    await expect(setup.getByText(/Unknown \/ [0-9]+ \/ 38/)).toBeVisible();
    await preview.getByRole('button', { name: 'Resume preview' }).click();
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toBeVisible();
    await preview.getByRole('button', { name: 'Turn preview off' }).click();
    await expect(preview.getByText('Preview off · capture active')).toBeVisible();
    await expect(preview.locator('canvas')).toBeHidden();
    await expect(preview.getByRole('img', { name: /Live USB camera preview/ })).toHaveCount(0);
    await expect
      .poll(async () => {
        const response = await page.request.get('http://127.0.0.1:8080/api/camera/usb/status');
        return (await response.json()).capture_diagnostics.buffer.history_frames;
      })
      .toBeGreaterThanOrEqual(18);
    const [offDownload, offRequest] = await Promise.all([
      page.waitForEvent('download'),
      page.waitForRequest('**/api/face-impact/camera-setup/record'),
      setup.getByRole('button', { name: 'Record and export diagnostic' }).click(),
    ]);
    expect(offDownload.suggestedFilename()).toBe('face-impact-diagnostic.zip');
    expect(offRequest.postDataJSON().preview_state).toBe('off');
    await setup.getByLabel('Recording window units').selectOption('ms');
    await expect(setup.getByLabel('Milliseconds before trigger')).toBeVisible();
    const continuous = page
      .locator('details')
      .filter({ has: page.getByText('Continuous Recording and Frame Replay', { exact: true }) });
    await continuous.getByText('Continuous Recording and Frame Replay').click();
    await continuous.getByLabel('Duration (seconds)').fill('1');
    await continuous.getByLabel('Countdown').selectOption('0');
    await continuous.getByRole('button', { name: 'Start Recording' }).click();
    await expect(continuous.getByRole('status')).toContainText('complete');
    await expect(preview.getByText('Preview off · capture active')).toBeVisible();
    await continuous.getByRole('button', { name: 'Refresh recordings' }).click();
    const options = continuous.getByLabel('Saved recording').locator('option');
    await expect(options).toHaveCount(2);
    await continuous.getByLabel('Saved recording').selectOption({ index: 1 });
    await continuous.getByRole('button', { name: 'Open recording' }).click();
    await expect(continuous.getByRole('img', { name: 'Recording replay' })).toBeVisible();
    await continuous.getByRole('button', { name: 'Next frame' }).click();
    await expect(continuous.getByText(/Frame 1 · driver/)).toBeVisible();
    await continuous.getByLabel('Replay visualization').selectOption('mask');
    await expect(continuous.getByText('Offline luminance mask · diagnostic only')).toBeVisible();
    await continuous.getByLabel('Replay visualization').selectOption('markers');
    await continuous.getByLabel('Expected markers').selectOption('3');
    await expect(continuous.getByText('Candidate count or geometry ambiguous · diagnostic only')).toBeVisible();
    const [replayZip] = await Promise.all([
      page.waitForEvent('download'),
      continuous.getByRole('button', { name: 'Export complete ZIP' }).click(),
    ]);
    expect(replayZip.suggestedFilename()).toMatch(/face-impact-.*\.zip/);
    await continuous.getByRole('button', { name: 'Analyze Recording' }).click();
    await expect(continuous.getByText(/indexed · 1 unique/)).toBeVisible();
    await expect(continuous.getByLabel('Replay visualization')).toHaveValue('observations');
    await expect(continuous.getByText(/uncalibrated diagnostic/)).toBeVisible();
    await continuous.getByLabel('Replay visualization').selectOption('tracking');
    await expect(continuous.getByText(/Marker tracking .*local track IDs/)).toBeVisible();
    const replayScreenshot = info.outputPath('continuous-recording.png');
    await continuous.screenshot({ path: replayScreenshot });
    const screenshot = info.outputPath('camera-setup.png');
    await setup.screenshot({ path: screenshot });
    await info.attach('camera-setup', { path: screenshot, contentType: 'image/png' });
  } finally {
    await setup.getByRole('button', { name: 'Stop fixture' }).click();
  }
});

test('physical setup requires explicit activation and uses advertised native modes', async ({ page }, info) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  let starts = 0;
  let loads = 0;
  const modes = [
    { width: 1280, height: 800, numerator: 10_000_000, denominator: 83_333, format: 2, pixel_format: 'NV12' },
    { width: 1280, height: 800, numerator: 10_000_000, denominator: 83_333, format: 3, pixel_format: 'MJPG' },
    { width: 640, height: 480, numerator: 30, denominator: 1, format: 1, pixel_format: 'YUY2' },
  ];
  const irMode = {
    width: 640,
    height: 480,
    numerator: 10_000_000,
    denominator: 47_619,
    format: 2,
    pixel_format: 'NV12',
  };
  const speedMode = {
    width: 320,
    height: 240,
    numerator: 10_000_000,
    denominator: 23_810,
    format: 2,
    pixel_format: 'NV12',
  };
  const inventories = [[...modes, irMode, speedMode], [...modes].reverse(), modes.slice(0, 2)];
  await page.route('**/api/face-impact/camera-setup/inventory', (route) =>
    route.fulfill({
      json: {
        devices: [{ identity: 'test-symbolic-link', name: 'Controlled camera entry', status: 'Media Foundation' }],
      },
    })
  );
  await page.route('**/api/face-impact/camera-setup/modes', (route) =>
    route.fulfill({
      json: { modes: inventories[loads++] },
    })
  );
  await page.route('**/api/face-impact/camera-setup/start', (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      identity: 'test-symbolic-link',
      activate_physical: true,
      mode: modes[starts++],
    });
    return route.fulfill({ status: 422, json: { error: 'Controlled test: no physical camera opened' } });
  });
  await gotoApp(page);
  const close = page.getByRole('button', { name: 'Close Select club' });
  if (await close.isVisible()) await close.click();
  await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
  const setup = page.getByLabel('Face Impact camera setup');
  await setup.getByText('Camera setup and diagnostics').click();
  await setup.getByRole('button', { name: 'Scan Windows cameras' }).click();
  await setup.getByLabel('Camera identity').selectOption('test-symbolic-link');
  await expect(setup.getByRole('button', { name: 'Load advertised modes' })).toBeDisabled();
  await expect(setup.getByRole('button', { name: 'Start or reconnect physical camera' })).toBeDisabled();
  await setup.getByLabel('Enable physical diagnostics').check();
  await setup.getByRole('button', { name: 'Load advertised modes' }).click();
  const modePicker = setup.getByLabel('Advertised camera mode');
  const load = setup.getByRole('button', { name: 'Load advertised modes' });
  await expect(modePicker).toHaveValue('1280:800:10000000:83333:2');
  await expect(modePicker.getByRole('option', { name: '1280 × 800 · 120 FPS · NV12' })).toHaveCount(1);
  await expect(setup.getByLabel('Proposed camera profile').locator('option:checked')).toHaveText(
    'Face Impact – IR Tracking'
  );
  await setup.getByRole('button', { name: 'Use profile values' }).click();
  await expect(modePicker).toHaveValue('640:480:10000000:47619:2');
  await expect(setup.getByLabel('Exposure (driver units)')).toHaveValue('-6');
  await expect(setup.getByLabel('Gain (driver units)')).toHaveValue('100');
  await expect(setup.getByLabel('Frames before trigger')).toHaveValue('20');
  await expect(setup.getByLabel('Frames after trigger')).toHaveValue('20');
  await expect(setup.getByRole('status')).toContainText('Use IR illumination');
  const preset = setup.getByLabel('Proposed camera profile');
  const usePreset = setup.getByRole('button', { name: 'Use profile values' });
  await preset.selectOption({ label: 'High Speed Tracking' });
  await usePreset.click();
  await expect(modePicker).toHaveValue('320:240:10000000:23810:2');
  await expect(setup.getByLabel('Exposure (driver units)')).toHaveValue('-10');
  await expect(setup.getByLabel('Gain (driver units)')).toHaveValue('150');
  expect(starts).toBe(0);
  await preset.selectOption({ label: 'Face Impact – IR Tracking' });
  await usePreset.click();
  await setup.getByLabel('Custom camera profile name').fill('IR station');
  await setup.getByRole('button', { name: 'Save custom profile' }).click();
  await setup.getByLabel('Exposure (driver units)').fill('-7');
  await setup.getByRole('button', { name: 'Load custom profile' }).click();
  await expect(setup.getByLabel('Exposure (driver units)')).toHaveValue('-6');
  await modePicker.selectOption('1280:800:10000000:83333:2');
  await load.click();
  await expect(setup.getByText('Advertised native modes loaded.')).toBeVisible();
  await expect(modePicker).toHaveValue('1280:800:10000000:83333:2');
  await setup.getByRole('button', { name: 'Use profile values' }).click();
  await expect(setup.getByRole('alert')).toContainText('requires exactly one matching advertised NV12 mode');
  await preset.selectOption({ label: 'High Speed Tracking' });
  await expect(usePreset).toBeDisabled();
  await expect(setup.getByText(/No unique matching advertised mode/)).toBeVisible();
  await expect(modePicker).toHaveValue('1280:800:10000000:83333:2');
  await setup.getByLabel('Proposed camera profile').selectOption({ label: 'High Resolution' });
  await setup.getByRole('button', { name: 'Use profile values' }).click();
  await expect(setup.getByLabel('Exposure (driver units)')).toHaveValue('-9');
  await expect(setup.getByLabel('Gain (driver units)')).toHaveValue('100');
  expect(starts).toBe(0);
  const screenshot = info.outputPath('physical-camera-controls.png');
  await setup.screenshot({ path: screenshot });
  await info.attach('physical-camera-controls', { path: screenshot, contentType: 'image/png' });
  await setup.getByRole('button', { name: 'Start or reconnect physical camera' }).click();
  await expect(setup.getByRole('alert')).toHaveText('Controlled test: no physical camera opened');
  await modePicker.selectOption({ label: '1280 × 800 · 120 FPS · MJPG' });
  await setup.getByRole('button', { name: 'Start or reconnect physical camera' }).click();
  await expect(setup.getByRole('alert')).toHaveText('Controlled test: no physical camera opened');
  await modePicker.selectOption({ label: '640 × 480 · 30 FPS · YUY2' });
  await setup.getByRole('button', { name: 'Start or reconnect physical camera' }).click();
  await expect(setup.getByRole('alert')).toHaveText('Controlled test: no physical camera opened');
  expect(starts).toBe(3);
  await load.click();
  await expect(setup.getByText('Advertised native modes loaded.')).toBeVisible();
  await expect(modePicker).toHaveValue('');
  await expect(setup.getByRole('button', { name: 'Start or reconnect physical camera' })).toBeDisabled();
});
