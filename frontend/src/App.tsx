import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import Home from './pages/Home'
import { Setup } from './pages/Setup'
import ExerciseList from './pages/ExerciseList'
import ExerciseView from './pages/ExerciseView'
import api from './api/client'

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const [isConfigured, setIsConfigured] = useState<boolean | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const checkConfig = async () => {
      try {
        const status = await api.getConfigStatus()
        setIsConfigured(status.configured)
      } catch (err) {
        console.error('Failed to check configuration:', err)
        setIsConfigured(false)
      } finally {
        setIsLoading(false)
      }
    }
    checkConfig()
  }, [])

  if (isLoading) {
    return (
      <div className="min-h-screen bg-deep-navy flex items-center justify-center">
        <div className="text-white">Loading...</div>
      </div>
    )
  }

  if (!isConfigured) {
    return <Navigate to="/setup" replace />
  }

  return <>{children}</>
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/setup" element={<Setup />} />
        <Route
          path="/exercises"
          element={
            <ProtectedRoute>
              <ExerciseList />
            </ProtectedRoute>
          }
        />
        <Route
          path="/exercises/:exerciseId"
          element={
            <ProtectedRoute>
              <ExerciseView />
            </ProtectedRoute>
          }
        />
      </Routes>
    </BrowserRouter>
  )
}

export default App
