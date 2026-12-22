"""生成一份符合《模型对比数据格式 v1》的示例数据集（用于跑通链路）。

⚠️ 数据性质说明
--------------
- `audio` 部分**是真的**：取自项目语料库（D:\\桌面\\项目实践声音\\录音），
  路径、sha256、时长、采样率都是从真实文件算出来的。
- `models.*.syllables[].verdict` 是**格式示例值**，不是真实模型输出。
  原因：专属模型（B 的 Wav2Vec2/Whisper 诊断）尚未交付，通用模型一次评测要消耗讯飞配额。
  格式与聚合链路可以用示例值完整验证；真实数值到位后替换本目录的 records 即可，
  校验器与聚合器不用改（见报告第五节的会签意见）。

用法：
    python make_sample.py [--dataset <输出目录>] [--corpus <语料库根目录>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import wave
from pathlib import Path

import os as _os
DEFAULT_CORPUS = Path(_os.environ.get("CORPUS_DIR") or r"D:\桌面\项目实践声音\录音")
DEFAULT_DATASET = Path(__file__).resolve().parent / "samples_format_demo"


def wav_info(p: Path) -> tuple[float, int]:
    """读 (时长秒, 采样率)。优先用标准库 wave（语料是 PCM WAV）。"""
    try:
        with wave.open(str(p), "rb") as w:
            sr = w.getframerate()
            return w.getnframes() / float(sr or 1), sr
    except Exception:  # noqa: BLE001  非 PCM 时退回 soundfile（装了才有）
        import soundfile as sf  # type: ignore

        info = sf.info(str(p))
        return float(info.duration), int(info.samplerate)

# (sampleId, taskClass, 语料文件, 发音人, 性别, 目标音节, 各侧 verdict, 音素时间)
SPECS = [
    {
        "sampleId": "MV1-ma-0001",
        "taskClass": "拼读类",
        "corpus": "MV1/ma1_MV1.wav",
        "speaker": "MV1", "gender": "male",
        "syllable": {"text": "妈", "pinyin": "ma1", "initial": "m", "final": "a", "tone": 1},
        "generic": {"initial": "pass", "final": "pass", "tone": "fail"},
        "specialized": {"initial": "pass", "final": "pass", "tone": "pass", "confidence": 0.91},
        "span": (0.03, 0.50),
    },
    {
        "sampleId": "MV1-bo-0001",
        "taskClass": "易混声母类",
        "corpus": "MV1/bo1_MV1.wav",
        "speaker": "MV1", "gender": "male",
        "syllable": {"text": "波", "pinyin": "bo1", "initial": "b", "final": "o", "tone": 1},
        "generic": {"initial": "pass", "final": "pass", "tone": "pass"},
        "specialized": {"initial": "pass", "final": "fail", "tone": "pass", "confidence": 0.77},
        "span": (0.10, 0.36),
    },
]

PARTS = ("initial", "final", "tone")


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = ap.parse_args(argv)

    corpus: Path = args.corpus
    dataset: Path = args.dataset
    missing = [s["corpus"] for s in SPECS if not (corpus / s["corpus"]).is_file()]
    if missing:
        print(f"[SKIP] 语料库缺文件，无法生成示例数据集：{missing}")
        print(f"       语料库根目录：{corpus}")
        return 2

    (dataset / "data" / "MV1").mkdir(parents=True, exist_ok=True)
    (dataset / "records_v1").mkdir(parents=True, exist_ok=True)

    manifest_lines: list[str] = []
    for spec in SPECS:
        src = corpus / spec["corpus"]
        rel = f"data/{spec['corpus']}"
        dst = dataset / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)

        info = wav_info(dst)
        entry = {
            "sampleId": spec["sampleId"],
            "taskClass": spec["taskClass"],
            "targetSyllable": spec["syllable"],
            "audio": {
                "path": rel,
                "sha256": sha256_of(dst),
                "durationSec": round(info[0], 3),
                "sampleRate": int(info[1]),
            },
            "speaker": {"code": spec["speaker"], "gender": spec["gender"]},
            "annotation": {"source": Path(spec["corpus"]).name, "verifiedBy": None},
        }
        manifest_lines.append(json.dumps(entry, ensure_ascii=False))

        verdicts = [
            {"part": p,
             "generic": spec["generic"][p],
             "specialized": spec["specialized"][p],
             "agreed": spec["generic"][p] == spec["specialized"][p]}
            for p in PARTS
        ]
        syn = {
            "text": spec["syllable"]["text"],
            "pinyin": spec["syllable"]["pinyin"],
            "initial": spec["syllable"]["initial"],
            "final": spec["syllable"]["final"],
            "tone": spec["syllable"]["tone"],
            "startSec": spec["span"][0],
            "endSec": spec["span"][1],
        }
        record = {
            "formatVersion": "1.0",
            "sampleId": spec["sampleId"],
            "generatedAt": "2026-11-29T12:00:00Z",
            "models": {
                "generic": {
                    "name": "xfyun-ise",
                    "version": "read_syllable",
                    "scoredAt": "2026-11-29T12:00:00Z",
                    "syllables": [{**syn, "verdict": dict(spec["generic"])}],
                },
                "specialized": {
                    "name": "rule-baseline",
                    "version": "format-demo",
                    "transcribedText": spec["syllable"]["text"],
                    "syllables": [{
                        **syn,
                        "verdict": {p: spec["specialized"][p] for p in PARTS},
                        "confidence": spec["specialized"]["confidence"],
                    }],
                },
            },
            "comparison": {"aligned": True, "verdicts": verdicts},
        }
        out = dataset / "records_v1" / f"{spec['sampleId']}.json"
        out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (dataset / "manifest_v1.jsonl").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(f"[OK] 已生成示例数据集：{dataset}")
    print(f"     样本 {len(SPECS)} 条，音频已复制到 {dataset / 'data'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
