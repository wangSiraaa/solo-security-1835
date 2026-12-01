"""馆际移交：唯一影印件在两馆之间的一次性交割状态机。

本模块实现题目给定的第二种交割办法：

- 馆际柜事先为每一案给移出方（发单站）和承接站（领件窗口）切出
  互不相交的办理时段（``windows``），时段以对齐的逻辑班拍（tick）计；
- 切班/交割只看对齐班钟与各自持久回执，不要求切班当时两站联络；
- 发单站在自己的时段内凭“本次真机接班凭据 + 该组件获准的移交能力”
  出具含案号、承担站、有效时段与承办身份的交割依据；
- 领件窗口只有在自己的时段内、持本柜清验过的原件编号、现场领件人
  和旧收条，且确有当前承担资格、手中确有该件、未交过，才签一次领走；
- 同一件（``item_no``）全链唯一交割：任何重放都只能找回已签收条，
  不能再耗另一份同编号影印件；
- 前站末拍已办却失了联单时，只认可核验的未交证或实物保管证明，
  否则留案；候办通知不算已交。

所有状态都是原子写入的 JSON + JSONL 审计（复用 :class:`museum_update.store.Store`），
签名用各站/馆际柜的模拟 HMAC 密钥，和既有 boot 回执同一信任模型。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..errors import CtlError
from ..security import canonical_json, sign_payload, verify_signature
from ..store import Store, add_event, new_device_secret, utc_now


METHOD = "disjoint_windows_v2"

# 一案的生命周期。
CASE_STATES = {
    "reserved": "具名单已收，旧收条已发，尚未出具交割依据",
    "basis_issued": "发单站已在本拍时段内出具交割依据，未封存",
    "sealed": "移出方已封住自己的办理权，交割依据随联单待移交",
    "handed_over": "承接站已核验联单并接手该案与实物（未领取）",
    "picked_up": "领件窗口已核验三要素并签一次领走",
    "retained": "联单丢失且无可用未交证/实物证明，留案待核",
    "claimed_proof": "凭可核验未交证或实物保管证明完成补交割",
}

# 单件影印件的保管位置。每批影印件只有一份。
ITEM_HELD_BY_ORIGIN = "held_by_origin"        # 尚在候用区/发单站柜中
ITEM_IN_TRANSFER = "with_receiving_window"     # 已随联单移交承接柜
ITEM_PICKED_UP = "picked_up"                  # 已被指定领件人签走


class HandoverError(CtlError):
    """馆际移交的可恢复业务拒绝（CLI 退出码 2）。"""


class WindowClosedError(HandoverError):
    """当前班拍不在该案被授权的办理时段内（CLI 退出码 3，便于演练区分）。"""


# ---------------------------------------------------------------------------
# 持久化小工具
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _save_state(store: Store, state: Dict[str, Any]) -> None:
    store.save(state)


def _new_signed(secret: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    doc = dict(payload)
    doc["signature"] = sign_payload(secret, doc)
    return doc


def _verify_signed(secret: str, doc: Dict[str, Any], *, what: str) -> None:
    if not isinstance(doc, dict) or not verify_signature(secret, doc):
        raise HandoverError(f"{what}签名无效或已被篡改")


def _station_store(state_dir: str | Path) -> Store:
    return Store(state_dir)


# ---------------------------------------------------------------------------
# 初始化：馆际柜（授权/排期）与两馆站点
# ---------------------------------------------------------------------------

def bureau_init(bureau_dir: str | Path, *, force: bool = False) -> Dict[str, Any]:
    store = Store(bureau_dir)
    if store.exists() and not force:
        raise HandoverError(f"馆际柜状态已存在: {store.state_path}（重放请用 --force）")
    store.ensure_dirs()
    state: Dict[str, Any] = {
        "schema": "museum-handover-bureau/v2",
        "method": METHOD,
        "bureau_id": "BUREAU",
        "bureau_secret": new_device_secret(),
        "next_capability_seq": 1,
        "capabilities": {},
        "schedules": {},
        "events": [],
        "next_event_seq": 1,
        "created_at": utc_now(),
    }
    add_event(
        store, state, "bureau_init",
        "馆际柜启用第二种交割办法：为每案预切两站互不相交的办理时段。",
    )
    _save_state(store, state)
    return state


def init_station(
    state_dir: str | Path,
    *,
    station_id: str,
    label: str,
    bureau_dir: str | Path,
    force: bool = False,
) -> Dict[str, Any]:
    store = _station_store(state_dir)
    if store.exists() and not force:
        raise HandoverError(f"站点状态已存在: {store.state_path}（重放请用 --force）")
    bureau = Store(bureau_dir).load()
    if bureau.get("schema") != "museum-handover-bureau/v2":
        raise HandoverError("馆际柜状态 schema 不符，请先 bureau-init")
    store.ensure_dirs()
    state: Dict[str, Any] = {
        "schema": "museum-handover-station/v2",
        "method": METHOD,
        "station_id": station_id,
        "label": label,
        "station_secret": new_device_secret(),
        "bureau_id": bureau["bureau_id"],
        "bureau_verify_secret": bureau["bureau_secret"],
        "clock": {"tick": 0},
        "next_event_seq": 1,
        "next_receipt_seq": 1,
        "capabilities": {},
        "schedules": {},
        "reservations": {},
        "old_receipts": {},
        "basis": {},
        "seals": {},
        "cases": {},
        "items": {},
        "pickup_records": {},
        "nondelivery_certs": {},
        "events": [],
        "created_at": utc_now(),
    }
    add_event(
        store, state, "station_init",
        f"{label}（{station_id}）启用馆际移交终端；信任馆际柜授权与对站签名。",
        station=station_id,
    )
    _save_state(store, state)
    return state


def advance_tick(
    store: Store, state: Dict[str, Any], *, by: int = 1, tick: Optional[int] = None
) -> int:
    """推进本站对齐班钟；也可用 tick 直接设定演练班拍。"""
    if tick is not None:
        new_tick = int(tick)
        if new_tick < int(state["clock"]["tick"]):
            raise HandoverError("班钟只能单调前进，不能回拨（切班凭对齐班钟）")
    else:
        if by < 1:
            raise HandoverError("前进班拍至少为 1")
        new_tick = int(state["clock"]["tick"]) + int(by)
    state["clock"]["tick"] = new_tick
    add_event(store, state, "tick_advanced", f"本站班钟对齐到第 {new_tick} 拍。", tick=new_tick)
    _save_state(store, state)
    return new_tick


# ---------------------------------------------------------------------------
# 组件获准的移交能力
# ---------------------------------------------------------------------------

def grant_capability(
    bureau_state: Dict[str, Any],
    *,
    capability_id: Optional[str],
    transfer_class: str,
    machine: str,
    component_path: str,
    component_digest: str,
    set_digest: str,
    generation: int,
    granted_by: str = "bureau-registry",
) -> Dict[str, Any]:
    """馆际柜为某代真机上的某组件签发“获准承担的移交能力”。

    能力绑定组件字节摘要与整套摘要：组件被换/回退到不再承担该类交割的
    代次后，旧能力即不再满足出具条件。
    """
    if not transfer_class or not machine or not component_path:
        raise HandoverError("移交能力必须包含 transfer_class、machine、component_path")
    seq = int(bureau_state.get("next_capability_seq", 1))
    cap_id = capability_id or f"CAP-{transfer_class}-{machine}-{seq:03d}"
    cap = _new_signed(
        bureau_state["bureau_secret"],
        {
            "schema": "museum-handover-capability/v2",
            "capability_id": cap_id,
            "bureau_id": bureau_state["bureau_id"],
            "transfer_class": transfer_class,
            "machine": machine,
            "component_path": component_path,
            "component_digest": component_digest,
            "set_digest": set_digest,
            "generation": int(generation),
            "granted_by": granted_by,
            "granted_at": utc_now(),
            "status": "active",
        },
    )
    bureau_state["capabilities"][cap_id] = cap
    bureau_state["next_capability_seq"] = seq + 1
    return cap


def revoke_capability(
    store: Store, state: Dict[str, Any], capability_id: str, *, by: str, reason: str
) -> Dict[str, Any]:
    """站点登记某能力被降级/撤销（例如真机回退且不再承办该类交割）。"""
    cap = state.get("capabilities", {}).get(capability_id)
    if cap is None:
        raise HandoverError(f"本站没有登记移交能力 {capability_id}")
    cap["status"] = "revoked"
    cap["revoked_at"] = utc_now()
    cap["revoked_by"] = by
    cap["revoke_reason"] = reason
    add_event(
        store, state, "capability_revoked",
        f"移交能力 {capability_id} 已撤销：{reason}；不得再凭旧交割依据收单。",
        capability_id=capability_id,
        transfer_class=cap.get("transfer_class"),
        machine=cap.get("machine"),
    )
    _save_state(store, state)
    return cap


def register_capability(
    store: Store, state: Dict[str, Any], cap_doc: Dict[str, Any]
) -> Dict[str, Any]:
    """站点把馆际柜签发的能力登记到本地（校验馆际柜签名）。"""
    _verify_signed(state["bureau_verify_secret"], cap_doc, what="馆际柜移交能力")
    if cap_doc.get("schema") != "museum-handover-capability/v2":
        raise HandoverError("能力文书 schema 不符")
    cap_id = cap_doc["capability_id"]
    state["capabilities"][cap_id] = dict(cap_doc)
    add_event(
        store, state, "capability_registered",
        f"登记获准移交能力 {cap_id}（{cap_doc['transfer_class']} @ {cap_doc['machine']}）。",
        capability_id=cap_id,
    )
    _save_state(store, state)
    return cap_doc


def resolve_component_credential(
    controller_state: Dict[str, Any],
    cap: Dict[str, Any],
    *,
    tick: int,
) -> Tuple[bool, str, Dict[str, Any]]:
    """核对“本次真机接班凭据”：组件所在真机当前现役代次与最近合格回执。

    复用馆内更新控制器的持久状态：只有实际换用并接班（active slot、
    最近开机 pass、回执签名由设备密钥签发）的组件才算本次凭据。
    尚在候用区的一代（仅写入/试启、未合格接班）不能签交割依据。
    """
    machine_id = cap.get("machine")
    machine = (controller_state.get("machines") or {}).get(machine_id)
    if machine is None:
        return False, f"控制器状态中没有真机 {machine_id} 的记录", {}

    active_slot = machine.get("active_slot")
    slot = machine.get("slots", {}).get(active_slot, {})
    generation = int(slot.get("generation", 0))
    credential: Dict[str, Any] = {
        "machine": machine_id,
        "active_slot": active_slot,
        "active_generation": generation,
        "state": machine.get("state"),
        "last_boot": machine.get("last_boot"),
    }

    last_boot = machine.get("last_boot") or {}
    if last_boot.get("result") != "pass":
        return False, (
            f"{machine_id} 最近一次开机不是合格接班（{last_boot.get('result') or '无记录'}）；"
            "候用区/失败/停用的一代不能承担交割"
        ), credential

    receipt_id = last_boot.get("receipt_id")
    receipt = next(
        (r for r in machine.get("receipts", []) if r.get("receipt_id") == receipt_id),
        None,
    )
    if receipt is None:
        return False, f"找不到最近接班回执 {receipt_id}，无法核验本次真机凭据", credential
    from ..security import verify_signature as _verify

    if not _verify(machine["device_secret"], receipt):
        return False, f"接班回执 {receipt_id} 设备签名无效", credential
    if int(receipt.get("generation", -1)) != generation:
        return False, "回执代次与现役槽代次不一致", credential
    if receipt.get("package_set_digest") != slot.get("set_digest"):
        return False, "回执整套摘要与现役槽材料不一致", credential

    if generation != int(cap.get("generation", -1)):
        return False, (
            f"真机 {machine_id} 已回退/换用为第 {generation} 代，"
            f"能力获准的是第 {cap.get('generation')} 代；旧组件不再承办该类交割"
        ), credential

    component_path = cap.get("component_path")
    file_digests = slot.get("file_digests", {})
    if file_digests.get(component_path) != cap.get("component_digest"):
        return False, (
            f"现役槽组件 {component_path} 摘要与能力获准摘要不符；"
            "实机已换用的组件不是获准备件"
        ), credential
    if slot.get("set_digest") != cap.get("set_digest"):
        return False, "现役整套摘要与能力绑定摘要不符", credential

    credential["receipt_id"] = receipt_id
    credential["receipt_shift"] = receipt.get("shift")
    credential["component_digest"] = file_digests.get(component_path)
    credential["verified_at_tick"] = tick
    return True, "本次真机接班凭据与获准组件一致", credential


# ---------------------------------------------------------------------------
# 排期：馆际柜预切互不相交时段
# ---------------------------------------------------------------------------

def add_schedule(
    bureau_store: Store,
    bureau_state: Dict[str, Any],
    *,
    case_id: str,
    origin_station: str,
    receiving_station: str,
    origin_window: Dict[str, int],
    receiving_window: Dict[str, int],
    note: str = "",
) -> Dict[str, Any]:
    """为一案登记两站互不相交的办理时段。

    窗口为闭区间班拍 ``{"start": a, "end": b}``。两窗不得相交；
    这是第二种办法“事先切时段、无须切班当时联络”的核心承诺。
    """
    if not case_id or not origin_station or not receiving_station:
        raise HandoverError("排期必须包含案号、移出站与承接站")
    if origin_station == receiving_station:
        raise HandoverError("馆际移交的移出站与承接站必须是两个不同馆")

    def _check(w: Dict[str, int], name: str) -> Tuple[int, int]:
        try:
            start, end = int(w["start"]), int(w["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HandoverError(f"{name} 时段必须是 {{start,end}} 整数班拍") from exc
        if start < 0 or end < start:
            raise HandoverError(f"{name} 时段非法: {w}")
        return start, end

    os_, oe = _check(origin_window, "移出方")
    rs, re_ = _check(receiving_window, "承接方")
    if max(os_, rs) <= min(oe, re_):
        raise HandoverError(
            f"两站办理时段必须互不相交: 移出[{os_},{oe}] 与承接[{rs},{re_}] 有重叠；"
            "不能为急单破坏分时承诺"
        )

    schedule = {
        "schema": "museum-handover-schedule/v2",
        "case_id": case_id,
        "method": METHOD,
        "origin_station": origin_station,
        "receiving_station": receiving_station,
        "origin_window": {"start": os_, "end": oe},
        "receiving_window": {"start": rs, "end": re_},
        "note": note,
        "scheduled_at": utc_now(),
    }
    bureau_state["schedules"][case_id] = schedule
    add_event(
        bureau_store, bureau_state, "schedule_set",
        f"案 {case_id} 预切时段：{origin_station} 班{os_}-{oe}；"
        f"{receiving_station} 班{rs}-{re_}；两窗互不相交。{note}",
        case_id=case_id,
    )
    bureau_store.save(bureau_state)
    return schedule


def attach_schedule_to_station(
    store: Store, state: Dict[str, Any], schedule: Dict[str, Any]
) -> Dict[str, Any]:
    """站点持有本场所属各案的排期副本（离线终端无需实时问柜）。"""
    case_id = schedule["case_id"]
    state["schedules"][case_id] = dict(schedule)
    add_event(
        store, state, "schedule_loaded",
        f"收到馆际柜排期：案 {case_id} 本站时段 "
        + (
            f"班{schedule['origin_window']['start']}-{schedule['origin_window']['end']}"
            if state["station_id"] == schedule["origin_station"]
            else f"班{schedule['receiving_window']['start']}-{schedule['receiving_window']['end']}"
        ),
        case_id=case_id,
    )
    _save_state(store, state)
    return schedule


def window_status(
    schedule: Dict[str, Any], station_id: str, tick: int
) -> Tuple[Optional[Dict[str, int]], str]:
    """返回某站在当前班拍的授权窗口与解释。"""
    if station_id == schedule["origin_station"]:
        w = schedule["origin_window"]
        role = "origin"
    elif station_id == schedule["receiving_station"]:
        w = schedule["receiving_window"]
        role = "receiving"
    else:
        return None, f"本站 {station_id} 不是案 {schedule['case_id']} 的当事站"
    start, end = int(w["start"]), int(w["end"])
    if tick < start:
        return w, f"第 {tick} 拍早于本站 {role} 窗口起点第 {start} 拍；不能提前接班/办理急单"
    if tick > end:
        return w, f"第 {tick} 拍已过本站 {role} 窗口截止第 {end} 拍；本拍无权办理，须走遗留核验"
    return w, f"第 {tick} 拍在本站 {role} 授权窗口 [{start},{end}] 内"


def require_window(schedule: Dict[str, Any], station_id: str, tick: int, action: str) -> Dict[str, int]:
    w, explanation = window_status(schedule, station_id, tick)
    if w is None:
        raise HandoverError(explanation)
    start, end = int(w["start"]), int(w["end"])
    if tick < start or tick > end:
        raise WindowClosedError(f"暂不能{action}：{explanation}")
    return w


# ---------------------------------------------------------------------------
# 具名单与旧收条
# ---------------------------------------------------------------------------

def add_reservation(
    store: Store,
    state: Dict[str, Any],
    reservation: Dict[str, Any],
) -> Dict[str, Any]:
    """登记预约方交来的具名单，并为柜中唯一原件开具旧收条。

    具名单必须有案号、指定领件人、领取截止拍，以及原件编号与批次。
    """
    required = ["case_id", "item_no", "batch_id", "title", "designated_recipient", "deadline_tick"]
    missing = [k for k in required if reservation.get(k) in (None, "")]
    if missing:
        raise HandoverError(f"具名单缺少必填项: {', '.join(missing)}")
    case_id = str(reservation["case_id"])
    if case_id in state["reservations"]:
        raise HandoverError(f"案号 {case_id} 的具名单已登记，不能重复立约")
    deadline = int(reservation["deadline_tick"])
    if deadline < 0:
        raise HandoverError("领取截止拍不能为负")

    seq = int(state.get("next_receipt_seq", 1))
    old_receipt = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-old-receipt/v2",
            "receipt_id": f"OLD-{state['station_id']}-{seq:04d}",
            "station": state["station_id"],
            "case_id": case_id,
            "item_no": str(reservation["item_no"]),
            "batch_id": str(reservation["batch_id"]),
            "title": str(reservation["title"]),
            "designated_recipient": str(reservation["designated_recipient"]),
            "deadline_tick": deadline,
            "issued_tick": int(state["clock"]["tick"]),
            "issued_at": utc_now(),
            "note": reservation.get("note", "预约方凭此旧收条到领件窗口兑取唯一影印件"),
        },
    )
    state["next_receipt_seq"] = seq + 1

    record = dict(reservation)
    record.update(
        {
            "schema": "museum-reservation/v2",
            "case_id": case_id,
            "item_no": str(reservation["item_no"]),
            "designated_recipient": str(reservation["designated_recipient"]),
            "deadline_tick": deadline,
            "registered_at": utc_now(),
            "old_receipt_id": old_receipt["receipt_id"],
        }
    )
    state["reservations"][case_id] = record
    state["old_receipts"][old_receipt["receipt_id"]] = old_receipt

    # 每批影印件只有一份：以原件编号建立唯一保管台账。
    item_no = record["item_no"]
    state["items"].setdefault(
        item_no,
        {
            "item_no": item_no,
            "batch_id": record["batch_id"],
            "title": record["title"],
            "case_id": case_id,
            "digest": reservation.get("item_digest"),
            "custody": ITEM_HELD_BY_ORIGIN,
            "custody_station": state["station_id"],
            "registered_at": utc_now(),
            "movements": [],
        },
    )
    if state["items"][item_no]["case_id"] != case_id:
        raise HandoverError(f"原件编号 {item_no} 已属于另一案，每批影印件只有一份")

    state["cases"][case_id] = {
        "case_id": case_id,
        "item_no": item_no,
        "origin_station": state["station_id"],
        "receiving_station": reservation.get("receiving_station"),
        "state": "reserved",
        "basis_id": None,
        "sealed": False,
        "pickup_receipt_id": None,
        "created_at": utc_now(),
    }
    add_event(
        store, state, "reservation_registered",
        f"具名单 {case_id} 已收：原件 {item_no}，指定领件人={record['designated_recipient']}，"
        f"领取截止第 {deadline} 拍；旧收条 {old_receipt['receipt_id']} 已签。",
        case_id=case_id,
        item_no=item_no,
        recipient=record["designated_recipient"],
        old_receipt_id=old_receipt["receipt_id"],
    )
    _save_state(store, state)
    return {"reservation": record, "old_receipt": old_receipt}


# ---------------------------------------------------------------------------
# 发单站出具交割依据并封存办理权
# ---------------------------------------------------------------------------

def issue_basis(
    store: Store,
    state: Dict[str, Any],
    *,
    case_id: str,
    capability_id: str,
    controller_state: Dict[str, Any],
    tick: Optional[int] = None,
    actor: str = "origin-desk",
) -> Dict[str, Any]:
    """发单站在自己的时段内出具交割依据（含案号/承担站/有效时段/承办身份）。"""
    tick = int(state["clock"]["tick"] if tick is None else tick)
    reservation = state["reservations"].get(case_id)
    if reservation is None:
        raise HandoverError(f"没有案号 {case_id} 的具名单，不能出具交割依据")
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"案 {case_id} 台账缺失")
    if case["origin_station"] != state["station_id"]:
        raise HandoverError(f"本站 {state['station_id']} 不是案 {case_id} 的发单站")

    schedule = state["schedules"].get(case_id)
    if schedule is None:
        raise HandoverError(f"案 {case_id} 没有馆际柜预切时段，不能办理")
    require_window(schedule, state["station_id"], tick, "出具交割依据")

    cap = state["capabilities"].get(capability_id)
    if cap is None:
        raise HandoverError(f"本站未登记移交能力 {capability_id}")
    if cap.get("status") != "active":
        raise HandoverError(
            f"移交能力 {capability_id} 已{cap.get('status')}（{cap.get('revoke_reason', '')}）；"
            "该组件已不再承办此类交割，不能出具依据"
        )

    ok, reason, credential = resolve_component_credential(controller_state, cap, tick=tick)
    if not ok:
        add_event(
            store, state, "basis_denied",
            f"案 {case_id} 出具依据被拒：{reason}",
            case_id=case_id,
            capability_id=capability_id,
            reason=reason,
        )
        _save_state(store, state)
        raise HandoverError(f"本次真机接班凭据不满足：{reason}")

    # 领取截止拍是预约方的兑取期限；发单时段不得晚于它。
    if tick > int(reservation["deadline_tick"]):
        raise WindowClosedError(
            f"第 {tick} 拍已晚于该案领取截止第 {reservation['deadline_tick']} 拍，不能再出具依据"
        )

    # 幂等：同一案已出过依据时，只找回原依据，不另造一份。
    existing_id = case.get("basis_id")
    if existing_id and existing_id in state.get("basis", {}):
        add_event(
            store, state, "basis_replayed",
            f"案 {case_id} 的交割依据 {existing_id} 已存在，重放只找回原依据。",
            case_id=case_id,
            basis_id=existing_id,
        )
        _save_state(store, state)
        return state["basis"][existing_id]

    basis_id = f"BASIS-{case_id}-{tick:02d}"
    origin_w = schedule["origin_window"]
    recv_w = schedule["receiving_window"]
    basis = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-handover-basis/v2",
            "basis_id": basis_id,
            "case_id": case_id,
            "item_no": reservation["item_no"],
            "batch_id": reservation["batch_id"],
            "title": reservation["title"],
            "origin_station": state["station_id"],
            "origin_label": state.get("label", state["station_id"]),
            "receiving_station": schedule["receiving_station"],
            "valid_window": {
                "origin": {"start": int(origin_w["start"]), "end": int(origin_w["end"])},
                "receiving": {"start": int(recv_w["start"]), "end": int(recv_w["end"])},
                "unit": "shift-tick",
            },
            "issued_tick": tick,
            "issued_at": utc_now(),
            "actor": actor,
            "承办身份": {
                "issuing_desk": actor,
                "issuing_station": state["station_id"],
                "receiving_window_desk": schedule["receiving_station"],
                "designated_recipient": reservation["designated_recipient"],
                "recipient_deadline_tick": int(reservation["deadline_tick"]),
            },
            "capability_id": capability_id,
            "transfer_class": cap["transfer_class"],
            "component": {
                "machine": cap["machine"],
                "path": cap["component_path"],
                "digest": cap["component_digest"],
                "generation": credential["active_generation"],
                "receipt_id": credential["receipt_id"],
                "receipt_shift": credential["receipt_shift"],
            },
            "reservation_old_receipt_id": reservation["old_receipt_id"],
            "method": METHOD,
        },
    )
    state.setdefault("basis", {})[basis_id] = basis
    case["basis_id"] = basis_id
    case["state"] = "basis_issued"
    case["issued_tick"] = tick
    item = state["items"][reservation["item_no"]]
    item["movements"].append({"at_tick": tick, "action": "basis_issued", "basis_id": basis_id})

    add_event(
        store, state, "basis_issued",
        f"已出具交割依据 {basis_id}：案 {case_id}，承担站={schedule['receiving_station']}，"
        f"有效时段 移出班{origin_w['start']}-{origin_w['end']}/承接班{recv_w['start']}-{recv_w['end']}，"
        f"承办={actor}，指定领件人={reservation['designated_recipient']}。",
        case_id=case_id,
        basis_id=basis_id,
        receiving_station=schedule["receiving_station"],
        tick=tick,
        capability_id=capability_id,
    )
    _save_state(store, state)
    return basis


def seal_case(
    store: Store, state: Dict[str, Any], *, case_id: str, tick: Optional[int] = None,
    actor: str = "origin-desk",
) -> Dict[str, Any]:
    """移出方先封住自己的办理权：封存后本站不能再交付/改写该案。"""
    tick = int(state["clock"]["tick"] if tick is None else tick)
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"案 {case_id} 不存在")
    basis_id = case.get("basis_id")
    if not basis_id or basis_id not in state.get("basis", {}):
        raise HandoverError(f"案 {case_id} 尚未出具交割依据，不能封存")
    schedule = state["schedules"][case_id]
    require_window(schedule, state["station_id"], tick, "封存办理权")

    if case.get("sealed"):
        add_event(store, state, "seal_replayed", f"案 {case_id} 已封存，找回原封存记录。", case_id=case_id)
        _save_state(store, state)
        return state["seals"][case_id]

    seal = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-handover-seal/v2",
            "seal_id": f"SEAL-{case_id}",
            "case_id": case_id,
            "basis_id": basis_id,
            "sealing_station": state["station_id"],
            "sealed_tick": tick,
            "sealed_at": utc_now(),
            "sealed_by": actor,
            "authority_revoked_for": state["station_id"],
            "note": "移出方办理权已封住；此后该站对本案无权再交付或另开依据",
        },
    )
    state.setdefault("seals", {})[case_id] = seal
    case["sealed"] = True
    case["seal_id"] = seal["seal_id"]
    case["state"] = "sealed"
    case["sealed_tick"] = tick
    state["items"][case["item_no"]]["movements"].append(
        {"at_tick": tick, "action": "origin_authority_sealed", "seal": seal["seal_id"]}
    )
    add_event(
        store, state, "origin_sealed",
        f"移出方 {state['station_id']} 已在第 {tick} 拍封存案 {case_id} 的办理权；"
        "即使联单随后遗失，也能凭此查明该站仍无权交付。",
        case_id=case_id,
        seal_id=case["seal_id"],
        tick=tick,
    )
    _save_state(store, state)
    return seal


# ---------------------------------------------------------------------------
# 联单（pouch）导出 / 导入：离线搬运，不要求两站当时联络
# ---------------------------------------------------------------------------

def export_pouch(
    store: Store, state: Dict[str, Any], *, case_id: str
) -> Dict[str, Any]:
    """把已封存案的交割依据、封存记录、具名单与旧收条打成签名联单。"""
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"案 {case_id} 不存在")
    if not case.get("sealed"):
        raise HandoverError(f"案 {case_id} 尚未封存移出方办理权，不能导出联单")
    basis = state["basis"][case["basis_id"]]
    seal = state["seals"][case_id]
    reservation = state["reservations"][case_id]
    old_receipt = state["old_receipts"][reservation["old_receipt_id"]]
    pouch = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-handover-pouch/v2",
            "pouch_id": f"POUCH-{case_id}",
            "case_id": case_id,
            "method": METHOD,
            "origin_station": state["station_id"],
            "exported_at": utc_now(),
            "basis": basis,
            "seal": seal,
            "reservation": reservation,
            "old_receipt": old_receipt,
            "item": state["items"][case["item_no"]],
        },
    )
    add_event(
        store, state, "pouch_exported",
        f"案 {case_id} 签名联单已导出（含依据 {basis['basis_id']} 与封存）；"
        "联单可经离线介质/人工携行，途中丢失不改变任何一方持久台账。",
        case_id=case_id,
        pouch_id=pouch["pouch_id"],
    )
    _save_state(store, state)
    return pouch


def import_pouch(
    store: Store, state: Dict[str, Any], pouch: Dict[str, Any], *,
    tick: Optional[int] = None, peer_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """承接站核验联单并接手该案；只在自己的时段内、且同案未交接过才受理。

    ``peer_secret`` 是发单站的 HMAC 验签密钥（离线演练中由密钥环/配置提供；
    真实部署应为馆际柜分发的对站公钥/共享密钥）。
    """
    tick = int(state["clock"]["tick"] if tick is None else tick)
    if pouch.get("schema") != "museum-handover-pouch/v2":
        raise HandoverError("联单 schema 不符")
    case_id = pouch["case_id"]
    origin_station = pouch["origin_station"]

    origin_secret = peer_secret or state.get("peer_secrets", {}).get(origin_station)
    if not origin_secret:
        raise HandoverError(
            f"缺少发单站 {origin_station} 的验签密钥，无法核验联单来源；"
            "请通过密钥环提供对站密钥"
        )
    _verify_signed(origin_secret, pouch, what="移交联单")

    basis = pouch["basis"]
    seal = pouch["seal"]
    reservation = pouch["reservation"]
    old_receipt = pouch["old_receipt"]
    _verify_signed(origin_secret, basis, what="交割依据")
    _verify_signed(origin_secret, seal, what="封存记录")
    _verify_signed(origin_secret, old_receipt, what="旧收条")

    if basis["case_id"] != case_id or seal["case_id"] != case_id:
        raise HandoverError("联单内案号不一致")
    if basis["receiving_station"] != state["station_id"]:
        raise HandoverError(
            f"交割依据的承担站是 {basis['receiving_station']}，本站 {state['station_id']} 无权接手"
        )
    if seal["sealing_station"] != origin_station or seal.get("authority_revoked_for") != origin_station:
        raise HandoverError("封存记录与发单站不一致，移出方办理权未有效封住")
    if basis["reservation_old_receipt_id"] != old_receipt["receipt_id"]:
        raise HandoverError("依据引用的旧收条与联单内旧收条不一致")
    if reservation["case_id"] != case_id or old_receipt["case_id"] != case_id:
        raise HandoverError("联单内具名单/旧收条案号不一致")
    if reservation["designated_recipient"] != basis["承办身份"]["designated_recipient"]:
        raise HandoverError("具名单指定领件人与交割依据承办身份不一致")

    schedule = state["schedules"].get(case_id) or {
        "case_id": case_id,
        "origin_station": origin_station,
        "receiving_station": state["station_id"],
        "origin_window": basis["valid_window"]["origin"],
        "receiving_window": basis["valid_window"]["receiving"],
    }
    if case_id not in state["schedules"]:
        state["schedules"][case_id] = schedule
    require_window(schedule, state["station_id"], tick, "接手馆际移交")

    # 唯一交割：同案已在本站接手/领取过，只允许找回，不重复接手。
    existing = state["cases"].get(case_id)
    if existing is not None and existing["state"] in ("handed_over", "picked_up", "claimed_proof"):
        add_event(
            store, state, "pouch_replay",
            f"案 {case_id} 联单重复到达；本站已有 {existing['state']} 记录，按唯一交割找回，不重复受理。",
            case_id=case_id,
            state=existing["state"],
        )
        _save_state(store, state)
        return existing

    # 与本地具名单/旧收条副本核对（若本站预先持有排期则应有案；离线搬运时以联单为准）。
    state["reservations"].setdefault(case_id, reservation)
    state["old_receipts"][old_receipt["receipt_id"]] = old_receipt
    state.setdefault("basis", {})[basis["basis_id"]] = basis
    state.setdefault("seals", {})[case_id] = seal

    item_no = basis["item_no"]
    item = state["items"].get(item_no)
    if item is None:
        item = {
            "item_no": item_no,
            "batch_id": basis["batch_id"],
            "title": basis["title"],
            "case_id": case_id,
            "custody": ITEM_IN_TRANSFER,
            "custody_station": state["station_id"],
            "registered_at": utc_now(),
            "movements": [],
        }
        state["items"][item_no] = item
    if item["case_id"] != case_id:
        raise HandoverError(f"原件编号 {item_no} 已绑定另一案，违反每批一份")
    item["custody"] = ITEM_IN_TRANSFER
    item["custody_station"] = state["station_id"]
    item["movements"].append({"at_tick": tick, "action": "pouch_imported", "pouch_id": pouch["pouch_id"]})

    state["cases"][case_id] = {
        "case_id": case_id,
        "item_no": item_no,
        "origin_station": origin_station,
        "receiving_station": state["station_id"],
        "state": "handed_over",
        "basis_id": basis["basis_id"],
        "sealed": True,
        "seal_id": f"SEAL-{case_id}",
        "handed_over_tick": tick,
        "pickup_receipt_id": None,
        "created_at": existing.get("created_at") if existing else utc_now(),
        "pouch_id": pouch["pouch_id"],
    }
    add_event(
        store, state, "handover_accepted",
        f"承接站 {state['station_id']} 在第 {tick} 拍核验联单通过并接手案 {case_id}；"
        f"原件 {item_no} 现由本柜清验保管，等待指定领件人领取。",
        case_id=case_id,
        item_no=item_no,
        basis_id=basis["basis_id"],
        tick=tick,
    )
    _save_state(store, state)
    return state["cases"][case_id]


# ---------------------------------------------------------------------------
# 领件窗口：三要素核验 + 签一次领走
# ---------------------------------------------------------------------------

def pickup(
    store: Store,
    state: Dict[str, Any],
    request: Dict[str, Any],
    *,
    tick: Optional[int] = None,
    origin_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """领件窗口办理领取。

    必须同时具备：本柜清验过的原件编号、现场领件人（与具名单一致）、
    旧收条（签名可验且指向本案/本件）；并且本站确有当前承担资格、
    手中确有该件、该案未交过。全部满足才签一次领取回执。
    """
    tick = int(state["clock"]["tick"] if tick is None else tick)
    case_id = str(request.get("case_id") or "")
    item_no = str(request.get("item_no") or "")
    on_site_recipient = str(request.get("recipient") or "")
    old_receipt = request.get("old_receipt")
    if not case_id or not item_no or not on_site_recipient or not isinstance(old_receipt, dict):
        raise HandoverError("领取请求必须包含 case_id、item_no、recipient 与旧收条 old_receipt")

    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"领件窗口没有案号 {case_id} 的交割记录：无权收单")

    # 幂等找回：已经签过一次，就找回已签收条，绝不再耗同编号另一份。
    prior_id = case.get("pickup_receipt_id")
    if prior_id and prior_id in state.get("pickup_records", {}):
        record = state["pickup_records"][prior_id]
        add_event(
            store, state, "pickup_replay",
            f"案 {case_id} 领取答复曾丢失：找回已签收条 {prior_id}，不重复交付。",
            case_id=case_id,
            pickup_receipt_id=prior_id,
        )
        _save_state(store, state)
        return {"already_picked": True, "pickup_receipt": record}

    if case["receiving_station"] != state["station_id"]:
        raise HandoverError(f"本案承担站是 {case['receiving_station']}，本窗口 {state['station_id']} 无承担资格")

    schedule = state["schedules"].get(case_id)
    # 常规领取必须在承接窗口内；但若该案已在窗口外凭可核验未交证/实物证明
    # 完成补交割（claimed_proof），签领走遗留核验通道，仍做全部三要素与
    # 唯一交割校验，只是不再受预切窗口限制。
    legacy_proof_path = case.get("state") == "claimed_proof"
    if schedule is not None and not legacy_proof_path:
        require_window(schedule, state["station_id"], tick, "办理领取")

    basis = state.get("basis", {}).get(case.get("basis_id"))
    if basis is None:
        raise HandoverError(f"案 {case_id} 缺少有效的交割依据，不能领取")

    # 1) 本柜清验过的原件编号。
    item = state["items"].get(item_no)
    if item is None or item.get("case_id") != case_id:
        raise HandoverError(f"原件编号 {item_no} 不是本柜清验登记的本案原件")
    if case.get("item_no") != item_no or basis.get("item_no") != item_no:
        raise HandoverError("请求原件编号与交割依据/台账编号不一致")
    if item.get("custody") != ITEM_IN_TRANSFER or item.get("custody_station") != state["station_id"]:
        raise HandoverError(
            f"本柜手中确无该件（当前保管状态={item.get('custody')} @ {item.get('custody_station')}）；"
            "不能凭空领取"
        )

    # 2) 现场领件人必须就是具名单指定人；换了人（如重启新版后改单）一律不收。
    designated = basis["承办身份"]["designated_recipient"]
    reservation = state["reservations"].get(case_id, {})
    reserved_recipient = reservation.get("designated_recipient", designated)
    if on_site_recipient != designated or on_site_recipient != reserved_recipient:
        raise HandoverError(
            f"现场领件人 {on_site_recipient!r} 与具名单指定领件人 {reserved_recipient!r} 不符；"
            "领取身份已在交割依据中绑定，不能沿旧依据为另一人收单"
        )

    # 领取截止拍。
    deadline = int(reservation.get("deadline_tick", basis["承办身份"]["recipient_deadline_tick"]))
    if tick > deadline:
        raise WindowClosedError(
            f"第 {tick} 拍已过领取截止第 {deadline} 拍；领件窗口不能再签领"
        )

    # 3) 旧收条：签名、案号、原件编号、领件人、截止拍全部对得上。
    case_origin = case["origin_station"]
    receipt_secret = origin_secret or state.get("peer_secrets", {}).get(case_origin)
    if not receipt_secret:
        raise HandoverError(f"缺少发单站 {case_origin} 的验签密钥，无法核验旧收条")
    _verify_signed(receipt_secret, old_receipt, what="旧收条")
    if old_receipt.get("schema") != "museum-old-receipt/v2":
        raise HandoverError("旧收条 schema 不符")
    if old_receipt.get("case_id") != case_id:
        raise HandoverError("旧收条案号与请求案号不一致")
    if old_receipt.get("item_no") != item_no:
        raise HandoverError("旧收条原件编号与请求编号不一致；不能用另一份同编号影印件")
    if old_receipt.get("designated_recipient") != on_site_recipient:
        raise HandoverError("旧收条指定领件人与现场领件人不一致")
    if int(old_receipt.get("deadline_tick", -1)) != deadline:
        raise HandoverError("旧收条领取截止拍与具名单不一致")
    registered_old = state["old_receipts"].get(old_receipt["receipt_id"])
    if registered_old is not None and registered_old.get("signature") != old_receipt.get("signature"):
        raise HandoverError("旧收条与本站登记的原件收条签名不一致")

    # 唯一交割闸门：状态必须是已接手未领取，或已凭证明补交割待签领。
    if case["state"] not in ("handed_over", "claimed_proof"):
        raise HandoverError(f"案 {case_id} 当前状态 {case['state']}，不能再签一次领走")

    seq = int(state.get("next_receipt_seq", 1))
    receipt = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-pickup-receipt/v2",
            "receipt_id": f"PICK-{state['station_id']}-{seq:04d}",
            "case_id": case_id,
            "item_no": item_no,
            "batch_id": item.get("batch_id"),
            "pickup_station": state["station_id"],
            "on_site_recipient": on_site_recipient,
            "designated_recipient": designated,
            "old_receipt_id": old_receipt["receipt_id"],
            "basis_id": basis["basis_id"],
            "signed_tick": tick,
            "signed_at": utc_now(),
            "one_time_delivery": True,
        },
    )
    state["next_receipt_seq"] = seq + 1
    state["pickup_records"][receipt["receipt_id"]] = receipt
    case["pickup_receipt_id"] = receipt["receipt_id"]
    case["state"] = "picked_up"
    case["picked_tick"] = tick
    item["custody"] = ITEM_PICKED_UP
    item["custody_station"] = on_site_recipient
    item["movements"].append({"at_tick": tick, "action": "picked_up", "receipt_id": receipt["receipt_id"]})

    add_event(
        store, state, "pickup_signed",
        f"领件窗口 {state['station_id']} 核验原件 {item_no}、现场领件人 {on_site_recipient} "
        f"与旧收条 {old_receipt['receipt_id']} 通过，签发领取回执 {receipt['receipt_id']}；"
        "该件唯一交割完成，此后同案重放只找回此条。",
        case_id=case_id,
        item_no=item_no,
        recipient=on_site_recipient,
        pickup_receipt_id=receipt["receipt_id"],
        old_receipt_id=old_receipt["receipt_id"],
        tick=tick,
    )
    _save_state(store, state)
    return {"already_picked": False, "pickup_receipt": receipt}


def resend_pickup_receipt(
    store: Store, state: Dict[str, Any], *, case_id: str
) -> Dict[str, Any]:
    """请求答复半途丢失后，找回已签收条（不重新交付）。"""
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"没有案 {case_id}")
    pid = case.get("pickup_receipt_id")
    if not pid or pid not in state.get("pickup_records", {}):
        raise HandoverError(f"案 {case_id} 尚无已签发的领取回执")
    receipt = state["pickup_records"][pid]
    add_event(
        store, state, "pickup_receipt_resent",
        f"答复丢失后重发案 {case_id} 的已签收条 {pid}；物件状态保持已领走。",
        case_id=case_id,
        pickup_receipt_id=pid,
    )
    _save_state(store, state)
    return receipt


# ---------------------------------------------------------------------------
# 联单丢失后的遗留核验：未交证 / 实物保管证明 / 留案
# ---------------------------------------------------------------------------

def issue_nondelivery_cert(
    store: Store, state: Dict[str, Any], *, case_id: str, tick: Optional[int] = None,
    actor: str = "origin-desk",
) -> Dict[str, Any]:
    """移出方在自己末拍之后出具“可核验的未交证”。

    只有持久台账证明：已封存办理权、但从未导出/完成移交、物件仍在本站
    候用区，才能出具。候办通知、口头说明不算。
    """
    tick = int(state["clock"]["tick"] if tick is None else tick)
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"案 {case_id} 不存在")
    if case["origin_station"] != state["station_id"]:
        raise HandoverError(f"本站不是案 {case_id} 的移出方")
    item = state["items"].get(case["item_no"])
    # 只有本站台账显示已经完成移交/领取/补交割，才不能出未交证。
    # 联单“已导出但在途丢失、承接站从未导入”仍是原站未交——这正是未交证
    # 要覆盖的情境；是否真未交以封存状态 + 物件仍在本站候用区为准。
    if case.get("state") in ("handed_over", "picked_up", "claimed_proof"):
        raise HandoverError(
            f"案 {case_id} 在本站台账中已是 {case.get('state')}，不能出具未交证；"
            "应找回交割或领取回执"
        )
    if not case.get("sealed"):
        raise HandoverError("案尚未封存；未交证必须建立在已封住办理权的记录上")
    if item is None or item.get("custody") != ITEM_HELD_BY_ORIGIN:
        raise HandoverError("实物保管台账不支持‘仍在移出方’，不能出具未交证")

    pouch_exported = any(
        e.get("kind") == "pouch_exported"
        and e.get("details", {}).get("case_id") == case_id
        for e in state.get("events", [])
    )
    attestation = (
        "本柜持久台账与审计日志证明：该案办理权已封存，原件仍在本柜候用区；"
        + ("签名联单曾导出但在途遗失、两站间无承接导入/交付记录；" if pouch_exported
           else "联单未导出、两站间无移交记录；")
        + "本证可由承接站验签核验。"
    )
    cert = _new_signed(
        state["station_secret"],
        {
            "schema": "museum-nondelivery-cert/v2",
            "cert_id": f"ND-{case_id}",
            "case_id": case_id,
            "item_no": case["item_no"],
            "issuing_station": state["station_id"],
            "seal_id": case.get("seal_id"),
            "sealed_tick": case.get("sealed_tick"),
            "pouch_exported_but_lost": bool(pouch_exported),
            "issued_tick": tick,
            "issued_at": utc_now(),
            "issued_by": actor,
            "attestation": attestation,
            "physical_custody": {
                "item_no": case["item_no"],
                "custody_station": state["station_id"],
                "custody_status": ITEM_HELD_BY_ORIGIN,
                "movements": item.get("movements", []),
            },
        },
    )
    state["nondelivery_certs"][case_id] = cert
    add_event(
        store, state, "nondelivery_cert_issued",
        f"移出方为案 {case_id} 出具可核验未交证 {cert['cert_id']}；"
        "承接站可凭此或实物保管证明补交割，否则留案。",
        case_id=case_id,
        cert_id=cert["cert_id"],
        tick=tick,
    )
    _save_state(store, state)
    return cert


def claim_with_proof(
    store: Store,
    state: Dict[str, Any],
    *,
    case_id: str,
    proof: Dict[str, Any],
    proof_kind: str,
    tick: Optional[int] = None,
    peer_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """承接站在联单丢失后凭可核验证明补交割/认领。

    proof_kind:
      - ``nondelivery_cert``：移出方签名的未交证（物件仍在原站，需实物随证）；
      - ``physical_custody``：本柜清验过的实物保管证明（物件实际已在本柜）；
      - ``pickup_receipt``：已签收条（答复丢失场景，直接找回）。
    候办通知（pending_notice）不是合法 proof_kind，调用方应改用 retain_case。
    """
    tick = int(state["clock"]["tick"] if tick is None else tick)
    case = state["cases"].get(case_id)
    if case is None:
        raise HandoverError(f"本站没有案 {case_id} 台账，无法凭证明认领")

    if proof_kind == "pickup_receipt":
        pid = proof.get("receipt_id")
        stored = state.get("pickup_records", {}).get(pid)
        if stored is None:
            raise HandoverError("已签收条在本站台账中核验不到")
        from ..security import verify_signature as _verify_sig

        if not _verify_sig(state["station_secret"], proof):
            raise HandoverError("已签收条签名无效")
        return resend_pickup_receipt(store, state, case_id=case_id)

    if proof_kind == "nondelivery_cert":
        origin = case["origin_station"]
        cert_secret = peer_secret or state.get("peer_secrets", {}).get(origin)
        if not cert_secret:
            raise HandoverError(f"缺少移出方 {origin} 的验签密钥，无法核验未交证")
        _verify_signed(cert_secret, proof, what="未交证")
        if proof.get("case_id") != case_id or proof.get("schema") != "museum-nondelivery-cert/v2":
            raise HandoverError("未交证案号/schema 不符")
        if proof.get("item_no") != case["item_no"]:
            raise HandoverError("未交证原件编号不符")
        # 未交证证明原站未交：物件必须随证实物移交到本柜，或本柜已有实物保管记录。
        item = state["items"].get(case["item_no"])
        physical_here = item is not None and item.get("custody_station") == state["station_id"] and item.get("custody") == ITEM_IN_TRANSFER
        if not physical_here:
            raise HandoverError(
                "未交证只证明原站未交；还须有随证到达的实物或本柜实物保管记录，"
                "不能凭一纸未交证把不存在于本柜的件签走"
            )
        case["state"] = "claimed_proof"
        case["proof_kind"] = "nondelivery_cert"
        case["proof_id"] = proof.get("cert_id")
        case["claimed_tick"] = tick
        item["movements"].append({"at_tick": tick, "action": "claimed_with_nondelivery_cert", "cert_id": proof.get("cert_id")})
        add_event(store, state, "claim_with_nondelivery",
                  f"案 {case_id} 凭可核验未交证 {proof.get('cert_id')} 与实物保管完成补交割。",
                  case_id=case_id, proof_id=proof.get("cert_id"), tick=tick)
        _save_state(store, state)
        return case

    if proof_kind == "physical_custody":
        item_no = proof.get("item_no")
        item = state["items"].get(item_no)
        if item is None or item.get("case_id") != case_id:
            raise HandoverError("实物保管证明对应的原件不在本柜清验台账")
        if item.get("custody_station") != state["station_id"] or item.get("custody") not in (
            ITEM_IN_TRANSFER, ITEM_HELD_BY_ORIGIN
        ):
            raise HandoverError("实物保管证明与本柜保管状态不符")
        _verify_signed(state["station_secret"], proof, what="实物保管证明")
        case["state"] = "claimed_proof"
        case["proof_kind"] = "physical_custody"
        case["proof_id"] = proof.get("custody_cert_id")
        case["claimed_tick"] = tick
        if item.get("custody") == ITEM_HELD_BY_ORIGIN:
            item["custody"] = ITEM_IN_TRANSFER
            item["custody_station"] = state["station_id"]
        item["movements"].append({"at_tick": tick, "action": "claimed_with_physical_proof"})
        add_event(store, state, "claim_with_physical",
                  f"案 {case_id} 凭本柜清验实物保管证明完成补交割。",
                  case_id=case_id, tick=tick)
        _save_state(store, state)
        return case

    raise HandoverError(
        f"未知证明类型 {proof_kind!r}；候办通知不算已交，不能作为交割证明"
    )


def retain_case(
    store: Store, state: Dict[str, Any], *, case_id: str, reason: str, tick: Optional[int] = None
) -> Dict[str, Any]:
    """前站末拍已办却失了联单，又拿不出可核未交证/实物证明：留案。

    承接站可能从未收到联单、本地没有该案台账；此时仍登记一条“仅据候办
    通知/现场陈述”的留案记录，等待可核验证明，绝不据此交付。
    """
    tick = int(state["clock"]["tick"] if tick is None else tick)
    case = state["cases"].get(case_id)
    if case is None:
        case = {
            "case_id": case_id,
            "item_no": None,
            "origin_station": None,
            "receiving_station": state["station_id"],
            "state": "retained",
            "basis_id": None,
            "sealed": False,
            "pickup_receipt_id": None,
            "created_at": utc_now(),
            "unknown_to_station": True,
        }
        state["cases"][case_id] = case
    case["state"] = "retained"
    case["retain_reason"] = reason
    case["retained_tick"] = tick
    add_event(
        store, state, "case_retained",
        f"案 {case_id} 留案待核：{reason}（第 {tick} 拍）；候办通知不等于已交，"
        "在拿到可核验未交证或实物保管证明前不得交付。",
        case_id=case_id,
        reason=reason,
        tick=tick,
    )
    _save_state(store, state)
    return case


# ---------------------------------------------------------------------------
# 复查：谁占有办理权、物件现存还是已领走、开机/降级记录
# ---------------------------------------------------------------------------

def authority_at(state: Dict[str, Any], case_id: str, tick: int) -> Dict[str, Any]:
    """纯查询：给定班拍，本案办理权在谁手里、为什么。"""
    schedule = state.get("schedules", {}).get(case_id)
    case = state.get("cases", {}).get(case_id)
    if schedule is None:
        return {"case_id": case_id, "tick": tick, "authority": None, "explanation": "本站无该案排期"}
    result: Dict[str, Any] = {
        "case_id": case_id,
        "tick": tick,
        "schedule": schedule,
        "case_state": (case or {}).get("state"),
    }
    if case and case.get("state") == "picked_up":
        result["authority"] = None
        result["explanation"] = "该案已签一次领走，交割权终结；重放只能找回回执"
        return result
    if case and case.get("sealed") and state["station_id"] == case.get("origin_station"):
        result["authority"] = None
        result["explanation"] = (
            f"移出方 {state['station_id']} 已在第 {case.get('sealed_tick')} 拍封存办理权，"
            "该站此后无权交付"
        )
        return result
    for station_id, role in (
        (schedule["origin_station"], "origin"),
        (schedule["receiving_station"], "receiving"),
    ):
        w = schedule["origin_window"] if role == "origin" else schedule["receiving_window"]
        if int(w["start"]) <= tick <= int(w["end"]):
            result["authority"] = station_id
            result["role"] = role
            result["window"] = w
            result["explanation"] = f"第 {tick} 拍办理权属于 {station_id}（{role} 窗口 {w}）"
            return result
    # 不在任何窗口：解释最近/下一窗口。
    ow, rw = schedule["origin_window"], schedule["receiving_window"]
    if tick < int(ow["start"]):
        result["explanation"] = f"尚未到移出方窗口（起点第 {ow['start']} 拍）；不能提前接班"
    elif tick > int(rw["end"]):
        result["explanation"] = f"两站窗口均已结束（承接截止第 {rw['end']} 拍）；只能走遗留证明核验"
    else:
        result["explanation"] = (
            f"处于两窗之间的空档（移出止于第 {ow['end']} 拍，承接始于第 {rw['start']} 拍）；"
            "此时两站均无新办理权，联单应已离线携行"
        )
    result["authority"] = None
    return result


def inspect_station(
    store: Store, state: Dict[str, Any], *, case_id: Optional[str] = None, tick: Optional[int] = None
) -> Dict[str, Any]:
    """汇总本站视角：班钟、能力、各案办理权与物件保管、近期审计。"""
    tick = int(state["clock"]["tick"] if tick is None else tick)
    cases = []
    for cid, case in state.get("cases", {}).items():
        if case_id and cid != case_id:
            continue
        item = state.get("items", {}).get(case.get("item_no"), {})
        cases.append(
            {
                "case_id": cid,
                "state": case.get("state"),
                "origin_station": case.get("origin_station"),
                "receiving_station": case.get("receiving_station"),
                "item_no": case.get("item_no"),
                "item_custody": item.get("custody"),
                "item_custody_station": item.get("custody_station"),
                "basis_id": case.get("basis_id"),
                "pickup_receipt_id": case.get("pickup_receipt_id"),
                "authority_now": authority_at(state, cid, tick),
            }
        )
    recent_events = [
        {"seq": e.get("seq"), "shift": e.get("shift"), "kind": e.get("kind"), "message": e.get("message")}
        for e in state.get("events", [])[-12:]
    ]
    return {
        "station_id": state["station_id"],
        "label": state.get("label"),
        "method": state.get("method"),
        "tick": tick,
        "capabilities": [
            {
                "capability_id": c["capability_id"],
                "transfer_class": c.get("transfer_class"),
                "machine": c.get("machine"),
                "component_path": c.get("component_path"),
                "generation": c.get("generation"),
                "status": c.get("status"),
            }
            for c in state.get("capabilities", {}).values()
        ],
        "cases": cases,
        "items": list(state.get("items", {}).values()),
        "pickup_receipts": list(state.get("pickup_records", {}).values()),
        "recent_events": recent_events,
    }
