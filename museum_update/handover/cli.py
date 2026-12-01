"""``python -m museum_update handover ...`` 的命令行入口。

与馆内更新控制器共用 :class:`museum_update.store.Store` 的持久 JSON/JSONL
约定；每个馆站一个状态目录，馆际柜一个独立目录。跨站验签密钥通过
``keyring`` 导出的密钥环文件传递（离线演练的信任装配）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..errors import CtlError
from ..store import Store
from . import domain


def _load_json(path: str) -> Dict[str, Any]:
    p = Path(path)
    try:
        value = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CtlError(f"输入文件不存在: {p}") from exc
    except json.JSONDecodeError as exc:
        raise CtlError(f"输入 JSON 无效 {p}: {exc}") from exc
    if not isinstance(value, dict):
        raise CtlError(f"输入文件顶层必须是 JSON 对象: {p}")
    return value


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _store(args: argparse.Namespace) -> Store:
    return Store(args.state_dir)


def _state(args: argparse.Namespace) -> Dict[str, Any]:
    try:
        return _store(args).load()
    except FileNotFoundError as exc:
        raise CtlError(str(exc)) from exc


def _bureau_store(args: argparse.Namespace) -> Store:
    if args.bureau_dir:
        bureau_dir = args.bureau_dir
    elif args.state_dir:
        bureau_dir = str(Path(args.state_dir).parent / "bureau")
    else:
        bureau_dir = str(Path.cwd() / "bureau")
    return Store(bureau_dir)


def _bureau_state(args: argparse.Namespace) -> Dict[str, Any]:
    try:
        return _bureau_store(args).load()
    except FileNotFoundError as exc:
        raise CtlError(
            f"馆际柜状态未初始化: {_bureau_store(args).state_path}；请先 handover bureau-init"
        ) from exc


def _keyring(args: argparse.Namespace) -> Dict[str, str]:
    if not getattr(args, "keyring", None):
        return {}
    return _load_json(args.keyring).get("peer_secrets", {})


def _peer_secret(args: argparse.Namespace, station_id: str) -> Optional[str]:
    return _keyring(args).get(station_id)


def _controller_state(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        raise CtlError("出具依据需要 --controller-state 指向发单站馆内终端控制器状态目录")
    controller_path = Path(path) / "controller-state.json"
    if not controller_path.is_file():
        raise CtlError(f"找不到馆内控制器状态: {controller_path}")
    return json.loads(controller_path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 命令实现
# ---------------------------------------------------------------------------

def cmd_bureau_init(args: argparse.Namespace) -> int:
    bureau_dir = args.bureau_dir or str(Path.cwd() / "bureau")
    state = domain.bureau_init(bureau_dir, force=args.force)
    print(f"🏛️ 馆际柜已启用交割办法二：{state['method']}（两站预切互不相交时段）")
    print(f"   状态: {Store(bureau_dir).state_path}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    bureau_dir = args.bureau_dir or str(Path(args.state_dir or Path.cwd() / "state").parent / "bureau")
    state = domain.init_station(
        args.state_dir,
        station_id=args.station,
        label=args.label or args.station,
        bureau_dir=bureau_dir,
        force=args.force,
    )
    print(f"🏛️ 站点 {state['station_id']}（{state['label']}）移交终端已初始化，班钟=第 0 拍")
    print(f"   状态: {Store(args.state_dir).state_path}")
    return 0


def cmd_tick(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    tick = domain.advance_tick(store, state, by=args.by, tick=args.to)
    if args.json:
        _print_json({"station": state["station_id"], "tick": tick})
    else:
        print(f"🕘 {state['station_id']} 对齐班钟到第 {tick} 拍")
    return 0


def cmd_keyring(args: argparse.Namespace) -> int:
    """汇总各站 HMAC 密钥为密钥环，供离线联单/旧收条跨站验签。"""
    stations: Dict[str, str] = {}
    for d in args.station_dir:
        st = Store(d).load()
        stations[st["station_id"]] = st["station_secret"]
    ring = {"schema": "museum-handover-keyring/v2", "peer_secrets": stations}
    if args.out:
        Path(args.out).write_text(
            json.dumps(ring, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"🔑 密钥环已写出: {args.out}（含 {', '.join(sorted(stations))}）")
    else:
        _print_json(ring)
    return 0


def cmd_capability_grant(args: argparse.Namespace) -> int:
    bs = _bureau_store(args)
    bureau = bs.load()
    cap = domain.grant_capability(
        bureau,
        capability_id=args.capability_id,
        transfer_class=args.transfer_class,
        machine=args.machine,
        component_path=args.component_path,
        component_digest=args.component_digest,
        set_digest=args.set_digest,
        generation=args.generation,
        granted_by=args.by,
    )
    bs.save(bureau)
    if args.json:
        _print_json(cap)
    else:
        print(f"✅ 馆际柜签发移交能力 {cap['capability_id']}：{cap['transfer_class']} @ {cap['machine']} "
              f"{cap['component_path']}（第{cap['generation']}代）")
    return 0


def cmd_capability_register(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    cap_doc = _load_json(args.capability)
    cap = domain.register_capability(store, state, cap_doc)
    if args.json:
        _print_json(cap)
    else:
        print(f"✅ {state['station_id']} 已登记并验签能力 {cap['capability_id']}")
    return 0


def cmd_capability_revoke(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    cap = domain.revoke_capability(store, state, args.capability_id, by=args.by, reason=args.reason)
    if args.json:
        _print_json(cap)
    else:
        print(f"⛔ 能力 {args.capability_id} 已在 {state['station_id']} 撤销：{args.reason}")
    return 0


def cmd_schedule_add(args: argparse.Namespace) -> int:
    bs = _bureau_store(args)
    bureau = bs.load()
    schedule = domain.add_schedule(
        bs,
        bureau,
        case_id=args.case_id,
        origin_station=args.origin,
        receiving_station=args.receiving,
        origin_window={"start": args.origin_start, "end": args.origin_end},
        receiving_window={"start": args.recv_start, "end": args.recv_end},
        note=args.note or "",
    )
    if args.json:
        _print_json(schedule)
    else:
        print(
            f"🗓️ 排期 {args.case_id}: {args.origin} 班[{args.origin_start},{args.origin_end}] → "
            f"{args.receiving} 班[{args.recv_start},{args.recv_end}]（互不相交）"
        )
    return 0


def cmd_schedule_attach(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    schedule = _load_json(args.schedule)
    out = domain.attach_schedule_to_station(store, state, schedule)
    print(f"🗓️ {state['station_id']} 已持有案 {out['case_id']} 的时段副本")
    return 0


def cmd_reservation_add(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    reservation = _load_json(args.input) if args.input else {
        "case_id": args.case_id,
        "item_no": args.item_no,
        "batch_id": args.batch_id,
        "title": args.title,
        "designated_recipient": args.recipient,
        "deadline_tick": args.deadline,
        "receiving_station": args.receiving,
        "item_digest": args.item_digest,
        "note": args.note or "",
    }
    result = domain.add_reservation(store, state, reservation)
    if args.json:
        _print_json(result)
    else:
        print(f"📋 具名单 {result['reservation']['case_id']} 已登记；旧收条 {result['old_receipt']['receipt_id']} 已签")
        print(f"   原件 {result['reservation']['item_no']}（每批仅此一份）；指定领件人={result['reservation']['designated_recipient']}")
    return 0


def cmd_basis_issue(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    controller = _controller_state(args.controller_state)
    basis = domain.issue_basis(
        store,
        state,
        case_id=args.case_id,
        capability_id=args.capability_id,
        controller_state=controller,
        tick=args.tick,
        actor=args.actor,
    )
    if args.json:
        _print_json(basis)
    else:
        print(f"📜 交割依据 {basis['basis_id']} 已出具：案 {args.case_id}")
        print(f"   承担站={basis['receiving_station']}；有效时段=移出{basis['valid_window']['origin']} "
              f"承接{basis['valid_window']['receiving']}；承办={basis['承办身份']['issuing_desk']}")
    return 0


def cmd_seal(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    seal = domain.seal_case(store, state, case_id=args.case_id, tick=args.tick, actor=args.actor)
    if args.json:
        _print_json(seal)
    else:
        print(f"🔒 {state['station_id']} 已封存案 {args.case_id} 的办理权（{seal['seal_id']} @ 第{seal['sealed_tick']}拍）")
    return 0


def cmd_pouch_export(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    pouch = domain.export_pouch(store, state, case_id=args.case_id)
    if args.out:
        Path(args.out).write_text(
            json.dumps(pouch, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"📦 联单已导出: {args.out}（{pouch['pouch_id']}）")
    else:
        _print_json(pouch)
    return 0


def cmd_pouch_import(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    pouch = _load_json(args.pouch)
    case = domain.import_pouch(
        store, state, pouch, tick=args.tick,
        peer_secret=_peer_secret(args, pouch.get("origin_station", "")),
    )
    if args.json:
        _print_json(case)
    else:
        print(f"📥 {state['station_id']} 已核验联单并接手案 {case['case_id']}，状态={case['state']}")
    return 0


def cmd_pickup(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    request = _load_json(args.input) if args.input else {
        "case_id": args.case_id,
        "item_no": args.item_no,
        "recipient": args.recipient,
        "old_receipt": _load_json(args.old_receipt) if args.old_receipt else None,
    }
    origin = state["cases"].get(request.get("case_id", ""), {}).get("origin_station")
    result = domain.pickup(
        store, state, request, tick=args.tick,
        origin_secret=_peer_secret(args, origin or ""),
    )
    r = result["pickup_receipt"]
    if args.json:
        _print_json(result)
    elif result.get("already_picked"):
        print(f"♻️ 该案此前已签领，找回已签收条 {r['receipt_id']}（不重复交付）")
    else:
        print(f"✅ 领件窗口核验三要素通过，签发领取回执 {r['receipt_id']}；原件 {r['item_no']} 已交 {r['on_site_recipient']}")
    return 0


def cmd_receipt_resend(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    receipt = domain.resend_pickup_receipt(store, state, case_id=args.case_id)
    if args.json:
        _print_json(receipt)
    else:
        print(f"🧾 已找回并重发签收条 {receipt['receipt_id']}（案 {args.case_id}，物件已领走）")
    return 0


def cmd_nondelivery_cert(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    cert = domain.issue_nondelivery_cert(
        store, state, case_id=args.case_id, tick=args.tick, actor=args.by
    )
    print(f"📄 未交证 {cert['cert_id']} 已出具：{cert['item_no']} 仍在 {cert['issuing_station']} 候用区")
    if args.out:
        Path(args.out).write_text(
            json.dumps(cert, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.json or not args.out:
        _print_json(cert)
    return 0


def cmd_claim(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    proof = _load_json(args.proof)
    origin = state["cases"].get(args.case_id, {}).get("origin_station")
    case = domain.claim_with_proof(
        store, state, case_id=args.case_id, proof=proof, proof_kind=args.kind,
        tick=args.tick, peer_secret=_peer_secret(args, origin or ""),
    )
    if args.json:
        _print_json(case)
    else:
        print(f"🤝 案 {args.case_id} 凭 {args.kind} 完成补交割，状态={case['state']}")
    return 0


def cmd_retain(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    case = domain.retain_case(store, state, case_id=args.case_id, reason=args.reason, tick=args.tick)
    if args.json:
        _print_json(case)
    else:
        print(f"🗄️ 案 {args.case_id} 已留案待核：{args.reason}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    store = _store(args)
    state = store.load()
    report = domain.inspect_station(store, state, case_id=args.case_id, tick=args.tick)
    if args.json:
        _print_json(report)
        return 0
    print(f"== {report['label']}（{report['station_id']}）班钟第 {report['tick']} 拍 / 办法 {report['method']} ==")
    print("移交能力:")
    for c in report["capabilities"]:
        print(f"  - {c['capability_id']} {c['transfer_class']} @ {c['machine']} {c['component_path']} "
              f"第{c['generation']}代 [{c['status']}]")
    if not report["capabilities"]:
        print("  - 无")
    print("案件与办理权:")
    for c in report["cases"]:
        a = c["authority_now"]
        print(f"  - {c['case_id']} [{c['state']}] 件={c['item_no']} 保管={c['item_custody']}@{c['item_custody_station']}")
        print(f"      办理权@{a.get('tick')}拍: {a.get('authority') or '无'} — {a.get('explanation')}")
    print("最近审计:")
    for e in report["recent_events"][-8:]:
        print(f"  #{e['seq']} 班{e['shift']} [{e['kind']}] {e['message']}")
    return 0


# ---------------------------------------------------------------------------
# 参数解析
# ---------------------------------------------------------------------------

def build_handover_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="museum_update handover",
        description="馆际移交：两馆预切互不相交时段的唯一影印件交割（办法二）",
    )
    # 公共参数放在每个子命令上，因此 `handover --state-dir X ...` 与
    # `handover <cmd> --state-dir X` 两种位置都能解析（主 CLI 路由时
    # 全局参数出现在 handover 之后）。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--state-dir", default=None, help="本站持久状态目录")
    common.add_argument("--bureau-dir", default=None, help="馆际柜状态目录（默认 <state-dir>../bureau）")
    common.add_argument("--keyring", default=None, help="跨站 HMAC 密钥环 JSON（keyring 命令生成）")
    sub = parser.add_subparsers(dest="handover_command", required=True)
    original_add_parser = sub.add_parser

    def sp(name: str, help_: str) -> argparse.ArgumentParser:
        return original_add_parser(name, help=help_, parents=[common])

    p = sp("bureau-init", "初始化馆际柜（授权与排期的信任根）")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_bureau_init)

    p = sp("init", "初始化一个馆站的移交终端状态")
    p.add_argument("station", help="站号，如 WEST / EAST")
    p.add_argument("--label", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sp("tick", "推进/设定本站对齐班钟")
    p.add_argument("--by", type=int, default=1)
    p.add_argument("--to", type=int, default=None, help="直接设定到指定班拍（演练用，不可回拨）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_tick)

    p = sp("keyring", "汇总各站密钥环")
    p.add_argument("--station-dir", action="append", required=True, help="站点状态目录，可重复")
    p.add_argument("--out", default=None, help="写出密钥环文件；缺省打印 JSON")
    p.set_defaults(func=cmd_keyring)

    p = sp("capability-grant", "馆际柜签发组件移交能力")
    p.add_argument("--capability-id", default=None)
    p.add_argument("--transfer-class", required=True, help="移交类别，如 photocopy-handover")
    p.add_argument("--machine", required=True, help="承担组件的真机号，如 M1")
    p.add_argument("--component-path", required=True)
    p.add_argument("--component-digest", required=True)
    p.add_argument("--set-digest", required=True)
    p.add_argument("--generation", type=int, required=True)
    p.add_argument("--by", default="bureau-registry")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_capability_grant)

    p = sp("capability-register", "站点登记并验签能力文书")
    p.add_argument("capability", help="能力 JSON 文件（capability-grant --json 的输出）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_capability_register)

    p = sp("capability-revoke", "站点撤销/降级某移交能力")
    p.add_argument("capability_id")
    p.add_argument("--by", default="station-desk")
    p.add_argument("--reason", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_capability_revoke)

    p = sp("schedule-add", "馆际柜为一案预切两站互不相交时段")
    p.add_argument("--case-id", required=True)
    p.add_argument("--origin", required=True)
    p.add_argument("--receiving", required=True)
    p.add_argument("--origin-start", type=int, required=True)
    p.add_argument("--origin-end", type=int, required=True)
    p.add_argument("--recv-start", type=int, required=True)
    p.add_argument("--recv-end", type=int, required=True)
    p.add_argument("--note", default="")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_schedule_add)

    p = sp("schedule-attach", "把馆际柜排期副本装入站点")
    p.add_argument("schedule", help="schedule-add --json 输出的排期 JSON")
    p.set_defaults(func=cmd_schedule_attach)

    p = sp("reservation-add", "登记预约方具名单并签发旧收条")
    p.add_argument("--input", help="具名单 JSON；提供后忽略下面的字段参数")
    p.add_argument("--case-id")
    p.add_argument("--item-no")
    p.add_argument("--batch-id", default="BATCH-1")
    p.add_argument("--title", default="影印件")
    p.add_argument("--recipient")
    p.add_argument("--deadline", type=int)
    p.add_argument("--receiving", default=None)
    p.add_argument("--item-digest", default=None)
    p.add_argument("--note", default="")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_reservation_add)

    p = sp("basis-issue", "发单站凭真机接班凭据与获准能力出具交割依据")
    p.add_argument("--case-id", required=True)
    p.add_argument("--capability-id", required=True)
    p.add_argument("--controller-state", required=True, help="发单站馆内控制器状态目录")
    p.add_argument("--tick", type=int, default=None, help="演练班拍；缺省用本站班钟")
    p.add_argument("--actor", default="origin-desk")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_basis_issue)

    p = sp("seal", "移出方封存自己的办理权")
    p.add_argument("--case-id", required=True)
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--actor", default="origin-desk")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_seal)

    p = sp("pouch-export", "导出含依据/封存/名单/旧收条的签名联单")
    p.add_argument("--case-id", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pouch_export)

    p = sp("pouch-import", "承接站核验联单并接手")
    p.add_argument("pouch", help="联单 JSON 文件")
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pouch_import)

    p = sp("pickup", "领件窗口凭原件编号+现场领件人+旧收条签一次领走")
    p.add_argument("--input", help="领取请求 JSON（含 old_receipt 对象）")
    p.add_argument("--case-id")
    p.add_argument("--item-no")
    p.add_argument("--recipient")
    p.add_argument("--old-receipt", help="旧收条 JSON 文件")
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pickup)

    p = sp("receipt-resend", "答复丢失后找回已签收条")
    p.add_argument("--case-id", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_receipt_resend)

    p = sp("nondelivery-cert", "移出方出具可核验未交证")
    p.add_argument("--case-id", required=True)
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--by", default="origin-desk")
    p.add_argument("--out", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_nondelivery_cert)

    p = sp("claim", "联单丢失后凭未交证/实物保管证明补交割")
    p.add_argument("--case-id", required=True)
    p.add_argument("--proof", required=True, help="证明 JSON 文件")
    p.add_argument("--kind", choices=["nondelivery_cert", "physical_custody", "pickup_receipt"], required=True)
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_claim)

    p = sp("retain", "无可用证明时留案")
    p.add_argument("--case-id", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_retain)

    p = sp("inspect", "复查办理权归属与物件现存/已领走")
    p.add_argument("--case-id", default=None)
    p.add_argument("--tick", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_inspect)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_handover_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "state_dir", None):
        args.state_dir = None  # Store 解析 MUSEUM_STATE_DIR / ./state
    try:
        return int(args.func(args) or 0)
    except domain.WindowClosedError as exc:
        print(f"⏳ 暂不能办理: {exc}", file=sys.stderr)
        if getattr(args, "json", False):
            _print_json({"error": "window_closed", "message": str(exc)})
        return 3
    except CtlError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        if getattr(args, "json", False):
            _print_json({"error": "rejected", "message": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
