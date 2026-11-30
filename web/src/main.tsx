import React from 'react'
import ReactDOM from 'react-dom/client'
import { HashRouter, Route, Routes, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import './styles/app.css'
import Start from './pages/Start'
import Home from './pages/Home'
import AdList from './pages/AdList'
import AdDetail from './pages/AdDetail'

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return null
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <HashRouter>
      <ScrollTop />
      <Routes>
        <Route path="/" element={<Start />} />
        <Route path="/results" element={<Home />} />
        <Route path="/ads" element={<AdList />} />
        <Route path="/ads/:id" element={<AdDetail />} />
        <Route path="*" element={<Start />} />
      </Routes>
    </HashRouter>
  </React.StrictMode>,
)
