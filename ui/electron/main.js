import { randomUUID } from 'node:crypto';
// Kiosk shell for the OpenFlight React UI. Loads whatever URL the launcher
// script gives it (the startup splash, then the app itself once it
// navigates there) in a chromeless, fullscreen window — this replaces
// scripts/start-kiosk.sh's old system-browser detection (chromium-browser /
// chromium / google-chrome / firefox) with one pinned Chromium version.

import { app, BrowserWindow, dialog, ipcMain, Menu } from 'electron';
import { fileURLToPath } from 'node:url';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { resolveTargetUrl } from './resolveTargetUrl.js';
import {
  armDesktopExitFallback, backendReadyTimeoutMs, finishOwnedBackendBeforeQuit, loopbackBackendPortResponds, probeBackendHealth, recoverFailedStartup, resolveBackendExecutable,
  routeDesktopWindowClose, startBackend, stopBackend, waitForBackendReady,
} from './backendProcess.js';
import { classifyBackendOutput, classifyBackendStages, recordBackendStartup } from './backendStartupLog.js';
import { armWindowsExitGuard } from './windowsExitGuard.js';

const targetUrl = resolveTargetUrl(process.env, process.argv);
const portableIndex = new URL('../dist/index.html', import.meta.url);
const portable = app.isPackaged || process.env.OPENFLIGHT_PORTABLE === '1' ||
  (!process.defaultApp && existsSync(fileURLToPath(portableIndex)));

Menu.setApplicationMenu(null);

const cameraToken = randomUUID();
let backendChild = null;
let backendStartupError = null;
let backendReady = false;
let backendGeneration = 0;
let quitting = false;
let backendStopped = false;
let smokeResult = null;
let backendRestartTimer = null;
let backendRestartsRemaining = 3;
let backendRecoveryEnabled = true;
let startup = { phase: 'starting', elapsedMs: 0, timeoutMs: backendReadyTimeoutMs, stage: null };

let waitingForInitialBackendWindow = null;
const startupLogPath = () =>
  (process.env.OPENFLIGHT_GATE11_SMOKE === '1' && process.env.OPENFLIGHT_GATE11_STARTUP_LOG) ||
  join(app.getPath('userData'), 'diagnostics', 'backend-startup.jsonl');

function bundledCommit(internal) {
  try {
    const source = readFileSync(join(internal, 'face-impact-source-sha.txt'), 'utf8').trim();
    return /^[a-f0-9]{40}$/.test(source) ? source : null;
  } catch {
    return null;
  }
}

function logStartup(event, details = {}) {
  try {
    recordBackendStartup(startupLogPath(), event, details);
  } catch {
    // Lack of write access must not suppress a working backend.
    console.error('Could not write OpenFlight startup diagnostics');
  }
}

function scheduleBackendRecovery() {
  if (quitting || !backendRecoveryEnabled || backendRestartTimer || backendRestartsRemaining === 0) return;
  startup = { ...startup, phase: 'retrying' };
  logStartup('retry-scheduled', { retriesRemaining: backendRestartsRemaining });
  backendRestartTimer = setTimeout(async () => {
    backendRestartTimer = null;
    if (quitting) return;
    backendRestartsRemaining -= 1;
    await launchOptInBackend(true);
    if (!backendReady) await retryIfStartupFailed();
    else await reloadInitialBackendWindow();
  }, 1500);
}

async function reloadInitialBackendWindow() {
  const window = waitingForInitialBackendWindow;
  waitingForInitialBackendWindow = null;
  if (window && !window.isDestroyed()) {
    // The local preload takes a new ready snapshot. Already connected renderers
    // are not reloaded after a backend reconnect.
    await window.loadFile(fileURLToPath(portableIndex)).catch(() => {});
  }
}

async function retryIfStartupFailed() {
  try {
    const result = await recoverFailedStartup({
      child: backendChild,
      schedule: scheduleBackendRecovery,
      canRecover: () => !quitting && backendRecoveryEnabled,
    });
    if (result !== 'not-requested') logStartup('retry-cleanup', { outcome: result });
    if (backendRestartsRemaining === 0 || result === 'timeout' || result === 'not-requested') {
      startup = { ...startup, phase: 'unavailable' };
      logStartup('retry-budget-exhausted');
    }
  } catch {
    logStartup('retry-cleanup-failed');
  }
}

