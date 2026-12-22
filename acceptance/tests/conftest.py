"""AC01 话术一致性检查的夹具。

本周成果要跑的是**已安装仓库**的运行时验收（烟测要打服务、回归要跑套件），
所以不嵌源码副本，只记录依赖文件的 blob SHA（见 `_depends_on.txt`）。
"""

import sys
from pathlib import Path

import pytest

WEEK_ROOT = Path(__file__).resolve().parents[1]

# 仓库根：acceptance/ 位于仓库根下，tests/conftest.py 上溯三级
REPO_CANDIDATES = [
    Path(__file__).resolve().parents[2],
]

for _p in (str(WEEK_ROOT),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


@pytest.fixture(scope="session")
def week_root() -> Path:
    return WEEK_ROOT


@pytest.fixture(scope="session")
def repo_root() -> Path:
    for cand in REPO_CANDIDATES:
        if (cand / "backend" / "app" / "content_seed_data.py").is_file():
            return cand
    pytest.skip("未找到已安装的项目仓库，跳过依赖生产代码的检查")


@pytest.fixture(scope="session")
def seed_data_text(repo_root: Path) -> str:
    return (repo_root / "backend" / "app" / "content_seed_data.py").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def seed_levels(repo_root: Path):
    """导入后端 content_seed_data.LEVELS（运行期已把四步模板替换为真实文案）。"""
    backend = str(repo_root / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    try:
        from app import content_seed_data  # type: ignore
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"无法导入 content_seed_data：{type(exc).__name__}: {exc}")
    return content_seed_data.LEVELS


def pytest_report_header(config):
    return ["第 13 周 · AC01 话术一致性 / 新关冒烟 / 回归基线 / 模型对比格式"]


@pytest.fixture()
def tmp_dir():
    """本地临时目录（不依赖系统 TEMP，跑完即删）。"""
    import shutil
    import uuid

    d = WEEK_ROOT / "tests" / ".runtime" / uuid.uuid4().hex[:12]
    d.mkdir(parents=True, exist_ok=True)
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="session")
def sample_dataset() -> Path:
    """示例数据集（由 model_compare/make_sample.py 生成）。"""
    d = WEEK_ROOT / "datasets" / "samples_format_demo"
    if not (d / "manifest_v1.jsonl").is_file():
        pytest.skip("示例数据集未生成，先跑 model_compare/make_sample.py")
    return d
