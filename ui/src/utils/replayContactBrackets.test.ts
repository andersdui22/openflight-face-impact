import { describe, expect, it } from 'vitest';
import { replayContactBrackets } from './replayContactBrackets';

function fixture() {
  const recording = {
    id: 'saved-original',
    frames: ['a', 'b', 'c', 'd', 'e'].map((value, index) => ({
      index,
      sha256: value.repeat(64),
      driver_sample: { discontinuity: false },
    })),
  };
  const report = {
    evidence_class: 'unverified_image_sequence',
    physically_validated: false,
    sensor_exposure_known: false,
    frames: recording.frames.map(({ index }) => ({ index, duplicate: false })),
    shots: [
      { shot_number: 1, departure_bracket_indexes: [0, 1] as [number, number], departure_confirmed_index: 2 },
      { shot_number: 2, departure_bracket_indexes: [3, 4] as [number, number], departure_confirmed_index: 4 },
    ],
  };
  const analysis = {
    recording_id: recording.id,
    real_shot_tracking: report,
    frames: recording.frames.map(({ index, sha256 }) => ({
      index,
      payload_sha256: sha256,
      duplicate_of_index: null as number | null,
      delivery_sequence_delta: null as number | null,
    })),
  };
  return { recording, analysis, report };
}

describe('reviewing replay departure suggestions', () => {
  it('offers only unique adjacent pairs from the exact recording in order', () => {
    const { recording, analysis, report } = fixture();
    report.shots.reverse().push({ ...report.shots[0], shot_number: 3 });
    expect(replayContactBrackets(recording, analysis)).toEqual([
      { first: 0, last: 1, shot: 1 },
      { first: 3, last: 4, shot: 2 },
    ]);
    expect(replayContactBrackets({ ...recording, id: 'different' }, analysis)).toEqual([]);
  });

  it.each([
    'index gap',
    'luma repeat',
    'payload repeat',
    'changed hash',
    'delivery gap',
    'discontinuity',
    'missing confirmation',
    'repeated confirming frame',
  ])('does not present a candidate with %s', (condition) => {
    const { recording, analysis, report } = fixture();
    switch (condition) {
      case 'index gap':
        report.shots[0].departure_bracket_indexes = [0, 2];
        break;
      case 'luma repeat':
        report.frames[1].duplicate = true;
        break;
      case 'payload repeat':
        analysis.frames[1].duplicate_of_index = 0;
        break;
      case 'changed hash':
        recording.frames[1].sha256 = 'f'.repeat(64);
        break;
      case 'delivery gap':
        analysis.frames[1].delivery_sequence_delta = 2;
        break;
      case 'discontinuity':
        recording.frames[1].driver_sample.discontinuity = true;
        break;
      case 'missing confirmation':
        report.shots[0].departure_confirmed_index = -1;
        break;
      case 'repeated confirming frame':
        report.frames[2].duplicate = true;
        break;
    }
    expect(replayContactBrackets(recording, analysis)).toEqual([{ first: 3, last: 4, shot: 2 }]);
  });

  it('does not infer sensor verification from a report', () => {
    const { recording, analysis, report } = fixture();
    report.sensor_exposure_known = true;
    expect(replayContactBrackets(recording, analysis)).toEqual([]);
  });
});
