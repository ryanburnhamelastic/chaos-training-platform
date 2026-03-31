import { Link, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import api from '../api/client'

export default function Home() {
  const navigate = useNavigate()
  const [isConfigured, setIsConfigured] = useState<boolean | null>(null)

  useEffect(() => {
    const checkConfig = async () => {
      try {
        const status = await api.getConfigStatus()
        setIsConfigured(status.configured)
      } catch (err) {
        console.error('Failed to check configuration:', err)
        setIsConfigured(false)
      }
    }
    checkConfig()
  }, [])

  const handleGetStarted = () => {
    if (isConfigured === false) {
      navigate('/setup')
    } else {
      navigate('/exercises')
    }
  }

  return (
    <div className="min-h-screen bg-developer-blue">
      {/* Elastic Brand: Hero section with Elastic Blue background */}
      <header className="bg-elastic-blue p-12 border-b-4 border-light-teal">
        <div className="max-w-6xl mx-auto">
          <div className="accent-line mb-4"></div>
          <h1 className="text-5xl font-extrabold text-white mb-4">
            Elastic Chaos Engineering Training
          </h1>
          <p className="text-xl text-white/90 max-w-3xl">
            Learn to diagnose and fix Elasticsearch issues through hands-on exercises
          </p>
        </div>
      </header>

      <main className="p-8 max-w-6xl mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 mb-12">
          {/* Welcome Card - Elastic Brand: White background with Developer Blue border */}
          <section className="card-dark">
            <div className="accent-line mb-4"></div>
            <h2 className="text-2xl font-bold text-dark-ink mb-4">Welcome</h2>
            <p className="text-ink mb-4">
              This platform provides hands-on chaos engineering exercises designed to teach
              you how to diagnose and fix common Elasticsearch operational issues.
            </p>
            <p className="text-ink mb-6">
              You'll work with real Elastic Cloud clusters, intentionally break them,
              and learn the tools and techniques to restore them to health.
            </p>
            <button onClick={handleGetStarted} className="btn-primary">
              {isConfigured === null ? 'Loading...' : 'Get Started'}
            </button>
          </section>

          {/* How It Works Card */}
          <section className="card">
            <div className="accent-line mb-4"></div>
            <h2 className="text-2xl font-bold text-dark-ink mb-4">How It Works</h2>
            <ol className="space-y-3 text-ink">
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">1.</span>
                <span>Choose an exercise from the catalog</span>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">2.</span>
                <span>Click "Start" to create a real Elastic Cloud cluster</span>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">3.</span>
                <span>The cluster will be misconfigured with a specific issue</span>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">4.</span>
                <span>Use Kibana Dev Tools to diagnose and fix the problem</span>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">5.</span>
                <span>Validate your solution to complete the exercise</span>
              </li>
            </ol>
          </section>
        </div>

        {/* Prerequisites - Elastic Brand: White card with Yellow left border for warnings */}
        <section className="bg-white border-l-4 border-yellow rounded-lg p-6 max-w-3xl mx-auto shadow-sm">
          <h3 className="text-xl font-bold mb-4 text-dark-ink flex items-center gap-2">
            <span className="text-2xl">⚠️</span>
            Prerequisites
          </h3>
          <ul className="space-y-3 text-dark-ink ml-6">
            <li className="flex items-start gap-2">
              <span className="text-elastic-blue text-lg">•</span>
              <span>Elastic Cloud API key</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-elastic-blue text-lg">•</span>
              <span>Basic Elasticsearch knowledge</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-elastic-blue text-lg">•</span>
              <span>$10-20 budget for exercises</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-elastic-blue text-lg">•</span>
              <span>Clusters auto-delete after 4 hours</span>
            </li>
          </ul>
        </section>
      </main>
    </div>
  )
}
