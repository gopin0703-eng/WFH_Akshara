export type Role = 'EMPLOYEE' | 'MANAGER' | 'MANAGEMENT' | 'ADMIN';

export interface User {
  id: number;
  employee_code?: string;
  name: string;
  email: string;
  role: Role;
  department: string;
  designation?: string;
  manager_id: number | null;
  active: boolean;
  work_schedule_id?: number | null;
  timezone?: string;
}

export interface SessionRow {
  id: number;
  employee_id: number;
  started: string;
  ended: string | null;
  seconds: number;
  break_seconds: number;
  unverified_seconds: number;
  auto_closed?: boolean;
}

export interface DashboardData {
  date: string;
  people: User[];
  sessions: SessionRow[];
  status: 'working' | 'break' | 'stopped';
  verified_seconds: number;
  unverified_seconds: number;
  break_seconds: number;
  idle_seconds: number;
  active_app_seconds: number;
  monitoring: boolean;
  schedule?: {
    name: string;
    start_time: string;
    end_time: string;
    timezone: string;
    expected_net_minutes: number;
    break_allowance_minutes: number;
  } | null;
}

export interface TaskItem {
  id: number;
  employee_id: number;
  project_name: string;
  sprint_name: string;
  title: string;
  description: string;
  priority: string;
  status: 'TODO' | 'IN_PROGRESS' | 'IN_REVIEW' | 'COMPLETED' | 'REWORK_REQUIRED' | 'CANCELLED';
  due_date: string;
  estimated_hours: number;
  actual_hours: number;
  progress: number;
  deliverable: string;
  quality_rating: number | null;
  rework_count: number;
  subtasks: { id: number; title: string; is_completed: boolean }[];
  reviews: { id: number; reviewer_id: number; decision: string; quality_rating: number; remarks: string; created_at: string }[];
}

export interface AnalyticsRow {
  employee_id: number;
  name: string;
  department: string;
  role: string;
  date: string;
  seconds: Record<string, number>;
  net_working_seconds: number;
  monitored: number;
  verified: number;
  break_seconds: number;
  unverified_seconds: number;
  idle_seconds: number;
  productive_pct: number;
  schedule_pct: number;
  tasks: number;
  completed: number;
  overdue: number;
  quality: number | null;
  contribution_score: number | null;
  score_breakdown?: {
    score: number | null;
    note: string;
    components: Record<string, { score: number | null; weight: number; applicable: boolean }>;
  };
  portal_counts: Record<string, number>;
  observation: string;
}

export interface ApprovalItem {
  id: number;
  employee_id: number;
  employee_name: string;
  request_type: string;
  target_date: string;
  start_time: string | null;
  end_time: string | null;
  requested_category: string;
  explanation: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  created_at: string;
  decisions: { reviewer_id: number; decision: string; remarks: string; created_at: string }[];
}

export interface NotificationItem {
  id: number;
  title: string;
  message: string;
  category: string;
  is_read: boolean;
  link_path: string;
  created_at: string;
}
