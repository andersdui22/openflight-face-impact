export const clubTypeChoices = {
  driver: 'Driver',
  fairway_wood: 'Fairway wood',
  hybrid: 'Hybrid',
  iron: 'Iron',
  wedge: 'Wedge',
} as const;

export type ClubCatalogDetails = {
  manufacturer?: string;
  model?: string;
  club_type?: keyof typeof clubTypeChoices;
  number?: string;
};

const fieldLimits = { manufacturer: 60, model: 80, number: 12 } as const;

export function parseClubCatalogDetails(value: unknown): ClubCatalogDetails | undefined {
  if (value === undefined) return undefined;
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid club details.');
  const input = value as Record<string, unknown>;
  if (Object.keys(input).some((key) => key !== 'club_type' && !Object.hasOwn(fieldLimits, key)))
    throw new Error('Unknown club details field.');
  const details: ClubCatalogDetails = {};
  for (const key of Object.keys(fieldLimits) as (keyof typeof fieldLimits)[]) {
    const field = input[key];
    if (field === undefined || field === '') continue;
    if (
      typeof field !== 'string' ||
      field.length > fieldLimits[key] ||
      [...field].some((c) => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127)
    )
      throw new Error('Invalid club catalog text.');
    if (field.trim()) details[key] = field.trim();
  }
  if (input.club_type !== undefined && input.club_type !== '') {
    if (typeof input.club_type !== 'string' || !Object.hasOwn(clubTypeChoices, input.club_type))
      throw new Error('Choose a supported club type.');
    details.club_type = input.club_type as keyof typeof clubTypeChoices;
  }
  return Object.keys(details).length ? details : undefined;
}