async function launchOptInBackend(recovering = false) {
  backendReady = false;
  startup = { phase: 'starting', elapsedMs: 0, timeoutMs: backendReadyTimeoutMs, stage: null };
  backendStartupError = null;
  backendChild = null;
  try {
    const executable = resolveBackendExecutable(process.env, app.isPackaged ? process.resourcesPath : null);
    const internal = executable ? join(dirname(executable), '_internal') : null;
    logStartup('launch-request', {
      version: app.getVersion(), recovering, executableFound: Boolean(executable),
      packaged: app.isPackaged, loopbackPort: 8080,
      ...(app.isPackaged && {
        sourceCommit: bundledCommit(internal),
        python312: Boolean(internal && existsSync(join(internal, 'python312.dll'))),
        openCv: Boolean(internal && existsSync(join(internal, 'cv2', 'cv2.pyd'))),
        mediaFoundationBridge: Boolean(internal && existsSync(join(internal, 'face_impact_mf.dll'))),
      }),
    });
    let outputTail = '';
    const outputCategories = new Set();
    const outputStages = new Set();
    backendChild = startBackend(executable, {
      cameraToken,
      onError: (error) => {
        backendStartupError = error;
        logStartup('spawn-error', { code: /^[A-Z0-9_]+$/.test(error.code ?? '') ? error.code : null });
      },
      onOutput: (chunk) => {
        if (backendChild !== child) return;
        // Keep only short-lived text in memory and persist recognized categories,
        // never device identities, absolute paths, environment or raw stdout.
        outputTail = (outputTail + chunk.slice(-2048)).slice(-2048);
        for (const stage of classifyBackendStages(outputTail)) {
          if (!outputStages.has(stage)) {
            outputStages.add(stage);
            startup = { ...startup, stage };
            logStartup('backend-initialization-stage', { stage });
          }
        }
        for (const category of classifyBackendOutput(outputTail)) {
          if (!outputCategories.has(category)) {
            outputCategories.add(category);
            logStartup('backend-output', { category });
          }
        }
      },
    });
    const child = backendChild;
    if (child) {
      child.once('exit', (code, signal) => {
        logStartup('backend-exit', { code, signal });
        if (backendChild !== child) return;
        const wasReady = backendReady;
        backendReady = false;
        // Failed attempts are handled after their readiness probe settles.
        if (wasReady) scheduleBackendRecovery();
      });
      const started = performance.now();
      let previousProgressAt = -5000;
      backendReady = await waitForBackendReady({
        probe: ({ timeoutMs }) => probeBackendHealth({ instance: child.openFlightInstance, timeoutMs }),
        onProgress: ({ elapsedMs, timeoutMs, attempt }) => {
          startup = { ...startup, elapsedMs, timeoutMs };
          if (elapsedMs - previousProgressAt >= 5000) {
            previousProgressAt = elapsedMs;
            logStartup('waiting-for-own-backend', { elapsedMs, timeoutMs, attempt, stage: startup.stage });
          }
        },
        isRunning: () => !!child.pid && child.exitCode === null &&
          child.signalCode === null && !backendStartupError && !quitting,
      });
      const elapsedMs = Math.round(performance.now() - started);
      if (backendReady) {
        backendGeneration += 1;
        startup = { ...startup, phase: 'ready', elapsedMs };
        logStartup('owned-backend-ready', { elapsedMs, cameraValidated: false });
      }
      else {
        const loopbackAcceptsConnection = await loopbackBackendPortResponds();
        startup = { ...startup, phase: 'unavailable', elapsedMs };
        logStartup('owned-backend-not-ready', {
          elapsedMs, timeoutMs: backendReadyTimeoutMs, stage: startup.stage, loopbackAcceptsConnection,
          reason: backendStartupError ? 'spawn-error' : (child.exitCode !== null || child.signalCode !== null)
            ? 'child-exited' : quitting ? 'desktop-quitting' : 'owned-health-deadline',
        });
      }
    }
  } catch (error) {
    backendStartupError = error;
    startup = { ...startup, phase: 'unavailable' };
    logStartup('backend-launch-error');
  }
}

// Exercise the real portable renderer in CI with either the mock backend or
// the UI-only bundle. The club picker must be closed before taking a screenshot.
async function verifySessionDownload(win, path, expectsRejectedShot) {
  const session = win.webContents.session;
  let onDownload;
  let timer;
  const downloaded = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error('Session export did not complete')), 10000);
    onDownload = (_event, item) => {
      item.setSavePath(path);
      item.once('done', (_doneEvent, state) => {
        if (state === 'completed') resolve();
        else reject(new Error(`Session export ended with ${state}`));
      });
    };
    session.once('will-download', onDownload);
  });
  try {
    await Promise.all([downloaded, win.webContents.executeJavaScript(`
      document.querySelector('[aria-label="Offline synthetic impact review"] a[href$="?download=1"]').click()
    `)]);
  } finally {
    clearTimeout(timer);
    session.removeListener('will-download', onDownload);
  }
  const exported = JSON.parse(readFileSync(path, 'utf8'));
  if (exported.source !== 'offline_synthetic_analysis' ||
      exported.shots.filter(({ evidence, provenance }) =>
        evidence.shot_id.startsWith('synthetic-contact-') && evidence.accepted &&
        provenance.capture.acquisition === 'synthetic-triggered-ring-v1').length !== 2 ||
      (expectsRejectedShot && !exported.shots.some(({ evidence }) =>
        evidence.shot_id.startsWith('synthetic-missing-ball-') && !evidence.accepted)) ||
      !exported.analysis.clubs.some((club) => club.points_mm.length === 2 && club.mean_mm.length === 2 &&
        club.spread_mm?.every((axis) => axis === 0))) {
    throw new Error('Downloaded session lacks the archived shot and statistics');
  }
}

async function verifyPackagedRecordingImport(win) {
  return win.webContents.executeJavaScript(`
    (async () => {
      const api = 'http://127.0.0.1:8080/api/face-impact/recordings';
      const headers = { 'X-OpenFlight-Recording': '1', 'Content-Type': 'application/json' };
      const response = await fetch(api + '/fixtures', { method: 'POST', headers, body: '{"case":"contact"}' });
      if (!response.ok) throw new Error('Packaged recording receipt creation failed');
      const { digest } = await response.json();
      const zip = await fetch(api + '/' + digest, { headers });
      if (!zip.ok) throw new Error('Packaged sample ZIP unavailable');
      const panel = document.querySelector('[aria-label="Recorded synthetic captures"]');
      panel.querySelector('summary').click();
      const findButton = (label) => [...panel.querySelectorAll('button')].find((item) => item.textContent.trim() === label);
      const wait = async (predicate, message) => {
        for (let attempt = 0; attempt < 100; attempt++) {
          if (predicate()) return;
          await new Promise((resolve) => setTimeout(resolve, 100));
        }
        throw new Error(message + ': ' + (panel.querySelector('[role="alert"]')?.textContent || 'timeout'));
      };
      const input = panel.querySelector('input[type="file"]');
      await wait(() => !input.disabled, 'Recording picker unavailable');
      const files = new DataTransfer();
      files.items.add(new File([await zip.blob()], 'fixture.zip', { type: 'application/zip' }));
      input.files = files.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
      await wait(() => !findButton('Import recording').disabled, 'Import action unavailable');
      findButton('Import recording').click();
      await wait(() => panel.textContent.includes('Independent synthetic receipt matched'), 'Receipt did not match');
      findButton('Replay recording').click();
      await wait(() => panel.textContent.includes('Synthetic replay accepted and saved'), 'Replay did not save');
      panel.scrollIntoView({ block: 'start' });
      await new Promise(requestAnimationFrame);
      return digest;
    })()
  `);
}

