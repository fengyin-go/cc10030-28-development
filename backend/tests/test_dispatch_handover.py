"""指令交接回执链路测试。

覆盖换班场景：
- 船员甲签收指令（响应中断后凭凭据幂等重试），生成交接回执；
- 排班安排乙接替，替班交接消费回执确认待续办指令归属；
- 同一指令至多一份有效确认执行，甲/乙分别尝试时只有归属人能成功；
- 换班后新指令只能由接替者乙办理；
- 甲重新打开原签收仍能回查当时办理结果。
"""
from __future__ import annotations

from app.services.crew_shift import CrewShiftService
from app.services.dispatch_note import DispatchNoteService
from app.services.vessel import VesselService
from app.services.voyage import VoyageService
from app.services.dispatch_receipt import DispatchReceiptService
from app.store import store

# 每个用例的排班使用互不重叠的月份窗口，避免同一船员跨用例的排班重叠校验
_shift_seq = 0


def _vessel_and_voyage(tag: str) -> int:
    vessel_svc = VesselService()
    vessel, result = vessel_svc.create_entry({
        "船名": f"交接测试船{tag}", "总吨位": "30000", "载重吨": "50000",
    })
    assert vessel is not None, result
    vessel_svc.run_action(vessel["id"], "确认档案")
    voyage_svc = VoyageService()
    voyage, result = voyage_svc.create_entry({
        "船舶编号": vessel["id"], "航线编号": 3, "计划离港": "2026-12-20",
    })
    assert voyage is not None, result
    return voyage["id"]


def _shift(crew_name: str, substitute: str, tag: str) -> int:
    """创建已确认排班。crew_name/substitute 由用例传入，保持与指令签收人一致。"""
    global _shift_seq
    _shift_seq += 1
    month = _shift_seq
    voyage_id = _vessel_and_voyage(tag)
    svc = CrewShiftService()
    shift, result = svc.create_entry({
        "船员姓名": crew_name,
        "岗位": "值班驾驶员",
        "上船日期": f"2027-{month:02d}-01",
        "下船日期": f"2027-{month:02d}-20",
        "所属航次": voyage_id,
        "替班人员": substitute,
    })
    assert shift is not None, result
    svc.run_action(shift["id"], "确认排班")
    return shift["id"]


def _note(tag: str, vessel: str = f"交接测试船N") -> int:
    svc = DispatchNoteService()
    note, result = svc.create_entry({
        "接收船舶": vessel,
        "指令内容": f"靠泊后核查系固{tag}",
        "发出时间": "2026-12-10 08:00",
        "执行期限": "2026-12-11 08:00",
        "发出人员": "调度员",
        "接收船员": "甲",
    })
    assert note is not None, result
    return note["id"]


class TestSignoffReceipt:
    def test_signoff_persists_receipt_and_credential(self):
        svc = DispatchNoteService()
        note_id = _note("签收")
        receipt, msg = svc.signoff(note_id, "甲", client_token="token-sign-1")
        assert receipt is not None, msg
        assert receipt["status"] == "待交接"
        assert receipt["原签收船员"] == "甲"
        assert receipt["签收凭据"] == "token-sign-1"
        # 回执快照冻结签收当时的指令内容
        assert receipt["指令快照"]["id"] == note_id

        note = store.find("dispatch_note", note_id)
        assert note["status"] == "已接收"
        assert note["交接回执"] == receipt["回执编号"]
        assert note["签收凭据"] == "token-sign-1"
        assert note["当前办理船员"] == "甲"

    def test_interrupted_signoff_is_idempotent_with_same_credential(self):
        """甲接收响应中断后重试：同一凭据不产生第二份回执。"""
        svc = DispatchNoteService()
        note_id = _note("中断")
        first, _ = svc.signoff(note_id, "甲", client_token="token-interrupt")
        second, _ = svc.signoff(note_id, "甲", client_token="token-interrupt")
        assert first["id"] == second["id"]
        assert len(svc.receipts.receipts_for(note_id)) == 1

    def test_duplicate_signoff_blocked(self):
        svc = DispatchNoteService()
        note_id = _note("重复签收")
        receipt, _ = svc.signoff(note_id, "甲")
        assert receipt is not None
        again, msg = svc.signoff(note_id, "乙")
        assert again is None
        assert "不能重复签收" in msg
        assert len(svc.receipts.receipts_for(note_id)) == 1

    def test_generic_action_requires_named_endpoint(self):
        svc = DispatchNoteService()
        note_id = _note("通用动作")
        result, msg = svc.run_action(note_id, "接收指令")
        assert result is None
        assert "办理船员" in msg

    def test_signoff_without_crew_rejected(self):
        svc = DispatchNoteService()
        note_id = _note("空办理人")
        result, msg = svc.signoff(note_id, "  ")
        assert result is None
        assert "办理船员" in msg


