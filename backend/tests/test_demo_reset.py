"""시연용 초기화: DELETE /assignments/{id}/submission (api-contract 12/1).

내 제출과 딸린 것만 지우고, 시연 모드(DEMO_TRACE)가 아니면 없는 기능처럼 404, 결과 공개 뒤면 409.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Answer,
    ChatMessage,
    ConceptCheckItem,
    Enrollment,
    PasteEvent,
    Submission,
    UnderstandingCheck,
    User,
)
from tests.factories import bearer
from tests.test_submissions import _submit_all, base, concept, needs_gcc, runner, setup, submit  # noqa: F401


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_trace", True)


def count(db: Session, model) -> int:  # noqa: ANN001
    return db.scalar(select(func.count()).select_from(model))


def second_student(client: TestClient, db: Session) -> dict[str, str]:
    code = db.scalar(select(Enrollment)).class_id
    from app.models import ClassRoom

    invite = db.get(ClassRoom, code).invite_code
    joined = client.post("/api/enrollments", json={"invite_code": invite, "student_no": "20260002"})
    return bearer(joined.json()["access_token"])


def paste(client: TestClient, student, qid: int) -> None:  # noqa: ANN001
    body = {"question_id": qid, "field": "ANSWER", "length": 300, "pasted_at": "2026-12-01T10:00:00+09:00"}
    assert client.post("/api/paste-events", json=body, headers=student).status_code == 200


def test_submission_tells_whether_demo_mode(client: TestClient, monkeypatch):
    _, student, aid, _ = setup(client)
    monkeypatch.setattr(get_settings(), "demo_trace", False)
    assert client.get(f"{base(aid)}/submission", headers=student).json()["demo"] is False
    monkeypatch.setattr(get_settings(), "demo_trace", True)
    assert client.get(f"{base(aid)}/submission", headers=student).json()["demo"] is True


def test_reset_removes_only_my_submission(client: TestClient, db: Session, runner, demo):  # noqa: F811
    _, student, aid, qids = setup(client)
    other = second_student(client, db)
    for who in (student, other):
        submit(client, who, aid, qids[0], "0")
        concept(client, who, aid, qids[0])
        paste(client, who, qids[1])
        client.get(f"{base(aid)}/questions/{qids[1]}/chat", headers=who)
    users_before = count(db, User)
    assert count(db, Submission) == 2 and count(db, ConceptCheckItem) == 2 and count(db, PasteEvent) == 2

    res = client.delete(f"{base(aid)}/submission", headers=student)

    assert res.status_code == 200
    assert res.json()["answers"] == {} and res.json()["finalized"] is False
    assert count(db, ConceptCheckItem) == 1 and count(db, PasteEvent) == 1
    assert count(db, Submission) == 2  # 내 제출은 빈 제출로 다시 만든다
    assert count(db, ChatMessage) == db.scalar(
        select(func.count()).select_from(ChatMessage).join(Answer).join(Submission)
    )  # 남은 대화는 남은 제출에 딸린 것뿐
    assert count(db, User) == users_before  # 계정 · 참여는 그대로
    assert client.get(f"{base(aid)}/submission", headers=other).json()["answers"]  # 다른 학생 답은 남는다


@needs_gcc
def test_reset_after_finalize_and_understanding_check(client: TestClient, db: Session, runner, demo):  # noqa: F811
    _, student, aid, qids = setup(client, policy={"concept_check_enabled": False})
    _submit_all(client, student, aid, qids)
    client.post(f"{base(aid)}/submission/finalize", headers=student)
    check = {"explanation": "자리값을 곱해 더했어요", "answers": []}
    assert client.post(f"{base(aid)}/understanding-check", json=check, headers=student).status_code == 200

    assert client.delete(f"{base(aid)}/submission", headers=student).status_code == 200

    assert count(db, UnderstandingCheck) == 0 and count(db, Answer) == 0
    again = client.get(f"{base(aid)}/submission", headers=student).json()
    assert again["finalized"] is False and again["answers"] == {}


def test_reset_is_hidden_without_demo_mode(client: TestClient, monkeypatch):
    _, student, aid, qids = setup(client)
    monkeypatch.setattr(get_settings(), "demo_trace", False)
    submit(client, student, aid, qids[0], "0")
    assert client.delete(f"{base(aid)}/submission", headers=student).status_code == 404


def test_reset_blocked_after_release_and_for_teacher(client: TestClient, demo):
    teacher, student, aid, _ = setup(client)
    assert client.delete(f"{base(aid)}/submission", headers=teacher).status_code == 403
    client.post(f"{base(aid)}/release", headers=teacher)
    assert client.delete(f"{base(aid)}/submission", headers=student).status_code == 409
