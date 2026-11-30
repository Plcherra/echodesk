import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/Shell";
import { useAuth } from "./lib/auth";
import { DemoDataProvider, LiveDataProvider } from "./lib/data";
import { LoginPage, ResetPasswordPage, SignupPage } from "./pages/AuthPages";
import { CallDetailPage, CallsPage } from "./pages/CallPages";
import { DashboardPage } from "./pages/DashboardPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { PlansPage } from "./pages/PlansPage";
import { CreateReceptionistPage, ReceptionistPage, ReceptionistsPage } from "./pages/ReceptionistPages";
import { SettingsPage } from "./pages/SettingsPage";

function RequireAuth() {
  const auth = useAuth();
  if (!auth.ready) return <p className="main">Loading…</p>;
  if (!auth.session) return <Navigate to="/login" replace />;
  return (
    <LiveDataProvider>
      <AppShell />
    </LiveDataProvider>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route
        path="/demo"
        element={
          <DemoDataProvider>
            <AppShell />
          </DemoDataProvider>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="onboarding" element={<OnboardingPage />} />
        <Route path="plans" element={<PlansPage />} />
        <Route path="receptionists" element={<ReceptionistsPage />} />
        <Route path="receptionists/new" element={<CreateReceptionistPage />} />
        <Route path="receptionists/:id" element={<ReceptionistPage />} />
        <Route path="calls" element={<CallsPage />} />
        <Route path="calls/:receptionistId/:callId" element={<CallDetailPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route element={<RequireAuth />}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/receptionists" element={<ReceptionistsPage />} />
        <Route path="/receptionists/new" element={<CreateReceptionistPage />} />
        <Route path="/receptionists/:id" element={<ReceptionistPage />} />
        <Route path="/calls" element={<CallsPage />} />
        <Route path="/calls/:receptionistId/:callId" element={<CallDetailPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  );
}
