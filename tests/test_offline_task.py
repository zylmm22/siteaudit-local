# -*- coding: utf-8 -*-
"""离线检查任务单文件（HTML 导出 + JSON 回传合并）测试。"""
from __future__ import annotations

import base64
import copy
import hashlib

from conftest import build_sample_record
from services.domain import normalize_record
from services.mobile_sync import sync_mobile_form, with_signature_baseline
from services.offline_task import build_offline_task, offline_task_filename, render_offline_task_html


def _data_url(raw: bytes) -> str:
    return "data:" + "image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def _sig_url(tag: bytes) -> str:
    return "data:" + "image/png;base64," + base64.b64encode(tag).decode("ascii")


def _fingerprint(data_url: str) -> str:
    return hashlib.sha256(data_url.encode("utf-8")).hexdigest()


def test_offline_task_render_embeds_previews_and_is_self_contained(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    # 上期遗留项：带一张已存在的现场照片
    prev_photo = storage.save_image("GCJL-2026-001", sample_photo_bytes, "上期照片.jpg")
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "NC-2026-002-01",
            "source_record_id": "GCJL-2026-002",
            "severity": "严重",
            "description": "上期问题：待验区物料未按状态标识分区存放。",
            "resp_dept": "质量管理部",
            "resp_person": "丁工",
            "due_date": "2026-04-15",
            "onsite_review": {"result": "pending", "note": "", "checked_at": "", "photos": [prev_photo]},
        }
    ]
    rec = normalize_record(rec)
    storage.save_record(rec)

    task = build_offline_task(rec, storage)
    assert task["format"] == "siteaudit-offline-task-v1"
    embedded = task["record"]
    # 姓名文字仍留在 signatures，多人手写图片独立存入 signature_images。
    assert embedded["meta"]["signatures"]["leader"] == "李组长"
    assert embedded["meta"]["signature_images"]["leader"] == signature_data_url
    # 下发基线指纹：有图片签名的角色记录指纹，没有的记为空串
    assert embedded["meta"]["signature_baseline"] == {
        "leader": _fingerprint(signature_data_url),
        "deputy": "",
        "members": "",
        "auditee": "",
    }
    # 现有 NC 照片 / 上期照片带压缩预览图，不携带原始大图 data
    nc1 = embedded["nc_records"][0]
    preview = nc1["photos_before"][0]["preview"]
    assert preview.startswith("data:" + "image/jpeg;base64,")
    assert "data" not in nc1["photos_before"][0]
    prev_photo_emb = embedded["prev_unclosed_ncs"][0]["onsite_review"]["photos"][0]
    assert prev_photo_emb["preview"].startswith("data:" + "image/jpeg;base64,")

    html = render_offline_task_html(rec, storage)
    assert "/*__OFFLINE_TASK__*/" not in html and "/*__MOBILE_CSS__*/" not in html
    assert "siteaudit-offline-task-v1" in html and "GCJL-2026-001" in html
    assert "<script src=" not in html and '<link rel="stylesheet"' not in html
    assert ".m-score-chips" in html  # 移动端样式已内联
    assert "离线检查任务" in html


def test_offline_task_endpoint(client, sample_template):
    tpl = client.post("/api/templates", json=sample_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "精密加工一工序", "check_date": "2026-04-12"}).json()
    rid = rec["meta"]["record_id"]
    r = client.get(f"/api/mobile/offline_task/{rid}")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["x-siteaudit-format"] == "offline-task-html"
    cd = r.headers["content-disposition"]
    assert f"{rid}_offline_task.html" in cd and "filename*=UTF-8''" in cd
    assert f'"{offline_task_filename(rid)}"' not in cd  # ASCII fallback + UTF-8 文件名
    assert rid in r.text and "siteaudit-offline-task-v1" in r.text
    assert client.get("/api/mobile/offline_task/GCJL-2026-999").status_code == 404

    # 手机 PWA 下发接口同样附带签名基线，且基线只下发、不写进磁盘记录
    task = client.get(f"/api/mobile/task/{rid}").json()
    assert task["meta"]["signature_baseline"] == {"leader": "", "deputy": "", "members": "", "auditee": ""}
    assert "signature_baseline" not in client.get(f"/api/records/{rid}").json()["meta"]


