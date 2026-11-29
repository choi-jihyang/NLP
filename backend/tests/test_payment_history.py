"""결제 내역 GET /payments — 내 결제만, 최신순, 연결된 클래스 이름."""

from fastapi.testclient import TestClient

from tests.factories import api_class, api_teacher


def test_lists_my_payments_newest_first_with_class_name(client: TestClient):
    teacher = api_teacher(client)
    klass = api_class(client, teacher, "1분반")
    client.post("/api/payments", json={"plan": "MEDIUM", "kind": "EXTEND", "class_id": klass["seq"]}, headers=teacher)
    client.post("/api/payments", json={"plan": "SMALL", "kind": "NEW"}, headers=teacher)  # 아직 개설 전

    res = client.get("/api/payments", headers=teacher)
    assert res.status_code == 200, res.text
    rows = res.json()
    assert [(r["kind"], r["plan"], r["class_name"]) for r in rows] == [
        ("NEW", "SMALL", None),
        ("EXTEND", "MEDIUM", "1분반"),
        ("NEW", "SMALL", "1분반"),
    ]
    assert rows[1]["amount"] == 150_000 and rows[1]["student_limit"] == 100
    assert all(r["paid_at"] and isinstance(r["payment_seq"], int) for r in rows)


def test_other_teachers_payments_are_hidden(client: TestClient):
    mine = api_teacher(client)
    other = api_teacher(client, "other@example.test")
    api_class(client, other, "남의 반")
    assert client.get("/api/payments", headers=mine).json() == []


def test_students_cannot_list_payments(client: TestClient):
    assert client.get("/api/payments").status_code == 401