async function runDashboardSmoke(win) {
  const expectsBackend = process.env.OPENFLIGHT_GATE11_EXPECT_BACKEND === '1';
  const expectsSavedSession = process.env.OPENFLIGHT_GATE11_EXPECT_SAVED_SESSION === '1';
  const expectsRejectedShot = process.env.OPENFLIGHT_GATE11_EXPECT_REJECTED_SHOT === '1';
  const closeMode = process.env.OPENFLIGHT_GATE11_CLOSE_MODE ?? 'internal';
  const resultPath = process.env.OPENFLIGHT_GATE11_RESULT;
  const usbFixture = process.env.OPENFLIGHT_GATE11_USB_FIXTURE === '1';
  try {
    if (backendReady !== expectsBackend) {
      throw new Error(`Expected mock backend ready=${expectsBackend}, got ${backendReady}`);
    }
    const result = await win.webContents.executeJavaScript(`
      (async (expectsBackend, expectsSavedSession, expectsRejectedShot, usbFixture) => {
        const waitFor = async (predicate, message) => {
          for (let attempt = 0; attempt < 100; attempt++) {
            const value = predicate();
            if (value) return value;
            await new Promise((resolve) => setTimeout(resolve, 100));
          }
          throw new Error(message);
        };
        const dashboard = await waitFor(() => document.querySelector('[aria-label="Face Impact workspace"]'),
          'Desktop workspace did not open by default');
        const nav = await waitFor(() => dashboard.querySelector('[aria-label="Face Impact navigation"]'),
          'Desktop navigation not rendered');
        const pageGroups = {
          live: 'live', history: 'records', stats: 'stats', replay: 'records', camera: 'settings',
          vision: 'settings', calibration: 'settings', players: 'players', clubs: 'clubs',
          studio: 'clubs', settings: 'settings', recording: 'settings', diagnostics: 'settings',
        };
        const defaultPages = {
          live: 'live', stats: 'stats', records: 'history', clubs: 'clubs', players: 'players', settings: 'settings',
        };
        const pages = Object.keys(pageGroups);
        const groups = Object.keys(defaultPages);
        const groupButton = (group) => nav.querySelector('button[data-impact-group="' + group + '"]');
        const sectionNav = () => dashboard.querySelector('[aria-label="Face Impact section"]');
        const pageButton = (page) => sectionNav()?.querySelector('button[data-impact-page="' + page + '"]');
        const visible = (element) => element?.getClientRects().length > 0;
        const accessible = (button) => visible(button) && button.innerText.trim() && !button.disabled;
        const pageHeading = () => [...dashboard.querySelectorAll('h1')].find(visible);
        const navigate = async (page, previousTitle) => {
          const group = pageGroups[page];
          const primary = groupButton(group);
          if (!accessible(primary)) throw new Error('Missing accessible primary navigation button: ' + group);
          if (primary.getAttribute('aria-current') !== 'page' || defaultPages[group] === page) primary.click();
          if (defaultPages[group] !== page) {
            const secondary = await waitFor(() => {
              const button = pageButton(page);
              return accessible(button) && button;
            }, 'Missing accessible secondary navigation button: ' + page);
            secondary.click();
          }
          return waitFor(() => {
            const heading = pageHeading();
            if (nav.querySelectorAll('button[aria-current="page"]').length !== 1 ||
                primary.getAttribute('aria-current') !== 'page' ||
                dashboard.dataset.activePage !== page || !heading) return false;
            if (sectionNav() && (sectionNav().querySelectorAll('button[aria-current="page"]').length !== 1 ||
                pageButton(page)?.getAttribute('aria-current') !== 'page')) return false;
            const title = heading.textContent.trim();
            return title && title !== previousTitle && title;
          }, 'Navigation did not expose a distinct desktop page heading: ' + page);
        };
        if (groupButton('live')?.getAttribute('aria-current') !== 'page' || dashboard.dataset.activePage !== 'live' ||
            nav.querySelectorAll('button[data-impact-group]').length !== groups.length) {
          throw new Error('Desktop must start in Live training with exactly six primary menu groups');
        }
        await waitFor(pageHeading, 'Live training heading unavailable');
        if (dashboard.querySelector('[aria-label="Club Studio"]')) {
          throw new Error('Optional Club Studio mounted before it was opened');
        }
        const titles = [pageHeading().textContent.trim()];
        let coloredPly = false;
        for (const page of pages.slice(1)) {
          titles.push(await navigate(page, titles.at(-1)));
          if (page === 'studio') {
            const studio = await waitFor(() => {
              const section = dashboard.querySelector('[aria-label="Club Studio"]');
              return visible(section) && section;
            }, 'Packaged optional Club Studio did not load when opened');
            if (expectsBackend && !expectsSavedSession && !usbFixture) {
              studio.open = true;
              const picker = studio.querySelector('input[type="file"]');
              const ply = [
                'ply', 'format ascii 1.0', 'element vertex 3', 'property float x', 'property float y',
                'property float z', 'property uchar red', 'property uchar green', 'property uchar blue',
                'element face 1', 'property list uchar int vertex_indices', 'end_header',
                '0 0 0 214 126 36', '3 0 0 214 126 36', '0 2 0 214 126 36', '3 0 1 2', '',
              ].join(String.fromCharCode(10));
              const transfer = new DataTransfer();
              transfer.items.add(new File([ply], 'synthetic-packaged-colors.ply', {type: 'application/octet-stream'}));
              picker.files = transfer.files;
              picker.dispatchEvent(new Event('change', {bubbles: true}));
              await waitFor(() => studio.querySelector('svg polygon[fill="rgb(214, 126, 36)"]'),
                'Packaged original PLY colors did not render');
              const checkbox = [...studio.querySelectorAll('label')].find((label) =>
                label.textContent.includes('Show source vertex colors'))?.querySelector('input');
              if (!checkbox?.checked) throw new Error('Packaged PLY color toggle unavailable');
              checkbox.click();
              await waitFor(() => studio.querySelector('svg polygon[fill="#22547e"]'),
                'Packaged PLY neutral view did not render');
              coloredPly = true;
            }
          }
        }
        if (new Set(titles).size !== pages.length) throw new Error('Desktop page headings were not unique');
        if (expectsBackend) {
          await waitFor(() => document.querySelector('[aria-label="Server connected"]'),
            'Packaged renderer did not connect to the mock backend');
        }
        await navigate('camera');
        const preview = await waitFor(() => {
          const cameraPreview = dashboard.querySelector('[aria-label="USB camera preview"]');
          return visible(cameraPreview) && cameraPreview;
        }, 'Camera page did not expose the USB preview');
        let cameraStatus = expectsBackend ? 'Camera: disabled' : 'Camera: offline';
        if (usbFixture) {
          const control = async (action) => {
            const response = await fetch('http://127.0.0.1:8080/api/test/usb-camera/' + action, {
              method: 'POST',
              headers: { 'X-OpenFlight-Smoke': 'usb-fixture' },
            });
            if (!response.ok) throw new Error('USB fixture action failed: ' + action);
            return response.json();
          };
          const width = () => preview.querySelector('img')?.naturalWidth;
          await waitFor(() => width() === 96, 'Expected delivered USB fixture preview at 96 pixels');
          const capture = await control('trigger');
          if (JSON.stringify(capture.frame_sizes) !== '[[96,64],[96,64]]' ||
              !capture.host_clock_aliases.every(Boolean) ||
              capture.rejection !== 'independent sensor timestamp unavailable') {
            throw new Error('USB trigger lost raster or timing provenance');
          }
          await control('disconnect');
          await waitFor(() => !width() && preview.textContent.includes('disconnected'),
            'USB fixture disconnect did not clear preview');
          if (!(await control('restart')).previous_handle_released) {
            throw new Error('USB fixture reopened without releasing the old handle');
          }
          await waitFor(() => width() === 80 && !preview.querySelector('[role="alert"]'),
            'USB fixture recovery did not deliver the new raster');
          if (!preview.textContent.includes('Calibration profile incompatible with camera mode')) {
            throw new Error('USB fixture did not report incompatible calibration');
          }
          cameraStatus = 'Camera: recovered USB fixture';
          const recovered = await control('trigger');
          if (JSON.stringify(recovered.frame_sizes) !== '[[80,48],[80,48]]') {
            throw new Error('USB fixture recovery retained a stale raster');
          }
        } else {
          await waitFor(() => preview?.textContent.includes(cameraStatus), 'Expected ' + cameraStatus);
        }
        await navigate('live');
        if (dashboard.querySelector('[aria-label="Conditional live Face Impact"]') ||
            !dashboard.innerText.includes('No measured impacts yet')) {
          throw new Error('Live training showed an impact without qualified measurements');
        }
        await navigate('diagnostics');
        const marker = () => dashboard.querySelector('[data-testid="synthetic-impact-marker"]');
        if (expectsBackend) {
          await waitFor(() => visible(marker()), 'Mock backend did not render a visible synthetic impact marker');
          await navigate('replay');
          const review = dashboard.querySelector('[aria-label="Offline synthetic impact review"]');
          if (!visible(review)) throw new Error('Replay page did not expose the offline review');
          const button = (label) => Array.from(review?.querySelectorAll('button') ?? [])
            .find((item) => item.textContent === label);
          if (expectsSavedSession) {
            review.querySelector('details').open = true;
            const load = await waitFor(() => {
              const item = button('Load session');
              return item && !item.disabled && item;
            }, 'Saved synthetic session did not survive backend restart');
            load.click();
          } else {
            const replay = button('Run synthetic replay');
            if (!replay) throw new Error('Offline replay button not rendered');
            replay.click();
            await waitFor(() => !replay.disabled &&
              review.textContent.includes('Saved shots 1 · Accepted 1 · Rejected 0'),
              'First replay did not update the saved analysis');
            replay.click();
          }
          if (expectsRejectedShot) {
            await waitFor(() => review.textContent.includes('REJECTED:'),
              'Rejected evidence did not survive backend loss');
            if (review.querySelector('[data-testid="synthetic-impact-marker"]')) {
              throw new Error('Restored rejected evidence displayed an impact marker');
            }
            Array.from(review.querySelectorAll('button'))
              .find((item) => item.textContent.includes('synthetic-contact'))?.click();
          }
          await waitFor(() => review.textContent.includes(
            expectsSavedSession ? 'Loaded from saved session' : 'Received from Python replay') &&
            review.textContent.includes('Selected shot: synthetic-contact') &&
            review.querySelector('[data-testid="synthetic-impact-marker"]'),
            'Mock backend did not deliver offline raster evidence');
          const analysis = await waitFor(() => {
            const section = review.querySelector('[aria-label="Saved synthetic session analysis"]');
            const summary = expectsRejectedShot
              ? 'Saved shots 3 · Accepted 2 · Rejected 1'
              : 'Saved shots 2 · Accepted 2 · Rejected 0';
            return section?.textContent.includes(summary) &&
              section.textContent.includes('Spread (standard deviation) X 0.00 mm · Y 0.00 mm') && section;
          }, 'Repeated shots and their statistics did not render');
          if (!expectsSavedSession) {
            const replay = button('Run synthetic replay');
            const select = review.querySelector('select');
            for (const [fixture, reason] of [
              ['invalid-frame', 'Synthetic capture rejected'],
              ['missing-markers', 'Synthetic marker or geometry analysis rejected'],
            ]) {
              select.value = fixture;
              select.dispatchEvent(new Event('change', { bubbles: true }));
              await new Promise((resolve) => requestAnimationFrame(resolve));
              replay.click();
              await waitFor(() => review.querySelector('[role="alert"]')?.textContent === reason,
                'Packaged backend did not reject ' + fixture);
              if (!review.textContent.includes('OFFLINE RESULTS: 2 · SYNTHETIC ACCEPTED: 2')) {
                throw new Error('Rejected capture changed the saved shot count');
              }
            }
          }
          analysis.querySelector('details').open = true;
          analysis.scrollIntoView({ block: 'start' });
        } else {
          await waitFor(() => dashboard.textContent.includes('OpenFlight backend is disconnected'),
            'UI did not report the disconnected backend');
          if (marker()) throw new Error('Disconnected workspace displayed a synthetic marker');
          await navigate('live');
        }
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        return { ok: true, groups: groups.length, pages: pages.length, backend_ready: expectsBackend, usb_fixture: usbFixture,
          camera: cameraStatus, restored_session: expectsSavedSession, colored_ply_checked: coloredPly };
      })(${JSON.stringify(expectsBackend)}, ${JSON.stringify(expectsSavedSession)}, ${JSON.stringify(expectsRejectedShot)}, ${JSON.stringify(usbFixture)})
    `);
    if (expectsSavedSession) {
      await verifySessionDownload(win, join(dirname(resultPath), 'exported-session-' + basename(resultPath)), expectsRejectedShot);
    }
    result.exported_session = expectsSavedSession;
    result.reconnected = expectsBackend && !expectsSavedSession;
    if (result.reconnected) await verifyRendererReconnect(win);
    if (expectsRejectedShot) {
      const digest = await verifyPackagedRecordingImport(win);
      await verifyRendererReconnect(win);
      result.recording_import = await win.webContents.executeJavaScript(`
        (async () => {
          const response = await fetch('http://127.0.0.1:8080/api/face-impact/recordings', {
            headers: { 'X-OpenFlight-Recording': '1' },
          });
          if (!response.ok) return false;
          const { recordings } = await response.json();
          return recordings.some((item) => item.zip_sha === ${JSON.stringify(digest)});
        })()
      `);
      if (!result.recording_import) throw new Error('Imported recording was lost after backend restart');
    }
    if (expectsBackend && !expectsSavedSession && !usbFixture) {
      result.original_zip_import = await win.webContents.executeJavaScript(`
        (async () => {
          const endpoint = 'http://127.0.0.1:8080/api/face-impact/camera-setup/';
          const call = (action, body) => fetch(endpoint + action, {
            method: 'POST', headers: { 'Content-Type': 'application/json', 'X-OpenFlight-Camera-Setup': '1' },
            body: JSON.stringify(body),
          });
          const inventory = await call('inventory', {});
          if (!inventory.ok || !Array.isArray((await inventory.json()).devices)) {
            throw new Error('Packaged Windows PnP inventory unavailable');
          }
          document.querySelector('[aria-label="Face Impact navigation"] button[data-impact-group="settings"]').click();
          const cameraButton = () => document.querySelector('[aria-label="Face Impact section"] button[data-impact-page="camera"]');
          for (let attempt = 0; attempt < 100 && !cameraButton(); attempt++) {
            await new Promise(resolve => setTimeout(resolve, 100));
          }
          if (!cameraButton()) throw new Error('Camera submenu unavailable');
          cameraButton().click();
          const cameraSetup = () => {
            const panel = document.querySelector('[aria-label="Face Impact camera setup"]');
            return panel?.getClientRects().length > 0 && panel;
          };
          for (let attempt = 0; attempt < 100 && !cameraSetup(); attempt++) {
            await new Promise(resolve => setTimeout(resolve, 100));
          }
          const setup = cameraSetup();
          if (!setup) throw new Error('Camera submenu did not expose camera setup');
          const summary = setup.querySelector(':scope > summary');
          if (summary?.parentElement instanceof HTMLDetailsElement && !summary.parentElement.open) summary.click();
          const start = [...setup.querySelectorAll('button')].find(button => button.textContent.trim() === 'Start or reconnect fixture');
          start.click();
          for (let attempt = 0; attempt < 100; attempt++) {
            if (setup.textContent.includes('320 × 200') && setup.textContent.includes('fixture · fixture_match')) {
              const status = await (await fetch('http://127.0.0.1:8080/api/camera/usb/status')).json();
              if (status.capture_diagnostics?.buffer.history_frames < 18) {
                await new Promise(resolve => setTimeout(resolve, 100));
                continue;
              }
              const response = await call('record', { pre_frames: 18, post_frames: 20 });
              if (!response.ok || response.headers.get('X-OpenFlight-Exported-Frames') !== '38' ||
                  (await response.blob()).size < 1000) {
                throw new Error('Packaged 38-frame diagnostic ZIP unavailable');
              }
              const cameraStatus = async () =>
                (await (await fetch('http://127.0.0.1:8080/api/camera/usb/status')).json()).capture_diagnostics;
              for (let poll = 0; poll < 40 && (await cameraStatus())?.buffer.history_frames < 20; poll++) {
                await new Promise(resolve => setTimeout(resolve, 50));
              }
              const clubPreview = await call('live-club-preview', {
                identity: 'fixture:camera-setup-v1', mode: null, marker_threshold: 100,
              });
              const preview = await clubPreview.json();
              if (!clubPreview.ok || preview.width !== 320 || preview.height !== 200 ||
                  preview.count !== 0 || !preview.jpeg_base64) {
                throw new Error('Packaged Club Library source snapshot unavailable');
              }
              const diagnostics = await call('record', {
                pre_frames: 20, post_frames: 20, include_trigger_frame: true,
              });
              if (!diagnostics.ok || diagnostics.headers.get('X-OpenFlight-Exported-Frames') !== '41' ||
                  (await diagnostics.blob()).size < 1000) {
                throw new Error('Packaged 20 + trigger + 20 diagnostic ZIP unavailable');
              }
              const recordingResponse = await call('continuous-start', { seconds: 1, countdown: 0 });
              if (!recordingResponse.ok) {
                const failure = await recordingResponse.json().catch(() => null);
                const detail = typeof failure?.error === 'string'
                  ? failure.error.slice(0, 240) : 'no JSON error from the local service';
                throw new Error('Packaged continuous recording did not start (HTTP ' +
                  recordingResponse.status + '): ' + detail);
              }
              const { id } = await recordingResponse.json();
              let completed = false;
              for (let poll = 0; poll < 40; poll++) {
                const state = await (await call('continuous-status', {})).json();
                if (state.recording?.state === 'complete') {
                  completed = state.recording.written > 0;
                  break;
                }
                if (state.recording?.state === 'partial') break;
                await new Promise(resolve => setTimeout(resolve, 100));
              }
              if (!completed) throw new Error('Packaged continuous recording did not finish');
              const replay = await call('continuous-frame', { id, index: 0 });
              if (!replay.ok || replay.headers.get('Content-Type') !== 'image/png') {
                throw new Error('Packaged recording replay unavailable');
              }
              const analysisResponse = await call('continuous-analyze', {
                id, threshold: 220, minimum_area: 200, marker_count: 4
              });
              if (!analysisResponse.ok) throw new Error('Packaged recording analysis unavailable');
              const report = await analysisResponse.json();
              if (report.validation_status !== 'uncalibrated_diagnostic' ||
                  report.indexed < 3 || report.departure_candidate_index !== null) {
                throw new Error('Unexpected packaged offline observation report');
              }
              const original = await call('continuous-open', { id });
              if (!original.ok) throw new Error('Packaged original recording is unavailable');
              const originalManifest = await original.json();
              const exportResponse = await call('continuous-export', { id, first: 1, last: 2 });
              if (!exportResponse.ok) throw new Error('Packaged original interval export failed');
              const ticket = await exportResponse.json();
              const prefix = '/api/face-impact/camera-setup/continuous-download/';
              if (typeof ticket.download !== 'string' || !ticket.download.startsWith(prefix) ||
                  !/^[a-zA-Z0-9_-]+$/.test(ticket.download.slice(prefix.length))) {
                throw new Error('Packaged recording export did not return a local ticket');
              }
              const archive = await fetch('http://127.0.0.1:8080' + ticket.download);
              if (!archive.ok) throw new Error('Packaged original ZIP download failed');
              const reimport = await fetch(endpoint + 'continuous-original-import', {
                method: 'POST', headers: { 'Content-Type': 'application/zip', 'X-OpenFlight-Camera-Setup': '1' },
                body: await archive.blob(),
              });
              if (!reimport.ok) {
                const failure = await reimport.json().catch(() => null);
                throw new Error('Packaged original ZIP import failed: ' + (failure?.error ?? reimport.status));
              }
              const copied = await reimport.json();
              const openedCopy = await call('continuous-open', { id: copied.recording_id });
              if (!openedCopy.ok) throw new Error('Packaged copied original could not be opened');
              const copy = await openedCopy.json();
              if (copied.recording_id === id || copy.source !== 'imported_original_replay' ||
                  copy.physically_validated !== false || copy.frames.length !== 2 ||
                  !copy.frames.every((row, i) => row.original_export_frame_index === i + 1 &&
                    row.sha256 === originalManifest.frames[i + 1].sha256)) {
                throw new Error('Packaged original ZIP round trip did not preserve the source frame hashes');
              }
              const stopped = await call('stop', {});
              if (!stopped.ok) throw new Error('Packaged fixture did not stop');
              return true;
            }
            await new Promise(resolve => setTimeout(resolve, 100));
          }
          throw new Error('Packaged camera setup did not deliver fixture frames');
        })()
      `);
    }
    const shot = await win.webContents.capturePage();
    const { width, height } = shot.getSize();
    if (width < 800 || height < 400) {
      throw new Error(`Dashboard capture has invalid dimensions ${width}x${height}`);
    }
    writeFileSync(process.env.OPENFLIGHT_GATE11_SCREENSHOT, shot.toPNG());
    if (closeMode === 'backend-loss') {
      await replayBeforeBackendLoss(win);
      // This scenario exercises exit while the owned backend is already down.
      backendRecoveryEnabled = false;
      backendChild.kill('SIGKILL');
      await waitForRendererDisconnect(win);
    }
    smokeResult = { ...result, close_mode: closeMode, restored_rejection: expectsRejectedShot };
    writeFileSync(resultPath, JSON.stringify(smokeResult));
    if (closeMode === 'window') {
      win.close();
    } else {
      await win.webContents.executeJavaScript(`
        (async () => {
          document.querySelector('[aria-label="Face Impact navigation"] button[data-impact-group="settings"]').click();
          for (let attempt = 0; attempt < 100; attempt++) {
            const exit = document.querySelector('.panel-footer__power');
            if (exit?.getClientRects().length) {
              exit.click();
              break;
            }
            await new Promise((resolve) => setTimeout(resolve, 100));
          }
          for (let attempt = 0; attempt < 100; attempt++) {
            const confirm = document.querySelector('.shutdown-dialog__confirm');
            if (confirm) {
              confirm.click();
              return;
            }
            await new Promise((resolve) => setTimeout(resolve, 100));
          }
          throw new Error('In-app shutdown confirmation did not render');
        })()
      `);
    }
  } catch (error) {
    // IPC can destroy the renderer while its confirmation script returns.
    if (smokeResult && (quitting || win.isDestroyed())) return;
    smokeResult = null;
    writeFileSync(resultPath, JSON.stringify({ ok: false, error: String(error) }));
    app.quit();
  }
}

