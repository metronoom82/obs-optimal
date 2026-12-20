import { Routes, Route } from 'react-router'
import Layout from './components/Layout'
import Home from './pages/Home'
import Scan from './pages/Scan'
import Optimize from './pages/Optimize'
import Configure from './pages/Configure'
import Audio from './pages/Audio'

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/scan" element={<Scan />} />
        <Route path="/optimize" element={<Optimize />} />
        <Route path="/configure" element={<Configure />} />
        <Route path="/audio" element={<Audio />} />
      </Routes>
    </Layout>
  )
}
