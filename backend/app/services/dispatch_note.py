"""调度指令领域服务：指令签收、替班交接回执与确认执行的完整链路。

业务规则：
1. 船员「接收指令」时保存指令签收凭据，并生成指令交接回执（待交接）。
2. 替班交接必须消费回执确认待续办指令归属；同一指令至多一份有效回执。
3. 同一指令至多一份有效确认执行：回执进入已执行终态后拒绝重复确认。
4. 换班后发出的新指令只能由接替者办理，原签收船员再次打开原签收仍可
   回查到当时的办理结果（回执快照与凭据长期保留）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.cross_module import (
    current_dispatch_handler,
    dispatch_signoff_without_handover,
    require_entity,
)
from app.services.dispatch_receipt import (
    RECEIPT_STATUSES,
    DispatchReceiptService,
    new_credential,
    now_text,
)
from app.store import store


class DispatchNoteService(BaseModuleService):
    MODULE = "dispatch_note"
    ENTITY = "指令单"
    OPERATION_TERM = "接收指令"
    LIST_FIELDS = [
        "接收船舶", "指令内容", "发出时间", "执行期限", "发出人员",
        "接收船员", "执行状态", "当前办理船员", "交接回执", "签收凭据", "备注说明",
    ]
    REQUIRED_FIELDS = ["接收船舶", "指令内容", "发出时间"]
    STATUS_ORDER = ["草稿", "待接收", "已接收", "已执行"]
    ACTION_RULES = {"接收指令": "已接收", "申请延期": "待接收", "确认执行": "已执行"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.receipts = DispatchReceiptService()

    # ------------------------------------------------------------------
    # 登记
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        entry["登记时间"] = now_text()
        # 新指令默认归属登记的接收船员，尚无交接回执
        entry["当前办理船员"] = entry.get("接收船员", "")
        entry["交接回执"] = ""
        entry["签收凭据"] = ""
        entry["执行凭据"] = ""
        return entry, []

    # ------------------------------------------------------------------
    # 通用动作：签收与执行都改为携带办理人的专用接口，避免身份缺失
    # ------------------------------------------------------------------
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in ("接收指令", "确认执行"):
            return None, (
                f"动作「{action}」需要携带办理船员，请使用指令页的"
                "「签收指令/确认执行」按钮提交办理人"
            )
        return super().run_action(entry_id, action)

    # ------------------------------------------------------------------
    # 回查
    # ------------------------------------------------------------------
    def signoff_view(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        """重新进入指令页时回查签收与办理结果，响应中断后仍能查到凭据。"""
        note = store.find(self.MODULE, entry_id)
        if note is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        receipt = self.receipts.active_receipt(entry_id)
        history = self.receipts.receipts_for(entry_id)
        return {
            "note": note,
            "receipt": receipt,
            "history": history,
            "receipt_statuses": list(RECEIPT_STATUSES),
            "current_handler": current_dispatch_handler(entry_id),
        }, ""

    # ------------------------------------------------------------------
    # 规则辅助
    # ------------------------------------------------------------------
    def _latest_handover_receipt(
        self,
        vessel: str,
        registered_at: str,
    ) -> dict[str, Any] | None:
        """找到该船在指令登记之前最近一次完成的替班交接，确定接替者。"""
        candidates = [
            row for row in store.rows("dispatch_receipt")
            if row.get("status") in ("已交接", "已执行")
            and str(row.get("指令快照", {}).get("接收船舶", "")) == vessel
            and str(row.get("交接时间", ""))
            and str(row.get("交接时间", "")) < registered_at
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda row: (str(row.get("交接时间", "")), int(row.get("id", 0))))

    def _vessel_successor_after_shift(self, note: dict[str, Any]) -> str:
        """换班后新指令的唯一合法办理人：该船最近一次交接的接替者。"""
        latest = self._latest_handover_receipt(
            str(note.get("接收船舶", "")), str(note.get("登记时间", "")),
        )
        return str(latest.get("替班船员", "")) if latest else ""

    # ------------------------------------------------------------------
    # 1) 指令签收（保存接收凭据）
    # ------------------------------------------------------------------
    def signoff(
        self,
        entry_id: int,
        crew_name: str,
        *,
        client_token: str = "",
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        crew_name = (crew_name or "").strip()
        if not crew_name:
            return None, "签收失败：必须填写实际接收的办理船员"

        note = store.find(self.MODULE, entry_id)
        if note is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        # 幂等重试：响应中断后用同一凭据/令牌再提交，直接返回已保存回执
        if client_token:
            existing = self.receipts.find_by_credential(client_token)
            if existing is not None:
                return existing, "该签收请求此前已到达，直接返回已保存的交接回执"
        for receipt in self.receipts.receipts_for(entry_id):
            if client_token and receipt.get("签收凭据") == client_token:
                return receipt, "该签收请求此前已到达，直接返回已保存的交接回执"

        active = self.receipts.active_receipt(entry_id)
        if active is not None:
            return None, (
                f"指令 {entry_id} 已由「{active.get('原签收船员')}」签收，"
                f"回执 {active.get('回执编号')} 仍有效，不能重复签收"
            )

        registered_at = str(note.get("登记时间", ""))
        if registered_at:
            successor = self._vessel_successor_after_shift(note)
            if successor and crew_name != successor:
                return None, (
                    f"该指令在换班后发出，只能由接替者「{successor}」办理，"
                    f"「{crew_name}」无权签收"
                )

        credential = client_token or new_credential("QS", entry_id)
        receipt = self.receipts.save_signoff(note, crew_name, credential, remark)

        note["status"] = "已接收"
        note["pending"] = True
        note["接收船员"] = crew_name
        note["当前办理船员"] = crew_name
        note["交接回执"] = receipt["回执编号"]
        note["签收凭据"] = credential
        note["签收时间"] = receipt["签收时间"]
        return receipt, "指令签收已保存，交接回执待替班交接"

    # ------------------------------------------------------------------
    # 2) 替班交接（消费回执，确认待续办指令归属）
    # ------------------------------------------------------------------
    def handover(
        self,
        entry_id: int,
        shift_id: int,
        successor: str,
        *,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        successor = (successor or "").strip()
        if not successor:
            return None, "交接失败：必须指定接替的替班船员"

        note = store.find(self.MODULE, entry_id)
        if note is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        shift = require_entity("crew_shift", shift_id)
        if shift is None:
            return None, f"交接失败：排班单 {shift_id} 不存在"
        if shift.get("status") != "已确认":
            return None, (
                f"交接失败：排班单 {shift_id} 状态为「{shift.get('status')}」，"
                "须先确认排班并安排替班"
            )

        receipt = self.receipts.active_receipt(entry_id)
        if receipt is None:
            return None, (
                f"交接失败：指令 {entry_id} 尚未保存指令签收，缺少交接回执，"
                "无法确认待续办指令归属"
            )
        if receipt.get("status") == "已交接":
            return None, (
                f"交接失败：回执 {receipt.get('回执编号')} 已由替班"
                f"「{receipt.get('替班船员')}」消费，不能重复交接"
            )
        if receipt.get("status") == "已执行":
            return None, f"交接失败：指令 {entry_id} 已确认执行，回执已终态"

        original = str(receipt.get("原签收船员", ""))
        if str(shift.get("船员姓名", "")) != original:
            return None, (
                f"交接失败：排班单 {shift_id} 的船员是「{shift.get('船员姓名')}」，"
                f"与指令签收人「{original}」不一致"
            )
        if str(shift.get("替班人员", "")) != successor:
            return None, (
                f"交接失败：排班单 {shift_id} 登记的替班人员是"
                f"「{shift.get('替班人员') or '（空）'}」，与办理人「{successor}」不一致；"
                "保存的签收必须与替班办理人对上"
            )

        receipt = self.receipts.apply_handover(receipt, int(shift_id), successor, remark)
        note["当前办理船员"] = successor
        note["交接回执"] = receipt["回执编号"]
        return receipt, f"替班交接已消费回执 {receipt['回执编号']}，指令 {entry_id} 归属「{successor}」"

    # ------------------------------------------------------------------
    # 3) 确认执行（同一指令至多一份有效确认执行）
    # ------------------------------------------------------------------
    def confirm_execution(
        self,
        entry_id: int,
        crew_name: str,
        *,
        result: str = "",
        client_token: str = "",
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        crew_name = (crew_name or "").strip()
        if not crew_name:
            return None, "确认执行失败：必须填写办理船员"

        note = store.find(self.MODULE, entry_id)
        if note is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if client_token:
            existing = self.receipts.find_by_credential(client_token)
            if existing is not None and existing.get("执行凭据"):
                return existing, "该执行请求此前已到达，直接返回已确认的回执"

        receipt = self.receipts.active_receipt(entry_id)
        if receipt is None:
            return None, (
                f"确认执行失败：指令 {entry_id} 没有有效交接回执，"
                "请先完成指令签收（必要时再完成替班交接）"
            )
        if receipt.get("status") == "已执行":
            return None, (
                f"确认执行失败：指令 {entry_id} 已由「{receipt.get('当前办理船员')}」"
                f"确认执行（凭据 {receipt.get('执行凭据')}），同一指令至多一份有效确认执行"
            )

        handler = str(receipt.get("当前办理船员", ""))
        if crew_name != handler:
            owner_desc = (
                f"替班办理人「{handler}」"
                if receipt.get("status") == "已交接"
                else f"签收船员「{handler}」"
            )
            return None, (
                f"确认执行失败：指令 {entry_id} 当前归属{owner_desc}，"
                f"「{crew_name}」无权确认执行"
            )

        credential = client_token or new_credential("ZX", entry_id)
        receipt = self.receipts.apply_execution(
            receipt, crew_name, credential, result or f"{crew_name}确认执行完成", remark,
        )

        note["status"] = "已执行"
        note["pending"] = False
        note["当前办理船员"] = crew_name
        note["执行凭据"] = credential
        note["执行状态"] = "已执行"
        note["执行确认时间"] = receipt["执行确认时间"]
        return receipt, f"指令 {entry_id} 已由「{crew_name}」确认执行，回执进入已执行终态"

    # ------------------------------------------------------------------
    # 给排班模块查询用：某船员尚未完成交接的签收指令
    # ------------------------------------------------------------------
    def pending_handover_notes(self, crew_name: str) -> list[dict[str, Any]]:
        return dispatch_signoff_without_handover(crew_name)
