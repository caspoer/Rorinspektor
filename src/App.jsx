import { Routes, Route } from 'react-router-dom'
import Home from './pages/Home.jsx'
import NewJob from './pages/NewJob.jsx'
import Analyze from './pages/Analyze.jsx'
import Review from './pages/Review.jsx'
import Report from './pages/Report.jsx'
import Manual from './pages/Manual.jsx'
import Dataset from './pages/Dataset.jsx'
import Settings from './pages/Settings.jsx'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/new" element={<NewJob />} />
      <Route path="/analyze/:id" element={<Analyze />} />
      <Route path="/review/:id" element={<Review />} />
      <Route path="/report/:id" element={<Report />} />
      <Route path="/manual/:id" element={<Manual />} />
      <Route path="/dataset" element={<Dataset />} />
      <Route path="/settings" element={<Settings />} />
      <Route path="*" element={<div style={{ padding: 40, color: '#EF4444', fontFamily: 'monospace' }}>404 – Side ikke funnet</div>} />
    </Routes>
  )
}
