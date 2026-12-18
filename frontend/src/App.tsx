import React, { Suspense, lazy, useState, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { authApi, Me } from './api/auth';
import { toProblem } from './api/http';
import { useMe, useSetMe } from './auth/useMe';
import { TopNav } from './components/TopNav';
import { ErrorState } from './components/ErrorState';
import { LoginView } from './views/auth/LoginView';
import { RegisterView } from './views/auth/RegisterView';
import { ForgotPasswordView } from './views/auth/ForgotPasswordView';
import { ResetPasswordView } from './views/auth/ResetPasswordView';
import { AcceptInviteView } from './views/auth/AcceptInviteView';
import { MfaSetupView } from './views/auth/MfaSetupView';
import styles from './App.module.css';

// Signed-in screens load on demand, so the sign-in page stays small.
const AssessmentView = lazy(() => import('./views/AssessmentView').then((m) => ({ default: m.AssessmentView })));
const ConnectorsView = lazy(() => import('./views/ConnectorsView').then((m) => ({ default: m.ConnectorsView })));
const GapsView = lazy(() => import('./views/GapsView').then((m) => ({ default: m.GapsView })));
const EvidenceView = lazy(() => import('./views/EvidenceView').then((m) => ({ default: m.EvidenceView })));
const ReportsView = lazy(() => import('./views/ReportsView').then((m) => ({ default: m.ReportsView })));
const OnboardingView = lazy(() => import('./views/OnboardingView').then((m) => ({ default: m.OnboardingView })));
const QuestionnaireView = lazy(() =>
  import('./views/QuestionnaireView').then((m) => ({ default: m.QuestionnaireView })),
);
const InventoryView = lazy(() => import('./views/InventoryView').then((m) => ({ default: m.InventoryView })));
const PolicyView = lazy(() => import('./views/PolicyView').then((m) => ({ default: m.PolicyView })));
const BreachesView = lazy(() => import('./views/BreachesView').then((m) => ({ default: m.BreachesView })));
const RequestsView = lazy(() => import('./views/RequestsView').then((m) => ({ default: m.RequestsView })));
const DashboardView = lazy(() => import('./views/DashboardView').then((m) => ({ default: m.DashboardView })));
const AlertsView = lazy(() => import('./views/AlertsView').then((m) => ({ default: m.AlertsView })));
const DevicesView = lazy(() => import('./views/DevicesView').then((m) => ({ default: m.DevicesView })));
const WebsiteView = lazy(() => import('./views/WebsiteView').then((m) => ({ default: m.WebsiteView })));
const ChecklistView = lazy(() => import('./views/ChecklistView').then((m) => ({ default: m.ChecklistView })));
const PortalView = lazy(() => import('./views/PortalView').then((m) => ({ default: m.PortalView })));
const PublicTrustView = lazy(() => import('./views/PublicTrustView').then((m) => ({ default: m.PublicTrustView })));
const RulebookView = lazy(() => import('./views/RulebookView').then((m) => ({ default: m.RulebookView })));

const createQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 1000 * 60 * 5, // 5 minutes
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });

