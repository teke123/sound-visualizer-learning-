"""AC05 模型对比数据格式 v1：校验器 + 聚合器 + CLI

对应《模型对比数据格式_v1》（B 定义，B/Z0/H 三方会签）：
    manifest_v1.jsonl       样本清单，一行一个样本
    records_v1/{sampleId}.json   单条对比记录（一条样本跑完两个模型后生成）
    report_v1.json          批量评测汇总 —— **由本脚本生成**

用法
----
    python model_compare.py validate --dataset <目录>
    python model_compare.py report   --dataset <目录> [--out report_v1.json]

设计原则
--------
- 只做**格式与聚合**，不产生任何模型数据；模型数据由 B（专属模型）与通用链路（讯飞 ISE）提供。
- 校验失败逐条列出，不用异常中断，便于一次看全所有问题。
- 指标口径严格按文档第 3 节：
    verdictAgreementRate = 一致部位数 ÷ 已对齐部位总数
    byPart               = 按 initial / final / tone 分别计算
- 样本量下限（≥30、两类各 ≥15，第 15 周拍板）作为 **warning** 输出，不阻断聚合。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

FORMAT_VERSION = "1.0"
TASK_CLASSES = ("拼读类", "易混声母类", "鼻韵母类")
VERDICTS = ("pass", "fail", "unknown")
PARTS = ("initial", "final", "tone")
GENDERS = ("male", "female")
SPEAKERS = ("FV1", "FV2", "FV3", "MV1", "MV2", "MV3")

# 样本量下限（分工表第 15 周拍板 ≥30；两类各 ≥15）
# 第 13–14 周的起步下限 10 已不再适用，常量按拍板口径改为 30。
FLOOR_TOTAL = 30
FLOOR_PER_CLASS = 15

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def load_manifest(path: Path) -> list[dict[str, Any]]:
    """读 manifest_v1.jsonl；空行忽略。"""
    entries: list[dict[str, Any]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"{path.name} 第 {lineno} 行不是合法 JSON：{e}") from e
    return entries


def load_records(records_dir: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(records_dir.glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            raise ValueError(f"{p.name} 不是合法 JSON：{e}") from e
    return out


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------
def _need(obj: dict, key: str, where: str) -> list[str]:
    return [] if key in obj else [f"{where} 缺字段 {key}"]


def validate_manifest_entry(idx: int, entry: dict[str, Any]) -> list[str]:
    where = f"manifest[{idx}]"
    errs: list[str] = []
    errs += _need(entry, "sampleId", where)
    errs += _need(entry, "taskClass", where)
    errs += _need(entry, "targetSyllable", where)
    errs += _need(entry, "audio", where)
    errs += _need(entry, "speaker", where)
    errs += _need(entry, "annotation", where)

    sid = entry.get("sampleId")
    if sid is not None and not re.match(r"^[A-Za-z0-9]+-[A-Za-z0-9]+-\d{4}$", str(sid)):
        errs.append(f"{where} sampleId 应为 『发音人-音节词干-4位序号』，实际 {sid!r}")

    cls = entry.get("taskClass")
    if cls is not None and cls not in TASK_CLASSES:
        errs.append(f"{where} taskClass 不在枚举内：{cls!r}（允许 {TASK_CLASSES}）")

    syl = entry.get("targetSyllable") or {}
    for key in ("text", "pinyin", "initial", "final", "tone"):
        errs += _need(syl, key, f"{where}.targetSyllable")
    if "tone" in syl and syl["tone"] not in (0, 1, 2, 3, 4):
        errs.append(f"{where}.targetSyllable.tone 应为 0–4，实际 {syl['tone']!r}")

    audio = entry.get("audio") or {}
    for key in ("path", "sha256", "durationSec", "sampleRate"):
        errs += _need(audio, key, f"{where}.audio")
    if "sha256" in audio and not _SHA256.match(str(audio["sha256"])):
        errs.append(f"{where}.audio.sha256 不是 64 位小写十六进制")
    if "durationSec" in audio and not (isinstance(audio["durationSec"], (int, float)) and audio["durationSec"] > 0):
        errs.append(f"{where}.audio.durationSec 应为正数")
    if "sampleRate" in audio and not isinstance(audio["sampleRate"], int):
        errs.append(f"{where}.audio.sampleRate 应为整数")

    spk = entry.get("speaker") or {}
    for key in ("code", "gender"):
        errs += _need(spk, key, f"{where}.speaker")
    if spk.get("code") is not None and spk["code"] not in SPEAKERS:
        errs.append(f"{where}.speaker.code 应为 {SPEAKERS}，实际 {spk['code']!r}")
    if spk.get("gender") is not None and spk["gender"] not in GENDERS:
        errs.append(f"{where}.speaker.gender 应为 {GENDERS}，实际 {spk['gender']!r}")

    ann = entry.get("annotation") or {}
    errs += _need(ann, "source", f"{where}.annotation")
    return errs


def validate_record(rec: dict[str, Any], known_ids: set[str] | None = None) -> list[str]:
    where = f"record[{rec.get('sampleId', '?')}]"
    errs: list[str] = []
    for key in ("formatVersion", "sampleId", "generatedAt", "models", "comparison"):
        errs += _need(rec, key, where)

    if rec.get("formatVersion") != FORMAT_VERSION:
        errs.append(f"{where} formatVersion 应为 {FORMAT_VERSION}，实际 {rec.get('formatVersion')!r}")
    if known_ids is not None and rec.get("sampleId") not in known_ids:
        errs.append(f"{where} sampleId 不在 manifest 中")

    models = rec.get("models") or {}
    comp0 = rec.get("comparison") or {}
    for side in ("generic", "specialized"):
        m = models.get(side)
        if m is None and side == "generic":
            # 过渡态（B 会签单 2026-12-13 补充 #2）：通用模型未到位时
            # models.generic=null，且 comparison.aligned=false、verdicts=[]
            if comp0.get("aligned") is not False or comp0.get("verdicts"):
                errs.append(
                    f"{where}.models.generic 为 null 时 comparison 必须 aligned=false 且 verdicts 为空"
                )
            continue
        if not isinstance(m, dict):
            errs.append(f"{where}.models.{side} 缺失")
            continue
        for key in ("name", "version", "syllables"):
            errs += _need(m, key, f"{where}.models.{side}")
        if not isinstance(m.get("syllables"), list) or not m.get("syllables"):
            errs.append(f"{where}.models.{side}.syllables 应为非空数组")
            continue
        for i, syl in enumerate(m["syllables"]):
            for key in ("text", "pinyin", "startSec", "endSec", "verdict"):
                errs += _need(syl, key, f"{where}.models.{side}.syllables[{i}]")
            v = syl.get("verdict") or {}
            for part in PARTS:
                if part not in v:
                    errs.append(f"{where}.models.{side}.syllables[{i}].verdict 缺 {part}")
                elif v[part] not in VERDICTS:
                    errs.append(f"{where}.models.{side}.syllables[{i}].verdict.{part} 非法：{v[part]!r}")
            if "startSec" in syl and "endSec" in syl and syl["startSec"] > syl["endSec"]:
                errs.append(f"{where}.models.{side}.syllables[{i}] startSec > endSec")

    comp = rec.get("comparison") or {}
    errs += _need(comp, "aligned", f"{where}.comparison")
    errs += _need(comp, "verdicts", f"{where}.comparison")
    if comp.get("aligned") is True and not comp.get("verdicts"):
        errs.append(f"{where}.comparison 已对齐但 verdicts 为空")
    if comp.get("aligned") is False and comp.get("verdicts"):
        errs.append(f"{where}.comparison 未对齐时 verdicts 应为空")
    for i, item in enumerate(comp.get("verdicts") or []):
        for key in ("part", "generic", "specialized", "agreed"):
            errs += _need(item, key, f"{where}.comparison.verdicts[{i}]")
        if item.get("part") not in PARTS:
            errs.append(f"{where}.comparison.verdicts[{i}].part 非法：{item.get('part')!r}")
        expect = item.get("generic") == item.get("specialized")
        if "agreed" in item and bool(item["agreed"]) != expect:
            errs.append(f"{where}.comparison.verdicts[{i}] agreed 与两侧结论不符")
    return errs


def validate_dataset(dataset: Path) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。"""
    errors: list[str] = []
    warnings: list[str] = []

    manifest_path = dataset / "manifest_v1.jsonl"
    records_dir = dataset / "records_v1"
    if not manifest_path.is_file():
        errors.append(f"缺样本清单：{manifest_path}")
        return errors, warnings
    if not records_dir.is_dir():
        errors.append(f"缺记录目录：{records_dir}")
        return errors, warnings

    try:
        entries = load_manifest(manifest_path)
    except ValueError as e:
        return [str(e)], warnings
    if not entries:
        errors.append("样本清单为空")
        return errors, warnings
    seen: Counter[str] = Counter()
    for i, e in enumerate(entries):
        errors += validate_manifest_entry(i, e)
        seen[str(e.get("sampleId"))] += 1
    for sid, n in seen.items():
        if n > 1:
            errors.append(f"sampleId 重复 {sid}（{n} 次）")

    # 清单内音频必须真实存在且哈希对得上（可复现性）
    for i, e in enumerate(entries):
        audio = e.get("audio") or {}
        rel = audio.get("path")
        if not rel:
            continue
        p = dataset / rel
        if not p.is_file():
            errors.append(f"manifest[{i}].audio.path 指向的文件不存在：{rel}")
            continue
        import hashlib

        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if audio.get("sha256") and got != audio["sha256"]:
            errors.append(f"manifest[{i}] 音频哈希不符：清单 {audio['sha256'][:12]}… 实际 {got[:12]}…")

    known = {str(e.get("sampleId")) for e in entries}
    try:
        records = load_records(records_dir)
    except ValueError as e:
        return errors + [str(e)], warnings
    for rec in records:
        errors += validate_record(rec, known)

    rec_ids = {str(r.get("sampleId")) for r in records}
    for sid in known - rec_ids:
        warnings.append(f"样本 {sid} 还没有对比记录")

    total = len(rec_ids)
    if total < FLOOR_TOTAL:
        warnings.append(f"样本量 {total} 条，低于下限 {FLOOR_TOTAL}（第 15 周拍板）")
    by_cls = Counter(str(e.get("taskClass")) for e in entries if str(e.get("sampleId")) in rec_ids)
    for cls in ("拼读类", "易混声母类"):
        if by_cls.get(cls, 0) < FLOOR_PER_CLASS:
            warnings.append(f"{cls} 仅 {by_cls.get(cls, 0)} 条，低于下限 {FLOOR_PER_CLASS}")
    return errors, warnings


