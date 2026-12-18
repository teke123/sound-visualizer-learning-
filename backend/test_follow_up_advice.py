"""对照重录（显式入口，只对比最近一轮）：

- build_material 把上一轮材料折叠进 context["previousRound"]，input_payload 快照随之；
- generate 用 chat_json 的 history 传上一轮 user/assistant 消息（图像随 pronunciation
  配置档的降采样上限）；
- _load_previous_round 从上一条录音的 llm_input 快照与建议行解析材料，缺失即降级；
- submit_recording 校验 followUpOf（同用户同关、建议已就绪），不合法 422。
"""
import base64
import datetime
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, JSONText, now
from app.detection import pronunciation_advice as advice
from app.detection import usecases as detection_uc
from app.platform.envelope import ApiError

PNG = b"\x89PNG\r\n\x1a\n fake image bytes"


def _previous(**overrides):
    fields = {
        "recording_id": "rec-prev",
        "context": {"syllables": [], "practice": [], "phenomena": [],
                    "score": {"overall": 55.0}, "level": {"layer": "vowel"}},
        "image": PNG,
        "reply": {"items": [{"target": "s0_tone", "status": "explained",
                             "analysis": "上一轮分析。", "nextAction": "上一轮建议。"}],
                  "script": [{"phenomenon": "p", "possibleCause": "c",
                              "cue": "u", "practice": "r"}] * 4},
    }
    fields.update(overrides)
    return advice.PreviousRound(**fields)


# ---------------- build_material / generate：previousRound 折叠与 history ----------------


def test_material_carries_previous_round_in_context_and_snapshot():
    request = advice.AdviceRequest(
        context={"syllables": []}, targets={}, parts_by_index={},
        formants=None)
    material = advice.build_material(request, None, previous=_previous())
    assert material.context["previousRound"]["recordingId"] == "rec-prev"
    assert material.context["previousRound"]["context"]["score"] == {"overall": 55.0}
    assert material.context["previousRound"]["reply"]["items"]
    payload = advice.input_payload(material)
    assert payload["context"]["previousRound"] == material.context["previousRound"]
    # 普通单轮不携带 previousRound 键
    plain = advice.build_material(advice.AdviceRequest(
        context={"syllables": []}, targets={}, parts_by_index={}, formants=None), None)
    assert "previousRound" not in plain.context


@pytest.fixture
def pronunciation_env(monkeypatch):
    """resolve_llm 需要配置档凭据齐备（与 configured() 同门槛）。"""
    monkeypatch.setenv("LLM_PRONUNCIATION_BASE_URL", "http://llm.test/v1")
    monkeypatch.setenv("LLM_PRONUNCIATION_MODEL", "test-model")
    monkeypatch.setenv("LLM_PRONUNCIATION_API_KEY", "test-key")


