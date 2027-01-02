# -*- coding: utf-8 -*-
"""签字人规范记录（meta.signers）与导出签字位的纯函数测试。"""
from __future__ import annotations

import base64

from services.domain import canonical_signers, legacy_signature_mirrors
from services.presentation import signature_slots


def _img(tag: bytes) -> str:
    return "data:" + "image/png;base64," + base64.b64encode(tag).decode("ascii")


def test_legacy_names_images_migrate_to_paired_signer_records():
    meta = {
        "signatures": {"leader": "张三，李四；王五", "members": "", "auditee": "赵工"},
        "signature_images": {"leader": [_img(b"A0"), "", _img(b"C2")], "auditee": _img(b"Z9")},
    }
    signers = canonical_signers(meta)
    assert [(e["name"], e["image"]) for e in signers["leader"]] == [("张三", _img(b"A0")), ("李四", ""), ("王五", _img(b"C2"))]
    assert [(e["name"], e["image"]) for e in signers["auditee"]] == [("赵工", _img(b"Z9"))]
    # id 由内容确定性生成：重复读取/规范化不会漂移，基线才能按 id 对齐
    assert canonical_signers(meta) == signers
    names, images = legacy_signature_mirrors(signers)
    assert names["leader"] == "张三、李四、王五"
    assert images["leader"] == [_img(b"A0"), "", _img(b"C2")]
    assert images["auditee"] == _img(b"Z9")


def test_signer_slots_follow_signer_records_not_array_positions():
    meta = {
        "signers": {
            # 已签的人改名/调序后，姓名与图片仍在同一条记录里一起移动
            "leader": [
                {"id": "sg-li", "name": "李四", "image": _img(b"B1")},
                {"id": "sg-zhang", "name": "张三", "image": _img(b"A0")},
                {"id": "sg-wang", "name": "王五", "image": ""},
            ]
        }
    }
    slots = [s for s in signature_slots(meta) if s["role"] == "leader"]
    assert [(s["id"], s["name"], bool(s["image"])) for s in slots] == [
        ("sg-li", "李四", True),
        ("sg-zhang", "张三", True),
        ("sg-wang", "王五", False),
    ]
    # 没有签字人的角色保留一个空白占位格
    deputy = [s for s in signature_slots(meta) if s["role"] == "deputy"]
    assert len(deputy) == 1 and deputy[0]["name"] == "" and deputy[0]["image"] == ""


def test_canonical_signers_ignore_stale_legacy_mirrors_and_sanitize_ids():
    meta = {
        "signatures": {"leader": "旧名字"},
        "signature_images": {"leader": _img(b"OLD")},
        "signers": {
            "leader": [
                {"id": "dup", "name": "张三", "image": _img(b"A0")},
                {"id": "dup", "name": "李四", "image": ""},
                {"id": "x", "name": "  ", "image": "not-an-image"},
            ]
        },
    }
    entries = canonical_signers(meta)["leader"]
    assert [(e["name"], e["image"]) for e in entries] == [("张三", _img(b"A0")), ("李四", "")]
    assert len({e["id"] for e in entries}) == 2 and entries[0]["id"] == "dup"
