type RecordedCamera = {
  id: string;
  identity?: { opened?: string };
  mode: Record<string, unknown>;
};

export function savedContactOptics(raw: string | undefined, recording: RecordedCamera) {
  if (!raw || new TextEncoder().encode(raw).length > 64 * 1024 || !recording.identity?.opened) return null;
  try {
    const candidate = JSON.parse(raw);
    if (
      candidate?.schema !== 'openflight-real-shot-calibration-candidate-v1' ||
      candidate.camera_identity !== recording.identity.opened ||
      typeof candidate.recording_id !== 'string' ||
      !candidate.recording_id.trim() ||
      candidate.recording_id === recording.id ||
      typeof candidate.candidate_sha256 !== 'string' ||
      !/^[0-9a-f]{64}$/.test(candidate.candidate_sha256) ||
      !candidate.mode ||
      Object.keys(candidate.mode).length !== Object.keys(recording.mode).length ||
      !Object.entries(recording.mode).every(
        ([key, value]) => Object.hasOwn(candidate.mode, key) && candidate.mode[key] === value
      )
    )
      return null;
    return { raw, digest: candidate.candidate_sha256 as string };
  } catch {
    return null;
  }
}
