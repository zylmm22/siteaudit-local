# -*- coding: utf-8 -*-
from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from services.domain import create_record_from_template, normalize_record, normalize_template  # noqa: E402
from services.parsers import parse_template_file  # noqa: E402
from services.storage import Storage  # noqa: E402


@pytest.fixture(scope="session")
def sample_pdf_path() -> Path:
    # 根目录样例 PDF 可能被整理到“检查表样式/”子目录：两处都查找，避免 35 个核心用例静默 skip
    preferred_name = "《生产过程监督检查考核办法》表单(1).pdf"
    sub_dir = ROOT / "检查表样式"
    for cand in (ROOT / preferred_name, sub_dir / preferred_name):
        if cand.is_file():
            return cand
    files = sorted(ROOT.glob("*.pdf")) or (sorted(sub_dir.glob("*过程监督检查*.pdf")) if sub_dir.is_dir() else [])
    if not files:
        pytest.skip("未找到样例检查表 PDF")
    return files[0]


@pytest.fixture(scope="session")
def sample_pdf_bytes(sample_pdf_path: Path) -> bytes:
    return sample_pdf_path.read_bytes()


@pytest.fixture(scope="session")
def parsed_sample(sample_pdf_bytes: bytes):
    return parse_template_file("sample.pdf", sample_pdf_bytes)


@pytest.fixture(scope="session")
def sample_template(parsed_sample) -> dict:
    return normalize_template(parsed_sample, "tpl_test_sample")


@pytest.fixture()
def storage(tmp_path: Path) -> Storage:
    return Storage(tmp_path / "data")


@pytest.fixture()
def client(tmp_path: Path):
    app = create_app(tmp_path / "data")
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def sample_photo_bytes() -> bytes:
    im = Image.new("RGB", (480, 320), (58, 96, 128))
    d = ImageDraw.Draw(im)
    d.rectangle((30, 30, 450, 290), outline=(245, 190, 90), width=6)
    buf = BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


@pytest.fixture()
def signature_data_url() -> str:
    im = Image.new("RGBA", (360, 120), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    d.line((20, 90, 80, 30, 140, 90, 200, 40, 330, 80), fill=(20, 40, 90, 255), width=5)
    buf = BytesIO()
    im.save(buf, "PNG")
    import base64

    return "data:" + "image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_sample_record(template: dict, storage: Storage | None = None, photo_bytes: bytes | None = None, signature: str = "") -> dict:
    """构造一条含 2 个不符合项、照片、签字、已填整改/评审的测试记录。"""
    rec = create_record_from_template(
        template,
        record_id="GCJL-2026-001",
        title_prefix="精密加工一工序",
        check_date="2026-03-31",
        today="2026-03-31",
    )
    item1 = rec["checklist_items"][0]
    item1["sub_items"][0]["status"] = "pass"
    item1["sub_items"][1]["status"] = "fail"
    item1["sub_items"][2]["status"] = "pass"
    item1["score"] = 3
    item1["record_summary"] = "现场抽查发现作业指导书版本失效。"
    item2 = rec["checklist_items"][1]
    item2["sub_items"][0]["status"] = "fail"
    item2["sub_items"][1]["status"] = "na"
    item2["score"] = 0
    rec = normalize_record(rec, today="2026-03-31")
    nc1 = rec["nc_records"][0]
    nc1.update(
        {
            "severity": "严重",
            "description": "现场使用的作业指导书为 A 版，受控清单显示现行版为 B 版。",
            "resp_dept": "精密加工一部",
            "resp_person": "张工",
            "due_date": "2026-04-05",
        }
    )
    nc1["rectification"].update(
        {
            "measures": "收回旧版文件，重新发放受控 B 版并完成岗位培训。",
            "finish_date": "2026-04-02",
            "resp_sign": "张工",
        }
    )
    nc1["review"].update({"decision": "accepted", "comment": "现场验证新版已受控，同意关闭。"})
    nc2 = rec["nc_records"][1]
    nc2.update(
        {
            "severity": "一般",
            "description": "工作令记录不完整，缺少首件确认签名。",
            "resp_dept": "精密加工一部",
            "resp_person": "李工",
            "due_date": "2026-04-08",
        }
    )
    if storage is not None and photo_bytes:
        photo = storage.save_image("GCJL-2026-001", photo_bytes, "现场照片_作业指导书.jpg")
        nc1["photos_before"].append(photo)
        photo_after = storage.save_image("GCJL-2026-001", photo_bytes, "整改后照片.jpg")
        nc1["rectification"]["photos_after"].append(photo_after)
        nc2["photos_before"].append(storage.save_image("GCJL-2026-001", photo_bytes, "工作令记录.jpg"))
    if signature:
        rec["meta"]["signatures"]["leader"] = "李组长"
        rec["meta"]["signatures"]["auditee"] = "张工"
        rec["meta"]["signature_images"] = {"leader": signature}
    rec = normalize_record(rec, today="2026-03-31")
    if storage is not None:
        storage.save_record(rec)
    return rec
