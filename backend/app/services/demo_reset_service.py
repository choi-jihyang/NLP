"""시연용 초기화 (api-contract "풀이 · 제출" DELETE /submission, 12/1).

학생 한 명으로 같은 과제를 여러 번 시연하려고 내 제출과 딸린 행만 지운다. 계정 · 참여 · 동의는 그대로.
시연 모드(DEMO_TRACE)가 아니면 없는 기능처럼 NOT_FOUND, 결과 공개 뒤에는 CONFLICT.
"""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.models import (
    Answer,
    ChatMessage,
    ConceptCheckItem,
    PasteEvent,
    Submission,
    UnderstandingAnswer,
    UnderstandingCheck,
    User,
)
from app.schemas.submissions import SubmissionOut
from app.services.access import active_enrollment
from app.services.student_assignment_service import published_for_student
from app.services.submission_service import get_submission


def reset_my_submission(db: Session, student: User, assignment_id: int) -> SubmissionOut:
    if not get_settings().demo_trace:
        raise AppError(ErrorCode.NOT_FOUND)
    assignment = published_for_student(db, student, assignment_id)
    if assignment.results_released_at is not None:
        raise AppError(ErrorCode.CONFLICT, "결과가 공개된 과제는 초기화할 수 없습니다.")
    enrollment = active_enrollment(db, student, assignment.class_id)
    sub = db.scalar(select(Submission).where(
        Submission.assignment_id == assignment.seq, Submission.enrollment_id == enrollment.seq
    ))
    if sub is not None:
        _delete_submission(db, sub.seq)
        db.commit()
    return get_submission(db, student, assignment_id)


def _delete_submission(db: Session, submission_id: int) -> None:
    """외래 키 순서대로: 이해 확인 → 답에 딸린 것 → 답 → 제출."""
    answer_ids = select(Answer.seq).where(Answer.submission_id == submission_id)
    check_ids = select(UnderstandingCheck.seq).where(UnderstandingCheck.submission_id == submission_id)
    db.execute(delete(UnderstandingAnswer).where(UnderstandingAnswer.check_id.in_(check_ids)))
    db.execute(delete(UnderstandingCheck).where(UnderstandingCheck.submission_id == submission_id))
    for model in (ConceptCheckItem, PasteEvent, ChatMessage):
        db.execute(delete(model).where(model.answer_id.in_(answer_ids)))
    db.execute(delete(Answer).where(Answer.submission_id == submission_id))
    db.execute(delete(Submission).where(Submission.seq == submission_id))