class TestShiftHandover:
    def test_arrange_substitute_blocked_until_receipt_consumed(self):
        shift_id = _shift("甲", "乙", "S1")
        svc = DispatchNoteService()
        note_id = _note("待交接", vessel="交接测试船S1")
        receipt, _ = svc.signoff(note_id, "甲")
        assert receipt is not None

        shift_svc = CrewShiftService()
        result, msg = shift_svc.run_action(shift_id, "安排替班")
        assert result is None
        assert "待交接" in msg

    def test_handover_requires_saved_signoff(self):
        shift_id = _shift("甲", "乙", "S2")
        svc = DispatchNoteService()
        note_id = _note("无签收", vessel="交接测试船S2")
        result, msg = svc.handover(note_id, shift_id, "乙")
        assert result is None
        assert "交接回执" in msg

    def test_handover_successor_must_match_shift_substitute(self):
        shift_id = _shift("甲", "乙", "S3")
        svc = DispatchNoteService()
        note_id = _note("错替班", vessel="交接测试船S3")
        svc.signoff(note_id, "甲")
        # 保存的签收与替班办理人对不上时拒绝
        result, msg = svc.handover(note_id, shift_id, "丙")
        assert result is None
        assert "替班人员" in msg

    def test_handover_consumes_receipt_and_transfers_ownership(self):
        # 用独立船员名，避免共享仓库中其他用例的待交接回执干扰本断言
        shift_id = _shift("甲S4", "乙S4", "S4")
        svc = DispatchNoteService()
        note_id = _note("正常交接", vessel="交接测试船S4")
        svc.signoff(note_id, "甲S4")

        receipt, msg = svc.handover(note_id, shift_id, "乙S4")
        assert receipt is not None, msg
        assert receipt["status"] == "已交接"
        assert receipt["原签收船员"] == "甲S4"
        assert receipt["替班船员"] == "乙S4"
        assert receipt["当前办理船员"] == "乙S4"
        assert int(receipt["关联排班"]) == shift_id

        note = store.find("dispatch_note", note_id)
        assert note["当前办理船员"] == "乙S4"

        # 回执已消费后，排班可以安排替班
        ok, _ = CrewShiftService().run_action(shift_id, "安排替班")
        assert ok is not None

    def test_double_handover_blocked(self):
        shift_id = _shift("甲", "乙", "S5")
        svc = DispatchNoteService()
        note_id = _note("重复交接", vessel="交接测试船S5")
        svc.signoff(note_id, "甲")
        first, _ = svc.handover(note_id, shift_id, "乙")
        assert first is not None
        again, msg = svc.handover(note_id, shift_id, "乙")
        assert again is None
        assert "不能重复交接" in msg


