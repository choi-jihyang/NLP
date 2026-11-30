import { get } from './client'
import type { PaymentKind, PlanCode } from './plans'

/** 마이페이지 결제 내역 한 줄 (GET /payments, 최신순) */
export type PaymentHistoryRow = {
  payment_seq: number
  paid_at: string
  kind: PaymentKind
  plan: PlanCode
  student_limit: number
  amount: number
  class_id: number | null
  /** 연결된 클래스 이름. 개설 전 이용권이면 null */
  class_name: string | null
}

/** 내 결제 내역 */
export const listPaymentHistory = () => get<PaymentHistoryRow[]>('/payments')

/** 결제 내역 '내용' 칸 문구 */
export const paymentTitle = (p: PaymentHistoryRow) =>
  p.kind === 'EXTEND' ? `기간 연장 · ${p.class_name ?? '클래스'}` : `새 클래스 · ${p.class_name ?? '개설 전'}`
