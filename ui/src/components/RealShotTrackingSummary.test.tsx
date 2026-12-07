import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { RealShotTrackingSummary, type RealShotReport } from './RealShotTrackingSummary';

const report: RealShotReport = {
  evidence_class: 'synthetic',
  physically_validated: false,
  sensor_exposure_known: false,
  shots: [
    {
      shot_number: 1,
      contact_frame_estimate: 9.714,
      coordinate_status: 'image_plane_normalized',
      face_u: 0.42,
      face_v: 0.55,
      x_mm: null,
      y_mm: null,
      physically_validated: false,
    },
    {
      shot_number: 2,
      contact_frame_estimate: 36.71,
      coordinate_status: 'outside_marker_quadrilateral',
      face_u: -0.2,
      face_v: 1.4,
      x_mm: null,
      y_mm: null,
      physically_validated: false,
    },
  ],
};

describe('RealShotTrackingSummary', () => {
  it('draws an in-face image-plane point and withholds millimetres', () => {
    const html = renderToString(<RealShotTrackingSummary report={report} />);
    expect(html).toContain('Not a physical measurement');
    expect(html).toContain('Shot 1');
    expect(html).toContain('9.71');
    expect(html).toContain('image plane normalized');
    expect(html).toContain('data-testid="image-plane-impact"');
    expect(html.match(/data-testid="image-plane-impact"/g)).toHaveLength(1);
    expect(html).not.toContain(' mm');
  });

  it('shows a departure bracket without drawing a contact point when observations are missing', () => {
    const shot = {
      ...report.shots[0],
      contact_frame_estimate: null,
      departure_bracket_indexes: [9, 13] as [number, number],
      coordinate_status: 'unavailable',
      face_u: null,
      face_v: null,
    };
    const html = renderToString(<RealShotTrackingSummary report={{ ...report, shots: [shot] }} />);
    expect(html).toContain('contact frame unavailable (departure bracket 9–13)');
    expect(html).not.toContain('image-plane-impact');
  });
  it('distinguishes partial image geometry from unavailable contact orientation', () => {
    const shot = {
      ...report.shots[0],
      departure_bracket_indexes: [9, 10] as [number, number],
      departure_confirmed_index: 11,
      local_clubhead: {
        anchor_index: 13,
        frames: [
          {
            index: 9,
            status: 'matched_partial',
            observed: [true, true, true, false],
            image_plane_center_px: [80, 60] as [number, number],
            angle_relative_to_anchor_deg: 7,
          },
          {
            index: 10,
            status: 'occluded',
            observed: [],
            image_plane_center_px: null,
            angle_relative_to_anchor_deg: null,
          },
          {
            index: 11,
            status: 'matched_partial',
            observed: [true, true, false, true],
            image_plane_center_px: [86, 62] as [number, number],
            angle_relative_to_anchor_deg: -2.3,
          },
        ],
      },
    };
    const html = renderToString(<RealShotTrackingSummary report={{ ...report, shots: [shot] }} />);
    expect(html).toContain('3/4 observed markers, image-plane estimate only');
    expect(html).toContain('No reliable clubhead orientation in frame 10');
    expect(html).toContain('Frame 11: 3/4 observed, -2.3° relative to anchor in the image plane.');
  });
  it('labels interpolated contact pose as image-plane only', () => {
    const shot = {
      ...report.shots[0],
      contact_pose_2d: {
        estimate: { center_px: [80, 60] as [number, number], angle_relative_to_anchor_deg: 2 },
      },
    };
    const html = renderToString(<RealShotTrackingSummary report={{ ...report, shots: [shot] }} />);
    expect(html).toContain('Estimated clubhead pose within the departure interval');
    expect(html).toContain('not the measured pose at contact');
    expect(html).not.toContain(' mm');
  });
});

it('separates conflicting and reacquired markers from a continuous contact pose', () => {
  const shot: RealShotReport['shots'][number] = {
    ...report.shots[0],
    departure_bracket_indexes: [9, 10],
    local_clubhead: {
      anchor_index: 8,
      frames: [
        {
          index: 9,
          status: 'ambiguous',
          observed: [],
          image_plane_center_px: null,
          angle_relative_to_anchor_deg: null,
          marker_assignment_reason: 'conflicting_continuity',
        },
        {
          index: 10,
          status: 'matched_full',
          observed: [true, true, true, true],
          image_plane_center_px: [70, 50],
          angle_relative_to_anchor_deg: 180,
          candidate_policy: 'club_profile_geometric_reacquisition',
        },
      ],
    },
    contact_pose_2d: { estimate: null },
  };
  const rendered = renderToString(<RealShotTrackingSummary report={{ ...report, shots: [shot] }} />);
  expect(rendered).toContain('nearby independent marker matches disagree');
  expect(rendered).toContain('found again as a separate observation');
  expect(rendered).toContain('not interpolated across this departure interval');
});

it('retains the departure bracket without presenting a fractional contact across a recorded gap', () => {
  const shot = {
    ...report.shots[0],
    departure_bracket_indexes: [9, 10] as [number, number],
    contact_frame_estimate: null,
    contact_pose_2d: { estimate: null, withheld_reason: 'nonconsecutive_native_deliveries' },
  };
  const rendered = renderToString(<RealShotTrackingSummary report={{ ...report, shots: [shot] }} />);
  expect(rendered).toContain('departure bracket 9–10');
  expect(rendered).toContain('The camera delivery sequence does not establish adjacent images');
  expect(rendered).not.toContain('estimated contact frame');
});
