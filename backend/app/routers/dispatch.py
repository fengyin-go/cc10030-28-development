"""调度指令交接回执接口：签收、回查、替班交接、确认执行。

通用资源路由只承载列表/登记/简单动作；指令交接涉及凭据落库、回执消费
与权限归属，集中在本路由分派给 DispatchNoteService 的领域方法。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.dispatch_note import DispatchNoteService

router = APIRouter(prefix="/api/dispatch_note", tags=["调度指令交接回执"])


class SignoffPayload(BaseModel):
    crew_name: str = Field(alias="crewName")
    credential: str = Field(default="", alias="credential")
    remark: str | None = None

    model_config = {"populate_by_name": True}


class HandoverPayload(BaseModel):
    shift_id: int = Field(alias="shiftId")
    successor: str
    remark: str | None = None

    model_config = {"populate_by_name": True}


class ExecutionPayload(BaseModel):
    crew_name: str = Field(alias="crewName")
    result: str = ""
    credential: str = Field(default="", alias="credential")
    remark: str | None = None

    model_config = {"populate_by_name": True}


def _service() -> DispatchNoteService:
    return DispatchNoteService()


@router.get("/{entry_id}/signoff", response_model=dict)
def get_signoff(entry_id: int) -> dict[str, Any]:
    """回查指令签收与交接回执：刷新或重新进入指令页时还原办理结果。"""
    view, message = _service().signoff_view(entry_id)
    if view is None:
        return {"ok": False, "message": message, "view": None}
    return {"ok": True, "message": message, "view": view}


@router.post("/{entry_id}/signoff", response_model=ActionResult)
def save_signoff(entry_id: int, payload: SignoffPayload) -> ActionResult:
    """船员接收指令：保存实际接收凭据并生成交接回执。"""
    receipt, message = _service().signoff(
        entry_id, payload.crew_name,
        client_token=payload.credential, remark=payload.remark,
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router.post("/{entry_id}/handover", response_model=ActionResult)
def save_handover(entry_id: int, payload: HandoverPayload) -> ActionResult:
    """船员排班替班交接：消费交接回执，确认待续办指令归属。"""
    receipt, message = _service().handover(
        entry_id, payload.shift_id, payload.successor, remark=payload.remark,
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router.post("/{entry_id}/confirm-execution", response_model=ActionResult)
def save_execution(entry_id: int, payload: ExecutionPayload) -> ActionResult:
    """当前归属船员确认执行：同一指令至多一份有效确认执行。"""
    receipt, message = _service().confirm_execution(
        entry_id, payload.crew_name,
        result=payload.result, client_token=payload.credential, remark=payload.remark,
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)
