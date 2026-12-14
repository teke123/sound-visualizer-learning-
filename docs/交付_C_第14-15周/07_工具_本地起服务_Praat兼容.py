# -*- coding: utf-8 -*-
"""在本机启动后端（带 Praat 兼容补丁）。

背景：f0_pipeline 用了 Praat 6.4 的 "To Pitch (filtered ac)"，本机 parselmouth 0.4.7
只带 Praat 6.1.38，检测会在提取 F0 时报 INTERNAL_ERROR。这里进程内换成等价的
"To Pitch (ac)"（参数一一对应），让检测流程能跑通；仓库代码不改。

用法：
    设置好 CORPUS_DIR / SVS_PROVIDER / SVS_PORT 后：
    python 工具_run_server_praat_fallback.py
"""
import os
import sys
from pathlib import Path

BACKEND = Path(r"C:\Users\taozi\Desktop\voice-study\projects\sound-visualizer-learning-\backend")
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from parselmouth.praat import call  # noqa: E402

import app.acoustics.f0_pipeline as fp  # noqa: E402


def _ac(snd, voicing_threshold):
    return call(
        snd, "To Pitch (ac)",
        fp.HOP_SEC, fp.PITCH_FLOOR_HZ, fp.MAX_CANDIDATES, False,
        fp.SILENCE_THRESHOLD, voicing_threshold,
        fp.OCTAVE_COST, fp.OCTAVE_JUMP_COST, fp.VOICED_UNVOICED_COST,
        fp.PITCH_TOP_HZ,
    )


fp._filtered_ac = _ac
print("[fallback] f0_pipeline._filtered_ac -> To Pitch (ac)")

import uvicorn  # noqa: E402

host = os.environ.get("SVS_HOST", "127.0.0.1")
port = int(os.environ.get("SVS_PORT", "8000"))
uvicorn.run("main:app", host=host, port=port, workers=1, log_level="info")