def test_generate_with_previous_passes_history_messages(monkeypatch, tmp_path, pronunciation_env):
    wav = tmp_path / "recording.wav"
    wav.write_bytes(b"RIFF sample")
    request = advice.AdviceRequest(
        context={"syllables": []}, targets={}, parts_by_index={}, formants=None)
    send = Mock(return_value={"script": {"steps": [
        {"phenomenon": "p", "possibleCause": "c", "cue": "u", "practice": "r"}] * 4}})
    monkeypatch.setattr(advice, "chat_json", send)
    from app.acoustics.pronunciation_figures import render as render_module
    monkeypatch.setattr(render_module, "render_advice", Mock(return_value=None))

    material = advice.build_material(request, None, previous=_previous())
    advice.generate(request, material, wav, previous=_previous())
    kwargs = send.call_args.kwargs
    history = kwargs["history"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    # 上一轮 user 消息：context JSON + 面板图像两个 content part
    parts = history[0]["content"]
    assert isinstance(parts, list) and len(parts) == 2
    assert parts[0]["type"] == "text"
    assert json.loads(parts[0]["text"]) == _previous().context
    assert parts[1]["type"] == "image_url"
    assert history[1]["content"] == json.dumps(_previous().reply, ensure_ascii=False)
    # 本轮消息照常携带当前录音与图像说明
    assert kwargs["audios"] == [wav]


def test_generate_previous_without_image_or_reply_degrades(monkeypatch, tmp_path, pronunciation_env):
    wav = tmp_path / "recording.wav"
    wav.write_bytes(b"RIFF sample")
    request = advice.AdviceRequest(
        context={"syllables": []}, targets={}, parts_by_index={}, formants=None)
    send = Mock(return_value={"script": {"steps": [
        {"phenomenon": "p", "possibleCause": "c", "cue": "u", "practice": "r"}] * 4}})
    monkeypatch.setattr(advice, "chat_json", send)
    from app.acoustics.pronunciation_figures import render as render_module
    monkeypatch.setattr(render_module, "render_advice", Mock(return_value=None))

    material = advice.build_material(request, None)
    previous = _previous(image=None, reply=None)
    advice.generate(request, material, wav, previous=previous)
    history = send.call_args.kwargs["history"]
    assert isinstance(history[0]["content"], str)      # 无图像 → 纯文本
    assert history[1]["content"] == "（上一轮未产出结构化回复）"


# ---------------- _load_previous_round：快照解析与降级 ----------------


def _db_with_recording(monkeypatch, *, result_payload, advice_status="ready"):
    from app.detection.models import PronunciationAdviceRow, RecordingRow
    from app.identity.models import UserRow  # noqa: F401  注册 user 表供外键解析

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add(RecordingRow(id="rec-prev", user_id="user", audio_id="audio-prev",
                            level_id="L01", submission_id="sub-prev",
                            submission_payload_hash="h", status="completed",
                            deadline_at=now() + datetime.timedelta(minutes=1),
                            created_at=now(), result_payload=result_payload))
        if advice_status is not None:
            db.add(PronunciationAdviceRow(
                recording_id="rec-prev", status=advice_status,
                items=JSONText.dump([
                    {"index": 0, "text": "妈", "pinyin": "ma1", "part": "tone",
                     "status": "explained", "analysis": "上一轮分析。",
                     "nextAction": "上一轮建议。"},
                    {"extra": "应被丢弃"}]),
                script_status="ready",
                script=JSONText.dump([{"phenomenon": "p", "possibleCause": "c",
                                       "cue": "u", "practice": "r"}] * 4)))
        db.add(RecordingRow(id="rec", user_id="user", audio_id="audio",
                            level_id="L01", submission_id="sub",
                            submission_payload_hash="h", status="processing",
                            deadline_at=now() + datetime.timedelta(minutes=1),
                            created_at=now(), follow_up_of="rec-prev"))
        db.commit()
    return sessions


def _llm_input_payload():
    encoded = base64.b64encode(PNG).decode("ascii")
    return {"context": {"syllables": [], "score": {"overall": 55.0}},
            "image": {"name": "advice_panels.png", "mime_type": "image/png",
                      "data_url": f"data:image/png;base64,{encoded}"}}


def test_load_previous_round_resolves_context_image_and_reply(monkeypatch):
    from app.detection.models import RecordingRow

    sessions = _db_with_recording(monkeypatch, result_payload=JSONText.dump(
        {"pronunciationEvidence": {"llm_input": _llm_input_payload()}}))
    with sessions() as db:
        rec = db.get(RecordingRow, "rec")
        previous = detection_uc._load_previous_round(db, rec)
    assert previous is not None
    assert previous.recording_id == "rec-prev"
    assert previous.context["score"] == {"overall": 55.0}
    assert previous.image == PNG
    assert previous.reply is not None
    assert previous.reply["items"][0]["analysis"] == "上一轮分析。"
    assert all("extra" not in item for item in previous.reply["items"])
    assert len(previous.reply["script"]) == 4


def test_load_previous_round_degrades_without_snapshot_or_ready_advice(monkeypatch):
    # 无 result_payload / llm_input：降级 None
    sessions = _db_with_recording(monkeypatch, result_payload=None)
    from app.detection.models import RecordingRow
    with sessions() as db:
        rec = db.get(RecordingRow, "rec")
        assert detection_uc._load_previous_round(db, rec) is None
    # 建议未就绪：context 照带、reply 为 None（按数据对比，无上一轮回复）
    sessions = _db_with_recording(monkeypatch, result_payload=JSONText.dump(
        {"pronunciationEvidence": {"llm_input": _llm_input_payload()}}),
        advice_status="pending")
    with sessions() as db:
        rec = db.get(RecordingRow, "rec")
        previous = detection_uc._load_previous_round(db, rec)
        assert previous is not None and previous.reply is None


# ---------------- submit_recording：followUpOf 校验 ----------------


@pytest.fixture
def follow_up_db(monkeypatch):
    """最小库：user + 上一条同关录音（建议 ready）。"""
    from app.detection.models import PronunciationAdviceRow, RecordingRow
    from app.identity.models import UserRow

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add(UserRow(id="user", username="user", password_hash="unused", created_at=now()))
        db.add(RecordingRow(id="rec-prev", user_id="user", audio_id="audio-prev",
                            level_id="L01", submission_id="sub-prev",
                            submission_payload_hash="h", status="completed",
                            deadline_at=now() + datetime.timedelta(minutes=1),
                            created_at=now()))
        db.add(PronunciationAdviceRow(recording_id="rec-prev", status="ready",
                                      items=None, script_status="ready", script=None))
        db.add(RecordingRow(id="rec-other", user_id="user", audio_id="audio-other",
                            level_id="L02", submission_id="sub-other",
                            submission_payload_hash="h", status="completed",
                            deadline_at=now() + datetime.timedelta(minutes=1),
                            created_at=now()))
        db.commit()
    return sessions


def _submit(db, user_id="user", level_id="L01", follow_up_of="rec-prev"):
    user = SimpleNamespace(id=user_id)
    return detection_uc.submit_recording(
        db, user=user, audio_id="audio", level_id=level_id,
        submission_id=f"sub-{level_id}-{follow_up_of}", request_id=None,
        follow_up_of=follow_up_of)


def test_submit_rejects_missing_foreign_or_unready_follow_up(follow_up_db):
    with follow_up_db() as db:
        with pytest.raises(ApiError) as exc:
            _submit(db, follow_up_of="missing")
        assert exc.value.status == 422
        with pytest.raises(ApiError) as exc:
            _submit(db, level_id="L02")     # 指向其他关卡的录音
        assert exc.value.status == 422
        with pytest.raises(ApiError) as exc:
            _submit(db, follow_up_of="rec-other")
        assert exc.value.status == 422


def test_submit_follow_up_passes_gate_then_fails_on_missing_audio(follow_up_db):
    """合法 followUpOf 通过校验后，因缺音频按常规路径 404（证明门已放行）。"""
    with follow_up_db() as db:
        with pytest.raises(ApiError) as exc:
            _submit(db)
        assert exc.value.status == 404
        assert "音频" in exc.value.message
