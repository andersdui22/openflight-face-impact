import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { SavedLiveContactEvidence, type SavedContactEvidence } from './SavedLiveContactEvidence';

const endpoint = {
  frame_index: 10,
  frame_state: 'distinct_original',
  ball_localization: 'configured',
  marker_evidence: null,
} as const;

it('shows gap evidence without calling an ambiguous or duplicate image a missing exposure', () => {
  const evidence: SavedContactEvidence = {
    schema: 'openflight-live-contact-evidence-v1',
    metric_profile_ready: false,
    endpoints: [endpoint, { ...endpoint, frame_index: 14 }],
    intervening_frames: {
      count: 3,
      truncated: false,
      rows: [
        { ...endpoint, frame_index: 11, ball_localization: 'ambiguous' },
        { ...endpoint, frame_index: 12, frame_state: 'duplicate', ball_localization: 'unavailable' },
        { ...endpoint, frame_index: 13, frame_state: 'unavailable', ball_localization: 'unavailable' },
      ],
    },
  };
  const html = renderToStaticMarkup(<SavedLiveContactEvidence evidence={evidence} bracket={[10, 14]} />);
  expect(html).toContain('Frames between departure endpoints');
  expect(html).toMatch(/Distinct retained frame.*Ambiguous ball localization/);
  expect(html).toMatch(/Duplicate frame.*Ball localization unavailable/);
  expect(html).toMatch(/Frame evidence unavailable.*Ball localization unavailable/);
  expect(html).toContain('does not prove a missing exposure');
});
