import { describe, expect, it } from 'vitest';
import { measuredSoleDraft, type MeasuredSoleRow, type MeasuredSoleSetup } from './measuredSoleDraft';

const rows: MeasuredSoleRow[] = [
  { id: 'toe', primary: ['2,4', '-11.3', '0'], repeat: ['2.5', '-11,4', '0.1'] },
  { id: 'centre', primary: ['0.1', '-10', '2'], repeat: ['0.1', '-10.1', '2.1'] },
  { id: 'heel', primary: ['-2', '-12', '4'], repeat: ['-2', '-12', '4'] },
];
const setup: MeasuredSoleSetup = {
  measurementFrame: 'Measured face coordinate frame',
  primaryEvidence: 'First survey',
  repeatEvidence: 'Independent survey',
  tolerance: '0,5',
  completeContactRegion: true,
};

describe('measured sole source draft', () => {
  it('preserves independent named triples and decimal comma inputs', () => {
    const result = measuredSoleDraft(rows, setup);
    expect(result.primary[0]).toEqual({ point_id: 'toe', xyz_face_mm: [2.4, -11.3, 0] });
    expect(result.independent_repeat[0]).toEqual({ point_id: 'toe', xyz_face_mm: [2.5, -11.4, 0.1] });
    expect(result.protocol.max_point_disagreement_mm).toBe(0.5);
  });
  it('does not silently convert missing measurements into zeros', () => {
    expect(() => measuredSoleDraft([{ ...rows[0], primary: [' ', '0', '1'] }, ...rows.slice(1)], setup)).toThrow(
      'all three'
    );
    expect(() => measuredSoleDraft(rows, { ...setup, repeatEvidence: setup.primaryEvidence })).toThrow('independent');
    expect(() => measuredSoleDraft(rows, { ...setup, completeContactRegion: false })).toThrow('contact-capable');
  });
});
