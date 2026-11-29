from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import now_kst
from app.core.enums import EnrollmentStatus, JoinMode, Role
from app.core.errors import AppError, ErrorCode
from app.core.tokens import decode_token
from app.models import Enrollment, User
from app.services.join_service import join
from tests.factories import add_member, enroll, make_class, make_student, make_teacher


def _error(*args: object) -> ErrorCode:
    with pytest.raises(AppError) as info:
        join(*args)  # type: ignore[arg-type]
    return info.value.code


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_roster_member_joins_approved(db: Session):
    klass = make_class(db, make_teacher(db))
    add_member(db, klass, "20260001")
    result = join(db, "TG-1000", "20260001", None)
    assert result.enrollment.status == EnrollmentStatus.APPROVED and result.enrollment.decided_at is not None
    student = db.get(User, result.enrollment.student_id)
    assert student is not None and (student.role, student.name, student.email) == (Role.STUDENT, "20260001", None)
    assert student.login_at is not None
    assert decode_token(result.access_token).user_seq == student.seq


def test_invite_code_is_normalized(db: Session):
    klass = make_class(db, make_teacher(db))
    assert join(db, " tg-1000 ", "20260001", None).klass.seq == klass.seq


def test_unknown_student_waits(db: Session):
    make_class(db, make_teacher(db))
    result = join(db, "TG-1000", "20269999", None)
    assert result.enrollment.status == EnrollmentStatus.PENDING and result.enrollment.decided_at is None


def test_open_mode_approves(db: Session):
    make_class(db, make_teacher(db), join_mode=JoinMode.OPEN)
    assert join(db, "TG-1000", "20269999", None).enrollment.status == EnrollmentStatus.APPROVED


def test_unknown_code(db: Session):
    assert _error(db, "TG-0000", "1", None) == ErrorCode.INVITE_CODE_INVALID


def test_not_started_and_expired(db: Session):
    teacher = make_teacher(db)
    make_class(db, teacher, code="TG-2000", starts_at=now_kst() + timedelta(days=3))
    past = now_kst() - timedelta(days=400)
    make_class(db, teacher, code="TG-3000", starts_at=past, expires_at=past + timedelta(days=365))
    assert _error(db, "TG-2000", "1", None) == ErrorCode.CLASS_NOT_STARTED
    assert _error(db, "TG-3000", "1", None) == ErrorCode.CLASS_EXPIRED


def test_full_class_rejects_and_creates_nothing(db: Session):
    klass = make_class(db, make_teacher(db), limit=1)
    enroll(db, klass, make_student(db, "X"), "X")
    add_member(db, klass, "A")
    users, enrollments = _count(db, User), _count(db, Enrollment)
    assert _error(db, "TG-1000", "A", None) == ErrorCode.CLASS_FULL
    assert (_count(db, User), _count(db, Enrollment)) == (users, enrollments)


def test_removed_number_is_forbidden(db: Session):
    klass = make_class(db, make_teacher(db))
    enroll(db, klass, make_student(db, "A"), "A", EnrollmentStatus.REMOVED)
    assert _error(db, "TG-1000", "A", None) == ErrorCode.FORBIDDEN


def test_teacher_token_cannot_join(db: Session):
    teacher = make_teacher(db)
    make_class(db, teacher)
    assert _error(db, "TG-1000", "A", teacher) == ErrorCode.FORBIDDEN


def test_same_account_rejoin_keeps_enrollment(db: Session):
    make_class(db, make_teacher(db))
    first = join(db, "TG-1000", "A", None)
    student = db.get(User, first.enrollment.student_id)
    users = _count(db, User)
    again = join(db, "TG-1000", "A", student)
    assert again.enrollment.seq == first.enrollment.seq
    assert again.enrollment.status == EnrollmentStatus.PENDING
    assert _count(db, User) == users


def test_rejoin_without_token_gets_same_account_token(db: Session):
    # 학번으로 다시 입장하면 그 계정 토큰을 바로 준다(schema D25)
    klass = make_class(db, make_teacher(db))
    add_member(db, klass, "A")
    first = join(db, "TG-1000", "A", None)
    users = _count(db, User)
    again = join(db, "TG-1000", "A", None)
    assert again.status == EnrollmentStatus.APPROVED
    assert decode_token(again.access_token).user_seq == first.enrollment.student_id
    assert again.enrollment.seq == first.enrollment.seq
    assert _count(db, User) == users


def test_other_account_with_same_number_gets_that_number_account(db: Session):
    klass = make_class(db, make_teacher(db))
    add_member(db, klass, "A")
    first = join(db, "TG-1000", "A", None)
    again = join(db, "TG-1000", "A", make_student(db, "S"))
    assert decode_token(again.access_token).user_seq == first.enrollment.student_id


def test_pending_number_rejoins_still_pending(db: Session):
    make_class(db, make_teacher(db))
    first = join(db, "TG-1000", "A", None)
    again = join(db, "TG-1000", "A", None)
    assert again.status == EnrollmentStatus.PENDING
    assert decode_token(again.access_token).user_seq == first.enrollment.student_id


def test_approved_after_leaving_enters_without_new_request(db: Session):
    # 요청 → 페이지를 나감 → 교수자 수락 → 다시 와도 바로 입장 (11/28 버그)
    make_class(db, make_teacher(db))
    first = join(db, "TG-1000", "A", None)
    first.enrollment.status = EnrollmentStatus.APPROVED
    db.commit()
    again = join(db, "TG-1000", "A", None)
    assert again.status == EnrollmentStatus.APPROVED and again.consented is False


def test_consent_is_reported_on_rejoin(db: Session):
    klass = make_class(db, make_teacher(db))
    add_member(db, klass, "A")
    assert join(db, "TG-1000", "A", None).consented is False
    enrollment = db.scalar(select(Enrollment))
    enrollment.consented_at = now_kst()
    db.commit()
    assert join(db, "TG-1000", "A", None).consented is True


def test_second_number_in_same_class_is_already_enrolled(db: Session):
    make_class(db, make_teacher(db))
    first = join(db, "TG-1000", "A", None)
    student = db.get(User, first.enrollment.student_id)
    assert _error(db, "TG-1000", "B", student) == ErrorCode.ALREADY_ENROLLED


def test_existing_student_is_reused_in_another_class(db: Session):
    teacher = make_teacher(db)
    make_class(db, teacher, code="TG-1001")
    make_class(db, teacher, code="TG-1002")
    first = join(db, "TG-1001", "A", None)
    student = db.get(User, first.enrollment.student_id)
    users = _count(db, User)
    second = join(db, "TG-1002", "A", student)
    assert second.enrollment.student_id == student.seq
    assert _count(db, User) == users


def test_rejected_student_can_ask_again(db: Session):
    klass = make_class(db, make_teacher(db))
    student = make_student(db, "A")
    rejected = enroll(db, klass, student, "A", EnrollmentStatus.REJECTED, decided=True)
    again = join(db, "TG-1000", "A", student)
    assert again.enrollment.seq == rejected.seq
    assert again.enrollment.status == EnrollmentStatus.PENDING and again.enrollment.decided_at is None
