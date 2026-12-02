"""缺证办理领域服务。

整改单现场无法拍摄时，班组先提交缺证说明，安全负责人审核后出具
“缺证补验回执”。回执绑定单一整改单，记录原说明、原审核人、要求到场的范围、
每次到场实际核过的范围、后补照片及关闭记录。所有流转校验都放在这里。

核心约束：
- 空说明属于资料异常，只留异常记录，不产出有效回执；
- 同一整改单同一轮只保留一笔有效说明和一份回执，重复提交不新增；
- 回执与整改单强绑定，H13 的回执、例外都不能替 H12 使用；
- 后补照片必须同时有拍摄部位和实际时点；照片只作佐证，
  已要求到场的范围必须由有权限的安全员实际到场核验后才能关闭；
- 原到场不合格、后补照片证明现状变化的记录全部保留，不做覆盖。
"""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.store import store

REQUEST_MODULE = "evidence_request"
RECEIPT_MODULE = "evidence_receipt"
VISIT_MODULE = "rectify_visit"
PHOTO_MODULE = "rectify_photo"
TODO_MODULE = "rectify_todo"
EXCEPTION_MODULE = "evidence_exception"
RECTIFY_MODULE = "rectify"
SAFETY_MODULE = "safety"

REQUEST_STATUS_ORDER = ["待审核", "已受理", "已退回", "已关闭"]
RECEIPT_STATUS_ORDER = ["待到场", "待补证", "待到场复核", "待关闭", "已关闭"]
PHOTO_STATUS_ORDER = ["待核验", "佐证有效", "仅现状记录", "核验不通过"]
TODO_STATUS_ORDER = ["待补证", "待到场", "待到场复核", "待关闭", "已完成"]

ACCEPT_WORDS = ("合格", "通过", "已清空", "已整改", "是")
REJECT_WORDS = ("不合格", "不通过", "未清空", "未完成", "未整改", "否")

PHOTO_VALID = "佐证有效"
PHOTO_CURRENT = "仅现状记录"
PHOTO_FAILED = "核验不通过"


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _value(data: dict[str, Any], *keys: str) -> Any:
    """按别名取第一个非空值，兼容中英文参数名。"""
    for key in keys:
        item = data.get(key)
        if item not in (None, ""):
            return item
    return ""


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((_int(row.get("id")) for row in rows), default=0) + 1


def _code(rows: list[dict[str, Any]], field: str, prefix: str) -> str:
    pattern = re.compile(rf"{prefix}-(\d+)$")
    used = set()
    for row in rows:
        match = pattern.match(_text(row.get(field)))
        if match:
            used.add(int(match.group(1)))
    return f"{prefix}-{max(used, default=0) + 1:04d}"


def _save(module: str, mutate):
    """在一个模块事务里执行变更并返回 mutate 的结果。"""
    with store.edit(module):
        rows = store.rows(module)
        return mutate(rows)


def _replace(rows: list[dict[str, Any]], entry: dict[str, Any]) -> dict[str, Any]:
    for index, row in enumerate(rows):
        if _int(row.get("id")) == _int(entry.get("id")):
            rows[index] = dict(entry)
            return rows[index]
    rows.append(dict(entry))
    return rows[-1]


def _parse_time(value: Any) -> datetime | None:
    text = _text(value).replace("T", " ").replace("/", "-").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _time_text(value: Any) -> str:
    parsed = _parse_time(value)
    return parsed.strftime("%Y-%m-%d %H:%M:%S") if parsed else _text(value)


def _is_safety(actor: Any, role: Any = "") -> bool:
    return "安全" in f"{_text(actor)} {_text(role)}"


def _dedupe(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def _format_scope(items: list[str] | str) -> str:
    if isinstance(items, str):
        return items or "无"
    return "、".join(_dedupe(items)) or "无"


def _scope_list(value: Any) -> list[str]:
    """把“两侧 / 左右 / 左侧、右侧”等形式展开成明确的单侧范围。"""
    if isinstance(value, (list, tuple)):
        items = [_text(item) for item in value]
    else:
        raw = _text(value)
        raw = re.sub(r"[,，、;；/|]+", ",", raw)
        items = [_text(item) for item in raw.split(",")]
    result: list[str] = []
    for item in items:
        if not item or item in ("无", "无范围", "—", "-"):
            continue
        if item in ("两侧", "左右", "左右侧", "两边") or "两侧" in item and item.endswith("两侧"):
            prefix = item[: item.find("两侧")].strip()
            result.extend([f"{prefix}左侧" if prefix else "左侧", f"{prefix}右侧" if prefix else "右侧"])
        elif item.endswith("左右") or item.endswith("左右侧"):
            prefix = item[: item.rfind("左右")].strip()
            result.extend([f"{prefix}左侧" if prefix else "左侧", f"{prefix}右侧" if prefix else "右侧"])
        elif item in ("左", "左边"):
            result.append("左侧")
        elif item in ("右", "右边"):
            result.append("右侧")
        else:
            result.append(item)
    return _dedupe(result)


def _match_scope(part: Any, scopes: list[str]) -> str | None:
    """把一个部位名归到回执要求范围内；对不上或歧义时返回 None。"""
    part = _text(part)
    if not part or not scopes:
        return None
    exact = [scope for scope in scopes if part == scope]
    if exact:
        return exact[0]
    contained = [scope for scope in scopes if part in scope or scope in part]
    if len(contained) == 1:
        return contained[0]
    side = None
    if "左" in part:
        side = "左"
    elif "右" in part:
        side = "右"
    keyed = [scope for scope in scopes if side and side in scope]
    if len(keyed) == 1:
        return keyed[0]
    return None


def _single_part(value: Any) -> tuple[str | None, str | None]:
    """照片部位只能是单个明确部位。"""
    raw = _text(value)
    if not raw:
        return None, "后补照片缺少拍摄部位，无法核对，不能登记。"
    parts = _scope_list(raw)
    if len(parts) != 1:
        return None, f"拍摄部位「{raw}」不是一个明确部位，请分别提交左、右两侧照片。"
    return parts[0], None


def _segments(value: Any) -> dict[str, str]:
    """把分段结论解析成 {范围: 结论}。"""
    result: dict[str, str] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            result[_text(key)] = _text(item)
        return result
    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, dict):
                name = _text(_value(item, "范围", "部位", "scope"))
                verdict = _text(_value(item, "结论", "结果", "verdict"))
                if name:
                    result[name] = verdict
        return result
    for chunk in re.split(r"[,，;；|]+", _text(value)):
        if not chunk:
            continue
        pair = re.split(r"[:：=]", chunk, maxsplit=1)
        if len(pair) == 2:
            result[_text(pair[0])] = _text(pair[1])
    return result


