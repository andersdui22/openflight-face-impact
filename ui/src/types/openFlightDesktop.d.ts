export {};

declare global {
  interface Window {
    openFlightDesktop?: {
      quit: () => void;
      backendAvailable: boolean;
      exportStartupDiagnostics?: () => Promise<'saved' | 'cancelled' | 'unavailable'>;
      workspace?: 'desktop';
    };
  }
}
