import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import ExerciseCard from '../components/ExerciseCard'
import { Exercise } from '../types'
import api from '../api/client'

type ExerciseProgress = {
  status: string
  started_at: string | null
  completed_at: string | null
  validation_attempts: number
}

type ProgressSummary = {
  completed: number
  in_progress: number
  not_started: number
  total: number
  completion_percentage: number
}

export default function ExerciseList() {
  const [exercises, setExercises] = useState<Exercise[]>([])
  const [progress, setProgress] = useState<Record<string, ExerciseProgress>>({})
  const [summary, setSummary] = useState<ProgressSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    async function loadData() {
      try {
        const [exercisesData, progressData, summaryData] = await Promise.all([
          api.getExercises(),
          api.getAllExerciseProgress(),
          api.getProgressSummary(),
        ])
        setExercises(exercisesData)
        setProgress(progressData)
        setSummary(summaryData)
      } catch (err) {
        setError('Failed to load exercises')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }

    loadData()
  }, [])

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <p className="text-xl text-gray-400">Loading exercises...</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <p className="text-xl text-red-400 mb-4">{error}</p>
          <Link to="/" className="text-electric-teal hover:underline">
            Go Home
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-developer-blue">
      {/* Elastic Brand: Elastic Blue hero header */}
      <header className="bg-elastic-blue p-8 border-b-4 border-light-teal">
        <div className="max-w-7xl mx-auto">
          <Link to="/" className="text-white hover:text-light-teal mb-4 inline-flex items-center gap-2 font-medium transition-colors">
            <span>←</span> Back to Home
          </Link>
          <div className="accent-line mb-4"></div>
          <h1 className="text-4xl font-extrabold text-white mb-2">Exercise Catalog</h1>
          <p className="text-white/90 text-lg">
            Choose an exercise to begin your chaos engineering training
          </p>

          {/* Elastic Brand: Progress Summary - White card */}
          {summary && (
            <div className="mt-8 bg-white rounded-lg p-6 max-w-2xl border-2 border-light-teal shadow-lg">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <div className="accent-line mb-2"></div>
                  <h2 className="text-xl font-bold text-dark-ink">Your Progress</h2>
                </div>
                <span className="text-3xl font-extrabold text-elastic-blue">
                  {summary.completed}/{summary.total}
                </span>
              </div>

              {/* Elastic Brand: Progress Bar with Light Teal */}
              <div className="w-full bg-light-grey rounded-full h-4 mb-6 overflow-hidden">
                <div
                  className="bg-light-teal h-4 rounded-full transition-all duration-500"
                  style={{ width: `${summary.completion_percentage}%` }}
                />
              </div>

              {/* Elastic Brand: Stats with brand colors */}
              <div className="grid grid-cols-3 gap-4">
                <div className="text-center bg-light-grey rounded-lg p-3">
                  <div className="text-3xl font-bold text-light-teal">{summary.completed}</div>
                  <div className="text-ink text-sm font-medium">Completed</div>
                </div>
                <div className="text-center bg-light-grey rounded-lg p-3">
                  <div className="text-3xl font-bold text-yellow">{summary.in_progress}</div>
                  <div className="text-ink text-sm font-medium">In Progress</div>
                </div>
                <div className="text-center bg-light-grey rounded-lg p-3">
                  <div className="text-3xl font-bold text-ink">{summary.not_started}</div>
                  <div className="text-ink text-sm font-medium">Not Started</div>
                </div>
              </div>
            </div>
          )}
        </div>
      </header>

      <main className="p-8">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 max-w-7xl mx-auto">
          {exercises.map((exercise) => (
            <ExerciseCard
              key={exercise.id}
              exercise={exercise}
              progress={progress[exercise.id]}
            />
          ))}
        </div>
      </main>
    </div>
  )
}
