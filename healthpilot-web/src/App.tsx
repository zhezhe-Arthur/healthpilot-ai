import {
  Navigate,
  Route,
  Routes,
  useLocation,
  useSearchParams,
} from 'react-router';
import { lazy, Suspense } from 'react';
import { useSession } from './stores/session';
import { Loading } from './components/Feedback';
import AppLayout from './layouts/AppLayout';
import AuthPage from './pages/AuthPage';
const OverviewPage = lazy(() => import('./pages/OverviewPage'));
const ChatPage = lazy(() => import('./pages/ChatPage'));
const ProfilePage = lazy(() => import('./pages/ProfilePage'));
const GoalsPage = lazy(() => import('./pages/GoalsPage'));
const PlansPage = lazy(() => import('./pages/PlansPage'));
const AssessmentsPage = lazy(() => import('./pages/AssessmentsPage'));
const MemoriesPage = lazy(() => import('./pages/MemoriesPage'));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'));
const ReminderSettingsPage = lazy(() => import('./pages/ReminderSettingsPage'));

function ChatRoute() {
  const [params] = useSearchParams();
  const request = params.get('request');
  const location = useLocation();
  return (
    <ChatPage
      key={location.key}
      initialDraft={request === 'plan' ? '规划健康计划' : ''}
    />
  );
}

export default function AppRoutes() {
  const authenticated = useSession((s) => Boolean(s.tokens));
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<AuthPage key="login" />} />
        <Route
          path="/register"
          element={<AuthPage key="register" register />}
        />
        <Route
          element={
            authenticated ? <AppLayout /> : <Navigate to="/login" replace />
          }
        >
          <Route index element={<OverviewPage />} />
          <Route path="chat" element={<ChatRoute />} />
          <Route path="profile" element={<ProfilePage />} />
          <Route path="goals" element={<GoalsPage />} />
          <Route path="plans" element={<PlansPage />} />
          <Route path="assessments" element={<AssessmentsPage />} />
          <Route path="memories" element={<MemoriesPage />} />
          <Route path="reminders" element={<ReminderSettingsPage />} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route
            path="*"
            element={
              <div className="state-block">
                <h1>页面不存在</h1>
                <a href="/">返回健康总览</a>
              </div>
            }
          />
        </Route>
      </Routes>
    </Suspense>
  );
}
