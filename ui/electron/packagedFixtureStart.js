// Serialized into the packaged smoke renderer; keep dependencies explicit.
export async function startPackagedCameraFixture({ findSetup, readStatus, pause, attempts = 100 }) {
  let buttonState = 'missing';
  let clicked = false;
  for (let attempt = 0; attempt < attempts; attempt++) {
    const button = Array.from(findSetup()?.querySelectorAll('button') ?? []).find(
      (candidate) => candidate.textContent?.trim() === 'Start or reconnect fixture'
    );
    buttonState = !button ? 'missing' : button.disabled ? 'disabled' :
      !button.getClientRects().length ? 'hidden' : 'enabled';
    if (buttonState === 'enabled') {
      button.click();
      clicked = true;
      break;
    }
    await pause();
  }
  if (!clicked) throw new Error('Packaged camera fixture start control is ' + buttonState);

  let summary;
  for (let attempt = 0; attempt < attempts; attempt++) {
    const rendered = findSetup()?.textContent ?? '';
    const status = await readStatus().catch(() => null);
    const identity = status?.identity;
    const history = status?.capture_diagnostics?.buffer?.history_frames;
    const size = status?.delivered_size;
    summary = {
      rendererDimensions: rendered.includes('320 × 200'),
      rendererFixture: rendered.includes('fixture · fixture_match'),
      backendState: ['running', 'starting', 'stopped', 'error', 'disabled'].includes(status?.state)
        ? status.state : 'unavailable',
      identityMatched: identity?.opened === 'fixture:camera-setup-v1' &&
        identity?.backend === 'fixture' && identity?.status === 'fixture_match',
      dimensionsMatched: Array.isArray(size) && size.length === 2 && size[0] === 320 && size[1] === 200,
      historyFrames: Number.isSafeInteger(history) ? history : null,
    };
    if (summary.rendererDimensions && summary.rendererFixture && status?.enabled === true &&
        summary.backendState === 'running' && summary.identityMatched && summary.dimensionsMatched &&
        summary.historyFrames !== null && summary.historyFrames >= 18) return status;
    await pause();
  }
  throw new Error('Packaged camera setup did not deliver fixture frames: ' + JSON.stringify(summary));
}
