"""指令交接回执领域服务。

换班前受理的指令必须留下实际接收凭据：船员签收指令时生成一份交接回执，
替班交接消费回执确认待续办指令的归属，确认执行后回执保留完整办理结果，
刷新或重新进入指令页时按指令编号回查。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any
from uuid import uuid4

from app.store import store

RECEIPT_TABLE = "dispatch_receipt"
DISPATCH_TABLE = "dispatch_note"
SHIFT_TABLE = "crew_shift"

# 回执状态：待交接（已签收未换班）→ 已交接（替班已消费）→ 已执行（终态）
RECEIPT_STATUSES = ["待交接", "已交接", "已执行"]


def now_text() -> str:
    # 微秒精度保证同一秒内的签收/交接/登记也能排出先后
    return datetime.now().isoformat(timespec="microseconds")


def new_credential(prefix: str, note_id: int) -> str:
    return f"{prefix}-{note_id}-{uuid4().hex[:12]}"


class DispatchReceiptService:
    """管理指令交接回执的落库、消费、执行与回查。"""

    def receipts_for(self, note_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(RECEIPT_TABLE)
            if int(row.get("指令编号", 0)) == note_id
        ]

    def active_receipt(self, note_id: int) -> dict[str, Any] | None:
        """同一指令至多一份有效回执：取最后一条未作废的回执。"""
        valid = [
            row for row in self.receipts_for(note_id)
            if row.get("status") != "已作废"
        ]
        return valid[-1] if valid else None

    def find_by_credential(self, credential: str) -> dict[str, Any] | None:
        """按签收/执行凭据检索，支撑响应中断后的幂等重试。"""
        if not credential:
            return None
        for row in store.rows(RECEIPT_TABLE):
            if row.get("签收凭据") == credential or row.get("执行凭据") == credential:
                return row
        return None

    def save_signoff(
        self,
        note: dict[str, Any],
        crew_name: str,
        credential: str,
        remark: str | None,
    ) -> dict[str, Any]:
        """保存指令签收并生成交接回执，快照冻结签收当时的指令内容。"""
        rows = store.rows(RECEIPT_TABLE)
        seq = len(self.receipts_for(int(note["id"]))) + 1
        receipt = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "回执编号": f"HS-{int(note['id']):04d}-{seq}",
            "指令编号": int(note["id"]),
            "status": "待交接",
            "原签收船员": crew_name,
            "当前办理船员": crew_name,
            "替班船员": "",
            "关联排班": "",
            "签收凭据": credential,
            "执行凭据": "",
            "签收时间": now_text(),
            "交接时间": "",
            "执行确认时间": "",
            "办理结果": "",
            "指令快照": deepcopy(note),
            "备注说明": remark or "",
        }
        rows.append(receipt)
        return receipt

    def apply_handover(
        self,
        receipt: dict[str, Any],
        shift_id: int,
        successor: str,
        remark: str | None,
    ) -> dict[str, Any]:
        """替班交接消费回执：归属由原签收船员转给替班办理人。"""
        receipt["status"] = "已交接"
        receipt["替班船员"] = successor
        receipt["当前办理船员"] = successor
        receipt["关联排班"] = shift_id
        receipt["交接时间"] = now_text()
        if remark:
            previous = str(receipt.get("备注说明", ""))
            receipt["备注说明"] = f"{previous} 交接备注：{remark}".strip()
        return receipt

    def apply_execution(
        self,
        receipt: dict[str, Any],
        crew_name: str,
        credential: str,
        result: str,
        remark: str | None,
    ) -> dict[str, Any]:
        """确认执行后回执进入终态，并留存办理结果供事后回查。"""
        receipt["status"] = "已执行"
        receipt["执行凭据"] = credential
        receipt["执行确认时间"] = now_text()
        receipt["办理结果"] = result
        receipt["当前办理船员"] = crew_name
        if remark:
            previous = str(receipt.get("备注说明", ""))
            receipt["备注说明"] = f"{previous} 执行备注：{remark}".strip()
        return receipt
