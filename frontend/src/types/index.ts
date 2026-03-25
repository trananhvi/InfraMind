export type Severity = 'info' | 'warn' | 'critical'
export type StackId = 'sonic' | 'cisco' | 'linux' | 'k8s' | 'docker'
export type ViewId  = 'dashboard' | 'config' | 'global-settings'
export type ConnStatus = 'connected' | 'disconnected' | 'testing' | 'error'

export interface InfraEvent {
  id:           string
  timestamp:    string
  source_agent: string
  tier:         string
  severity:     Severity
  entity:       string
  metric:       string
  value:        number
  tags:         string[]
  raw:          Record<string, unknown>
}

export interface Issue {
  id:        string
  entity:    string
  metric:    string
  value:     number
  severity:  Severity
  timestamp: string
  tags:      string[]
  diagnosis?: string
  fixes?:    Fix[]
}

export interface Fix {
  label:            string
  action_type:      string
  command:          string
  requires_approval: boolean
}

export interface MetricPoint { t: string; v: number }

export interface StackStatus {
  id:          StackId
  label:       string
  conn_status: ConnStatus
  issue_count: number
  warn_count:  number
  last_seen?:  string
}

export interface StackConfig {
  id:       StackId
  fields:   Record<string, string>
  status:   ConnStatus
  message?: string
}

export interface DashboardData {
  metrics:  Record<string, number | string>
  issues:   Issue[]
  healthy:  HealthyItem[]
  history:  MetricPoint[]
}

export interface HealthyItem {
  name:  string
  value: string
}

export interface DiagnosisResponse {
  issue_id:  string
  diagnosis: string
  fixes:     Fix[]
  ai_used:   boolean
}
