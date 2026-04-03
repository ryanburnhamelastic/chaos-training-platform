import { Exercise, ExerciseStatus, ValidationResult, Cluster } from '../types'

const baseURL = ''

// Fetch helper with error handling
async function fetchJSON<T>(
  endpoint: string,
  options?: RequestInit
): Promise<T> {
  const url = `${baseURL}${endpoint}`

  const response = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  })

  if (!response.ok) {
    const error = await response.json().catch(() => ({
      detail: `HTTP error! status: ${response.status}`,
    }))
    throw new Error(error.detail || error.message || 'Request failed')
  }

  return response.json()
}

export const api = {
  // Health check
  async health() {
    return fetchJSON('/api/health')
  },

  // Exercises
  async getExercises(): Promise<Exercise[]> {
    return fetchJSON('/api/exercises')
  },

  async getExercise(exerciseId: string): Promise<Exercise> {
    return fetchJSON(`/api/exercises/${exerciseId}`)
  },

  async startExercise(exerciseId: string): Promise<ExerciseStatus> {
    return fetchJSON(`/api/exercises/${exerciseId}/start`, {
      method: 'POST',
    })
  },

  async setupExercise(exerciseId: string): Promise<{ status: string; cluster_id: string; message: string }> {
    return fetchJSON(`/api/exercises/${exerciseId}/setup`, {
      method: 'POST',
    })
  },

  async getExerciseStatus(exerciseId: string): Promise<ExerciseStatus> {
    return fetchJSON(`/api/exercises/${exerciseId}/status`)
  },

  async validateExercise(exerciseId: string): Promise<ValidationResult> {
    return fetchJSON(`/api/exercises/${exerciseId}/validate`, {
      method: 'POST',
    })
  },

  async getHints(exerciseId: string, attempt: number = 1): Promise<{ hint: string }> {
    return fetchJSON(`/api/exercises/${exerciseId}/hints?attempt=${attempt}`)
  },

  async stopExercise(exerciseId: string): Promise<{ status: string }> {
    return fetchJSON(`/api/exercises/${exerciseId}`, {
      method: 'DELETE',
    })
  },

  async getInstructions(exerciseId: string): Promise<{ instructions: string }> {
    return fetchJSON(`/api/exercises/${exerciseId}/instructions`)
  },

  // Clusters
  async getClusters(): Promise<Cluster[]> {
    return fetchJSON('/api/clusters')
  },

  async getCluster(clusterId: string): Promise<Cluster> {
    return fetchJSON(`/api/clusters/${clusterId}`)
  },

  async deleteCluster(clusterId: string): Promise<{ status: string }> {
    return fetchJSON(`/api/clusters/${clusterId}`, {
      method: 'DELETE',
    })
  },

  async getCostSummary(): Promise<{
    total_spent_this_month: number
    active_clusters: number
    hourly_burn_rate: number
  }> {
    return fetchJSON('/api/clusters/cost/summary')
  },

  // Settings
  async getConfigStatus(): Promise<{ configured: boolean; has_api_key: boolean }> {
    return fetchJSON('/api/settings/status')
  },

  async saveConfig(config: { ec_api_key: string }): Promise<{
    status: string
    message: string
    configured: boolean
  }> {
    return fetchJSON('/api/settings/setup', {
      method: 'POST',
      body: JSON.stringify(config),
    })
  },

  async verifyApiKey(apiKey: string): Promise<{
    valid: boolean
    message: string
  }> {
    return fetchJSON('/api/settings/verify-api-key', {
      method: 'POST',
      body: JSON.stringify({ ec_api_key: apiKey }),
    })
  },

  async resetConfig(): Promise<{
    status: string
    message: string
    configured: boolean
  }> {
    return fetchJSON('/api/settings/reset', {
      method: 'DELETE',
    })
  },

  // Progress
  async getProgressSummary(): Promise<{
    completed: number
    in_progress: number
    not_started: number
    total: number
    completion_percentage: number
  }> {
    return fetchJSON('/api/progress/summary')
  },

  async getAllExerciseProgress(): Promise<Record<string, {
    status: string
    started_at: string | null
    completed_at: string | null
    validation_attempts: number
  }>> {
    return fetchJSON('/api/progress/exercises')
  },

  async getExerciseProgress(exerciseId: string): Promise<{
    exercise_id: string
    status: string
    started_at: string | null
    completed_at: string | null
    validation_attempts: number
  }> {
    return fetchJSON(`/api/progress/exercises/${exerciseId}`)
  },

  async resetExerciseProgress(exerciseId: string): Promise<{
    exercise_id: string
    status: string
    message: string
  }> {
    return fetchJSON(`/api/progress/exercises/${exerciseId}/reset`, {
      method: 'POST',
    })
  },
}

export default api
