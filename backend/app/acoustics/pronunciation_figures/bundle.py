"""发音声学证据包（测量数据 + 分析图像）及离线导出。

大模型反馈材料不在此组装：在线链路的实际输入由
app.detection.pronunciation_advice 统一生成，随检测结果 llm_input 字段下发。
"""
from __future__ import annotations

import base64
from importlib.metadata import version
import json
from pathlib import Path

from . import measure
from .compare import compare
from .render import render, select_kinds
from app.acoustics import formants as formant_core

VERSION = "pronunciation-evidence-2.1"


def _upper_constants(module) -> dict:
    return {key: value for key, value in vars(module).items()
            if key.isupper() and isinstance(value, (str, int, float, tuple))}


def metadata() -> dict:
    return {"schema_version": VERSION, "sample_rate_hz": measure.SR,
            "spectrogram_top_hz": measure.ANALYSIS_TOP_HZ,
            "sibilant_spectrum_start_hz": measure.SIBILANT_BAND_START_HZ,
            "parameters": _upper_constants(measure),
            "formant_parameters": _upper_constants(formant_core),
            "bandwidth_null": "带宽为 null：对应共振峰无效（原因见 vowel.sample_reasons），"
                              "或估计值超出 formant_parameters 中的 BANDWIDTH_RANGE_HZ",
            "software": {name: version(name) for name in ("numpy", "scipy", "praat-parselmouth", "matplotlib")},
            "units": {"time": "seconds; *_ms in milliseconds", "frequency": "Hz", "intensity": "relative dB"},
            "validation": {"learner_recordings": "pending", "noise_rise_diagnostic": False,
                           "nasal_coda_diagnostic": False}}


def _recording_json(a):
    data = measure.to_json(a)
    data["boundaries"] = []
    for left, right in zip(a.syllables, a.syllables[1:]):
        end, start = left["tone"]["end_degree"], right["tone"]["start_degree"]
        data["boundaries"].append({"left_index": left["index"], "right_index": right["index"],
                                   "end_degree": end, "start_degree": start,
                                   "difference": measure._rnd(start-end, 3) if start is not None and end is not None else None})
    return data


def build_bundle(learner: measure.Analysis, reference: measure.Analysis | None = None, *,
                 goal="general", all_figures=False, kinds: list[str] | None = None) -> dict:
    measurements = {"metadata": metadata(), "learner": _recording_json(learner),
                    "reference": _recording_json(reference) if reference else None,
                    "comparison": compare(learner, reference)}
    if all_figures:
        kinds = None                    # 全部适用图
    elif kinds is None:
        kinds = select_kinds(learner, goal)
    images = render(learner, reference, kinds=kinds)
    result = {"status": "ready", "measurements": measurements,
              "images": [{"name": name, "mime_type": "image/png",
                          "data_url": "data:image/png;base64,"+base64.b64encode(data).decode("ascii")}
                         for name, data in images.items()]}
    # 使用严格 JSON 校验持久化结果。
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def export_bundle(bundle: dict, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "measurements.json").write_text(json.dumps(bundle["measurements"], ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    for image in bundle["images"]:
        (out / image["name"]).write_bytes(base64.b64decode(image["data_url"].split(",", 1)[1]))
    return out
