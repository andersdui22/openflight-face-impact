import driver from '../assets/club-art/driver.webp';
import fairwayWood from '../assets/club-art/fairway-wood.webp';
import hybrid from '../assets/club-art/hybrid.webp';
import iron from '../assets/club-art/iron.webp';
import wedge from '../assets/club-art/wedge.webp';

export type ImpactClubArtFamily = 'driver' | 'fairway-wood' | 'hybrid' | 'iron' | 'wedge';

const artwork: Record<ImpactClubArtFamily, string> = {
  driver,
  'fairway-wood': fairwayWood,
  hybrid,
  iron,
  wedge,
};

function getImpactClubArtFamily(label?: string): ImpactClubArtFamily {
  const name = label?.trim().toLowerCase() ?? '';
  if (/\b(driver|dr)\b/.test(name)) return 'driver';
  if (/\b(hybrid|\d+h)\b/.test(name)) return 'hybrid';
  if (/\b(wedge|[pgsul]w)\b/.test(name)) return 'wedge';
  if (/\b(wood|woods|fairway|\d+w)\b/.test(name)) return 'fairway-wood';
  return 'iron';
}

export function ImpactClubArtwork({
  family,
  className,
  handedness,
}: {
  family?: string;
  className?: string;
  handedness?: 'left' | 'right';
}) {
  const kind = getImpactClubArtFamily(family);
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
      src={artwork[kind]}
      style={handedness === 'left' ? { transform: 'scaleX(-1)' } : undefined}
    />
  );
}