def _verdict(value: Any) -> str | None:
    text = _text(value)
    if not text:
        return None
    if any(word in text for word in REJECT_WORDS):
        return "不合格"
    if any(word in text for word in ACCEPT_WORDS):
        return "合格"
    return None


def _rectify_no(row: dict[str, Any]) -> str:
    return _text(row.get("登记编号")) or f"RECT-{row.get('id')}"


# ---------------------------------------------------------------------------
# 领域服务
# ---------------------------------------------------------------------------


class EvidenceService:
    """缺证办理：说明 -> 审核回执 -> 到场核验 -> 补证 -> 关闭。"""

    MODULE = "evidence"

    # ----- 查询 --------------------------------------------------------

    def list_requests(self, *, rectify_no: str = "", status: str = "", keyword: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(REQUEST_MODULE))
        if rectify_no:
            rows = [row for row in rows if rectify_no in _text(row.get("整改单编号"))]
        if status:
            rows = [row for row in rows if status == row.get("status")]
        if keyword:
            rows = [
                row for row in rows
                if keyword.casefold() in _text(row.get("整改事项")).casefold()
                or keyword.casefold() in _text(row.get("说明内容")).casefold()
            ]
        return rows[-200:]

    def list_receipts(self, *, rectify_no: str = "", status: str = "", keyword: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(RECEIPT_MODULE))
        if rectify_no:
            rows = [row for row in rows if rectify_no in _text(row.get("整改单编号"))]
        if status:
            rows = [row for row in rows if status == row.get("status")]
        if keyword:
            rows = [
                row for row in rows
                if keyword.casefold() in _text(row.get("整改事项")).casefold()
                or keyword.casefold() in _text(row.get("回执编号")).casefold()
            ]
        return rows[-200:]

    def list_visits(self, *, receipt_no: str = "", rectify_no: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(VISIT_MODULE))
        if receipt_no:
            rows = [row for row in rows if receipt_no == _text(row.get("到场回执编号"))]
        if rectify_no:
            rows = [row for row in rows if rectify_no == _text(row.get("整改单编号"))]
        return rows[-200:]

    def list_photos(self, *, receipt_no: str = "", rectify_no: str = "", status: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(PHOTO_MODULE))
        if receipt_no:
            rows = [row for row in rows if receipt_no == _text(row.get("回执编号"))]
        if rectify_no:
            rows = [row for row in rows if rectify_no == _text(row.get("整改单编号"))]
        if status:
            rows = [row for row in rows if status == row.get("status")]
        return rows[-200:]

    def list_todos(self, *, rectify_no: str = "", status: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(TODO_MODULE))
        if rectify_no:
            rows = [row for row in rows if rectify_no in _text(row.get("整改单编号"))]
        if status:
            rows = [row for row in rows if status == row.get("status")]
        return rows[-200:]

    def list_exceptions(self, *, rectify_no: str = "") -> list[dict[str, Any]]:
        rows = list(store.rows(EXCEPTION_MODULE))
        if rectify_no:
            rows = [row for row in rows if rectify_no in _text(row.get("整改单编号"))]
        return rows[-200:]

    def get_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        return store.find(RECEIPT_MODULE, receipt_id)

    def get_request(self, request_id: int) -> dict[str, Any] | None:
        return store.find(REQUEST_MODULE, request_id)

    def receipt_by_no(self, receipt_no: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(RECEIPT_MODULE) if _text(row.get("回执编号")) == _text(receipt_no)),
            None,
        )

    def summary(self) -> dict[str, Any]:
        receipts = list(store.rows(RECEIPT_MODULE))
        requests = list(store.rows(REQUEST_MODULE))
        return {
            "说明": len(requests),
            "回执": len(receipts),
            "待到场回执": sum(1 for row in receipts if row.get("status") in ("待到场", "待到场复核")),
            "待补证回执": sum(1 for row in receipts if row.get("status") == "待补证"),
            "已关闭回执": sum(1 for row in receipts if row.get("status") == "已关闭"),
            "异常说明": sum(1 for row in requests if row.get("abnormal")),
        }

    # ----- 内部工具 ----------------------------------------------------

    def _find_rectify(self, value: Any) -> dict[str, Any] | None:
        value = _text(value)
        if not value:
            return None
        rows = store.rows(RECTIFY_MODULE)
        by_code = [row for row in rows if _text(row.get("登记编号")) == value]
        if len(by_code) >= 1:
            return by_code[0]
        if value.isdigit():
            by_id = [row for row in rows if _int(row.get("id")) == _int(value)]
            if len(by_id) == 1:
                return by_id[0]
        by_item = [row for row in rows if value in _text(row.get("整改事项"))]
        if len(by_item) == 1:
            return by_item[0]
        return None

    def _receipt_ref(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        raw = _value(payload, "回执编号", "缺证补验回执", "receipt_no", "receipt_id", "关联回执编号")
        if not raw:
            return None
        raw = _text(raw)
        by_no = self.receipt_by_no(raw)
        if by_no is not None:
            return by_no
        if raw.isdigit():
            return self.get_receipt(_int(raw))
        return None

    def _exception_for(self, rectify_no: str) -> dict[str, Any] | None:
        return next(
            (
                row for row in store.rows(EXCEPTION_MODULE)
                if _text(row.get("整改单编号")) == rectify_no and row.get("status") == "已批准"
            ),
            None,
        )

    def _scope_mention(self, text: str) -> list[str]:
        if "两侧" in text or "左右" in text or "两边" in text:
            return ["左侧", "右侧"]
        found: list[str] = []
        if "左" in text:
            found.append("左侧")
        if "右" in text:
            found.append("右侧")
        return found

    def _latest_verdicts(self, receipt: dict[str, Any]) -> dict[str, str]:
        """按到场顺序取每个范围的最新结论，历史仍留在到场记录里。"""
        verdicts: dict[str, str] = {}
        for visit in self._visits_for(receipt):
            for scope, verdict in (_segments(visit.get("分段结论")) or {}).items():
                if verdict in ("合格", "不合格"):
                    verdicts[scope] = verdict
        return verdicts

    def _visits_for(self, receipt: dict[str, Any]) -> list[dict[str, Any]]:
        receipt_no = _text(receipt.get("回执编号"))
        return [
            row for row in store.rows(VISIT_MODULE)
            if _text(row.get("到场回执编号")) == receipt_no
        ]

    def _photos_for(self, receipt: dict[str, Any]) -> list[dict[str, Any]]:
        receipt_no = _text(receipt.get("回执编号"))
        return [
            row for row in store.rows(PHOTO_MODULE)
            if _text(row.get("回执编号")) == receipt_no
        ]

    def _scope_history(self, receipt: dict[str, Any]) -> dict[str, list[str]]:
        history: dict[str, list[str]] = {}
        for visit in self._visits_for(receipt):
            for scope, verdict in (_segments(visit.get("分段结论")) or {}).items():
                history.setdefault(scope, []).append(
                    f"{visit.get('到场时间')} {visit.get('到场人')} {verdict}"
                )
        return history

    def _refresh_receipt(self, receipt: dict[str, Any]) -> dict[str, Any]:
        """按到场与照片记录重算范围、下一趟要求、状态，保留全部历史。"""
        required = list(receipt.get("_required_scope") or _scope_list(receipt.get("要求到场范围")))
        verdicts = self._latest_verdicts(receipt)
        history = self._scope_history(receipt)
        verified = [scope for scope in required if verdicts.get(scope) == "合格"]
        failed = [scope for scope in required if verdicts.get(scope) == "不合格"]
        remaining = [scope for scope in required if scope not in verified]
        photos = self._photos_for(receipt)
        covered = _dedupe([
            _text(row.get("拍摄部位"))
            for row in photos
            if row.get("status") in (PHOTO_VALID, PHOTO_CURRENT)
        ])
        missing_photo = [scope for scope in required if scope not in covered]
        exception = _text(receipt.get("例外依据"))

        def nature(scope: str) -> str:
            return "复验" if (scope in history or scope in failed) else "首次核验"

        receipt["已核实范围"] = _format_scope(verified)
        receipt["仍需到场范围"] = _format_scope(remaining)
        receipt["不合格范围"] = _format_scope(failed)
        receipt["待补证范围"] = _format_scope(missing_photo)
        receipt["不合格记录"] = (
            "；".join(
                f"{_text(row.get('到场时间'))} {_text(row.get('到场人'))} 核验 {scope} 不合格"
                for row in self._visits_for(receipt)
                for scope, verdict in (_segments(row.get("分段结论")) or {}).items()
                if verdict == "不合格"
            ) or "无"
        )
        receipt["补证材料"] = (
            "；".join(
                f"{_text(row.get('照片编号'))} {row.get('拍摄部位')} {row.get('拍摄时间')}（{row.get('status')}）"
                for row in photos
            ) or "无"
        )
        if not required:
            receipt["下一趟到场要求"] = "无需到场（按批准例外）" if exception else "无需到场"
        elif remaining:
            receipt["下一趟到场要求"] = "、".join(f"{scope}（{nature(scope)}）" for scope in remaining)
        elif missing_photo:
            receipt["下一趟到场要求"] = "无需到场，等待班组补证"
        else:
            receipt["下一趟到场要求"] = "无需到场，可提交关闭"

        receipt["_required_scope"] = required
        receipt["_verified_scope"] = verified
        receipt["_failed_scope"] = failed

        current = _text(receipt.get("status"))
        if current == "已关闭":
            status = "已关闭"
        elif exception:
            # 例外复核只免除照片要求；负责人明确写了到场范围的，仍要逐段核验。
            status = "待到场复核" if failed else ("待到场" if remaining else "待关闭")
        elif failed:
            status = "待到场复核"
        elif remaining:
            status = "待到场"
        elif missing_photo:
            status = "待补证"
        else:
            status = "待关闭"
        receipt["status"] = status
        receipt["pending"] = status != "已关闭"
        receipt["abnormal"] = bool(failed)
        self._sync_rectify(receipt)
        return receipt

    def _sync_rectify(self, receipt: dict[str, Any]) -> None:
        """把复核结果写回整改记录，供整改台账直接查看；历史不合格保留在本回执。"""
        rectify_no = _text(receipt.get("整改单编号"))
        status = _text(receipt.get("status"))
        verified = _text(receipt.get("已核实范围")) or "无"
        remaining = _text(receipt.get("仍需到场范围")) or "无"
        failed = _text(receipt.get("不合格范围"))
        if status == "已关闭":
            summary = (
                f"{receipt.get('关闭时间', '')} 由 {receipt.get('关闭人', '')} 关闭："
                f"{verified} 均已有效核验（回执 {receipt.get('回执编号')}）"
            )
        elif failed and failed != "无":
            summary = (
                f"{failed} 到场核验不合格，待复验；"
                f"已核实 {verified}，仍需到场 {remaining}（回执 {receipt.get('回执编号')}）"
            )
        else:
            summary = (
                f"缺证办理中：已核实 {verified}，仍需到场 {remaining}"
                f"（回执 {receipt.get('回执编号')}，第 {receipt.get('原说明编号')} 号说明）"
            )

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next(
                (row for row in rows if _text(row.get("登记编号")) == rectify_no),
                None,
            )
            if target is None:
                return None
            target["复核结果"] = summary
            if status != "已关闭":
                target["abnormal"] = bool(failed and failed != "无")
            return target

        _save(RECTIFY_MODULE, mutate)

    def _sync_todo(self, receipt: dict[str, Any], *, note: str = "") -> dict[str, Any]:
        todo_status = {
            "待到场": "待到场",
            "待补证": "待补证",
            "待到场复核": "待到场复核",
            "待关闭": "待关闭",
            "已关闭": "已完成",
        }.get(_text(receipt.get("status")), "待到场")

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            existing = next(
                (
                    row for row in rows
                    if _text(row.get("回执编号")) == _text(receipt.get("回执编号"))
                ),
                None,
            )
            if existing is None:
                existing = {"id": _next_id(rows)}
                rows.append(existing)
                existing["待办编号"] = _code(rows, "待办编号", "TODO")
            existing.update(
                {
                    "status": todo_status,
                    "pending": todo_status != "已完成",
                    "abnormal": bool(receipt.get("_failed_scope")),
                    "回执编号": receipt.get("回执编号"),
                    "整改单编号": receipt.get("整改单编号"),
                    "责任班组": receipt.get("责任班组"),
                    "事项": receipt.get("整改事项"),
                    "待补证范围": receipt.get("待补证范围", "无"),
                    "待到场范围": receipt.get("仍需到场范围", "无"),
                    "下一趟到场要求": receipt.get("下一趟到场要求", ""),
                    "完成情况": note,
                    "附注": receipt.get("附注", ""),
                }
            )
            return existing

        return _save(TODO_MODULE, mutate)

    # ----- 1. 班组提交缺证说明 ----------------------------------------

    def submit_request(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        rectify_ref = _value(payload, "整改单编号", "整改单", "登记编号", "rectify_no", "rectify_id")
        content = _text(_value(payload, "说明内容", "缺证说明", "原因", "content", "reason"))
        actor = _text(_value(payload, "说明人", "提交人", "班组", "actor", "submitted_by"))
        evidence = _text(_value(payload, "附件情况", "已提交材料", "evidence"))
        submitted_at = _value(payload, "提交时间", "时间", "submitted_at")
        cited_receipt = _text(_value(payload, "关联回执编号", "例外回执编号", "receipt_no", "related_receipt"))
        exception_note = _text(_value(payload, "例外依据", "exception_basis"))

        rectify = self._find_rectify(rectify_ref)
        if rectify is None:
            return None, f"未找到整改单「{_text(rectify_ref) or '（空）'}」，请先在整改记录中登记后再提交缺证说明。"
        rectify_no = _rectify_no(rectify)
        rectify_item = _text(rectify.get("整改事项"))

        # 跨单引用：别人整改单的回执或例外不能拿来用。
        cited = self._receipt_ref({"回执编号": cited_receipt}) if cited_receipt else None
        if cited is not None and _text(cited.get("整改单编号")) != rectify_no:
            return None, (
                f"回执「{cited.get('回执编号')}」属于整改单 {cited.get('整改单编号')}，"
                f"不能替 {rectify_no} 办理；请为 {rectify_no} 单独提交缺证说明。"
            )
        cited_exception = next(
            (
                row for row in store.rows(EXCEPTION_MODULE)
                if cited_receipt
                and (cited_receipt == _text(row.get("例外编号")) or cited_receipt == _text(row.get("回执编号")))
            ),
            None,
        )
        if cited_exception is not None and _text(cited_exception.get("整改单编号")) != rectify_no:
            return None, (
                f"例外「{cited_receipt}」批准的是整改单 {cited_exception.get('整改单编号')}，"
                f"不能跨用到 {rectify_no}。"
            )

        # 同一整改单同一轮只留一笔：已有未退回说明时不再新增。
        existing = next(
            (
                row for row in store.rows(REQUEST_MODULE)
                if _text(row.get("整改单编号")) == rectify_no
                and row.get("status") in ("待审核", "已受理")
            ),
            None,
        )
        if existing is not None:
            return existing, (
                f"{rectify_no} 本轮已有一笔缺证说明（{existing.get('说明编号')}，"
                f"状态 {existing.get('status')}），重复提交不新增，请在原说明上继续办理。"
            )

        # 轮次按“同一整改单已有的有效说明”递增；空说明属资料异常，不占轮次。
        round_no = 1 + sum(
            1
            for row in store.rows(REQUEST_MODULE)
            if _text(row.get("整改单编号")) == rectify_no
            and not row.get("abnormal")
            and _text(row.get("说明内容"))
        )

        if not content:
            def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
                entry = {"id": _next_id(rows)}
                rows.append(entry)
                entry.update(
                    {
                        "status": "已退回",
                        "pending": False,
                        "abnormal": True,
                        "说明编号": _code(rows, "说明编号", "QZSM"),
                        "整改单编号": rectify_no,
                        "整改事项": rectify_item,
                        "责任班组": rectify.get("责任班组", ""),
                        "说明内容": "",
                        "说明人": actor,
                        "附件情况": evidence,
                        "提交时间": _time_text(submitted_at) or _now(),
                        "轮次": str(round_no),
                        "关联安全检查": rectify.get("登记编号", ""),
                        "受理回执编号": "",
                        "审核人": "",
                        "审核时间": "",
                        "审核意见": "说明内容为空，属资料异常，不产出回执",
                        "例外依据": exception_note,
                        "附注": "",
                    }
                )
                return entry

            entry = _save(REQUEST_MODULE, mutate)
            return entry, (
                f"{rectify_no} 的缺证说明为空，已登记为资料异常（{entry.get('说明编号')}）。"
                "空说明不能出具有效缺证补验回执，请补充无法拍摄的原因和已掌握的材料后重新提交。"
            )

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            entry = {"id": _next_id(rows)}
            rows.append(entry)
            entry.update(
                {
                    "status": "待审核",
                    "pending": True,
                    "abnormal": False,
                    "说明编号": _code(rows, "说明编号", "QZSM"),
                    "整改单编号": rectify_no,
                    "整改事项": rectify_item,
                    "责任班组": rectify.get("责任班组", ""),
                    "说明内容": content,
                    "说明人": actor,
                    "附件情况": evidence,
                    "提交时间": _time_text(submitted_at) or _now(),
                    "轮次": str(round_no),
                    "关联安全检查": rectify.get("登记编号", ""),
                    "受理回执编号": "",
                    "审核人": "",
                    "审核时间": "",
                    "审核意见": "",
                    "例外依据": exception_note,
                    "附注": "",
                }
            )
            return entry

        entry = _save(REQUEST_MODULE, mutate)
        return entry, (
            f"{rectify_no} 的缺证说明已提交（{entry.get('说明编号')}，第 {round_no} 轮），"
            "等待安全负责人审核并书面说明需要到场的范围。"
        )

    # ----- 2. 安全负责人审核 / 出具回执 ------------------------------

    def review_request(
        self, request_id: int, action: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        request = store.find(REQUEST_MODULE, request_id)
        if request is None:
            return None, f"缺证说明 {request_id} 不存在。"
        if action in ("退回", "驳回", "reject"):
            return self._reject_request(request, payload)
        if action not in ("受理", "出具", "出具回执", "accept"):
            return None, f"动作「{action}」不属于缺证审核范围（只能受理或退回）。"
        return self._accept_request(request, payload)

    def _reject_request(self, request: dict[str, Any], payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        reviewer = _text(_value(payload, "审核人", "安全负责人", "审核", "reviewer"))
        if reviewer and not _is_safety(reviewer):
            return None, "缺证说明只能由安全负责人（岗位含“安全”）审核。"
        reason = _text(_value(payload, "审核意见", "原因", "remark")) or "说明不满足要求，退回补充"

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next((row for row in rows if _int(row.get("id")) == request_id), None)
            if target is None:
                return None
            target.update(
                {
                    "status": "已退回",
                    "pending": False,
                    "abnormal": True,
                    "审核人": reviewer,
                    "审核时间": _now(),
                    "审核意见": reason,
                }
            )
            return target

        entry = _save(REQUEST_MODULE, mutate)
        if entry is None:
            return None, f"缺证说明 {request_id} 不存在。"
        return entry, f"说明「{entry.get('说明编号')}」已退回，本轮不产出回执；请补充后重新提交。"

    def _accept_request(self, request: dict[str, Any], payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        status = _text(request.get("status"))
        if status == "已受理":
            receipt = self.receipt_by_no(_text(request.get("受理回执编号")))
            if receipt is not None:
                return receipt, (
                    f"该说明已受理，回执为 {receipt.get('回执编号')}，不重复出具；"
                    "同一轮只保留一笔有效回执。"
                )
        if status == "已退回" and request.get("abnormal") and not _text(request.get("说明内容")):
            return None, (
                f"说明「{request.get('说明编号')}」为空，属资料异常，不能受理，也不能产出回执。"
            )
        if status == "已退回":
            return None, (
                f"说明「{request.get('说明编号')}」已退回，本轮不再出回执；"
                "请补充原因后重新提交一份合法说明。"
            )

        reviewer = _text(_value(payload, "审核人", "安全负责人", "审核", "reviewer"))
        if not reviewer or not _is_safety(reviewer):
            return None, "缺证说明必须由安全负责人（岗位含“安全”）审核并出具回执。"
        note = _text(_value(payload, "审核意见", "说明", "到场理由", "结论", "reason")) or _text(
            request.get("说明内容")
        )
        scope_text = _text(_value(payload, "要求到场范围", "到场范围", "核验范围", "required_scope", "scope"))
        mentioned = self._scope_mention(scope_text) if scope_text else []
        if not mentioned:
            mentioned = self._scope_mention(note) if note else []
        exception = self._exception_for(_text(request.get("整改单编号")))
        # 已批准例外且未指定到场范围时，本轮不强制到场；负责人明确写了范围才按范围核验。
        required = _dedupe(mentioned) or ([] if exception else ["左侧", "右侧"])
        exception_basis = _text(request.get("例外依据")) or (exception.get("例外依据") if exception else "")
        if exception is not None and exception.get("例外依据"):
            exception_basis = exception["例外依据"]

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next((row for row in rows if _int(row.get("id")) == _int(request.get("id"))), None)
            if target is None:
                return None
            target.update(
                {
                    "status": "已受理",
                    "pending": False,
                    "abnormal": False,
                    "审核人": reviewer,
                    "审核时间": _now(),
                    "审核意见": exception_basis or note,
                }
            )
            return target

        updated = _save(REQUEST_MODULE, mutate)
        if updated is None:
            return None, f"缺证说明 {request.get('id')} 不存在。"

        receipt_no = _code(store.rows(RECEIPT_MODULE), "回执编号", "QZHY")

        def make_receipt(rows: list[dict[str, Any]]) -> dict[str, Any]:
            entry = {"id": _next_id(rows)}
            rows.append(entry)
            entry.update(
                {
                    "status": "待关闭" if exception else "待到场",
                    "pending": not bool(exception),
                    "abnormal": False,
                    "回执编号": receipt_no,
                    "整改单编号": request.get("整改单编号"),
                    "整改事项": request.get("整改事项"),
                    "责任班组": request.get("责任班组"),
                    "原说明编号": request.get("说明编号"),
                    "原说明内容": request.get("说明内容"),
                    "原说明人": request.get("说明人"),
                    "原说明时间": request.get("提交时间"),
                    "原审核人": reviewer,
                    "原审核时间": _now(),
                    "要求到场范围": _format_scope(required),
                    "已核实范围": "无",
                    "仍需到场范围": _format_scope(required),
                    "待补证范围": _format_scope(required),
                    "不合格范围": "无",
                    "不合格记录": "无",
                    "下一趟到场要求": _format_scope(required),
                    "到场补验记录": "无",
                    "复验记录": "无",
                    "补证材料": "无",
                    "原到场结论": "现场无法拍摄，待安全员实际到场核验",
                    "例外依据": exception_basis,
                    "例外批准人": (exception.get("批准人") if exception else ""),
                    "关联安全检查": request.get("关联安全检查", ""),
                    "关闭人": "",
                    "关闭时间": "",
                    "_required_scope": required,
                    "附注": "",
                }
            )
            return entry

        receipt = _save(RECEIPT_MODULE, make_receipt)

        def link(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next((row for row in rows if _int(row.get("id")) == _int(request.get("id"))), None)
            if target is not None:
                target["受理回执编号"] = receipt_no
            return target

        _save(REQUEST_MODULE, link)
        receipt = self._refresh_receipt(receipt)
        _save(RECEIPT_MODULE, lambda rows: _replace(rows, receipt))
        self._sync_todo(receipt, note="回执已出具，按下一趟到场要求办理")
        message = f"说明「{request.get('说明编号')}」已受理，出具缺证补验回执 {receipt_no}。"
        if exception:
            message += f"{request.get('整改单编号')} 已有批准例外（{exception_basis}），本轮按例外复核。"
        else:
            message += f"安全负责人明确要到场，要求到场范围：{_format_scope(required)}。"
        return receipt, message

    # ----- 3. 安全员到场核验 ------------------------------------------

    def submit_visit(
        self, receipt_id: int, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        if receipt is None:
            return None, f"缺证补验回执 {receipt_id} 不存在。"
        guard = self._guard_receipt(receipt, payload)
        if guard:
            return None, guard
        if _text(receipt.get("status")) == "已关闭":
            return None, f"回执「{receipt.get('回执编号')}」已关闭，不能再补充到场记录。"

        actor = _text(_value(payload, "到场人", "安全员", "核验人", "actor", "inspector"))
        if not actor or not _is_safety(actor):
            return None, "到场核验必须由有权限的安全员（岗位含“安全”）执行，当前操作人无权限。"
        visited_at = _time_text(_value(payload, "到场时间", "核验时间", "time", "visited_at")) or _now()
        required = list(receipt.get("_required_scope") or _scope_list(receipt.get("要求到场范围")))
        scope_text = _value(payload, "核验范围", "到场范围", "已核范围", "scope", "scopes")
        # 只登记本次实际核过的范围：仅填了某一段结论时，按结论里出现的范围到场。
        segments = _segments(_value(payload, "分段结论", "各范围结论", "segments", "range_results"))
        scope = _scope_list(scope_text) if scope_text else (
            _dedupe([_match_scope(k, required) or k for k in segments]) if segments else required
        )
        matched: list[str] = []
        for part in scope:
            hit = _match_scope(part, required)
            if hit is None:
                return None, (
                    f"核验范围「{part}」不在回执「{receipt.get('回执编号')}」的要求范围内"
                    f"（{_format_scope(required)}）；请按原回执领取范围后再到场。"
                )
            if hit not in matched:
                matched.append(hit)
        if not matched:
            return None, "到场核验至少需要登记一个实际核过的范围。"

        overall = _verdict(_value(payload, "核验结论", "结论", "result", "verdict"))
        verdicts: dict[str, str] = {}
        for item in matched:
            verdict = None
            for key, value in segments.items():
                if _match_scope(key, [item]) == item:
                    verdict = _verdict(value)
                    break
            verdict = verdict or overall
            if verdict is None:
                return None, f"范围「{item}」缺少核验结论（合格 / 不合格），无法登记到场结果。"
            verdicts[item] = verdict

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            entry = {"id": _next_id(rows)}
            rows.append(entry)
            all_failed = any(v == "不合格" for v in verdicts.values())
            entry.update(
                {
                    "status": "已到场",
                    "pending": False,
                    "abnormal": all_failed,
                    "到场编号": _code(rows, "到场编号", "VISIT"),
                    "到场回执编号": receipt.get("回执编号"),
                    "整改单编号": receipt.get("整改单编号"),
                    "到场人": actor,
                    "到场时间": visited_at,
                    "核验范围": _format_scope(matched),
                    "分段结论": "；".join(f"{key}：{value}" for key, value in verdicts.items()),
                    "核验结论": "不合格" if all_failed else "合格",
                    "备注": _text(_value(payload, "备注", "remark")),
                    "附注": "",
                }
            )
            return entry

        visit = _save(VISIT_MODULE, mutate)

        def update(rows: list[dict[str, Any]]) -> dict[str, Any]:
            target = next(row for row in rows if _int(row.get("id")) == receipt_id)
            summary = (
                f"{visited_at} {actor} 到场核验 {_format_scope(matched)}："
                + "、".join(f"{key} {value}" for key, value in verdicts.items())
                + f"（{visit.get('到场编号')}）"
            )
            target["到场补验记录"] = self._append(target.get("到场补验记录"), summary)
            if any(v == "不合格" for v in verdicts.values()):
                target["复验记录"] = self._append(target.get("复验记录"), summary)
            target["原到场结论"] = (
                f"{visited_at} {actor} 现场核验："
                + "、".join(f"{key}{value}" for key, value in verdicts.items())
            )
            return target

        try:
            _save(RECEIPT_MODULE, update)
        except StopIteration:  # pragma: no cover - 回执应存在
            return visit, "到场记录已保存，但回执已变更，请刷新后重试。"

        receipt = store.find(RECEIPT_MODULE, receipt_id)
        assert receipt is not None
        receipt = self._refresh_receipt(receipt)
        _save(RECEIPT_MODULE, lambda rows: _replace(rows, receipt))
        self._sync_todo(receipt, note="安全员已到场核验，按下一趟到场要求继续")
        return receipt, (
            f"已登记到场核验：{_format_scope(matched)}。"
            f"已核实：{receipt.get('已核实范围')}；"
            f"下一趟到场要求：{receipt.get('下一趟到场要求')}。"
        )

    @staticmethod
    def _append(current: Any, item: str) -> str:
        text = _text(current)
        if text in ("", "无"):
            return item
        return f"{text}；{item}"

    def _guard_receipt(self, receipt: dict[str, Any], payload: dict[str, Any]) -> str | None:
        """回执只能用于它绑定的整改单。"""
        rectify_ref = _text(_value(payload, "整改单编号", "整改单", "rectify_no"))
        if not rectify_ref:
            return None
        expected = _text(receipt.get("整改单编号"))
        if rectify_ref != expected:
            return (
                f"回执「{receipt.get('回执编号')}」绑定整改单 {expected}，"
                f"不能用于 {rectify_ref}；H13 一类的例外回执不能替其它整改单办理。"
            )
        return None

    # ----- 4. 后补照片 -------------------------------------------------

    def submit_photo(
        self, receipt_id: int, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        if receipt is None:
            return None, f"缺证补验回执 {receipt_id} 不存在。"
        guard = self._guard_receipt(receipt, payload)
        if guard:
            return None, guard
        if _text(receipt.get("status")) == "已关闭":
            return None, f"回执「{receipt.get('回执编号')}」已关闭，不能再补交照片。"

        part, error = _single_part(_value(payload, "拍摄部位", "部位", "photo_part", "part"))
        if error:
            return None, error
        shot_at = _text(_value(payload, "拍摄时间", "实际时点", "拍摄日期", "shot_at", "photo_time"))
        if not shot_at:
            return None, "后补照片缺少实际拍摄时点；拍摄部位和时点必须同时核对，不能登记。"
        shot_time = _parse_time(shot_at)
        if shot_time is None:
            return None, f"拍摄时间「{shot_at}」无法解析，请按 YYYY-MM-DD HH:MM 填写实际时点。"
        if shot_time > datetime.now():
            return None, f"拍摄时间 {shot_time:%Y-%m-%d %H:%M} 晚于当前时间，不能作为已发生的现场证明。"
        submitted_at = _time_text(_value(payload, "补交时间", "提交时间", "submitted_at")) or _now()
        note = _text(_value(payload, "说明", "照片说明", "note", "description"))
        claimed = _text(_value(payload, "照片结论", "结论", "claim", "verdict"))

        required = list(receipt.get("_required_scope") or _scope_list(receipt.get("要求到场范围")))
        hit = _match_scope(part, required)
        if hit is None:
            return None, (
                f"拍摄部位「{part}」不在回执「{receipt.get('回执编号')}」的要求范围内"
                f"（{_format_scope(required)}），不能作为本单补证。"
            )
        part = hit

        related = None
        visit_verdict = None
        for row in self._visits_for(receipt):
            verdict = (_segments(row.get("分段结论")) or {}).get(part)
            if _match_scope(part, _scope_list(row.get("核验范围"))) == part and verdict:
                related = row
                visit_verdict = verdict
        visit_time = _parse_time(related.get("到场时间")) if related else None

        claimed_verdict = _verdict(claimed)
        if related is None:
            status = PHOTO_CURRENT
            reason = (
                f"{part} 尚无到场核验记录，照片只登记现状，不能代替安全员到场；"
                "该范围仍需实际核验。"
            )
        elif visit_verdict == "合格":
            status = PHOTO_VALID
            reason = (
                f"与 {related.get('到场时间')} 的到场核验（{related.get('到场编号')}）结果一致，"
                f"可作 {part} 已合格的佐证。"
            )
        elif claimed_verdict == "合格" and visit_time is not None and shot_time <= visit_time:
            status = PHOTO_FAILED
            reason = (
                f"到场核验（{related.get('到场编号')} {related.get('到场时间')}）已记录 {part} 不合格；"
                f"照片时点 {shot_time:%Y-%m-%d %H:%M} 不晚于该次到场，"
                f"不能把当时未清空的 {part} 写成已合格。"
            )
        else:
            status = PHOTO_CURRENT
            reason = (
                f"照片时点 {shot_time:%Y-%m-%d %H:%M} 晚于到场核验（{related.get('到场时间')}），"
                f"只反映此后现状变化；{part} 仍需有权限的安全员实际到场复核，照片不能关闭该范围。"
            )

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            entry = {"id": _next_id(rows)}
            rows.append(entry)
            entry.update(
                {
                    "status": status,
                    "pending": status == PHOTO_CURRENT,
                    "abnormal": status == PHOTO_FAILED,
                    "照片编号": _code(rows, "照片编号", "PHOTO"),
                    "回执编号": receipt.get("回执编号"),
                    "整改单编号": receipt.get("整改单编号"),
                    "拍摄部位": part,
                    "拍摄时间": shot_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "补交时间": submitted_at,
                    "说明": note,
                    "照片结论": claimed,
                    "核验结论": status,
                    "核验人": "",
                    "核验时间": "",
                    "对应到场编号": related.get("到场编号") if related else "",
                    "对应到场时间": related.get("到场时间") if related else "",
                    "核验说明": reason,
                    "附注": "",
                }
            )
            return entry

        photo = _save(PHOTO_MODULE, mutate)

        def update(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next((row for row in rows if _int(row.get("id")) == receipt_id), None)
            if target is not None:
                summary = f"{photo.get('照片编号')} {part} {photo.get('拍摄时间')}（{status}）"
                target["补证材料"] = self._append(target.get("补证材料"), summary)
            return target

        _save(RECEIPT_MODULE, update)
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        assert receipt is not None
        receipt = self._refresh_receipt(receipt)
        _save(RECEIPT_MODULE, lambda rows: _replace(rows, receipt))
        self._sync_todo(receipt, note="收到后补照片，已按部位与时点核验")
        return receipt, f"照片 {photo.get('照片编号')} 已登记（{part} / {photo.get('拍摄时间')}）：{reason}"

    def verify_photo(
        self, receipt_id: int, photo_id: int, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        if receipt is None:
            return None, f"缺证补验回执 {receipt_id} 不存在。"
        photo = store.find(PHOTO_MODULE, photo_id)
        if photo is None:
            return None, f"照片 {photo_id} 不存在。"
        if _text(photo.get("回执编号")) != _text(receipt.get("回执编号")):
            return None, f"照片 {photo_id} 不属于回执「{receipt.get('回执编号')}」，不能混用。"
        reviewer = _text(_value(payload, "核验人", "审核人", "安全员", "reviewer"))
        if not reviewer or not _is_safety(reviewer):
            return None, "照片核验必须由有权限的安全员执行，当前操作人无权限。"
        decision = _text(_value(payload, "核验结论", "结论", "decision")) or _text(photo.get("核验结论"))
        if decision not in (PHOTO_VALID, PHOTO_CURRENT, PHOTO_FAILED):
            return None, f"核验结论只能是 {PHOTO_VALID} / {PHOTO_CURRENT} / {PHOTO_FAILED}。"
        if decision == PHOTO_VALID:
            part = _text(photo.get("拍摄部位"))
            passed = any(
                (_segments(row.get("分段结论")) or {}).get(part) == "合格"
                for row in self._visits_for(receipt)
            )
            if not passed:
                return None, (
                    f"{part} 还没有安全员到场核验合格，后补照片不能单独作为佐证，请先实地复核。"
                )

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            target = next(row for row in rows if _int(row.get("id")) == photo_id)
            target.update(
                {
                    "status": decision,
                    "pending": decision == PHOTO_CURRENT,
                    "abnormal": decision == PHOTO_FAILED,
                    "核验结论": decision,
                    "核验人": reviewer,
                    "核验时间": _now(),
                    "核验说明": _text(_value(payload, "说明", "核验说明", "remark")) or target.get("核验说明", ""),
                }
            )
            return target

        photo = _save(PHOTO_MODULE, mutate)
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        assert receipt is not None
        receipt = self._refresh_receipt(receipt)
        _save(RECEIPT_MODULE, lambda rows: _replace(rows, receipt))
        self._sync_todo(receipt, note="照片核验完成")
        return receipt, f"照片 {photo.get('照片编号')} 核验为「{decision}」。"

    # ----- 5. 关闭回执 -------------------------------------------------

    def close_receipt(
        self, receipt_id: int, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        receipt = store.find(RECEIPT_MODULE, receipt_id)
        if receipt is None:
            return None, f"缺证补验回执 {receipt_id} 不存在。"
        guard = self._guard_receipt(receipt, payload)
        if guard:
            return None, guard
        if _text(receipt.get("status")) == "已关闭":
            return receipt, f"回执「{receipt.get('回执编号')}」已关闭，无需重复办理。"
        closer = _text(_value(payload, "关闭人", "安全员", "核验人", "closer", "actor"))
        if not closer or not _is_safety(closer):
            return None, "关闭回执必须由有权限的安全员执行，当前操作人无权限。"

        receipt = self._refresh_receipt(receipt)
        verified = list(receipt.get("_verified_scope") or [])
        failed = list(receipt.get("_failed_scope") or [])
        remaining = [scope for scope in (receipt.get("_required_scope") or []) if scope not in verified]
        exception = _text(receipt.get("例外依据"))
        # 关闭的两项硬条件：要求范围内每一段都有安全员到场核验，且班组已按待办补齐照片。
        # 照片不能替代到场，但也不能拿后到照片把未到场的范围写进关闭结果。
        missing_photo = [] if exception else [s for s in _split_scope(receipt.get("待补证范围")) if s]

        if failed:
            return None, (
                f"回执「{receipt.get('回执编号')}」仍有不合格范围：{_format_scope(failed)}，"
                "需再次到场复核合格后才能关闭。"
            )
        if remaining:
            if not verified:
                return None, (
                    f"回执「{receipt.get('回执编号')}」尚未有任何到场核验，后补照片不能替代到场，"
                    f"不能关闭。下一趟需到场：{receipt.get('下一趟到场要求')}。"
                )
            return None, (
                f"回执「{receipt.get('回执编号')}」仍有未到场核验范围：{_format_scope(remaining)}，"
                "后补照片不能关闭这些范围；请先由安全员实际到场复核。"
            )
        if missing_photo and not exception:
            return None, (
                f"回执「{receipt.get('回执编号')}」仍有待补证范围：{_format_scope(missing_photo)}，"
                "请班组按整改待办补齐对应部位照片后再提交关闭；照片只作佐证，"
                "仍需到场的范围必须由安全员实际核查。"
            )

        detail = _text(_value(payload, "复验记录", "结论", "remark"))

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            target = next(row for row in rows if _int(row.get("id")) == receipt_id)
            target.update(
                {
                    "status": "已关闭",
                    "pending": False,
                    "abnormal": False,
                    "关闭人": closer,
                    "关闭时间": _now(),
                }
            )
            return target

        receipt = _save(RECEIPT_MODULE, mutate)
        receipt = self._refresh_receipt(receipt)
        scope_text = _format_scope(receipt.get("已核实范围"))
        note = (
            f"{receipt.get('关闭时间')} {closer} 关闭："
            + ("按批准例外完成复核" if exception else f"{scope_text} 已获有效核验")
        )
        if detail:
            note += f"；{detail}"

        def record(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
            target = next((row for row in rows if _int(row.get("id")) == receipt_id), None)
            if target is not None:
                target["复验记录"] = self._append(target.get("复验记录"), note)
            return target

        _save(RECEIPT_MODULE, record)
        close_request(receipt)
        self._sync_todo(receipt, note="回执已关闭，本轮复核完成")
        if exception:
            summary_tail = "已按批准例外完成本轮复核"
        else:
            summary_tail = f"{scope_text} 均已获得有效核验"
        return receipt, (
            f"回执「{receipt.get('回执编号')}」已关闭：{summary_tail}；"
            "原到场不合格记录、原说明与每次核验范围仍保留可查。"
        )

    # ----- 6. 例外登记（邻区 H13 一类） -------------------------------

    def grant_exception(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        rectify = self._find_rectify(_value(payload, "整改单编号", "整改单", "rectify_no"))
        if rectify is None:
            return None, "未找到整改单，无法批准例外。"
        approver = _text(_value(payload, "批准人", "安全负责人", "approver"))
        if not approver or not _is_safety(approver):
            return None, "例外必须由安全负责人批准。"
        basis = _text(_value(payload, "例外依据", "依据", "原因", "basis"))
        if not basis:
            return None, "例外必须写明依据。"
        rectify_no = _rectify_no(rectify)

        def mutate(rows: list[dict[str, Any]]) -> dict[str, Any]:
            entry = {"id": _next_id(rows)}
            rows.append(entry)
            entry.update(
                {
                    "status": "已批准",
                    "pending": False,
                    "abnormal": False,
                    "例外编号": _code(rows, "例外编号", "EXC"),
                    "整改单编号": rectify_no,
                    "整改事项": rectify.get("整改事项", ""),
                    "批准人": approver,
                    "例外依据": basis,
                    "批准时间": _time_text(_value(payload, "批准时间", "time")) or _now(),
                    "备注": "",
                }
            )
            return entry

        entry = _save(EXCEPTION_MODULE, mutate)
        return entry, f"{rectify_no} 已登记例外「{entry.get('例外编号')}」，只对本整改单有效。"


def _split_scope(text: Any) -> list[str]:
    raw = _text(text)
    if raw in ("", "无"):
        return []
    return [_text(item) for item in re.split(r"[、,，;；]+", raw) if _text(item)]


def close_request(receipt: dict[str, Any]) -> None:
    def mutate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        target = next(
            (row for row in rows if _text(row.get("说明编号")) == _text(receipt.get("原说明编号"))),
            None,
        )
        if target is not None:
            target.update({"status": "已关闭", "pending": False, "abnormal": False})
        return target

    _save(REQUEST_MODULE, mutate)


evidence_service = EvidenceService()
