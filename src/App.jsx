import { lazy, Suspense } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './lib/auth-context.js'
import { T } from './theme.js'

const Home       = lazy(() => import('./pages/Home.jsx'))
const NewJob     = lazy(() => import('./pages/NewJob.jsx'))
const JobDetail  = lazy(() => import('./pages/JobDetail.jsx'))
const Analyze    = lazy(() => import('./pages/Analyze.jsx'))
const Review     = lazy(() => import('./pages/Review.jsx'))
const Report     = lazy(() => import('./pages/Report.jsx'))
const Manual     = lazy(() => import('./pages/Manual.jsx'))
const Dataset    = lazy(() => import('./pages/Dataset.jsx'))
const ReviewQueue = lazy(() => import('./pages/ReviewQueue.jsx'))
const Settings   = lazy(() => import('./pages/Settings.jsx'))
const VlmDemo    = lazy(() => import('./pages/VlmDemo.jsx'))
const Sketch     = lazy(() => import('./pages/Sketch.jsx'))
const Login      = lazy(() => import('./pages/Login.jsx'))

const Loader = () => (
  <div style={{ minHeight: '100vh', background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
    <div style={{ width: 36, height: 36, border: `3px solid ${T.accentBorder}`, borderTopColor: T.accent, borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
    <style>{`@keyframes spin { to { transform: rotate(360deg) } }`}</style>
  </div>
)

function ProtectedRoutes() {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Loader />
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />
  return <Outlet />
}

export default function App() {
  return (
    <Suspense fallback={<Loader />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<ProtectedRoutes />}>
          <Route path="/"                          element={<Home />} />
          <Route path="/new"                       element={<NewJob />} />
          <Route path="/job/:id"                   element={<JobDetail />} />
          {/* segment-scoped routes */}
          <Route path="/analyze/:jobId/:segId"     element={<Analyze />} />
          <Route path="/review/:jobId/:segId"      element={<Review />} />
          <Route path="/manual/:jobId/:segId"      element={<Manual />} />
          {/* legacy single-id routes (backward compat) */}
          <Route path="/analyze/:id"               element={<Analyze />} />
          <Route path="/review/:id"                element={<Review />} />
          <Route path="/manual/:id"                element={<Manual />} />
          <Route path="/report/:id"                element={<Report />} />
          <Route path="/sketch/:jobId"             element={<Sketch />} />
          <Route path="/dataset"                   element={<Dataset />} />
          <Route path="/dataset/review-queue"      element={<ReviewQueue />} />
          <Route path="/settings"                  element={<Settings />} />
          <Route path="/demo"                      element={<VlmDemo />} />
        </Route>
        <Route path="*" element={<div style={{ padding: 40, color: '#EF4444', fontFamily: 'monospace' }}>404 – Side ikke funnet</div>} />
      </Routes>
    </Suspense>
  )
}
