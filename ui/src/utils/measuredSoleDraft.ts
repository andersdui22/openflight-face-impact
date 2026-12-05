type Triple = [string, string, string];

export type MeasuredSoleRow = {
  id: string;
  primary: Triple;
  repeat: Triple;
};

export type MeasuredSoleSetup = {
  measurementFrame: string;
  primaryEvidence: string;
  repeatEvidence: string;
  tolerance: string;
  completeContactRegion: boolean;
};

function physicalNumber(value: string) {
  const cleaned = value.trim();
  if (!/^[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(cleaned)) return null;
  const number = Number(cleaned.replace(',', '.'));
  return Number.isFinite(number) ? number : null;
}

function evidenceName(value: string) {
  const normal = value.trim();
  if (!normal || normal.length > 160) throw new Error('Name the common face frame and both independent measurements.');
  return normal;
}

export function measuredSoleDraft(rows: MeasuredSoleRow[], setup: MeasuredSoleSetup) {
  if (!setup.completeContactRegion) throw new Error('Confirm the points span the contact-capable sole region.');
  if (rows.length < 3 || rows.length > 64) throw new Error('Enter three to 64 named sole points.');
  const ids = rows.map((row) => row.id.trim());
  if (ids.some((id) => !id || id.length > 160) || new Set(ids).size !== ids.length)
    throw new Error('Give the sole points distinct names.');
  const coordinates = (values: Triple, point: string) => {
    const xyz = values.map(physicalNumber);
    if (xyz.some((value) => value === null)) throw new Error(`Enter all three measured millimetre axes for ${point}.`);
    return xyz as [number, number, number];
  };
  const maxDisagreement = physicalNumber(setup.tolerance);
  if (maxDisagreement === null || maxDisagreement <= 0)
    throw new Error('Enter a positive repeat tolerance in millimetres.');
  const primaryId = evidenceName(setup.primaryEvidence);
  const repeatId = evidenceName(setup.repeatEvidence);
  if (primaryId === repeatId) throw new Error('Identify the two independent measurements separately.');
  return {
    primary: rows.map((row, i) => ({ point_id: ids[i], xyz_face_mm: coordinates(row.primary, ids[i]) })),
    independent_repeat: rows.map((row, i) => ({ point_id: ids[i], xyz_face_mm: coordinates(row.repeat, ids[i]) })),
    protocol: {
      measurement_frame_id: evidenceName(setup.measurementFrame),
      primary_evidence_id: primaryId,
      repeat_evidence_id: repeatId,
      max_point_disagreement_mm: maxDisagreement,
      contact_region_confirmed: true,
    },
  };
}
