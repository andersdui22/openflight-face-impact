import { defineConfig, devices } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import { PROFILES_PATH_ENV, uniqueE2eProfilesPath } from './tests/e2e/isolateProfilesPath';

const PORT = 5173;
const HOST = '127.0.0.1';
const BASE_URL = `http://${HOST}:${PORT}`;
const CONFIG_DIR = fileURLToPath(new URL('.', import.meta.url));
const BACKEND_ARGS = `--mock --host ${HOST} --web-port 8080 --no-logging`;
const USB_FIXTURE = process.env.OPENFLIGHT_PLAYWRIGHT_USB_FIXTURE === '1';
const USB_FIXTURE_SPECS = [
  '**/face-impact-usb-fixture.spec.ts',
  '**/synthetic-usb-training-flow.spec.ts',
  '**/synthetic-guided-replay.spec.ts',
  '**/synthetic-live-metric-flow.spec.ts',
  '**/synthetic-desktop-navigation-training.spec.ts',
  '**/club-marker-pattern.spec.ts',
];
// Synthetic Face Impact imports OpenCV from the existing optional camera extra.
// This installs the dependency for CI without initializing or opening a camera.
const BACKEND_COMMAND = USB_FIXTURE
  ? 'uv run --extra camera python tests/face_impact_usb_fixture_server.py'
  : `uv run --extra camera openflight-server ${BACKEND_ARGS}`;

const E2E_PROFILES_PATH = uniqueE2eProfilesPath();

function backendEnv(): { [key: string]: string } {
  const env: { [key: string]: string } = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (value !== undefined) env[key] = value;
  }
  env[PROFILES_PATH_ENV] = E2E_PROFILES_PATH;
  return env;
}

export default defineConfig({
  testDir: './tests/e2e',
  testMatch: USB_FIXTURE ? USB_FIXTURE_SPECS : '**/*.spec.ts',
  testIgnore: USB_FIXTURE ? [] : USB_FIXTURE_SPECS,
  ...(USB_FIXTURE && { outputDir: 'test-results/usb-fixture' }),
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI
    ? [
        ['html', { outputFolder: USB_FIXTURE ? 'playwright-report-usb' : 'playwright-report', open: 'never' }],
        ['github'],
      ]
    : 'list',
  use: {
    baseURL: BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  webServer: [
    {
      command: BACKEND_COMMAND,
      url: `http://${HOST}:8080`,
      reuseExistingServer: false,
      cwd: fileURLToPath(new URL('..', import.meta.url)),
      env: backendEnv(),
    },
    {
      command: `npm run dev -- --host ${HOST} --port ${PORT} --mode test`,
      url: BASE_URL,
      reuseExistingServer: !process.env.CI,
      cwd: CONFIG_DIR,
    },
  ],
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
