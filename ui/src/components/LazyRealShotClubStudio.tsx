import { Component, lazy, Suspense, useEffect, type ReactNode } from 'react';
import type { BoundStudioSole } from '../services/clubStudioMesh';

const Studio = lazy(() => import('./RealShotClubStudio'));

class StudioBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return <p role="alert">3D Club Studio could not open. You can continue training without it.</p>;
    }
    return this.props.children;
  }
}

function StudioReady({ notify }: { notify: () => void }) {
  useEffect(() => {
    notify();
  }, [notify]);
  return null;
}

export function LazyRealShotClubStudio({
  onReady,
  onGroundSole,
}: {
  onReady?: () => void;
  onGroundSole?: (source: BoundStudioSole) => void;
}) {
  return (
    <StudioBoundary>
      <Suspense fallback={<p role="status">Opening 3D Club Studio…</p>}>
        <Studio onGroundSole={onGroundSole} />
        {onReady && <StudioReady notify={onReady} />}
      </Suspense>
    </StudioBoundary>
  );
}
