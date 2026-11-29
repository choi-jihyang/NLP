"""학생 입장(수업 코드 + 학번). 이미 입장한 학번은 그 계정으로 다시 들어온다 (schema D25)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import now_kst
from app.core.enums import EnrollmentStatus, JoinMode, Role
from app.core.errors import AppError, ErrorCode
from app.core.tokens import issue_token
from app.models import ClassMember, ClassRoom, Enrollment, User
from app.services.access import approved_count, find_enrollment


@dataclass(frozen=True)
class JoinResult:
    klass: ClassRoom
    enrollment: Enrollment
    status: EnrollmentStatus
    access_token: str

    @property
    def consented(self) -> bool:
        """이미 기록 안내에 동의했는지 — 동의는 처음 한 번만."""
        return self.enrollment.consented_at is not None


def join(db: Session, invite_code: str, student_no: str, caller: User | None) -> JoinResult:
    """caller: 유효한 토큰의 사용자(없으면 None). student_no는 스키마에서 정리된 값."""
    klass = _open_class(db, invite_code)
    if caller is not None and caller.role != Role.STUDENT:
        raise AppError(ErrorCode.FORBIDDEN, "학생만 수업에 입장할 수 있습니다.")
    now = now_kst()
    existing = db.scalar(
        select(Enrollment).where(Enrollment.class_id == klass.seq, Enrollment.student_no == student_no)
    )
    if existing is not None and existing.status == EnrollmentStatus.REMOVED:
        raise AppError(ErrorCode.FORBIDDEN, "이 수업에서 내보낸 학번입니다.")
    if existing is not None:  # 탭을 닫았거나 다른 기기 — 학번 계정으로 (학번을 아는 사람도 들어올 수 있음 · 감수)
        enrollment = _rejoin_own(existing)
        account = db.get(User, existing.student_id)
    else:
        account, enrollment = _first_join(db, klass, student_no, caller, now)
    assert account is not None
    account.login_at = now
    _commit(db)
    return JoinResult(klass, enrollment, enrollment.status, issue_token(account, klass.expires_at))


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # 같은 학번 · 같은 계정이 동시에 입장
        db.rollback()
        raise AppError(ErrorCode.CONFLICT) from exc


def _open_class(db: Session, invite_code: str) -> ClassRoom:
    klass = db.scalar(select(ClassRoom).where(ClassRoom.invite_code == invite_code.strip().upper()))
    if klass is None:
        raise AppError(ErrorCode.INVITE_CODE_INVALID)
    now = now_kst()
    if now < klass.starts_at:
        raise AppError(ErrorCode.CLASS_NOT_STARTED)
    if now >= klass.expires_at:
        raise AppError(ErrorCode.CLASS_EXPIRED)
    return klass


def _rejoin_own(enrollment: Enrollment) -> Enrollment:
    if enrollment.status == EnrollmentStatus.REJECTED:
        enrollment.status = EnrollmentStatus.PENDING  # 새 요청
        enrollment.decided_at = None
    return enrollment


def _first_join(
    db: Session, klass: ClassRoom, student_no: str, caller: User | None, now: datetime
) -> tuple[User, Enrollment]:
    if caller is not None and find_enrollment(db, klass.seq, caller.seq) is not None:
        raise AppError(ErrorCode.ALREADY_ENROLLED)
    on_roster = db.scalar(
        select(ClassMember.seq).where(
            ClassMember.class_id == klass.seq, ClassMember.student_no == student_no, ClassMember.is_use.is_(True)
        )
    )
    approve = on_roster is not None or klass.join_mode == JoinMode.OPEN
    if approve and approved_count(db, klass.seq) >= klass.student_limit:
        raise AppError(ErrorCode.CLASS_FULL)
    account = caller if caller is not None else User(role=Role.STUDENT, name=student_no)
    db.add(account)
    db.flush()
    enrollment = Enrollment(
        class_id=klass.seq, student_id=account.seq, student_no=student_no,
        status=EnrollmentStatus.APPROVED if approve else EnrollmentStatus.PENDING,
        decided_at=now if approve else None,
    )
    db.add(enrollment)
    db.flush()
    return account, enrollment
