import type { ReactNode } from 'react';

export type FaceImpactPage =
  | 'live'
  | 'history'
  | 'stats'
  | 'replay'
  | 'camera'
  | 'vision'
  | 'calibration'
  | 'recording'
  | 'players'
  | 'clubs'
  | 'studio'
  | 'settings'
  | 'diagnostics';

export function FaceImpactDesktopArea({
  page,
  area,
  children,
}: {
  page?: FaceImpactPage;
  area: FaceImpactPage | FaceImpactPage[];
  children: ReactNode;
}) {
  if (page === undefined) return children;
  const visible = Array.isArray(area) ? area.includes(page) : area === page;
  return (
    <div className="impact-desktop__area" hidden={!visible} inert={!visible}>
      {children}
    </div>
  );
}
