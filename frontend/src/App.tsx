import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import Batch from './pages/Batch'
import Dashboard from './pages/Dashboard'
import Events from './pages/Events'
import History from './pages/History'
import Libraries from './pages/Libraries'
import Movies from './pages/Movies'
import OtherVideos from './pages/OtherVideos'
import Profiles from './pages/Profiles'
import Queue from './pages/Queue'
import Review from './pages/Review'
import Settings from './pages/Settings'
import Subtitles from './pages/Subtitles'
import System from './pages/System'
import TvShows from './pages/TvShows'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="movies" element={<Movies />} />
          <Route path="tv" element={<TvShows />} />
          <Route path="other" element={<OtherVideos />} />
          <Route path="libraries" element={<Libraries />} />
          <Route path="batch" element={<Batch />} />
          <Route path="queue" element={<Queue />} />
          <Route path="review" element={<Review />} />
          <Route path="subtitles" element={<Subtitles />} />
          <Route path="history" element={<History />} />
          <Route path="profiles" element={<Profiles />} />
          <Route path="settings" element={<Settings />} />
          <Route path="system" element={<System />} />
          <Route path="events" element={<Events />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