async function verifyRendererReconnect(win) {
  const expectConnection = (message) => win.webContents.executeJavaScript(`
    (async () => {
      const status = document.querySelector('[aria-label="Replay connection"]');
      for (let attempt = 0; attempt < 150; attempt++) {
        if (status.textContent === ${JSON.stringify(message)}) return;
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      throw new Error('Expected Socket.IO state: ' + ${JSON.stringify(message)});
    })()
  `);
  const crashed = backendChild;
  const disconnected = expectConnection('Synthetic replay requires a backend connection');
  crashed.kill('SIGKILL');
  await disconnected;
  await expectConnection('Python backend connected for replay');
  // The renderer can reconnect before Electron's next independent health probe.
  const newBackendReady = await waitForBackendReady({
    probe: async () => backendReady && backendChild !== crashed &&
      backendChild.openFlightInstance !== crashed.openFlightInstance,
    isRunning: () => !quitting,
    attempts: 30,
    delayMs: 100,
  });
  if (!newBackendReady) throw new Error('Owned backend did not recover with a new process identity');
}

function replayBeforeBackendLoss(win) {
  return win.webContents.executeJavaScript(`
    (async () => {
      const review = document.querySelector('[aria-label="Offline synthetic impact review"]');
      const select = review.querySelector('select');
      select.value = 'missing-ball';
      select.dispatchEvent(new Event('change', { bubbles: true }));
      const replay = Array.from(review.querySelectorAll('button'))
        .find((button) => button.textContent === 'Run synthetic replay');
      replay.click();
      for (let attempt = 0; attempt < 100; attempt++) {
        if (review.textContent.includes('Selected shot: synthetic-missing-ball') &&
            review.textContent.includes('REJECTED:') && !replay.disabled) return;
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      throw new Error('Rejected replay was not committed before backend loss');
    })()
  `);
}

