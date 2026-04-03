export interface Exercise {
  id: string
  title: string
  description: string
  difficulty: 'beginner' | 'intermediate' | 'advanced'
  estimated_duration_minutes: number
  learning_objectives: string[]
}

export interface ExerciseStatus {
  exercise_id: string
  status: 'not_started' | 'creating' | 'ready' | 'in_progress' | 'completed' | 'failed'
  cluster_id?: string
  cluster_status?: 'creating' | 'ready' | 'deleting' | 'deleted'
  cluster_url?: string
  cluster_username?: string
  cluster_password?: string
  kibana_url?: string
  started_at?: string
  completed_at?: string
  validation_attempts: number
  cost_estimate?: number
}

export interface ValidationCheck {
  name: string
  description: string
  passed: boolean
  actual_value?: string
  expected_value?: string
  severity: 'critical' | 'warning' | 'info'
  hint?: string
}

export interface ValidationResult {
  passed: boolean
  checks: ValidationCheck[]
  total_count: number
  passed_count: number
  hint?: string
  all_passed: boolean
}

export interface Cluster {
  id: string
  deployment_id: string
  exercise_id: string
  region: string
  status: 'creating' | 'ready' | 'deleting' | 'deleted' | 'failed'
  setup_status?: 'pending' | 'setting_up' | 'ready' | 'failed'
  es_url?: string
  kibana_url?: string
  username?: string
  password?: string
  created_at: string
  deleted_at?: string
  hourly_rate: number
  estimated_cost: number
}
