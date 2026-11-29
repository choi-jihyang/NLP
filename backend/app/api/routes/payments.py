from fastapi import APIRouter

from app.api.deps import DbSession, TeacherUser
from app.schemas.classes import PaymentCreate, PaymentHistoryOut, PaymentOut
from app.services import payment_service

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("", status_code=201, response_model_exclude_none=True)  # NEW 응답 모양은 그대로
def create_payment(body: PaymentCreate, teacher: TeacherUser, db: DbSession) -> PaymentOut:
    if body.kind == "EXTEND" and body.class_id is not None:
        payment = payment_service.extend_class(db, teacher, body.class_id, body.plan)
    else:
        payment = payment_service.create_new_payment(db, teacher, body.plan)
    return PaymentOut(
        payment_seq=payment.seq, plan=payment.plan, student_limit=payment.student_limit, amount=payment.amount,
        class_id=payment.class_id, expires_at=payment.period_end if body.kind == "EXTEND" else None,
    )


@router.get("")
def list_payments(teacher: TeacherUser, db: DbSession) -> list[PaymentHistoryOut]:
    return [
        PaymentHistoryOut(
            payment_seq=p.seq, paid_at=p.created_at, kind=p.kind, plan=p.plan, student_limit=p.student_limit,
            amount=p.amount, class_id=p.class_id, class_name=name,
        )
        for p, name in payment_service.list_payments(db, teacher)
    ]