def test_stale_signature_from_task_does_not_overwrite_pc_resign(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = normalize_record(build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url))
    storage.save_record(rec)
    before = storage.get_record("GCJL-2026-001")
    baseline = build_offline_task(before, storage)["record"]["meta"]["signature_baseline"]

    # 任务发出后，PC 端把组长签名改签成另一张图
    pc_new = _sig_url(b"pc-resigned-later")
    pc = copy.deepcopy(before)
    pc["meta"]["signers"]["leader"][0]["image"] = pc_new
    storage.save_record(normalize_record(pc))

    # 1) 检查员没重签：回传仍是下发时的旧图 + 基线 → 保留 PC 新签名
    ret = copy.deepcopy(before)
    ret["meta"]["signatures"] = {"leader": signature_data_url, "deputy": "", "members": "", "auditee": ""}
    ret["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["leader"] == pc_new
    assert "signature_baseline" not in out["meta"]

    # 2) 检查员真的重写了组长签名 → 新图覆盖 PC
    drawn = _sig_url(b"inspector-new-signature")
    ret2 = copy.deepcopy(before)
    ret2["meta"]["signatures"] = {"leader": drawn, "deputy": "", "members": "", "auditee": ""}
    ret2["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret2, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["leader"] == drawn

    # 3) 下发时为空签名的角色：检查员新签照常写入；同时旧图仍不覆盖已改签的组长签名
    ret3 = copy.deepcopy(before)
    ret3["meta"]["signatures"] = {"leader": signature_data_url, "deputy": "", "members": "", "auditee": drawn}
    ret3["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret3, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["auditee"] == drawn
    assert out["meta"]["signature_images"]["leader"] == drawn


def test_return_without_baseline_only_fills_empty_signature_slots(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = normalize_record(build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url))
    storage.save_record(rec)
    before = storage.get_record("GCJL-2026-001")
    other = _sig_url(b"unknown-client-image")
    ret = copy.deepcopy(before)
    ret["meta"].pop("signature_baseline", None)
    ret["meta"]["signatures"] = {"leader": other, "deputy": other, "members": "", "auditee": other}
    sync_mobile_form(ret, [], storage)
    out = storage.get_record("GCJL-2026-001")
    # PC 已有签名（手写图或文字姓名）的角色不被无基线的旧客户端覆盖
    assert out["meta"]["signature_images"]["leader"] == signature_data_url
    assert out["meta"]["signatures"]["leader"] == "李组长"
    assert out["meta"]["signatures"]["auditee"] == "张工" and "auditee" not in out["meta"]["signature_images"]
    assert out["meta"]["signature_images"]["deputy"] == other  # 原本为空的角色照常补上


def test_multiple_signers_are_merged_and_cleared_independently(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    # 本用例专门覆盖旧协议（仅凭 signature_baseline + 旧镜像字段）的回传兼容：先移除规范记录再按旧字段规范化
    rec["meta"].pop("signers", None)
    rec["meta"]["signatures"]["leader"] = "李组长、王组长"
    rec["meta"]["signature_images"]["leader"] = [signature_data_url, ""]
    rec = normalize_record(rec)
    storage.save_record(rec)
    before = storage.get_record("GCJL-2026-001")
    baseline = build_offline_task(before, storage)["record"]["meta"]["signature_baseline"]
    assert baseline["leader"] == [_fingerprint(signature_data_url), ""]

    drawn = _sig_url(b"second-leader")
    ret = copy.deepcopy(before)
    ret["meta"]["signature_images"]["leader"] = [signature_data_url, drawn]
    ret["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["leader"] == [signature_data_url, drawn]
    assert out["meta"]["signatures"]["leader"] == "李组长、王组长"

    # PC 后来重签第一位；旧包仍携带原图，回传时不得覆盖 PC 新签，第二位的新签仍合并。
    pc_new = _sig_url(b"pc-first-leader")
    pc = copy.deepcopy(out)
    pc["meta"]["signers"]["leader"][0]["image"] = pc_new
    storage.save_record(normalize_record(pc))
    ret2 = copy.deepcopy(before)
    ret2["meta"]["signature_images"]["leader"] = [signature_data_url, drawn]
    ret2["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret2, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["leader"] == [pc_new, drawn]

    # 新任务带着当前基线下发后，第二位明确清空只影响自己，不删除第一位。
    baseline2 = build_offline_task(out, storage)["record"]["meta"]["signature_baseline"]
    ret3 = copy.deepcopy(out)
    ret3["meta"]["signature_images"]["leader"] = [pc_new]
    ret3["meta"]["signature_baseline"] = baseline2
    sync_mobile_form(ret3, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert out["meta"]["signature_images"]["leader"] == pc_new
    assert out["meta"]["signatures"]["leader"] == "李组长、王组长"

    baseline3 = build_offline_task(out, storage)["record"]["meta"]["signature_baseline"]
    ret4 = copy.deepcopy(out)
    ret4["meta"]["signature_images"]["leader"] = []
    ret4["meta"]["signature_baseline"] = baseline3
    sync_mobile_form(ret4, [], storage)
    out = storage.get_record("GCJL-2026-001")
    assert "leader" not in out["meta"].get("signature_images", {})
    assert out["meta"]["signatures"]["leader"] == "李组长、王组长"


def test_signer_manifest_and_tasks_carry_stable_ids_and_pending_names(sample_template, storage, signature_data_url):
    rec = build_sample_record(sample_template, storage, signature=signature_data_url)
    rec["meta"]["signers"]["leader"] = [
        {"id": "sg-li", "name": "李组长", "image": signature_data_url},
        {"id": "sg-wang", "name": "王组长", "image": ""},
        {"id": "sg-zhao", "name": "赵组长", "image": ""},
    ]
    rec = normalize_record(rec)
    storage.save_record(rec)
    task = build_offline_task(storage.get_record("GCJL-2026-001"), storage)["record"]
    entries = task["meta"]["signers"]["leader"]
    assert [(e["name"], bool(e["image"])) for e in entries] == [("李组长", True), ("王组长", False), ("赵组长", False)]
    assert len({e["id"] for e in entries}) == 3
    manifest = task["meta"]["signature_manifest"]["leader"]
    assert [m["id"] for m in manifest] == [e["id"] for e in entries]
    assert manifest[0]["fp"] == _fingerprint(signature_data_url) and manifest[1]["fp"] == ""


def test_new_protocol_clears_last_signer_and_keeps_pending_name(sample_template, storage, signature_data_url):
    rec = normalize_record(build_sample_record(sample_template, storage, signature=signature_data_url))
    rec["meta"]["signatures"]["leader"] = "李组长"
    storage.save_record(normalize_record(rec))
    before = storage.get_record("GCJL-2026-001")
    task = build_offline_task(before, storage)["record"]
    signer_id = task["meta"]["signers"]["leader"][0]["id"]
    mob = copy.deepcopy(task)
    mob["meta"]["signers"]["leader"][0]["image"] = ""  # 手机/离线页清除唯一的签名
    sync_mobile_form(mob, [], storage)
    out = storage.get_record("GCJL-2026-001")
    entries = out["meta"]["signers"]["leader"]
    assert len(entries) == 1 and entries[0]["id"] == signer_id and entries[0]["name"] == "李组长" and entries[0]["image"] == ""
    assert "leader" not in out["meta"].get("signature_images", {})
    # 再次下发：该位仍以待签身份出现在清单里（指纹为空），重新签字复用同一个 id
    task2 = build_offline_task(out, storage)["record"]
    assert task2["meta"]["signature_manifest"]["leader"] == [{"id": signer_id, "name": "李组长", "fp": ""}]
    mob2 = copy.deepcopy(task2)
    drawn = _sig_url(b"leader-redrawn")
    mob2["meta"]["signers"]["leader"][0]["image"] = drawn
    sync_mobile_form(mob2, [], storage)
    again = storage.get_record("GCJL-2026-001")
    assert again["meta"]["signers"]["leader"][0]["id"] == signer_id
    assert again["meta"]["signature_images"]["leader"] == drawn


def test_new_protocol_concurrent_appends_and_resigns_never_overwrite_pc(sample_template, storage, signature_data_url):
    rec = normalize_record(build_sample_record(sample_template, storage, signature=signature_data_url))
    rec["meta"]["signatures"]["leader"] = "李组长"
    storage.save_record(normalize_record(rec))
    before = storage.get_record("GCJL-2026-001")
    task = build_offline_task(before, storage)["record"]
    first_id = task["meta"]["signers"]["leader"][0]["id"]

    # PC 在任务发出后：改签李组长 + 现场新增王组长；手机离线包则仍是旧图，并现场新签了张组长
    pc_new = _sig_url(b"pc-resign-first")
    pc = copy.deepcopy(before)
    pc["meta"]["signers"]["leader"][0]["image"] = pc_new
    pc["meta"]["signers"]["leader"].append({"id": "sg-pc-new-leader", "name": "王组长", "image": _sig_url(b"pc-new-second")})
    storage.save_record(normalize_record(pc))

    mob = copy.deepcopy(task)
    mob["meta"]["signers"]["leader"].append({"id": "sg-mob-new-leader", "name": "", "image": _sig_url(b"mob-new-second")})
    sync_mobile_form(mob, [], storage)
    out = storage.get_record("GCJL-2026-001")
    entries = out["meta"]["signers"]["leader"]
    assert [e["id"] for e in entries] == [first_id, "sg-pc-new-leader", "sg-mob-new-leader"]
    assert entries[0]["image"] == pc_new  # 手机未重签该位：PC 改签保留
    assert entries[1]["name"] == "王组长" and entries[2]["image"] == _sig_url(b"mob-new-second")
    assert all(e["image"] != _sig_url(b"mob-new-second") for e in entries[:2])

    # 手机与 PC 同时重签同一位：保留 PC 的新图（离线旧包不得用陈旧修改覆盖 PC）
    mob2 = copy.deepcopy(task)
    mob2["meta"]["signers"]["leader"][0]["image"] = _sig_url(b"mob-resign-stale")
    sync_mobile_form(mob2, [], storage)
    final = storage.get_record("GCJL-2026-001")["meta"]["signers"]["leader"]
    assert final[0]["image"] == pc_new
    assert [e["id"] for e in final] == [first_id, "sg-pc-new-leader", "sg-mob-new-leader"]


def test_previous_protocol_client_clearing_only_signature_sends_empty_image_field(sample_template, storage, signature_data_url):
    rec = normalize_record(build_sample_record(sample_template, storage, signature=signature_data_url))
    storage.save_record(rec)
    before = storage.get_record("GCJL-2026-001")
    baseline = with_signature_baseline(before)["meta"]["signature_baseline"]
    # 上一版客户端清空组长唯一签名后会删掉 role 键，但整个 signature_images 对象（{}）仍随包回传
    ret = copy.deepcopy(before)
    ret["meta"].pop("signers", None)
    ret["meta"]["signature_images"] = {}
    ret["meta"]["signatures"]["leader"] = "李组长"
    ret["meta"]["signature_baseline"] = baseline
    sync_mobile_form(ret, [], storage)
    out = storage.get_record("GCJL-2026-001")
    entries = out["meta"]["signers"]["leader"]
    assert len(entries) == 1 and entries[0]["name"] == "李组长" and entries[0]["image"] == ""
    assert "leader" not in out["meta"].get("signature_images", {})


def test_offline_return_json_merges_inline_photos_and_signatures(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "NC-2026-002-01",
            "source_record_id": "GCJL-2026-002",
            "severity": "严重",
            "description": "上期问题：待验区物料未按状态标识分区存放。",
            "resp_dept": "质量管理部",
            "resp_person": "丁工",
            "due_date": "2026-04-15",
            "onsite_review": {"result": "pending", "note": "", "checked_at": "", "photos": []},
        }
    ]
    rec = normalize_record(rec)
    storage.save_record(rec)
    before = storage.get_record("GCJL-2026-001")
    nc1_before = before["nc_records"][0]
    assert nc1_before["review"]["decision"] == "accepted"
    assert len(nc1_before["rectification"]["photos_after"]) == 1
    assert before["meta"]["signature_images"]["leader"] == signature_data_url

    # 模拟离线页面导出的回传 JSON：新增 NC、内嵌照片、复查结论、新签名
    ret = copy.deepcopy(before)
    ret["meta"]["signatures"] = {
        "leader": signature_data_url,  # 覆盖 PC 上已有的手写签名
        "deputy": "副组长文字签名",
        "members": "",
        "auditee": signature_data_url,  # 新增被检查人签名
    }
    ret["meta"].pop("signature_images", None)
    ret["meta"]["signature_baseline"] = build_offline_task(before, storage)["record"]["meta"]["signature_baseline"]
    ret["meta"]["updated_at"] = "2026-04-12T10:00:00+08:00"

    # 1) 已有 NC：更新描述并新增一张内嵌照片
    ret["nc_records"][0]["description"] = "离线补充：作业指导书旧版已现场确认。"
    ret["nc_records"][0]["photos_before"].append(
        {"id": "ph_offline_01", "filename": "offline_new.jpg", "mime": "image/jpeg", "path": "images/offline_new.jpg", "caption": "", "data": _data_url(sample_photo_bytes)}
    )
    # 2) 新判不符合的子项（1-3）：手机/离线端新建 NC
    ret["checklist_items"][0]["sub_items"][2]["status"] = "fail"
    existing_ids = [n["nc_id"] for n in ret["nc_records"]]
    new_nc_id = "NC-2026-001-%02d" % (len(existing_ids) + 1)
    ret["nc_records"].append(
        {
            "nc_id": new_nc_id,
            "linked_item_no": 1,
            "linked_sub_id": "1-3",
            "severity": "严重",
            "description": "离线新建：员工操作与现行作业指导书不一致。",
            "photos_before": [
                {"id": "ph_offline_02", "filename": "offline_nc_new.jpg", "mime": "image/jpeg", "path": "images/offline_nc_new.jpg", "caption": "", "data": _data_url(sample_photo_bytes)}
            ],
            "ai_ocr_note": "",
            "ai_vision_note": "",
            "resp_dept": "精密加工二部",
            "resp_person": "王工",
            "due_date": "2026-04-20",
            "rectification": {"measures": "", "finish_date": "", "photos_after": [], "resp_sign": ""},
            "review": {"decision": "pending", "comment": "", "close_date": ""},
        }
    )
    # 3) 上期遗留复查：已落实 + 备注 + 内嵌复查照片
    ret["prev_unclosed_ncs"][0]["onsite_review"] = {
        "result": "closed",
        "note": "现场复查已落实整改。",
        "checked_at": "2026-04-12",
        "photos": [
            {"id": "ph_offline_prev_01", "filename": "offline_prev.jpg", "mime": "image/jpeg", "path": "images/offline_prev.jpg", "caption": "", "data": _data_url(sample_photo_bytes)}
        ],
    }

    saved, action = sync_mobile_form(ret, [], storage)
    assert action == "updated"
    out = storage.get_record("GCJL-2026-001")

    # 已有 NC：描述更新、整改/评审结论保留、新照片落盘且原照片未被重复复制
    nc1 = out["nc_records"][0]
    assert nc1["description"].startswith("离线补充")
    assert nc1["review"]["decision"] == "accepted"
    assert len(nc1["rectification"]["photos_after"]) == 1
    assert len(nc1["photos_before"]) == 2
    new_photo = [p for p in nc1["photos_before"] if p["id"] == "ph_offline_01"][0]
    assert new_photo["path"].startswith("images/GCJL-2026-001/")
    assert storage.resolve_photo_path(new_photo).read_bytes() == sample_photo_bytes

    # 新建 NC 已保存，照片落盘
    created = [n for n in out["nc_records"] if n["nc_id"] == new_nc_id][0]
    assert created["linked_item_no"] == 1 and created["linked_sub_id"] == "1-3"
    assert created["severity"] == "严重" and created["description"].startswith("离线新建")
    assert len(created["photos_before"]) == 1
    assert storage.resolve_photo_path(created["photos_before"][0]).read_bytes() == sample_photo_bytes

    # 上期复查结果、备注、内嵌照片均已合并
    prev = out["prev_unclosed_ncs"][0]
    assert prev["onsite_review"]["result"] == "closed" and prev["onsite_review"]["note"] == "现场复查已落实整改。"
    assert len(prev["onsite_review"]["photos"]) == 1
    assert storage.resolve_photo_path(prev["onsite_review"]["photos"][0]).read_bytes() == sample_photo_bytes

    # 手写签名：被检查人是检查员新签的 → 图片覆盖旧文字姓名；组长回传的是下发旧图（未重签）→ PC 原值保留
    assert out["meta"]["signature_images"]["auditee"] == signature_data_url
    assert out["meta"]["signatures"]["auditee"] == "张工"
    assert out["meta"]["signature_images"]["leader"] == signature_data_url
    assert out["meta"]["signatures"]["leader"] == "李组长"
    assert out["meta"]["signatures"]["deputy"] == "副组长文字签名"
    assert "signature_baseline" not in out["meta"]
