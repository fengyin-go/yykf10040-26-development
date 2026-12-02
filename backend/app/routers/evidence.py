"""缺证办理接口。

接口清单：
- GET  /api/evidence/summary                     概览统计
- GET  /api/evidence/requests                    缺证说明列表
- GET  /api/evidence/receipts                    缺证补验回执列表
- GET  /api/evidence/receipts/{id}               回执详情（含原说明、核验范围、照片）
- GET  /api/evidence/visits                      到场核验记录
- GET  /api/evidence/photos                      后补照片记录
- GET  /api/evidence/todos                       整改待办
- GET  /api/evidence/exceptions                  例外记录
- POST /api/evidence/requests                    班组提交缺证说明
- POST /api/evidence/requests/{id}/review        安全负责人审核（受理/退回）
- POST /api/evidence/receipts/{id}/visits        安全员到场核验
- POST /api/evidence/receipts/{id}/photos        班组补交照片
- POST /api/evidence/receipts/{id}/photos/{pid}/verify  安全员核验照片
- POST /api/evidence/receipts/{id}/close         安全员关闭回执
- POST /api/evidence/exceptions                  登记例外（邻区 H13 一类）

业务判断全部在 app.services.evidence 里，路由只做参数分派和序列化。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas_evidence import EvidenceActionPayload, EvidenceResult
from app.services.evidence import evidence_service

router = APIRouter(prefix="/api/evidence", tags=["缺证办理"])


def _ok(entry: dict[str, Any] | None, message: str, **extra: Any) -> EvidenceResult:
    return EvidenceResult(ok=entry is not None, message=message, entry=entry, **extra)


@router.get("/summary", response_model=dict)
def summary() -> dict[str, Any]:
    return evidence_service.summary()


@router.get("/requests", response_model=list[dict])
def list_requests(
    rectify_no: str = Query(default=""),
    status: str = Query(default=""),
    keyword: str = Query(default=""),
) -> list[dict[str, Any]]:
    return evidence_service.list_requests(
        rectify_no=rectify_no.strip(), status=status.strip(), keyword=keyword.strip()
    )


@router.get("/receipts", response_model=list[dict])
def list_receipts(
    rectify_no: str = Query(default=""),
    status: str = Query(default=""),
    keyword: str = Query(default=""),
) -> list[dict[str, Any]]:
    return evidence_service.list_receipts(
        rectify_no=rectify_no.strip(), status=status.strip(), keyword=keyword.strip()
    )


@router.get("/receipts/{receipt_id}", response_model=dict)
def get_receipt(receipt_id: int) -> dict[str, Any]:
    receipt = evidence_service.get_receipt(receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"缺证补验回执 {receipt_id} 不存在")
    receipt = dict(receipt)
    receipt["到场记录"] = evidence_service.list_visits(receipt_no=receipt.get("回执编号", ""))
    receipt["照片记录"] = evidence_service.list_photos(receipt_no=receipt.get("回执编号", ""))
    receipt["待办"] = evidence_service.list_todos(rectify_no=receipt.get("整改单编号", ""))
    return receipt


@router.get("/visits", response_model=list[dict])
def list_visits(
    receipt_no: str = Query(default=""),
    rectify_no: str = Query(default=""),
) -> list[dict[str, Any]]:
    return evidence_service.list_visits(receipt_no=receipt_no.strip(), rectify_no=rectify_no.strip())


@router.get("/photos", response_model=list[dict])
def list_photos(
    receipt_no: str = Query(default=""),
    rectify_no: str = Query(default=""),
    status: str = Query(default=""),
) -> list[dict[str, Any]]:
    return evidence_service.list_photos(
        receipt_no=receipt_no.strip(), rectify_no=rectify_no.strip(), status=status.strip()
    )


@router.get("/todos", response_model=list[dict])
def list_todos(
    rectify_no: str = Query(default=""),
    status: str = Query(default=""),
) -> list[dict[str, Any]]:
    return evidence_service.list_todos(rectify_no=rectify_no.strip(), status=status.strip())


@router.get("/exceptions", response_model=list[dict])
def list_exceptions(rectify_no: str = Query(default="")) -> list[dict[str, Any]]:
    return evidence_service.list_exceptions(rectify_no=rectify_no.strip())


@router.post("/requests", response_model=EvidenceResult)
def submit_request(payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.submit_request(payload.values)
    return _ok(entry, message)


@router.post("/requests/{request_id}/review", response_model=EvidenceResult)
def review_request(request_id: int, payload: EvidenceActionPayload) -> EvidenceResult:
    action = str(payload.values.get("action") or payload.values.get("动作") or "受理").strip()
    entry, message = evidence_service.review_request(request_id, action, payload.values)
    receipt = entry if entry is not None and entry.get("回执编号") and action not in ("退回", "驳回", "reject") else None
    return _ok(entry, message, receipt=receipt)


@router.post("/receipts/{receipt_id}/visits", response_model=EvidenceResult)
def submit_visit(receipt_id: int, payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.submit_visit(receipt_id, payload.values)
    return _ok(entry, message, receipt=entry)


@router.post("/receipts/{receipt_id}/photos", response_model=EvidenceResult)
def submit_photo(receipt_id: int, payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.submit_photo(receipt_id, payload.values)
    return _ok(entry, message, receipt=entry)


@router.post("/receipts/{receipt_id}/photos/{photo_id}/verify", response_model=EvidenceResult)
def verify_photo(receipt_id: int, photo_id: int, payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.verify_photo(receipt_id, photo_id, payload.values)
    return _ok(entry, message, receipt=entry)


@router.post("/receipts/{receipt_id}/close", response_model=EvidenceResult)
def close_receipt(receipt_id: int, payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.close_receipt(receipt_id, payload.values)
    return _ok(entry, message, receipt=entry)


@router.post("/exceptions", response_model=EvidenceResult)
def grant_exception(payload: EvidenceActionPayload) -> EvidenceResult:
    entry, message = evidence_service.grant_exception(payload.values)
    return _ok(entry, message)
