import { useEffect, useState, useRef, createContext, useContext } from 'react'
import { useParams, Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import rehypeRaw from 'rehype-raw'

const InsidePreContext = createContext(false)
import { Exercise, ExerciseStatus, ValidationResult as ValidationResultType } from '../types'
import { api } from '../api/client'
import ClusterStatus from '../components/ClusterStatus'
import ValidationResult from '../components/ValidationResult'

const POLL_INTERVAL_MS = 10_000

export default function ExerciseView() {
  const { exerciseId } = useParams<{ exerciseId: string }>()
  const [exercise, setExercise] = useState<Exercise | null>(null)
  const [status, setStatus] = useState<ExerciseStatus | null>(null)
  const [setupStatus, setSetupStatus] = useState<string>('pending') // pending | setting_up | ready | failed
  const [instructions, setInstructions] = useState<string>('')
  const [validationResult, setValidationResult] = useState<ValidationResultType | null>(null)
  const [hint, setHint] = useState<string>('')
  const [hintAttempt, setHintAttempt] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadingInstructions, setLoadingInstructions] = useState(true)
  const [starting, setStarting] = useState(false)
  const [injecting, setInjecting] = useState(false)
  const [validating, setValidating] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [error, setError] = useState<string>('')
  const [showCostConfirm, setShowCostConfirm] = useState(false)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const stopPolling = () => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }

  function mapClusterToStatus(cluster: any): Partial<ExerciseStatus> {
    return {
      cluster_id: cluster.id,
      cluster_status: cluster.status,
      cluster_url: cluster.es_url,
      cluster_username: cluster.username,
      cluster_password: cluster.password,
      kibana_url: cluster.kibana_url,
    }
  }

  const startPolling = () => {
    stopPolling()
    pollRef.current = setInterval(async () => {
      if (!exerciseId) return
      try {
        const data = await api.getExerciseStatus(exerciseId)
        if (data.cluster?.status) {
          const clusterSetupStatus = data.cluster.setup_status ?? 'pending'
          setSetupStatus(clusterSetupStatus)
          setStatus(prev =>
            prev
              ? { ...prev, cluster_status: data.cluster.status, ...mapClusterToStatus(data.cluster) }
              : prev
          )

          const clusterStatus = data.cluster.status
          if (clusterStatus === 'failed') {
            stopPolling()
            setError('Cluster creation failed. Please try starting the exercise again.')
            setStatus(null)
            return
          }

          // Stop polling once cluster is ready AND setup is settled
          if (clusterStatus === 'ready' && clusterSetupStatus !== 'setting_up') {
            stopPolling()
          }
          if (clusterStatus === 'deleted') {
            stopPolling()
          }
        }
      } catch {
        // Silently ignore polling errors
      }
    }, POLL_INTERVAL_MS)
  }

  useEffect(() => {
    if (!exerciseId) return

    async function init() {
      try {
        const [exerciseData, statusData] = await Promise.all([
          api.getExercise(exerciseId!),
          api.getExerciseStatus(exerciseId!).catch(() => null),
        ])
        setExercise(exerciseData)

        const clusterStatus = statusData?.cluster?.status
        if (statusData?.cluster && clusterStatus !== 'deleted' && clusterStatus !== 'failed') {
          const clusterSetupStatus = statusData.cluster.setup_status ?? 'pending'
          setSetupStatus(clusterSetupStatus)
          setStatus({
            exercise_id: exerciseId!,
            status: statusData.progress?.status ?? 'in_progress',
            validation_attempts: statusData.validation_attempts ?? 0,
            ...mapClusterToStatus(statusData.cluster),
          })
          // Keep polling if cluster still provisioning or setup is in progress
          if (clusterStatus === 'creating' || clusterSetupStatus === 'setting_up') {
            startPolling()
          }
        }
      } catch (err: any) {
        setError(err.message ?? 'Failed to load exercise')
      } finally {
        setLoading(false)
      }
    }

    async function loadInstructions() {
      try {
        const data = await api.getInstructions(exerciseId!)
        setInstructions(data.instructions)
      } catch {
        setInstructions('*Instructions unavailable.*')
      } finally {
        setLoadingInstructions(false)
      }
    }

    init()
    loadInstructions()

    return () => stopPolling()
  }, [exerciseId])

  const handleStartConfirmed = async () => {
    if (!exerciseId) return
    setShowCostConfirm(false)
    setStarting(true)
    setError('')
    try {
      const data = await api.startExercise(exerciseId)
      setSetupStatus('pending')
      setStatus({
        exercise_id: exerciseId,
        status: 'in_progress',
        cluster_id: data.cluster_id,
        cluster_status: 'creating',
        validation_attempts: 0,
        cost_estimate: data.cost_estimate?.estimated_total,
      })
      startPolling()
    } catch (err: any) {
      setError(err.message ?? 'Failed to start exercise')
    } finally {
      setStarting(false)
    }
  }

  const handleInjectChaos = async () => {
    if (!exerciseId) return
    setInjecting(true)
    setError('')
    try {
      await api.setupExercise(exerciseId)
      setSetupStatus('setting_up')
      startPolling() // poll until setup_status becomes 'ready'
    } catch (err: any) {
      setError(err.message ?? 'Failed to inject chaos')
      setInjecting(false)
      return
    }
    setInjecting(false)
  }

  const handleValidate = async () => {
    if (!exerciseId) return
    setValidating(true)
    setError('')
    try {
      const result = await api.validateExercise(exerciseId)
      setValidationResult(result)
      setHintAttempt(prev => prev + 1)
    } catch (err: any) {
      setError(err.message ?? 'Failed to validate solution')
    } finally {
      setValidating(false)
    }
  }

  const handleGetHint = async () => {
    if (!exerciseId) return
    setError('')
    try {
      const data = await api.getHints(exerciseId, hintAttempt)
      setHint(data.hint)
    } catch (err: any) {
      setError(err.message ?? 'Failed to get hint')
    }
  }

  const handleReset = async () => {
    if (!exerciseId || !window.confirm('Stop this exercise and delete the cluster?')) return
    setResetting(true)
    setError('')
    try {
      await api.stopExercise(exerciseId)
      setStatus(null)
      setSetupStatus('pending')
      setValidationResult(null)
      setHint('')
      setHintAttempt(1)
      stopPolling()
    } catch (err: any) {
      setError(err.message ?? 'Failed to reset exercise')
    } finally {
      setResetting(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-developer-blue flex items-center justify-center">
        <p className="text-xl text-white">Loading exercise...</p>
      </div>
    )
  }

  if (!exercise) {
    return (
      <div className="min-h-screen bg-developer-blue flex items-center justify-center">
        <div className="text-center">
          <p className="text-xl text-light-poppy mb-4">Exercise not found</p>
          <Link to="/exercises" className="text-light-teal hover:underline font-medium">
            Back to Exercises
          </Link>
        </div>
      </div>
    )
  }

  const isCreating = status?.cluster_status === 'creating'
  const isReady = status?.cluster_status === 'ready'
  const chaosInjected = setupStatus === 'ready'
  const chaosInProgress = setupStatus === 'setting_up'

  return (
    <div className="min-h-screen bg-developer-blue">
      {/* Cost confirmation modal */}
      {showCostConfirm && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl p-8 max-w-md w-full mx-4 shadow-2xl">
            <h3 className="text-2xl font-bold text-dark-ink mb-4">Start Exercise?</h3>
            <p className="text-ink mb-2">This will spin up an Elastic Cloud cluster.</p>
            <p className="text-ink mb-6">
              Estimated cost:{' '}
              <span className="font-bold text-dark-ink">~$2–5 USD</span> for a 4-hour session.
            </p>
            <div className="flex gap-3">
              <button onClick={handleStartConfirmed} className="btn-primary flex-1">
                Yes, Start
              </button>
              <button
                onClick={() => setShowCostConfirm(false)}
                className="btn-secondary flex-1"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Header */}
      <header className="bg-elastic-blue p-8 border-b-4 border-light-teal">
        <div className="max-w-6xl mx-auto">
          <Link
            to="/exercises"
            className="text-white hover:text-light-teal mb-4 inline-flex items-center gap-2 font-medium transition-colors"
          >
            <span>←</span> Back to Exercises
          </Link>
          <div className="accent-line mb-4"></div>
          <h1 className="text-4xl font-extrabold text-white">{exercise.title}</h1>
          <p className="text-white/90 mt-2 text-lg">{exercise.description}</p>
          <div className="mt-4 flex gap-4 text-sm">
            <span className="px-3 py-1 bg-white/10 text-white border border-white/30 rounded-full font-medium">
              {exercise.difficulty}
            </span>
            <span className="text-white/80">⏱ {exercise.estimated_duration_minutes} minutes</span>
          </div>
        </div>
      </header>

      <main className="p-8 max-w-6xl mx-auto">
        {/* Error banner */}
        {error && (
          <div className="mb-6 p-4 bg-red-900/60 border-2 border-red-400 rounded-lg flex items-start gap-3">
            <span className="text-xl flex-shrink-0">⚠️</span>
            <div className="flex-grow">
              <p className="font-bold text-red-200">Error</p>
              <p className="text-red-100">{error}</p>
            </div>
            <button
              onClick={() => setError('')}
              className="text-red-300 hover:text-white text-xl flex-shrink-0"
            >
              ✕
            </button>
          </div>
        )}

        {/* Learning Objectives */}
        <section className="card-dark mb-8">
          <div className="accent-line mb-4"></div>
          <h2 className="text-2xl font-bold mb-4 text-dark-ink">Learning Objectives</h2>
          <ul className="space-y-3">
            {exercise.learning_objectives.map((objective, idx) => (
              <li key={idx} className="flex items-start">
                <span className="text-light-teal mr-3 font-bold text-xl">✓</span>
                <span className="text-ink leading-relaxed">{objective}</span>
              </li>
            ))}
          </ul>
        </section>

        {/* Control Panel */}
        <section className="card-dark mb-8">
          <div className="accent-line mb-4"></div>
          <h2 className="text-2xl font-bold mb-4 text-dark-ink">Control Panel</h2>

          {!status ? (
            /* Phase 0: No cluster yet */
            <button
              onClick={() => setShowCostConfirm(true)}
              disabled={starting}
              className="btn-primary disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {starting ? 'Starting...' : 'Start Exercise'}
            </button>
          ) : (
            <>
              {/* Phase 1: Cluster provisioning */}
              {isCreating && (
                <div className="mb-6">
                  <p className="text-yellow mb-3 font-medium">
                    Provisioning cluster... This may take 5–10 minutes
                  </p>
                  <div className="w-full bg-light-grey rounded-full h-3 overflow-hidden">
                    <div className="bg-light-teal h-3 rounded-full w-1/2 animate-pulse"></div>
                  </div>
                  <p className="text-ink text-sm mt-2">Checking status every 10 seconds...</p>
                </div>
              )}

              {/* Phase 2: Cluster ready, chaos not yet injected */}
              {isReady && !chaosInjected && !chaosInProgress && (
                <div className="mb-6">
                  <div className="p-4 bg-green-900/30 border border-green-500/50 rounded-lg mb-4">
                    <p className="text-green-300 font-medium">
                      Cluster is ready. Now inject the chaos scenario to create the problematic conditions.
                    </p>
                  </div>
                  <button
                    onClick={handleInjectChaos}
                    disabled={injecting}
                    className="px-6 py-3 bg-light-poppy hover:bg-light-poppy/80 text-white font-bold rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed text-lg"
                  >
                    {injecting ? 'Injecting...' : '💥 Break It'}
                  </button>
                </div>
              )}

              {/* Phase 2b: Chaos injection in progress */}
              {isReady && chaosInProgress && (
                <div className="mb-6">
                  <p className="text-yellow mb-3 font-medium">
                    Injecting chaos... Creating broken index and loading 500K log documents
                  </p>
                  <div className="w-full bg-light-grey rounded-full h-3 overflow-hidden">
                    <div className="bg-light-poppy h-3 rounded-full w-2/3 animate-pulse"></div>
                  </div>
                  <p className="text-ink text-sm mt-2">This takes a few minutes. Checking status every 10 seconds...</p>
                </div>
              )}

              {/* Phase 3: Chaos active — validate and solve */}
              {isReady && chaosInjected && (
                <div className="flex flex-wrap gap-3 mb-6">
                  <button
                    onClick={handleValidate}
                    disabled={validating}
                    className="btn-primary disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {validating ? 'Validating...' : 'Validate Solution'}
                  </button>
                  <button onClick={handleGetHint} className="btn-secondary">
                    Get Hint
                  </button>
                  <button
                    onClick={handleReset}
                    disabled={resetting}
                    className="px-4 py-2 border-2 border-light-poppy text-light-poppy rounded-lg font-medium hover:bg-light-poppy/10 transition-colors disabled:opacity-50"
                  >
                    {resetting ? 'Stopping...' : 'Reset Exercise'}
                  </button>
                </div>
              )}

              {isReady && (
                <ClusterStatus
                  clusterUrl={status.cluster_url!}
                  username={status.cluster_username!}
                  password={status.cluster_password!}
                  kibanaUrl={status.kibana_url!}
                />
              )}

              {hint && (
                <div className="mt-4 p-4 bg-yellow/10 border-l-4 border-yellow rounded-lg">
                  <p className="font-bold text-dark-ink mb-1">💡 Hint</p>
                  <p className="text-ink whitespace-pre-line">{hint}</p>
                </div>
              )}

              {/* Reset always available when cluster exists */}
              {isReady && !chaosInjected && !chaosInProgress && (
                <div className="mt-4">
                  <button
                    onClick={handleReset}
                    disabled={resetting}
                    className="px-4 py-2 border-2 border-light-poppy text-light-poppy rounded-lg font-medium hover:bg-light-poppy/10 transition-colors disabled:opacity-50 text-sm"
                  >
                    {resetting ? 'Stopping...' : 'Delete Cluster'}
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Instructions */}
        <section className="card-dark mb-8">
          <div className="accent-line mb-4"></div>
          <h2 className="text-2xl font-bold mb-4 text-dark-ink">Instructions</h2>
          {loadingInstructions ? (
            <p className="text-ink">Loading instructions...</p>
          ) : (
            <div className="prose prose-slate max-w-none">
              <div className="text-ink">
              <ReactMarkdown
                rehypePlugins={[rehypeRaw]}
                components={{
                  h1: ({node, ...props}) => <h1 className="text-3xl font-bold text-dark-ink mt-8 mb-4" {...props} />,
                  h2: ({node, ...props}) => <h2 className="text-2xl font-bold text-dark-ink mt-6 mb-3" {...props} />,
                  h3: ({node, ...props}) => <h3 className="text-xl font-bold text-dark-ink mt-4 mb-2" {...props} />,
                  p: ({node, ...props}) => <p className="text-ink leading-relaxed mb-4" {...props} />,
                  ul: ({node, ...props}) => <ul className="list-disc pl-6 mb-4 text-ink space-y-2" {...props} />,
                  ol: ({node, ...props}) => <ol className="list-decimal pl-6 mb-4 text-ink space-y-2" {...props} />,
                  li: ({node, ...props}) => <li className="text-ink leading-relaxed" {...props} />,
                  pre: ({node, children, ...props}) => (
                    <InsidePreContext.Provider value={true}>
                      <pre className="bg-slate-900 border border-slate-700 rounded-lg p-4 mb-4 overflow-x-auto font-mono text-sm text-slate-100 whitespace-pre" {...props}>
                        {children}
                      </pre>
                    </InsidePreContext.Provider>
                  ),
                  code: ({node, className, children, ...props}) => {
                    const inPre = useContext(InsidePreContext)
                    if (inPre) {
                      return <code {...props}>{children}</code>
                    }
                    return (
                      <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-800 font-mono text-sm border border-slate-300" {...props}>
                        {children}
                      </code>
                    )
                  },
                  a: ({node, ...props}) => <a className="text-elastic-blue hover:text-light-teal underline" {...props} />,
                  strong: ({node, ...props}) => <strong className="font-bold text-dark-ink" {...props} />,
                  blockquote: ({node, ...props}) => <blockquote className="border-l-4 border-light-teal pl-4 italic text-ink my-4" {...props} />,
                  table: ({node, ...props}) => <table className="border-collapse border border-developer-blue my-4 w-full" {...props} />,
                  thead: ({node, ...props}) => <thead className="bg-light-grey" {...props} />,
                  th: ({node, ...props}) => <th className="border border-developer-blue px-4 py-2 text-dark-ink font-bold text-left" {...props} />,
                  td: ({node, ...props}) => <td className="border border-developer-blue px-4 py-2 text-ink" {...props} />,
                }}
              >
                {instructions}
              </ReactMarkdown>
              </div>
            </div>
          )}
        </section>

        {/* Validation Results */}
        {validationResult && (
          <ValidationResult result={validationResult} />
        )}
      </main>
    </div>
  )
}
