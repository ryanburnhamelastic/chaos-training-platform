import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useEffect, useState, Component, ReactNode } from 'react'

class ErrorBoundary extends Component<{ children: ReactNode }, { error: string | null }> {
  constructor(props: { children: ReactNode }) {
    super(props)
    this.state = { error: null }
  }
  static getDerivedStateFromError(error: Error) {
    return { error: error.message }
  }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-developer-blue flex items-center justify-center p-8">
          <div className="bg-white rounded-xl p-8 max-w-2xl w-full">
            <h2 className="text-2xl font-bold text-dark-ink mb-4">Something went wrong</h2>
            <pre className="bg-light-grey p-4 rounded text-sm text-dark-ink overflow-auto">{this.state.error}</pre>
            <button onClick={() => window.location.href = '/exercises'} className="btn-primary mt-4">
              Back to Exercises
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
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
              <ErrorBoundary>
                <ExerciseView />
              </ErrorBoundary>
            </ProtectedRoute>
          }
        />
      </Routes>
    </BrowserRouter>
  )
}

export default App
