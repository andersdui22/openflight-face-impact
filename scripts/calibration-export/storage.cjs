'use strict';

const {createHash} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const prefix = 'openflight.face-impact.';
const bagKey = prefix + 'player-club-profiles.v2';
const legacyKey = prefix + 'club-marker-profiles.v1';
const cameraKey = prefix + 'camera-identity';
const keys = new Set([bagKey, legacyKey, cameraKey, cameraKey + '.restore.v1',
  cameraKey + '.preferred-opt-out.v1']);
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex');
const isObject = (value) => !!value && typeof value === 'object' && !Array.isArray(value);
const own = (value, fields) => Object.fromEntries(fields.filter((key) => Object.hasOwn(value, key))
  .map((key) => [key, value[key]]));
const clubFields = ['id', 'playerId', 'club', 'reference_px', 'camera_identity', 'mode',
  'club_details', 'calibration_json', 'live_metric_setup', 'retained_live_measurements',
  'marker_geometry_review', 'studio_registration_candidate', 'recorded_surface_reviews'];

function allowedKey(key) {
  return keys.has(key) || key.startsWith(cameraKey + '.settings.') ||
    key.startsWith(cameraKey + '.profile.');
}

function clubRows(value, fields) {
  return Array.isArray(value) ? value.filter(isObject).map((row) => own(row, fields)) : [];
}

function selectedStorage(rows) {
  const values = {};
  for (const [key, value] of rows) {
    if (!allowedKey(key) || typeof value !== 'string' || value.length > 12 * 1024 * 1024) continue;
    if (key === bagKey) {
      let bag;
      try { bag = JSON.parse(value); } catch { continue; }
      if (!isObject(bag) || !Array.isArray(bag.profiles) || !Array.isArray(bag.players)) continue;
      values[key] = {...own(bag, ['schema']), players: clubRows(bag.players, ['id', 'name']),
        profiles: clubRows(bag.profiles, clubFields),
        uncalibrated: clubRows(bag.uncalibrated, ['id', 'playerId', 'club', 'club_details'])};
    } else if (key === legacyKey) {
      try { values[key] = clubRows(JSON.parse(value), clubFields); } catch { continue; }
    } else {
      try { values[key] = JSON.parse(value); } catch { values[key] = value; }
    }
  }
  return values;
}

function sourceCandidates(values) {
  const result = [];
  for (const row of [...(values[bagKey]?.profiles || []), ...(values[legacyKey] || [])]) {
    if (typeof row.calibration_json !== 'string') continue;
    let candidate;
    try { candidate = JSON.parse(row.calibration_json); } catch { continue; }
    if (candidate?.schema === 'openflight-real-shot-calibration-candidate-v1' &&
        candidate.optics?.camera_matrix && /^[\w-]{1,128}$/.test(candidate.recording_id ?? '')) {
      result.push(candidate);
    }
  }
  return result;
}

function writeJson(file, data) {
  fs.writeFileSync(file, JSON.stringify(data, null, 2) + '\n', {flag: 'wx'});
}

function safeInput(file, type) {
  const stats = fs.lstatSync(file, {throwIfNoEntry: false});
  return !!stats && !stats.isSymbolicLink() && (type === 'dir' ? stats.isDirectory() : stats.isFile());
}

function saveFitEvidence(base, candidate, output) {
  const dir = path.join(base, candidate.recording_id);
  if (!safeInput(base, 'dir') || !safeInput(dir, 'dir')) return null;
  const files = ['recording.json', 'frames.jsonl', 'frames.bin'].map((name) => path.join(dir, name));
  if (!files.every((file) => safeInput(file, 'file'))) return null;
  if (fs.statSync(files[0]).size > 128 * 1024 || fs.statSync(files[1]).size > 12 * 1024 * 1024) return null;
  const manifest = JSON.parse(fs.readFileSync(files[0], 'utf8'));
  if (manifest.schema !== 'openflight-continuous-v1' || manifest.id !== candidate.recording_id ||
      manifest.identity?.opened !== candidate.camera_identity ||
      !isObject(manifest.mode) || JSON.stringify(Object.entries(manifest.mode).sort()) !==
      JSON.stringify(Object.entries(candidate.mode || {}).sort()) ||
      (manifest.capture_purpose && manifest.capture_purpose !== 'optics_checkerboard')) return null;
  const requested = [...(candidate.fit_images || []).map((r) => ({...r, use: 'fit'})),
    ...(candidate.validation_images || []).map((r) => ({...r, use: 'validation'}))];
  if (!requested.length || requested.length > 100 || new Set(requested.map((r) => r.index)).size !== requested.length) return null;
  const rows = fs.readFileSync(files[1], 'utf8').trimEnd().split('\n').map((line) => JSON.parse(line));
  const shaEntries = [];
  const outputPayloads = [];
  const input = fs.openSync(files[2], 'r');
  try {
    const total = fs.fstatSync(input).size;
    for (const frame of requested) {
      const row = rows[frame.index];
      if (!row || row.index !== frame.index || row.sha256 !== frame.sha256 ||
          !Number.isSafeInteger(row.offset) || row.offset < 0 ||
          !Number.isSafeInteger(row.size) || row.size < 1 || row.size > 1920 * 1080 * 4 ||
          row.offset + row.size > total) return null;
      const bytes = Buffer.alloc(row.size);
      if (fs.readSync(input, bytes, 0, row.size, row.offset) !== row.size || hash(bytes) !== frame.sha256) return null;
      const name = `frame-${row.index}.raw`;
      shaEntries.push({...own(row, ['index', 'offset', 'size', 'sha256', 'host_timestamp_ns']), use: frame.use, file: name});
      outputPayloads.push([name, bytes]);
    }
  } finally { fs.closeSync(input); }
  fs.mkdirSync(output, {recursive: true});
  for (const [name, bytes] of outputPayloads) fs.writeFileSync(path.join(output, name), bytes, {flag: 'wx'});
  writeJson(path.join(output, 'frames.json'), {source: own(manifest,
    ['schema', 'id', 'source', 'mode', 'identity', 'capture_purpose', 'sampling', 'driver_controls', 'requested_fps',
      'exposure_mode', 'created_unix_ns']), frames: shaEntries});
  return shaEntries.length;
}

exports.allowedKey = allowedKey;
exports.bagKey = bagKey;
exports.selectedStorage = selectedStorage;
exports.sourceCandidates = sourceCandidates;
exports.saveFitEvidence = saveFitEvidence;
exports.writeJson = writeJson;
