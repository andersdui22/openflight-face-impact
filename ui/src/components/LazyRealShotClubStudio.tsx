import { Component, lazy, Suspense, type ReactNode } from 'react';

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

export function LazyRealShotClubStudio() {
  return (
    <StudioBoundary>
      <Suspense fallback={<p role="status">Opening 3D Club Studio…</p>}>
        <Studio />
      </Suspense>
    </StudioBoundary>
  );
}
