export {};

declare global {
  interface Window {
    openFlightDesktop?: {
      quit: () => void;
      backendAvailable: boolean;
      readBackendStartup?: () => Promise<{
        phase: 'starting' | 'retrying' | 'unavailable' | 'ready';
        elapsedMs: number;
        timeoutMs: number;
        stage: string | null;
      } | null>;
      exportStartupDiagnostics?: () => Promise<'saved' | 'cancelled' | 'unavailable'>;
      workspace?: 'desktop';
    };
  }
}
