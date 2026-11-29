import { del, get, post, put, session } from './client'

/** 입장 방식. APPROVAL: 명단에 없는 학생은 참여 요청 → 교수자 수락 / OPEN: 코드만 있으면 바로 입장 */
export type JoinMode = 'APPROVAL' | 'OPEN'
export type EnrollmentStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'REMOVED'

export type JoinRequest = { invite_code: string; student_no: string }
export type JoinResult = {
  class_id: number
  class_name: string
  status: 'APPROVED' | 'PENDING'
  access_token: string
  /** 이미 기록 안내에 동의했으면 true — 동의 화면을 건너뛴다(동의는 처음 한 번만) */
  consented: boolean
}

/** 교수자가 보는 참여 요청 한 건 */
export type PendingRequest = { seq: number; student_no: string; requested_at: string }

/** 수업 전에 미리 넣어 두는 학생 명단. 명단에서 빼면 지우지 않고 is_use = false */
export type RosterEntry = { student_no: string; is_use: boolean }
export type RosterSettings = { join_mode: JoinMode; roster: RosterEntry[] }

/**
 * 학생: 수업 코드 + 학번으로 참여. 이미 입장했던 학번이면 그 계정으로 바로 다시 들어온다(schema D25).
 * 오류: 없는 코드 · 정원 초과 · 만료 · 내보낸 학생
 */
export const joinClass = async (body: JoinRequest): Promise<JoinResult> => {
  const r = await post<JoinResult>('/enrollments', body)
  session.save(r.access_token, 'STUDENT')
  return r
}

/** 학생: 참여 요청이 수락됐는지 확인 */
export const getMyEnrollment = (classId: number) => get<{ status: EnrollmentStatus }>(`/enrollments/${classId}/me`)
/** 첫 접속 기록 동의. 동의하지 않으면 AI 도움 과제를 이용할 수 없다 */
export const acceptConsent = (classId: number) => post<{ ok: boolean }>(`/enrollments/${classId}/consent`)

/** 교수자: 참여 요청 목록 · 수락 · 거절 */
export const listJoinRequests = (classId: number) => get<PendingRequest[]>(`/classes/${classId}/join-requests`)
export const decideJoinRequest = (classId: number, enrollmentSeq: number, approve: boolean) =>
  post<unknown>(`/classes/${classId}/join-requests/${enrollmentSeq}`, { approve })
/** 교수자: 학생 내보내기. 제출 기록은 남고, 학생은 더 이상 과제·AI 도움에 들어올 수 없다 */
export const removeStudent = (classId: number, studentSeq: number) => del<unknown>(`/classes/${classId}/students/${studentSeq}`)
/** 교수자: 입장 방식과 미리 넣어 둔 명단 */
export const getRosterSettings = (classId: number) => get<RosterSettings>(`/classes/${classId}/roster`)
export const saveRosterSettings = (classId: number, body: RosterSettings) =>
  put<RosterSettings>(`/classes/${classId}/roster`, body)
