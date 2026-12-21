import { Navigate, Route, Routes } from 'react-router';
import Layout from './components/Layout';
import { AppProvider } from './context/AppProvider';
import Home from './pages/Home';
import Scan from './pages/Scan';
import Optimize from './pages/Optimize';
import Configure from './pages/Configure';
import Audio from './pages/Audio';

export default function App() {
  return (
    <AppProvider>
      <Layout>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/scan" element={<Scan />} />
          <Route path="/optimize" element={<Optimize />} />
          <Route path="/configure" element={<Configure />} />
          <Route path="/audio" element={<Audio />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </AppProvider>
  );
}
