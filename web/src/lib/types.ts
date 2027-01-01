/** Shapes of the portal API (api/schemas/portal.py). */

export type Role = 'SUPER_ADMIN' | 'ADMIN' | 'MANAGER' | 'STAFF' | 'AUDITOR'
export type Level = 'NONE' | 'VIEW' | 'EDIT'
export type Module =
  | 'DASHBOARD'
  | 'DOCUMENTS'
  | 'ASSISTANT'
  | 'ESCALATIONS'
  | 'CONVERSATIONS'
  | 'MONITORING'
  | 'COLLEGES'
  | 'USERS'

export type ModuleAccess = { module: Module; access: Level }
export type Page<T> = { items: T[]; total: number }

export type SessionUser = {
  id: number
  name: string
  email: string
  role: Role
  college_id: number | null
  college_name: string | null
  must_change_password: boolean
  last_login_at: string | null
  module_access: ModuleAccess[]
}

export type User = {
  id: number
  college_id: number | null
  college_name: string | null
  name: string
  email: string
  employee_id: string
  phone_number: string | null
  role: Role
  status: 'ACTIVE' | 'INACTIVE'
  manager_id: number | null
  must_change_password: boolean
  last_login_at: string | null
  access_expires_at: string | null
  created_at: string
  module_access: ModuleAccess[]
  can_manage: boolean
}

export type College = {
  id: number
  college_name: string
  entity_type: 'GROUP' | 'COLLEGE' | 'CAMPUS' | 'DEPARTMENT' | 'OFFICE'
  code: string | null
  short_name: string | null
  college_type: string | null
  established_year: number | null
  affiliated_university: string | null
  about: string | null
  contact_person: string | null
  contact_email: string | null
  contact_phone: string | null
  address: string | null
  city: string | null
  state: string | null
  pincode: string | null
  website: string | null
  accreditation: string | null
  parent_id: number | null
  managed_by_id: number | null
  is_active: boolean
  parent_name: string | null
  managed_by_name: string | null
  user_count: number
  document_count: number
  course_count: number
  facility_count: number
  open_escalations: number
  can_edit: boolean
  can_move: boolean
}

export type Course = {
  id: number
  program_level: string
  course_name: string
  course_code: string | null
  duration: string | null
  intake_capacity: number | null
  department: string | null
  status: string
  eligibility: string | null
  fees: string | null
  course_details: string | null
  career_opportunities: string | null
}

export type Facility = { id: number; name: string; description: string | null }

export type Extraction = {
  college_profile: Record<string, string | number | null>
  courses: Array<Partial<Course> & { course_name: string }>
  facilities: Array<{ name: string; description: string | null }>
}

export type Category =
  | 'ADMISSIONS'
  | 'FEES'
  | 'COURSES'
  | 'PLACEMENTS'
  | 'HOSTEL'
  | 'SCHOLARSHIPS'
  | 'ACCREDITATION'
  | 'CIRCULARS'
  | 'POLICIES'
  | 'OTHER'
export type Visibility = 'PUBLIC' | 'INTERNAL'
export type IngestStatus = 'PROCESSING' | 'READY' | 'FAILED'

export type CollegeDocument = {
  id: number
  college_id: number
  college_name: string | null
  title: string
  description: string | null
  category: Category
  visibility: Visibility
  academic_year: string | null
  valid_until: string | null
  filename: string
  size_bytes: number
  version: number
  status: IngestStatus
  error: string | null
  chunk_count: number
  times_used: number
  last_used_at: string | null
  uploaded_by_name: string | null
  created_at: string
  updated_at: string
}

export type DocumentPage = Page<CollegeDocument> & {
  status_counts: Partial<Record<IngestStatus, number>>
}
export type Passage = { chunk_index: number; text_content: string }
export type OfficialDocument = {
  id: number
  document_ref: string
  chunk_count: number
  created_at: string
}

export type AskSource = {
  title: string
  college_name: string | null
  document_id: number | null
  visibility: string
  excerpt: string
  similarity: number | null
}
export type AskResponse = { answer: string; sources: AskSource[] }

export type EscalationStatus = 'pending' | 'in_progress' | 'resolved'
export type Priority = 'LOW' | 'NORMAL' | 'HIGH' | 'URGENT'

