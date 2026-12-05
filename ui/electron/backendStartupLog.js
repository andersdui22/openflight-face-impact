import { appendFileSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const maxBytes = 64 * 1024;
const childCategories = [
  ['port-bind-rejected', /address already in use|winerror\s*10048|eaddrinuse/i],
  ['runtime-library-error', /failed to load python|dll load failed|module not found|modulenotfounderror|winerror\s*126/i],
  ['startup-traceback', /traceback \(most recent call last\)/i],
];

const startupStages = [
  'entry-reached', 'server-import-start', 'server-import-complete',
  'arguments-parsed', 'runtime-prepared', 'loopback-listen-start',
];

export function classifyBackendStages(text) {
  return startupStages.filter((stage) => text.includes('OPENFLIGHT_STARTUP_STAGE:' + stage));
}

export function classifyBackendOutput(text) {
  return childCategories.filter(([, pattern]) => pattern.test(text)).map(([category]) => category);
}

export function recordBackendStartup(path, event, details = {}) {
  const line = JSON.stringify({ at: new Date().toISOString(), event, ...details }) + '\n';
  mkdirSync(dirname(path), { recursive: true });
  let size = 0;
  try {
    size = statSync(path).size;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  if (size + Buffer.byteLength(line) > maxBytes) {
    let tail = readFileSync(path).subarray(-Math.floor(maxBytes / 2));
    tail = tail.subarray(tail.indexOf(10) + 1);
    writeFileSync(path, tail);
  }
  appendFileSync(path, line);
}