# ---------------------------------------------------------------------------
# 聚合
# ---------------------------------------------------------------------------
def aggregate(dataset: Path, generated_at: str) -> dict[str, Any]:
    entries = load_manifest(dataset / "manifest_v1.jsonl")
    records = load_records(dataset / "records_v1")
    by_id = {str(e.get("sampleId")): e for e in entries}

    part_total = {p: 0 for p in PARTS}
    part_agreed = {p: 0 for p in PARTS}
    aligned_records = 0
    by_class: Counter[str] = Counter()
    record_ids: list[str] = []

    for rec in records:
        sid = str(rec.get("sampleId"))
        record_ids.append(sid)
        cls = str((by_id.get(sid) or {}).get("taskClass") or "未知")
        by_class[cls] += 1
        comp = rec.get("comparison") or {}
        if not comp.get("aligned"):
            continue
        aligned_records += 1
        for item in comp.get("verdicts") or []:
            part = item.get("part")
            if part not in PARTS:
                continue
            part_total[part] += 1
            if item.get("agreed"):
                part_agreed[part] += 1

    total_parts = sum(part_total.values())
    total_agreed = sum(part_agreed.values())
    generic_pending = sum(
        1 for rec in records if (rec.get("models") or {}).get("generic") is None
    )
    specialized_pending = sum(
        1 for rec in records if (rec.get("models") or {}).get("specialized") is None
    )
    return {
        "formatVersion": FORMAT_VERSION,
        "generatedAt": generated_at,
        "manifest": "manifest_v1.jsonl",
        "totalSamples": len(record_ids),
        "byTaskClass": dict(sorted(by_class.items())),
        "status": {
            "generic": "pending" if generic_pending else "complete",
            "specialized": "pending" if specialized_pending else "complete",
            "pendingGenericSamples": generic_pending,
            "pendingSpecializedSamples": specialized_pending,
        },
        "metrics": {
            "verdictAgreementRate": round(total_agreed / total_parts, 4) if total_parts else None,
            "byPart": {
                p: (round(part_agreed[p] / part_total[p], 4) if part_total[p] else None)
                for p in PARTS
            },
        },
        "alignedSamples": aligned_records,
        "records": sorted(record_ids),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AC05 模型对比数据格式 v1 校验与聚合")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="校验数据集格式")
    v.add_argument("--dataset", required=True, type=Path)

    r = sub.add_parser("report", help="生成 report_v1.json")
    r.add_argument("--dataset", required=True, type=Path)
    r.add_argument("--out", type=Path, default=None)
    r.add_argument("--generated-at", default="2026-11-29T12:00:00Z")

    args = ap.parse_args(argv)

    if args.cmd == "validate":
        errors, warnings = validate_dataset(args.dataset)
        for w in warnings:
            print(f"[WARN] {w}")
        for e in errors:
            print(f"[ERROR] {e}")
        print(f"\n校验完成：{len(errors)} 个错误，{len(warnings)} 个告警")
        return 1 if errors else 0

    errors, warnings = validate_dataset(args.dataset)
    if errors:
        for e in errors:
            print(f"[ERROR] {e}")
        print("\n存在格式错误，拒绝生成报告")
        return 1
    report = aggregate(args.dataset, args.generated_at)
    out = args.out or (args.dataset / "report_v1.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for w in warnings:
        print(f"[WARN] {w}")
    print(f"[OK] 已生成 {out}")
    print(f"     样本 {report['totalSamples']} 条，整体一致率 {report['metrics']['verdictAgreementRate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
