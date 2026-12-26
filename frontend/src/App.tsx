import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { PlaceholderPage } from "./pages/PlaceholderPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route
            path="/"
            element={
              <PlaceholderPage
                title="Dashboard Overview"
                subtitle="Funnel metrics, top matches, and pipeline activity"
              />
            }
          />
          <Route
            path="/jobs"
            element={
              <PlaceholderPage
                title="Jobs Feed"
                subtitle="Searchable jobs list, requirement evidence matrix, and application kit"
              />
            }
          />
          <Route
            path="/tracker"
            element={
              <PlaceholderPage
                title="Application Tracker"
                subtitle="Track saved, applied, interview, offer, and rejected applications"
              />
            }
          />
          <Route
            path="/runs"
            element={
              <PlaceholderPage
                title="Pipeline Runs"
                subtitle="Trigger jobhunt runs and inspect live streaming logs"
              />
            }
          />
          <Route
            path="/profile"
            element={
              <PlaceholderPage
                title="Profile & Resume"
                subtitle="Manage candidate profile.json and resume parsing"
              />
            }
          />
          <Route
            path="/settings"
            element={
              <PlaceholderPage
                title="Settings & Configuration"
                subtitle="Filters, ATS company boards, and provider status"
              />
            }
          />
          <Route
            path="/setup"
            element={
              <PlaceholderPage
                title="Setup Wizard"
                subtitle="First-time onboarding for AI provider, resume, preferences, and SMTP"
              />
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
