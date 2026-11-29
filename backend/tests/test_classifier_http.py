from app.classifier import get_classifier
from app.classifier.http import HttpClassifier
from app.core.config import get_settings


def test_http_classifier_waits_long_enough_for_a_cold_judge_server(monkeypatch):
    # 판단 서버가 오래 쉬다 받은 첫 요청은 10초를 넘겨 학생에게 "분류기 연결 안 됨"이 떴다
    monkeypatch.setenv("CLASSIFIER", "http")
    get_settings.cache_clear()
    get_classifier.cache_clear()
    try:
        classifier = get_classifier()
        assert isinstance(classifier, HttpClassifier)
        assert classifier._timeout >= 30
    finally:
        get_settings.cache_clear()
        get_classifier.cache_clear()
