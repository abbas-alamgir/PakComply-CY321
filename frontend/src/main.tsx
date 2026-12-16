import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
// Fonts are self-hosted: no third-party font CDN sees our users' IPs.
import '@fontsource/instrument-serif/400.css';
import '@fontsource-variable/inter';
import './styles/tokens.css';
import './i18n/config';

/**
 * Development only: screens that have no Django endpoint yet (the legacy
 * /api/* paths) are served by MSW mock data. Every /api/v1 request passes
 * through to Django. Production builds never include the mocks.
 * Set VITE_MOCK_LEGACY_API=false to turn the mocks off.
 */
async function enableLegacyMocks() {
  if (!import.meta.env.DEV || import.meta.env.VITE_MOCK_LEGACY_API === 'false') return;
  const { worker } = await import('./mocks/browser');
  await worker.start({ onUnhandledFrame: 'bypass', quiet: true });
}

enableLegacyMocks().then(() => {
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  );
});