const useOnline = () => {
  const [isOffline, setIsOffline] = useState(!navigator.onLine);
  useEffect(() => {
    const handleOnline = () => setIsOffline(false);
    const handleOffline = () => setIsOffline(true);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);
  return isOffline;
};

const useSignOut = () => {
  const setMe = useSetMe();
  return async () => {
    try {
      await authApi.logout();
    } finally {
      setMe(null);
    }
  };
};

/** Screens for people who are not signed in. Anything else goes to the sign-in page. */
const PublicRoutes: React.FC = () => {
  const location = useLocation();
  return (
    <Routes>
      <Route path="/login" element={<LoginView />} />
      <Route path="/register" element={<RegisterView />} />
      <Route path="/forgot-password" element={<ForgotPasswordView />} />
      <Route path="/reset-password" element={<ResetPasswordView />} />
      <Route path="/accept-invite" element={<AcceptInviteView />} />
      <Route path="/trust/:slug" element={<Suspense fallback={null}><PublicTrustView /></Suspense>} />
      <Route path="*" element={<Navigate to="/login" replace state={{ from: location.pathname }} />} />
    </Routes>
  );
};

/** The signed-in application. The role comes from the server, never from the browser. */
const AppShell: React.FC<{ me: Me }> = ({ me }) => {
  const { t } = useTranslation();
  const isOffline = useOnline();
  const signOut = useSignOut();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const currentRole = me.role;
  // An organisation that has not answered the scoping questions starts there (BUILD_SPEC 8.1).
  const needsOnboarding =
    Boolean(me.organisation) && !me.organisation?.onboarded_at && (currentRole === 'admin' || currentRole === 'dpo');

  return (
    <div className={styles.layout}>
      <TopNav me={me} onSignOut={signOut} />
      <main className={styles.mainContent}>
        {isOffline && (
          <div className={styles.offlineBanner} role="alert">
            {t('error.offlineMessage', 'You are currently offline. Check your internet connection and retry.')}
          </div>
        )}
        <Suspense
          fallback={
            <div className={styles.pageLoading} role="status" aria-live="polite">
              {t('common.loading', 'Loading...')}
            </div>
          }
        >
        <Routes>
          <Route
            path="/"
            element={
              needsOnboarding ? <Navigate to="/onboarding" replace /> : <AssessmentView currentRole={currentRole} />
            }
          />
          <Route path="/onboarding" element={<OnboardingView currentRole={currentRole} />} />
          <Route path="/questionnaire" element={<QuestionnaireView currentRole={currentRole} />} />
          <Route path="/rulebook" element={<RulebookView />} />
          <Route path="/integrations" element={<ConnectorsView currentRole={currentRole} />} />
          <Route path="/gaps" element={<GapsView currentRole={currentRole} currentUserId={me.id} />} />
          <Route path="/checklist" element={<ChecklistView />} />
          <Route path="/dashboard" element={<DashboardView />} />
          <Route path="/alerts" element={<AlertsView currentRole={currentRole} />} />
          <Route path="/inventory" element={<InventoryView currentRole={currentRole} />} />
          <Route path="/policy" element={<PolicyView currentRole={currentRole} />} />
          <Route path="/breaches" element={<BreachesView currentRole={currentRole} />} />
          <Route path="/requests" element={<RequestsView currentRole={currentRole} />} />
          <Route path="/devices" element={<DevicesView currentRole={currentRole} />} />
          <Route path="/website" element={<WebsiteView currentRole={currentRole} />} />
          <Route path="/evidence" element={<EvidenceView currentRole={currentRole} />} />
          <Route path="/reports" element={<ReportsView currentRole={currentRole} />} />
          <Route path="/security" element={<MfaSetupView />} />
          <Route path="/portal" element={<PortalView currentRole={currentRole} />} />
          <Route path="/trust/:slug" element={<PublicTrustView />} />
          {/* Signed-in users who land on an auth page go back where they were heading. */}
          {['/login', '/register', '/forgot-password', '/reset-password', '/accept-invite'].map((path) => (
            <Route key={path} path={path} element={<Navigate to={from && from !== path ? from : '/'} replace />} />
          ))}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </main>
    </div>
  );
};

const AuthGate: React.FC = () => {
  const { t } = useTranslation();
  const { data: me, isPending, isError, error, refetch } = useMe();
  const signOut = useSignOut();

  if (isPending) {
    return (
      <div className={styles.splash} role="status" aria-live="polite">
        {t('common.loading', 'Loading...')}
      </div>
    );
  }
  if (isError) {
    return (
      <div className={styles.splash}>
        <ErrorState message={toProblem(error).message} onRetry={() => refetch()} />
      </div>
    );
  }
  if (!me) return <PublicRoutes />;
  if (me.mfa_setup_required) return <MfaSetupView required onSignOut={signOut} />;
  return <AppShell me={me} />;
};

export const App: React.FC = () => {
  // One cache per mounted app, so nothing cached survives a remount (or leaks between tests).
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthGate />
      </BrowserRouter>
    </QueryClientProvider>
  );
};

export default App;