function waitForRendererDisconnect(win) {
  return win.webContents.executeJavaScript(`
    (async () => {
      const review = document.querySelector('[aria-label="Offline synthetic impact review"]');
      for (let attempt = 0; attempt < 100; attempt++) {
        if (review.querySelector('[aria-label="Replay connection"]').textContent.includes('requires a backend connection') &&
            review.textContent.includes('OFFLINE RESULTS: 3 · SYNTHETIC ACCEPTED: 2')) return;
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      throw new Error('Backend loss did not update the connection status while retaining replay evidence');
    })()
  `);
}

function createWindow() {
  const win = new BrowserWindow({
    kiosk: true,
    fullscreen: true,
    autoHideMenuBar: true,
    backgroundColor: '#000000',
    webPreferences: {
      contextIsolation: true,
      sandbox: true,
      ...(portable && {
        preload: fileURLToPath(new URL('./desktopPreload.cjs', import.meta.url)),
      }),
    },
  });

  if (portable) {
    win.webContents.session.webRequest.onBeforeSendHeaders(
      { urls: ['http://127.0.0.1:8080/api/face-impact/camera-setup/*', 'http://127.0.0.1:8080/api/camera/preview.jpg*'] },
      (details, callback) => {
        if (details.webContentsId === win.webContents.id && win.webContents.getURL() === portableIndex.href) {
          details.requestHeaders['X-OpenFlight-Physical-Camera'] = cameraToken;
        }
        callback({ requestHeaders: details.requestHeaders });
      },
    );
  }
  win.setMenuBarVisibility(false);
  // The kiosk shell only ever shows the OpenFlight UI itself; deny any
  // attempt (e.g. target="_blank" links) to pop a second window.
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  if (process.env.OPENFLIGHT_GATE11_SMOKE === '1') {
    win.webContents.once('did-finish-load', () => void runDashboardSmoke(win));
  }
  if (portable) {
    const isLocalRenderer = (event) => event.sender === win.webContents &&
      event.senderFrame === win.webContents.mainFrame && event.senderFrame?.url === portableIndex.href;
    const quitFromRenderer = (event) => {
      if (isLocalRenderer(event)) app.quit();
    };
    const availability = (event) => {
      // Preload asks before navigation commits the file URL. Expose only
      // availability to the owning top-frame, not diagnostics or other data.
      event.returnValue = event.sender === win.webContents &&
        event.senderFrame === win.webContents.mainFrame && backendReady;
    };
    ipcMain.on('openflight:quit', quitFromRenderer);
    ipcMain.on('openflight:backend-ready', availability);
    ipcMain.handle('openflight:backend-startup', (event) =>
      isLocalRenderer(event) ? { ...startup, backendGeneration } : null);
    ipcMain.handle('openflight:export-startup-diagnostics', async (event) => {
      if (!isLocalRenderer(event)) return 'unavailable';
      try {
        if (!existsSync(startupLogPath())) return 'unavailable';
        const selected = await dialog.showSaveDialog(win, {
          defaultPath: 'OpenFlight-backend-startup.jsonl',
          filters: [{ name: 'Startup diagnostics', extensions: ['jsonl'] }],
        });
        if (selected.canceled || !selected.filePath) return 'cancelled';
        writeFileSync(selected.filePath, readFileSync(startupLogPath()));
        return 'saved';
      } catch {
        return 'unavailable';
      }
    });
    win.once('closed', () => {
      ipcMain.removeListener('openflight:quit', quitFromRenderer);
      ipcMain.removeListener('openflight:backend-ready', availability);
      ipcMain.removeHandler('openflight:export-startup-diagnostics');
      ipcMain.removeHandler('openflight:backend-startup');
    });
    if (!backendReady) waitingForInitialBackendWindow = win;
    void win.loadFile(fileURLToPath(portableIndex)).catch(() => {});
  } else {
    win.loadURL(targetUrl);
  }

  if (portable) {
    win.on('close', routeDesktopWindowClose({
      isQuitting: () => quitting,
      quit: () => app.quit(),
    }));
  }
}

