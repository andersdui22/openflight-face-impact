import { describe, expect, it } from 'vitest';
import { opticalAddressProposal } from './opticalAddressProposal';

function fixture() {
  const frames = ['a', 'b', 'c', 'd', 'e'].map((value, index) => ({
    index,
    sha256: value.repeat(64),
    driver_sample: { discontinuity: false },
  }));
  const recording = { id: 'framed', frames, mode: { width: 640, height: 480 } };
  const report = {
    evidence_class: 'unverified_image_sequence',
    physically_validated: false,
    sensor_exposure_known: false,
    shots: [
      {
        shot_number: 1,
        contact_frame_estimate: null,
        departure_bracket_indexes: [2, 4] as [number, number],
        coordinate_status: 'unavailable',
        face_u: null,
        face_v: null,
        x_mm: null,
        y_mm: null,
        physically_validated: false,
      },
    ],
    frames: frames.map(({ index }) => ({
      index,
      duplicate: false,
      ball_source: 'dim_ir',
      ball: { x: 200 + index, y: 120, radius: 11 },
    })),
  };
  const analysis = {
    recording_id: recording.id,
    real_shot_tracking: report,
    frames: frames.map(({ index, sha256 }) => ({ index, payload_sha256: sha256, delivery_sequence_delta: 1 })),
  };
  return { recording, analysis, report };
}

describe('tracked address suggestions', () => {
  it('uses only three frames before departure, even for an unmeasured gap', () => {
    const { recording, analysis } = fixture();
    expect(opticalAddressProposal(recording, analysis, 2)).toEqual({ first: 0, count: 3, x: 201, y: 120, radius: 11 });
  });

  it.each(['recording', 'hash', 'repeat', 'gap', 'ambiguous', 'motion', 'multiple'])(
    'withholds when the original evidence is incompatible: %s',
    (condition) => {
      const { recording, analysis, report } = fixture();
      if (condition === 'recording') analysis.recording_id = 'different';
      if (condition === 'hash') analysis.frames[1].payload_sha256 = 'f'.repeat(64);
      if (condition === 'repeat') report.frames[1].duplicate = true;
      if (condition === 'gap') analysis.frames[1].delivery_sequence_delta = 2;
      if (condition === 'ambiguous') report.frames[1].ball_source = 'ambiguous';
      if (condition === 'motion') report.frames[1].ball.x = 229;
      if (condition === 'multiple') report.shots.push({ ...report.shots[0], shot_number: 2 });
      expect(opticalAddressProposal(recording, analysis, 2)).toBeUndefined();
    }
  );
});
