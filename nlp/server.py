"""분류기를 HTTP로 노출하는 서버 (백엔드 CLASSIFIER=http 용).

실행: uvicorn server:app --port 8001   (nlp/ 디렉터리에서)
"""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from thinkguard_nlp.classifier import classify

# 첫 추론은 GPU(MPS) 준비로 느리다. 서버가 뜰 때 한 번 미리 돌려 첫 학생 요청이 늦지 않게 한다
classify("힌트 주세요", [])

app = FastAPI(title="ThinkGuard NLP Classifier")


class Turn(BaseModel):
    role: Literal["student", "assistant"]
    content: str


class ClassifyRequest(BaseModel):
    message: str
    history: list[Turn] = []


class ClassifyResponse(BaseModel):
    is_learning_context: bool
    requests_complete_answer: bool
    has_self_attempt_evidence: bool
    uncertain: bool
    confidence: float


@app.post("/classify", response_model=ClassifyResponse)
def classify_endpoint(req: ClassifyRequest) -> dict:
    return classify(req.message, [t.model_dump() for t in req.history])
