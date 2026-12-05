export {};

declare global {
  interface Window {
    openFlightDesktop?: {
      quit: () => void;
      backendAvailable: boolean;
      preferredCameraStartup?: boolean;
      readBackendStartup?: () => Promise<{
        phase: 'starting' | 'retrying' | 'unavailable' | 'ready';
        elapsedMs: number;
        timeoutMs: number;
        stage: string | null;
        backendGeneration?: number;
      } | null>;
      exportStartupDiagnostics?: () => Promise<'saved' | 'cancelled' | 'unavailable'>;
      workspace?: 'desktop';
    };
  }
}
