import { expect, test } from '@playwright/test';

test('distinguishes host delivery from byte-unique traced payloads in Camera Diagnostics', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.addInitScript(() => {
    Object.defineProperty(window, 'openFlightDesktop', {
      value: { workspace: 'desktop', backendAvailable: true, quit() {} },
    });
  });
  await page.route('**/api/camera/usb/status', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        state: 'running',
        native_mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 },
        identity: { opened: 'synthetic-rate-fixture', backend: 'media_foundation', status: 'handle_match' },
        timestamp_source: 'host_arrival_monotonic',
        sensor_timestamp_available: false,
        latest_driver_sample: { discontinuity: false, delivery_sequence: 123, sequence: null },
        capture_diagnostics: {
          buffer: { history_frames: 22, history_capacity: 40, history_evictions: 0 },
          timing: { discontinuities: 0, adjacent_equal_sample_timestamps: 18 },
          preview: { encodes: 1, encode_wall_ms: 0.4 },
          payload_window: { frames: 22, unique: 8, repeated: 14 },
          payload_host_cadence: {
            frames: 22,
            unique_payloads: 8,
            host_window_ms: 100,
            host_deliveries_per_second: 210,
            new_payloads_per_second: 70,
          },
        },
      },
    })
  );
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Face Impact navigation' })
    .getByRole('button', { name: 'Settings', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: 'Face Impact section' })
    .getByRole('button', { name: 'Diagnostics', exact: true })
    .click();
  const result = page.getByText('Raw payload bytes, not independent sensor exposures.', { exact: false });
  await expect(result).toBeVisible();
  await expect(page.getByText('false / 123', { exact: true })).toBeVisible();
  await expect(result).toContainText('210.0 / 70.0 · 22 traced frames over 100.0 ms');
  if (process.env.OPENFLIGHT_PAYLOAD_RATE_SCREENSHOT) {
    await result.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.OPENFLIGHT_PAYLOAD_RATE_SCREENSHOT, type: 'jpeg' });
  }
});
