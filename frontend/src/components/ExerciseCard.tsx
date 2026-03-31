import { Link } from 'react-router-dom'
import { Exercise } from '../types'

interface ExerciseProgress {
  status: string
  started_at: string | null
  completed_at: string | null
  validation_attempts: number
}

interface ExerciseCardProps {
  exercise: Exercise
  progress?: ExerciseProgress
}

export default function ExerciseCard({ exercise, progress }: ExerciseCardProps) {
  // Elastic Brand: Use brand colors with proper contrast for readability
  const difficultyColors = {
    beginner: 'bg-light-teal/10 text-dark-ink border-light-teal',
    intermediate: 'bg-yellow/10 text-dark-ink border-yellow',
    advanced: 'bg-light-poppy/10 text-dark-ink border-light-poppy',
  }

  const getStatusBadge = () => {
    const status = progress?.status || 'not_started'

    switch (status) {
      case 'completed':
        return (
          <span className="px-3 py-1 rounded-full text-sm bg-light-teal/10 text-dark-ink border border-light-teal font-medium">
            ✅ Completed
          </span>
        )
      case 'in_progress':
        return (
          <span className="px-3 py-1 rounded-full text-sm bg-yellow/10 text-dark-ink border border-yellow font-medium">
            🔄 In Progress
          </span>
        )
      default:
        return (
          <span className="px-3 py-1 rounded-full text-sm bg-light-grey text-ink border border-developer-blue font-medium">
            ⭕ Not Started
          </span>
        )
    }
  }

  return (
    <Link to={`/exercises/${exercise.id}`} className="bg-white rounded-lg p-6 border-2 border-developer-blue hover:border-light-teal transition-colors shadow-sm block h-full">
      <div className="flex flex-col h-full">
        <div className="mb-4 flex items-center justify-between gap-2">
          <span
            className={`px-3 py-1 rounded-full text-sm border font-medium ${
              difficultyColors[exercise.difficulty]
            }`}
          >
            {exercise.difficulty}
          </span>
          {getStatusBadge()}
        </div>

        <h3 className="text-2xl font-bold mb-2 text-dark-ink">{exercise.title}</h3>
        <p className="text-ink mb-4 flex-grow leading-relaxed">{exercise.description}</p>

        <div className="pt-4 border-t border-light-grey space-y-2">
          <p className="text-sm text-ink">
            ⏱️ Estimated time: {exercise.estimated_duration_minutes} minutes
          </p>
          {progress?.validation_attempts > 0 && (
            <p className="text-sm text-ink">
              🎯 {progress.validation_attempts} validation attempt{progress.validation_attempts !== 1 ? 's' : ''}
            </p>
          )}
          {progress?.completed_at && (
            <p className="text-sm text-light-teal font-medium">
              ✓ Completed {new Date(progress.completed_at).toLocaleDateString()}
            </p>
          )}
        </div>
      </div>
    </Link>
  )
}
