import { impactClubAsset } from '../utils/impactClubArt';

export function ImpactClubArtwork({
  family,
  className,
  handedness,
}: {
  family?: string;
  className?: string;
  handedness?: 'left' | 'right';
}) {
  const { kind, url } = impactClubAsset(family);
  return (
    <img
      alt=""
      aria-hidden="true"
      draggable={false}
      data-club-art-family={kind}
      className={className ? 'impact-club-artwork ' + className : 'impact-club-artwork'}
      decoding="async"
      width={864}
      height={576}
      src={url}
      style={handedness === 'left' ? { transform: 'scaleX(-1)' } : undefined}
    />
  );
}