export type Escalation = {
  id: number
  sender: string
  channel: 'whatsapp' | 'web'
  query_text: string
  reason: string | null
  status: EscalationStatus
  priority: Priority
  college_id: number | null
  college_name: string | null
  assigned_to_id: number | null
  assigned_to_name: string | null
  level: number
  created_at: string
  due_at: string | null
  first_reply_at: string | null
  resolved_at: string | null
  overdue: boolean
}
export type ThreadMessage = {
  id: number
  kind: 'STUDENT' | 'REPLY' | 'NOTE' | 'SYSTEM'
  body: string
  author_name: string | null
  delivered: boolean | null
  created_at: string
}
export type ChatTurn = { id: number; role: string; content: string; created_at: string }
export type EscalationDetail = Escalation & { thread: ThreadMessage[]; transcript: ChatTurn[] }
export type EscalationPage = Page<Escalation> & {
  status_counts: Partial<Record<EscalationStatus, number>>
  overdue: number
}
export type PersonOption = { id: number; name: string; role: Role; college_name: string | null }

export type Conversation = {
  id: number
  student: string
  channel: 'whatsapp' | 'web'
  college_name: string | null
  message_count: number
  last_message: string
  created_at: string
  last_message_at: string
}
export type ConversationDetail = Conversation & { messages: ChatTurn[] }

export type DayPoint = { day: string; questions: number; escalations: number; resolved: number }
export type HeatCell = { weekday: number; hour: number; count: number }
export type LabelCount = { key: string; count: number }
export type CoverageRow = {
  college_id: number
  college_name: string
  counts: Partial<Record<Category, number>>
}
export type Dashboard = {
  days: number
  kpis: {
    documents: number
    documents_ready: number
    documents_failed: number
    passages: number
    questions: number
    questions_before: number
    students: number
    open_escalations: number
    overdue_escalations: number
    resolved: number
    resolution_rate: number | null
    avg_first_reply_hours: number | null
    avg_resolution_hours: number | null
  }
  daily: DayPoint[]
  heatmap: HeatCell[]
  topics: LabelCount[]
  categories: LabelCount[]
  coverage: CoverageRow[]
  escalations_by_college: Array<{
    college_id: number | null
    college_name: string
    pending: number
    in_progress: number
    resolved: number
  }>
  workload: Array<{ name: string; open: number; overdue: number }>
  attention: Escalation[]
  unanswered: LabelCount[]
  demand_branches: string[]
  demand: Array<{ college: string; counts: Record<string, number> }>
  ageing: LabelCount[]
  on_time_by_college: Rate[]
  on_time_by_person: Rate[]
  channels: LabelCount[]
  languages: LabelCount[]
  answers_rated: number
  answers_helpful: number
  top_documents: LabelCount[]
  unused_documents: number
}
export type Rate = { name: string; on_time: number; total: number }

export type GapStatus = 'OPEN' | 'ANSWERED' | 'DISMISSED'
export type Gap = {
  id: number
  question: string
  college_id: number | null
  college_name: string | null
  times: number
  status: GapStatus
  first_seen: string
  last_seen: string
  closed_by_name: string | null
  document_id: number | null
}
export type GapPage = Page<Gap> & { status_counts: Partial<Record<GapStatus, number>> }

export type DraftReply = { draft: string | null; sources: string[] }

export type Notification = {
  id: number
  module: Module
  title: string
  body: string
  target_id: number | null
  created_at: string
  read_at: string | null
}
export type NotificationList = { unread: number; items: Notification[] }

export type CutoffPoint = {
  branch_code: string
  branch: string
  year: number
  community: string
  mark: number | null
}

export type AuditItem = {
  id: number
  created_at: string
  actor_name: string
  actor_role: Role | null
  action: string
  target_type: string
  target_name: string | null
  college_id: number | null
  college_name: string | null
  changes: Record<string, [unknown, unknown]> | null
  ip_address: string | null
}
export type Monitoring = {
  services: Array<{ name: string; state: 'ok' | 'warn' | 'down'; detail: string }>
  processing: number
  failed: CollegeDocument[]
  expiring: CollegeDocument[]
  unrouted_escalations: number
  unrouted_conversations: number
  storage_bytes: number
  recent: AuditItem[]
}
