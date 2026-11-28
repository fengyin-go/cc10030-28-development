"""指令交接回执 HTTP 接口端到端测试：跑通换班全链路的真实请求序列。"""
from __future__ import annotations

import pytest

from app.main import app
from app.services.crew_shift import CrewShiftService
from app.services.dispatch_note import DispatchNoteService
from app.services.vessel import VesselService
from app.services.voyage import VoyageService

client = pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def api() -> TestClient:
    return TestClient(app)


def _prepare_shift(crew: str, substitute: str) -> tuple[int, int]:
    vessel_svc = VesselService()
    vessel, _ = vessel_svc.create_entry({
        "船名": f"API交接船{crew}", "总吨位": "30000", "载重吨": "50000",
    })
    vessel_svc.run_action(vessel["id"], "确认档案")
    voyage, _ = VoyageService().create_entry({
        "船舶编号": vessel["id"], "航线编号": 3, "计划离港": "2027-06-01",
    })
    shift_svc = CrewShiftService()
    shift, _ = shift_svc.create_entry({
        "船员姓名": crew,
        "岗位": "值班驾驶员",
        "上船日期": "2027-06-01",
        "下船日期": "2027-06-20",
        "所属航次": voyage["id"],
        "替班人员": substitute,
    })
    shift_svc.run_action(shift["id"], "确认排班")
    return vessel["id"], shift["id"]


def _create_note(vessel_name: str) -> int:
    svc = DispatchNoteService()
    note, _ = svc.create_entry({
        "接收船舶": vessel_name,
        "指令内容": "API 全链路旧指令",
        "发出时间": "2027-05-10 08:00",
        "执行期限": "2027-05-11 08:00",
        "发出人员": "调度员",
        "接收船员": "甲API",
    })
    return note["id"]


class TestDispatchHandoverApi:
    def test_full_shift_handover_flow(self, api: TestClient):
        vessel_id, shift_id = _prepare_shift("甲API", "乙API")
        vessel = VesselService().get_entry(vessel_id)
        note_id = _create_note(vessel["船名"])

        # 1. 甲接收指令（首次响应中断，凭同一凭据重试只落一份回执）
        payload = {"crewName": "甲API", "credential": "api-token-1"}
        first = api.post(f"/api/dispatch_note/{note_id}/signoff", json=payload)
        retry = api.post(f"/api/dispatch_note/{note_id}/signoff", json=payload)
        assert first.status_code == retry.status_code == 200
        assert first.json()["entry"]["id"] == retry.json()["entry"]["id"]
        receipt_id = first.json()["entry"]["id"]

        # 2. 刷新页面回查签收
        review = api.get(f"/api/dispatch_note/{note_id}/signoff")
        assert review.status_code == 200
        body = review.json()
        assert body["ok"] is True
        assert body["view"]["receipt"]["签收凭据"] == "api-token-1"
        assert body["view"]["current_handler"] == "甲API"

        # 3. 排班直接安排替班被拦截：回执未消费
        blocked = api.post(
            f"/api/crew_shift/{shift_id}/actions", json={"action": "安排替班"},
        )
        assert blocked.json()["ok"] is False
        assert "待交接" in blocked.json()["message"]

        # 4. 替班办理人与排班登记不一致时拒绝交接
        bad = api.post(
            f"/api/dispatch_note/{note_id}/handover",
            json={"shiftId": shift_id, "successor": "丙API"},
        )
        assert bad.json()["ok"] is False
        assert "替班人员" in bad.json()["message"]

        # 5. 乙接替，交接消费回执
        ok = api.post(
            f"/api/dispatch_note/{note_id}/handover",
            json={"shiftId": shift_id, "successor": "乙API"},
        )
        assert ok.json()["ok"] is True
        assert ok.json()["entry"]["status"] == "已交接"

        # 6. 甲、乙分别确认执行旧指令：只有归属人乙成功，至多一份有效确认
        by_甲 = api.post(
            f"/api/dispatch_note/{note_id}/confirm-execution",
            json={"crewName": "甲API"},
        )
        assert by_甲.json()["ok"] is False
        assert "无权确认执行" in by_甲.json()["message"]

        by_乙 = api.post(
            f"/api/dispatch_note/{note_id}/confirm-execution",
            json={"crewName": "乙API", "result": "API 链路执行完成"},
        )
        assert by_乙.json()["ok"] is True
        assert by_乙.json()["entry"]["status"] == "已执行"

        duplicate = api.post(
            f"/api/dispatch_note/{note_id}/confirm-execution",
            json={"crewName": "乙API"},
        )
        assert duplicate.json()["ok"] is False
        assert "至多一份有效确认执行" in duplicate.json()["message"]

        # 7. 换班后新指令只能由接替者乙办理
        new_note, _ = DispatchNoteService().create_entry({
            "接收船舶": vessel["船名"],
            "指令内容": "API 全链路新指令",
            "发出时间": "2027-05-12 08:00",
            "执行期限": "2027-05-13 08:00",
            "发出人员": "调度员",
            "接收船员": "乙API",
        })
        rejected = api.post(
            f"/api/dispatch_note/{new_note['id']}/signoff",
            json={"crewName": "甲API"},
        )
        assert rejected.json()["ok"] is False
        assert "接替者" in rejected.json()["message"]

        accepted = api.post(
            f"/api/dispatch_note/{new_note['id']}/signoff",
            json={"crewName": "乙API"},
        )
        assert accepted.json()["ok"] is True

        # 8. 甲重新打开原签收仍能查到当时办理结果
        final = api.get(f"/api/dispatch_note/{note_id}/signoff").json()
        receipt = final["view"]["receipt"]
        assert receipt["id"] == receipt_id
        assert receipt["原签收船员"] == "甲API"
        assert receipt["当前办理船员"] == "乙API"
        assert receipt["办理结果"] == "API 链路执行完成"
        assert receipt["指令快照"]["指令内容"] == "API 全链路旧指令"

        # 通用动作接口不再放行无办理人的签收/执行
        generic = api.post(
            f"/api/dispatch_note/{note_id}/actions", json={"action": "接收指令"},
        )
        assert generic.json()["ok"] is False