app.whenReady().then(async () => {
  const launch = launchOptInBackend();
  const packagedSmoke = process.env.OPENFLIGHT_GATE11_SMOKE === '1';
  if (!quitting && !packagedSmoke) createWindow();
  await launch;
  if (quitting) return;
  if (packagedSmoke) createWindow();
  else if (backendReady) await reloadInitialBackendWindow();
  if (!backendReady) await retryIfStartupFailed();
});

app.on('before-quit', (event) => {
  if (backendStopped) return;
  const child = backendChild;
  if (quitting) {
    if (child) event.preventDefault();
    return;
  }
  quitting = true;
  clearTimeout(backendRestartTimer);
  if (!child) return;

  const failedQuit = (error) => {
    logStartup('desktop-quit-error', { message: String(error) });
    console.error('Could not stop the owned OpenFlight backend', error);
    app.exit(1);
  };
  const emitShutdownEvidence = (outcome, desktopExitMode = 'pending') => {
    if (!smokeResult) return;
    writeFileSync(process.env.OPENFLIGHT_GATE11_RESULT, JSON.stringify({
      ...smokeResult, backend_shutdown: outcome, backend_pid: child.pid,
      desktop_exit_fallback: desktopExitMode === 'fallback', desktop_exit_mode: desktopExitMode,
    }));
  };
  const portableWindows = portable && process.platform === 'win32';
  const exerciseExitFallback = process.env.OPENFLIGHT_GATE11_SMOKE === '1' &&
    process.env.OPENFLIGHT_GATE11_TEST_EXIT_FALLBACK === '1';
  try {
    void finishOwnedBackendBeforeQuit(child, event, {
      deferDeadChild: portableWindows,
      finalize(outcome) {
        backendStopped = outcome !== 'timeout';
        logStartup('owned-backend-quit-complete', { outcome });
        emitShutdownEvidence(outcome);
      },
      resume(outcome) {
        if (outcome === 'timeout') { app.exit(1); return; }
        if (!portableWindows) { app.quit(); return; }
        // A second Chromium quit sequence can stall after its owned backend
        // already exited. Flush saved renderer preferences, then finish the
        // Windows app on this fresh loop turn without a second quit sequence.
        try {
          for (const window of BrowserWindow.getAllWindows()) window.webContents.session.flushStorageData();
        } catch (error) {
          logStartup('desktop-storage-flush-error', { message: String(error) });
        }
        void armWindowsExitGuard({
          guardPath: join(process.resourcesPath, 'backend', '_internal', 'face_impact_exit_guard.exe'),
          imagePath: app.getPath('exe'), logPath: startupLogPath(),
          onFailure: (message) => logStartup('desktop-exit-guard-launch-error', { message }),
        }).then((armed) => {
          logStartup('desktop-exit-guard', { armed, outcome });
          if (!armed) armDesktopExitFallback(outcome, { onDeadline: () => app.exit(0) });
          if (exerciseExitFallback && armed) {
            emitShutdownEvidence(outcome, 'fallback');
            // Reproduce a blocked Electron main loop, not merely a skipped quit.
            Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 15000);
          }
          logStartup('desktop-exit-after-backend-release', { outcome });
          try {
            emitShutdownEvidence(outcome, 'explicit');
          } finally {
            app.exit(0);
          }
        }).catch(failedQuit);
      },
    })?.catch(failedQuit);
  } catch (error) {
    failedQuit(error);
  }
});

app.on('window-all-closed', () => {
  app.quit();
});
