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
        {
          ...endpoint,
          frame_index: 11,
          ball_localization: 'ambiguous',
          optical_review: {
            status: 'withheld',
            track_radius_px: 43,
            address_track_radius_px: 24,
            reason: 'No unambiguous original rim',
          },
        },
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
  expect(html).toContain('Original ball rim not corroborated: No unambiguous original rim.');
  expect(html).toMatch(/Detector patch radius: 43.*stationary detector radius: 24/);
});