class TestConfirmExecution:
    def _handed_note(self, tag: str) -> tuple[DispatchNoteService, int, int]:
        shift_id = _shift("甲", "乙", tag)
        svc = DispatchNoteService()
        note_id = _note(tag, vessel=f"交接测试船{tag}")
        svc.signoff(note_id, "甲")
        receipt, msg = svc.handover(note_id, shift_id, "乙")
        assert receipt is not None, msg
        return svc, note_id, shift_id

    def test_original_crew_cannot_confirm_after_handover(self):
        svc, note_id, _ = self._handed_note("E1")
        result, msg = svc.confirm_execution(note_id, "甲")
        assert result is None
        assert "无权确认执行" in msg

    def test_only_successor_confirms_and_single_valid_confirmation(self):
        svc, note_id, _ = self._handed_note("E2")
        receipt, msg = svc.confirm_execution(note_id, "乙", result="系固核查完成")
        assert receipt is not None, msg
        assert receipt["status"] == "已执行"
        assert receipt["执行凭据"]
        assert receipt["办理结果"] == "系固核查完成"

        note = store.find("dispatch_note", note_id)
        assert note["status"] == "已执行"
        assert note["当前办理船员"] == "乙"

        # 同一指令至多一份有效确认执行：乙再确认、甲再确认都被拒绝
        again, msg = svc.confirm_execution(note_id, "乙")
        assert again is None
        assert "至多一份有效确认执行" in msg
        by_甲, _ = svc.confirm_execution(note_id, "甲")
        assert by_甲 is None

    def test_confirm_without_receipt_rejected(self):
        svc = DispatchNoteService()
        note_id = _note("无回执执行", vessel="孤船X")
        result, msg = svc.confirm_execution(note_id, "甲")
        assert result is None
        assert "交接回执" in msg

    def test_execution_idempotent_on_retry(self):
        svc, note_id, _ = self._handed_note("E3")
        first, _ = svc.confirm_execution(note_id, "乙", client_token="token-exec-1")
        second, msg = svc.confirm_execution(note_id, "乙", client_token="token-exec-1")
        assert first["id"] == second["id"]
        assert "已到达" in msg


class TestNewNoteAfterShift:
    def test_new_note_only_successor_can_sign(self):
        shift_id = _shift("甲", "乙", "N1")
        svc = DispatchNoteService()
        old_note = _note("换班前旧指令", vessel="交接测试船N1")
        svc.signoff(old_note, "甲")
        svc.handover(old_note, shift_id, "乙")

        new_note, result = svc.create_entry({
            "接收船舶": "交接测试船N1",
            "指令内容": "换班后新指令",
            "发出时间": "2026-12-12 08:00",
            "执行期限": "2026-12-13 08:00",
            "发出人员": "调度员",
            "接收船员": "乙",
        })
        assert new_note is not None, result

        # 甲再次尝试办理新指令：换班后新指令只能由接替者乙办理
        rejected, msg = svc.signoff(new_note["id"], "甲")
        assert rejected is None
        assert "接替者" in msg and "乙" in msg

        accepted, ok_msg = svc.signoff(new_note["id"], "乙")
        assert accepted is not None, ok_msg
        assert accepted["原签收船员"] == "乙"

    def test_signoff_review_keeps_full_history_for_original_crew(self):
        """甲重新打开原签收仍能查到当时办理结果。"""
        shift_id = _shift("甲", "乙", "R1")
        svc = DispatchNoteService()
        note_id = _note("回查旧指令", vessel="交接测试船R1")
        svc.signoff(note_id, "甲", client_token="token-review")
        svc.handover(note_id, shift_id, "乙")
        svc.confirm_execution(note_id, "乙", result="已按指令执行")

        view, msg = svc.signoff_view(note_id)
        assert view is not None, msg
        receipt = view["receipt"]
        assert receipt["原签收船员"] == "甲"
        assert receipt["当前办理船员"] == "乙"
        assert receipt["签收凭据"] == "token-review"
        assert receipt["办理结果"] == "已按指令执行"
        assert receipt["指令快照"]["指令内容"].startswith("靠泊后核查系固")
        assert view["current_handler"] == "乙"
        assert len(view["history"]) == 1

    def test_review_missing_note_reports_error(self):
        svc = DispatchNoteService()
        view, msg = svc.signoff_view(999999)
        assert view is None
        assert "不存在" in msg


class TestReceiptInvariant:
    def test_single_active_receipt_per_note(self):
        svc = DispatchNoteService()
        note_id = _note("唯一回执")
        svc.signoff(note_id, "甲")
        active = DispatchReceiptService().active_receipt(note_id)
        assert active is not None and active["status"] == "待交接"
        # 无效重复签收不会产生新回执，有效回执始终唯一
        svc.signoff(note_id, "乙")
        assert DispatchReceiptService().active_receipt(note_id)["id"] == active["id"]
