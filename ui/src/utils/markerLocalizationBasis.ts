export type LocalizationBasis =
  'original_luma_subpixel_candidate' | 'clipped_luma_wings_subpixel_candidate' | 'component_weighted_centroid';

export function isMarkerLocalizationBasis(value: unknown): value is LocalizationBasis {
  return (
    value === 'original_luma_subpixel_candidate' ||
    value === 'clipped_luma_wings_subpixel_candidate' ||
    value === 'component_weighted_centroid'
  );
}

export function markerLocalizationHint(value?: LocalizationBasis): string {
  if (value === 'original_luma_subpixel_candidate') return ' (subpixel candidate)';
  if (value === 'clipped_luma_wings_subpixel_candidate') return ' (subpixel from unsaturated edges)';
  return '';
}
