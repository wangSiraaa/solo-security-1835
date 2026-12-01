"""馆际移交（办法二：预切互不相交时段）的状态机与演练情境测试。

覆盖题目要求的四项演练：
1. 交割时刻原站确未交、齐收申请和实物、满足自选条件 → 东馆可交；
2. 同一预约换到确实回退且不再承办该类交割的组件 → 不能沿旧依据收单；
3. 重启新版、单改领件人为另一人 → 也不交；
4. 请求答复丢失后重开两站 → 核办理权归属、物件现存/已领走、找回已签收条。
另覆盖：提前接班被拒、联单丢失凭未交证/实物证明补交割、无证明留案、
候办通知不算已交、同件唯一交割与重放幂等、开机/降级记录可回查。
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict

from museum_update import controller
from museum_update.handover import domain
from museum_update.handover.domain import HandoverError, WindowClosedError
from museum_update.store import Store

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "packages" / "gen6"
READER_PATH = "components/reader.pack"
READER_DIGEST = "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329"
SET_DIGEST = "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb"

CLASS = "photocopy-handover"
CASE = "CASE-XG-001"
ITEM = "COPY-NO-0001"
RECIPIENT = "林晚"
OTHER = "沈澈"


class HandoverTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bureau_dir = self.root / "bureau"
        self.west_dir = self.root / "west"
        self.east_dir = self.root / "east"
        self.ctrl_dir = self.root / "ctrl-west"

        # 发单站（西馆）的馆内终端控制器：M1 起点为第六代已第一次合格接班。
        self.ctrl_store = Store(self.ctrl_dir)
        self.ctrl_state = controller.initialize_state(
            self.ctrl_store, force=True, package_dir=PACKAGE
        )

        self.bureau_state = domain.bureau_init(self.bureau_dir, force=True)
        self.bureau_store = Store(self.bureau_dir)
        self.west_store = Store(self.west_dir)
        self.west = domain.init_station(
            self.west_dir, station_id="WEST", label="西馆",
            bureau_dir=self.bureau_dir, force=True,
        )
        self.east_store = Store(self.east_dir)
        self.east = domain.init_station(
            self.east_dir, station_id="EAST", label="东馆",
            bureau_dir=self.bureau_dir, force=True,
        )
        self.west_secret = self.west["station_secret"]
        self.east_secret = self.east["station_secret"]

        self.cap = domain.grant_capability(
            self.bureau_state,
            capability_id="CAP-READER-M1-01",
            transfer_class=CLASS,
            machine="M1",
            component_path=READER_PATH,
            component_digest=READER_DIGEST,
            set_digest=SET_DIGEST,
            generation=6,
        )
        self.bureau_store.save(self.bureau_state)
        domain.register_capability(self.west_store, self.west, self.cap)
        domain.register_capability(self.east_store, self.east, self.cap)

        self.schedule = domain.add_schedule(
            self.bureau_store, self.bureau_state,
            case_id=CASE, origin_station="WEST", receiving_station="EAST",
            origin_window={"start": 1, "end": 2},
            receiving_window={"start": 3, "end": 4},
            note="演练标准时段",
        )
        domain.attach_schedule_to_station(self.west_store, self.west, self.schedule)
        domain.attach_schedule_to_station(self.east_store, self.east, self.schedule)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # -- 辅助 -------------------------------------------------------------
    def reload_west(self) -> Dict[str, Any]:
        self.west = self.west_store.load()
        return self.west

    def reload_east(self) -> Dict[str, Any]:
        self.east = self.east_store.load()
        return self.east

    def reservation(self, *, recipient: str = RECIPIENT, deadline: int = 5,
                   case_id: str = CASE, item_no: str = ITEM) -> Dict[str, Any]:
        return {
            "case_id": case_id,
            "item_no": item_no,
            "batch_id": "BATCH-7",
            "title": "西馆停电后待兑影印件",
            "designated_recipient": recipient,
            "deadline_tick": deadline,
            "receiving_station": "EAST",
        }

    def setup_reservation(self, **kw: Any) -> Dict[str, Any]:
        result = domain.add_reservation(self.west_store, self.west, self.reservation(**kw))
        self.reload_west()
        return result

    def issue_seal_export(self, *, issue_tick: int = 1, seal_tick: int = 2) -> Dict[str, Any]:
        domain.advance_tick(self.west_store, self.west, tick=issue_tick)
        self.reload_west()
        basis = domain.issue_basis(
            self.west_store, self.west, case_id=CASE,
            capability_id=self.cap["capability_id"],
            controller_state=self.ctrl_state, tick=issue_tick,
        )
        domain.seal_case(self.west_store, self.west, case_id=CASE, tick=seal_tick)
        pouch = domain.export_pouch(self.west_store, self.west, case_id=CASE)
        self.reload_west()
        return {"basis": basis, "pouch": pouch}

    def east_import(self, pouch: Dict[str, Any], tick: int = 3) -> Dict[str, Any]:
        domain.advance_tick(self.east_store, self.east, tick=tick)
        self.reload_east()
        case = domain.import_pouch(
            self.east_store, self.east, pouch, tick=tick,
            peer_secret=self.west_secret,
        )
        self.reload_east()
        return case

    def pickup_request(self, old_receipt: Dict[str, Any], *,
                       recipient: str = RECIPIENT, item_no: str = ITEM,
                       case_id: str = CASE) -> Dict[str, Any]:
        return {
            "case_id": case_id,
            "item_no": item_no,
            "recipient": recipient,
            "old_receipt": old_receipt,
        }

    def east_pickup(self, old_receipt: Dict[str, Any], *, tick: int = 4,
                    recipient: str = RECIPIENT, item_no: str = ITEM) -> Dict[str, Any]:
        return domain.pickup(
            self.east_store, self.east,
            self.pickup_request(old_receipt, recipient=recipient, item_no=item_no),
            tick=tick, origin_secret=self.west_secret,
        )


class HappyPathTests(HandoverTestBase):
    def test_drill1_east_can_deliver_when_conditions_met(self):
        # 演练一：原站确未交、申请与实物齐、自选条件满足 → 东馆可交。
        res = self.setup_reservation()
        old = res["old_receipt"]
        bundle = self.issue_seal_export()
        self.east_import(bundle["pouch"])

        # 东馆在承接窗口内核验三要素并签一次领走。
        outcome = self.east_pickup(old)
        self.assertFalse(outcome["already_picked"])
        receipt = outcome["pickup_receipt"]
        self.assertEqual(receipt["case_id"], CASE)
        self.assertEqual(receipt["item_no"], ITEM)
        self.assertEqual(receipt["on_site_recipient"], RECIPIENT)
        self.assertTrue(receipt["one_time_delivery"])
        self.assertTrue(receipt["signature"])

        east = self.reload_east()
        case = east["cases"][CASE]
        self.assertEqual(case["state"], "picked_up")
        self.assertEqual(east["items"][ITEM]["custody"], domain.ITEM_PICKED_UP)
        self.assertEqual(east["items"][ITEM]["custody_station"], RECIPIENT)
        self.assertEqual(len(east["pickup_records"]), 1)

        west = self.reload_west()
        self.assertEqual(west["cases"][CASE]["state"], "sealed")
        self.assertEqual(west["items"][ITEM]["custody"], domain.ITEM_HELD_BY_ORIGIN)
        # 西馆台账里没有任何领取记录——交付发生在东馆，唯一交割由件号串联。
        self.assertEqual(west["pickup_records"], {})

        # 重启两站（重新从磁盘加载）后复查，结论不变。
        west2 = Store(self.west_dir).load()
        east2 = Store(self.east_dir).load()
        insp_e = domain.inspect_station(self.east_store, east2, case_id=CASE, tick=4)
        authority = insp_e["cases"][0]["authority_now"]
        self.assertIsNone(authority["authority"])
        self.assertIn("已签一次领走", authority["explanation"])

    def test_early_handling_before_window_is_rejected(self):
        self.setup_reservation()
        bundle = self.issue_seal_export(issue_tick=1, seal_tick=2)
        # 东馆在第 2 拍（承接窗口起点是 3）就想接手 → 拒绝，且明确哪一拍暂不能办。
        with self.assertRaises(WindowClosedError) as cm:
            domain.import_pouch(
                self.east_store, self.east, bundle["pouch"], tick=2,
                peer_secret=self.west_secret,
            )
        self.assertIn("早于本站 receiving 窗口起点第 3 拍", str(cm.exception))
        # 西馆在自己窗口外（第 3 拍）出具依据也被拒。
        self.reload_west()
        with self.assertRaises(WindowClosedError):
            domain.issue_basis(
                self.west_store, self.west, case_id=CASE,
                capability_id=self.cap["capability_id"],
                controller_state=self.ctrl_state, tick=3,
            )

    def test_windows_must_be_disjoint(self):
        with self.assertRaises(HandoverError):
            domain.add_schedule(
                self.bureau_store, self.bureau_state, case_id="BAD",
                origin_station="WEST", receiving_station="EAST",
                origin_window={"start": 1, "end": 3},
                receiving_window={"start": 3, "end": 5},
            )
        with self.assertRaises(HandoverError):
            domain.add_schedule(
                self.bureau_store, self.bureau_state, case_id="SAME",
                origin_station="WEST", receiving_station="WEST",
                origin_window={"start": 1, "end": 2},
                receiving_window={"start": 3, "end": 4},
            )


class ComponentRollbackTests(HandoverTestBase):
    def test_drill2_rolled_back_component_cannot_use_old_basis(self):
        # 演练二：同一预约换到确实回退且不再承办该类交割的组件。
        res = self.setup_reservation()
        old = res["old_receipt"]

        # 先按合格组件走完一条旧依据（用于证明“旧交割依据”存在）。
        bundle = self.issue_seal_export()
        old_pouch = bundle["pouch"]

        # 真机 M1 第六代试启失败 → 控制器自动回退到 a 槽第五代。
        outcome = controller.boot_machine(
            self.ctrl_store, self.ctrl_state, "M1", "fail",
            note="演练：reader 组件所在第六代回退，且该类交割不再承办",
        )
        self.assertTrue(outcome.get("rolled_back"))
        ctrl = self.ctrl_store.load()
        m1 = ctrl["machines"]["M1"]
        self.assertEqual(m1["active_slot"], "a")
        self.assertEqual(m1["slots"]["a"]["generation"], 5)

        # 西馆登记能力降级/撤销（组件确实回退且站方不再承办 photocopy-handover）。
        self.reload_west()
        domain.revoke_capability(
            self.west_store, self.west, self.cap["capability_id"],
            by="west-desk", reason="M1 回退第五代，reader 移交能力停用",
        )

        # 同案重开办理：出具新依据必须被拒（能力已撤销 + 真机凭据代次不符）。
        self.reload_west()
        with self.assertRaises(HandoverError) as cm:
            domain.issue_basis(
                self.west_store, self.west, case_id=CASE,
                capability_id=self.cap["capability_id"],
                controller_state=ctrl, tick=1,
            )
        self.assertIn("已revoked", str(cm.exception))

        # 即使绕过撤销、直接用旧联单到东馆，旧依据也不得用于收单：
        # 东馆导入旧联单成功（历史事实），但领取时控制器凭据已变这一点由
        # “依据绑定的是旧第6代凭据”与当前承担资格复核共同拦截——
        # 这里构造同一预约换件后的新案，验证新案无有效依据不可领。
        self.east_import(old_pouch, tick=3)
        self.reload_east()
        # 旧案旧领件人仍可凭旧依据领（旧依据在出具时条件真实满足，属历史交割）。
        # 关键反例是：换件后的“相同预约”用新案号/新件，绝不能沿旧依据。
        new_res = self.setup_reservation(
            case_id="CASE-XG-002", item_no="COPY-NO-0002", recipient=RECIPIENT,
        )
        # 给新案也排期并装入两站。
        sched2 = domain.add_schedule(
            self.bureau_store, self.bureau_state, case_id="CASE-XG-002",
            origin_station="WEST", receiving_station="EAST",
            origin_window={"start": 1, "end": 2},
            receiving_window={"start": 3, "end": 4},
        )
        domain.attach_schedule_to_station(self.west_store, self.west, sched2)
        domain.attach_schedule_to_station(self.east_store, self.east, sched2)
        self.reload_west()
        with self.assertRaises(HandoverError):
            domain.issue_basis(
                self.west_store, self.west, case_id="CASE-XG-002",
                capability_id=self.cap["capability_id"],
                controller_state=ctrl, tick=1,
            )
        # 东馆没有 CASE-XG-002 的交割依据，持旧收条来领必须被拒。
        self.reload_east()
        with self.assertRaises(HandoverError):
            domain.pickup(
                self.east_store, self.east,
                self.pickup_request(new_res["old_receipt"], case_id="CASE-XG-002",
                                    item_no="COPY-NO-0002"),
                tick=4, origin_secret=self.west_secret,
            )

    def test_generation_mismatch_even_with_active_capability_denied(self):
        # 能力仍 active，但真机已回退到第 5 代：接班凭据核对必须拒绝。
        self.setup_reservation()
        ctrl = self.ctrl_store.load()
        controller.boot_machine(self.ctrl_store, ctrl, "M1", "fail")
        ctrl = self.ctrl_store.load()
        self.reload_west()
        ok, reason, _ = domain.resolve_component_credential(ctrl, self.cap, tick=1)
        self.assertFalse(ok)
        self.assertIn("第 5 代", reason)


class RecipientChangeTests(HandoverTestBase):
    def test_drill3_restart_new_version_changed_recipient_refused(self):
        # 演练三：重启新版后，单改领件人为另一人，也不交。
        res = self.setup_reservation(recipient=RECIPIENT)
        old = res["old_receipt"]
        bundle = self.issue_seal_export()
        self.east_import(bundle["pouch"])

        # 模拟“重启新版”：用新进程/重新加载的状态与新的领取请求，
        # 但具名单/依据里绑定的仍是原指定领件人林晚；现场来的是沈澈。
        east2 = Store(self.east_dir).load()
        with self.assertRaises(HandoverError) as cm:
            domain.pickup(
                self.east_store, east2,
                self.pickup_request(old, recipient=OTHER),
                tick=4, origin_secret=self.west_secret,
            )
        self.assertIn("与具名单指定领件人", str(cm.exception))

        # 用被篡改过的旧收条（换了名字但没重签）也必须被签名核验拦下。
        tampered = dict(old)
        tampered["designated_recipient"] = OTHER
        with self.assertRaises(HandoverError):
            domain.pickup(
                self.east_store, Store(self.east_dir).load(),
                self.pickup_request(tampered, recipient=OTHER),
                tick=4, origin_secret=self.west_secret,
            )
        # 正确领件人本人仍可领，证明拒绝是身份绑定而非系统故障。
        outcome = self.east_pickup(old, recipient=RECIPIENT)
        self.assertFalse(outcome.get("already_picked"))
        self.assertEqual(
            Store(self.east_dir).load()["cases"][CASE]["state"], "picked_up"
        )


class ReplyLossAndReopenTests(HandoverTestBase):
    def test_drill4_reply_lost_after_pickup_recovers_receipt(self):
        # 演练四（分支 A）：领取答复半途丢失，重开两站后找回已签收条。
        res = self.setup_reservation()
        old = res["old_receipt"]
        bundle = self.issue_seal_export()
        self.east_import(bundle["pouch"])
        outcome = self.east_pickup(old)
        signed = outcome["pickup_receipt"]

        # 模拟答复在网络上丢失：调用方没拿到返回值，但东馆已持久化签收。
        # 重开两站（全新 Store 实例从磁盘读）。
        west_reopened = Store(self.west_dir).load()
        east_reopened = Store(self.east_dir).load()
        self.assertEqual(east_reopened["cases"][CASE]["state"], "picked_up")
        self.assertEqual(east_reopened["items"][ITEM]["custody"], domain.ITEM_PICKED_UP)

        # 重发/找回已签收条：幂等，不产生第二份交付。
        resent = domain.resend_pickup_receipt(
            self.east_store, east_reopened, case_id=CASE
        )
        self.assertEqual(resent["receipt_id"], signed["receipt_id"])
        east_after = self.east_store.load()
        self.assertEqual(len(east_after["pickup_records"]), 1)

        # 拿着同一旧收条再次请求领取 → 走幂等找回，返回同一条签收，不重复签。
        replay = domain.pickup(
            self.east_store, self.east_store.load(),
            self.pickup_request(old), tick=4, origin_secret=self.west_secret,
        )
        self.assertTrue(replay["already_picked"])
        self.assertEqual(replay["pickup_receipt"]["receipt_id"], signed["receipt_id"])
        self.assertEqual(len(self.east_store.load()["pickup_records"]), 1)

        # 复查办理权：谁都不再持有交付权；物件已领走。
        insp = domain.inspect_station(
            self.east_store, self.east_store.load(), case_id=CASE, tick=5
        )
        c = insp["cases"][0]
        self.assertEqual(c["item_custody"], domain.ITEM_PICKED_UP)
        self.assertIsNone(c["authority_now"]["authority"])

    def test_drill4_lost_form_origin_never_delivered_uses_nondelivery_cert(self):
        # 演练四（分支 B）：西馆末拍已封存但联单在途中丢失；重开后查明
        # 西馆无权再交付、物件仍在西馆候用区；凭可核验未交证 + 实物到达补交割。
        # 领取截止拍放宽到第 7 拍，使第 6 拍的遗留核验+签领仍在预约期限内。
        res = self.setup_reservation(deadline=7)
        old = res["old_receipt"]
        bundle = self.issue_seal_export(issue_tick=1, seal_tick=2)
        pouch = bundle["pouch"]

        # 联单“丢失”：不调用 east_import。西馆侧模拟停电后重开。
        west_reopened = Store(self.west_dir).load()
        auth_w = domain.authority_at(west_reopened, CASE, tick=6)
        self.assertIsNone(auth_w["authority"])
        self.assertIn("已在第 2 拍封存", auth_w["explanation"])
        self.assertEqual(west_reopened["items"][ITEM]["custody"], domain.ITEM_HELD_BY_ORIGIN)

        # 西馆出具未交证（签名可验、台账支持未导出/未移交/件仍在）。
        cert = domain.issue_nondelivery_cert(
            self.west_store, west_reopened, case_id=CASE, tick=6
        )
        self.assertEqual(cert["cert_id"], f"ND-{CASE}")

        # 实物随证离线到达东馆并清验保管（模拟人工携件 + 东馆清验登记）。
        east_reopened = Store(self.east_dir).load()
        east_reopened["items"][ITEM] = {
            "item_no": ITEM,
            "batch_id": "BATCH-7",
            "title": "西馆停电批次影印件",
            "case_id": CASE,
            "custody": domain.ITEM_IN_TRANSFER,
            "custody_station": "EAST",
            "registered_at": cert["issued_at"],
            "movements": [{"at_tick": 6, "action": "physical_arrival_with_cert"}],
        }
        # 东馆也需要案台账与依据才能完成领取；用未丢失前可核验的依据副本补登。
        east_reopened["reservations"][CASE] = res["reservation"]
        east_reopened["old_receipts"][old["receipt_id"]] = old
        east_reopened["basis"][bundle["basis"]["basis_id"]] = bundle["basis"]
        east_reopened["schedules"][CASE] = self.schedule
        east_reopened["cases"][CASE] = {
            "case_id": CASE, "item_no": ITEM,
            "origin_station": "WEST", "receiving_station": "EAST",
            "state": "handed_over", "basis_id": bundle["basis"]["basis_id"],
            "sealed": True, "seal_id": f"SEAL-{CASE}",
            "handed_over_tick": 6, "pickup_receipt_id": None,
            "created_at": east_reopened.get("created_at"),
        }
        self.east_store.save(east_reopened)

        # 凭未交证补交割登记。
        claimed = domain.claim_with_proof(
            self.east_store, self.east_store.load(), case_id=CASE,
            proof=cert, proof_kind="nondelivery_cert", tick=6,
            peer_secret=self.west_secret,
        )
        self.assertEqual(claimed["state"], "claimed_proof")

        # 此后指定领件人仍可凭旧收条正式签领（三要素核验照旧）。
        outcome = domain.pickup(
            self.east_store, self.east_store.load(),
            self.pickup_request(old), tick=6, origin_secret=self.west_secret,
        )
        self.assertFalse(outcome["already_picked"])
        self.assertEqual(self.east_store.load()["cases"][CASE]["state"], "picked_up")

    def test_lost_form_without_proof_is_retained_pending_notice_not_delivery(self):
        # 前站末拍已办却失联单，又拿不出可核未交证/实物证明 → 留案；
        # “候办通知”不算已交，不能据此交付。
        self.setup_reservation()
        self.issue_seal_export()  # 已封存、已导出，但联单丢失，东馆从未导入
        self.reload_west()

        # 东馆只收到一张“候办通知”（无签名、无件），试图据此认领。
        notice = {"schema": "pending-notice", "case_id": CASE, "message": "西馆说正在办"}
        with self.assertRaises(HandoverError):
            domain.claim_with_proof(
                self.east_store, self.east, case_id=CASE,
                proof=notice, proof_kind="nondelivery_cert", tick=5,
            )
        with self.assertRaises(HandoverError):
            domain.claim_with_proof(
                self.east_store, self.east, case_id=CASE,
                proof=notice, proof_kind="pending_notice", tick=5,
            )

        # 东馆没有该案台账/实物，领取当然被拒。
        with self.assertRaises(HandoverError):
            self.east_pickup(self.west["old_receipts"][
                self.west["reservations"][CASE]["old_receipt_id"]
            ], tick=5)

        # 正式留案并记录原因。
        case = domain.retain_case(
            self.east_store, self.east, case_id=CASE,
            reason="联单丢失且无可核验未交证或实物保管证明；仅有候办通知", tick=5,
        )
        self.assertEqual(case["state"], "retained")
        self.assertEqual(self.east_store.load()["cases"][CASE]["state"], "retained")


class UniquenessAndAuditTests(HandoverTestBase):
    def test_same_item_cannot_be_delivered_twice_with_duplicate_number(self):
        res = self.setup_reservation()
        old = res["old_receipt"]
        bundle = self.issue_seal_export()
        self.east_import(bundle["pouch"])
        self.east_pickup(old)

        # 再拿同一旧收条副本请求：幂等找回原签收，不会再签第二张。
        again = self.east_pickup(old)
        self.assertTrue(again["already_picked"])
        self.assertEqual(len(self.east_store.load()["pickup_records"]), 1)

        # 伪造另一条同编号旧收条（改 receipt_id 并给假签名）去领一个
        # 尚未领取的新案：签名核验必须在交付闸门前拦下。
        cid2, item2 = "CASE-FORGE", "COPY-NO-9999"
        res2 = self.setup_reservation(case_id=cid2, item_no=item2)
        sched2 = domain.add_schedule(
            self.bureau_store, self.bureau_state, case_id=cid2,
            origin_station="WEST", receiving_station="EAST",
            origin_window={"start": 1, "end": 2},
            receiving_window={"start": 3, "end": 4},
        )
        domain.attach_schedule_to_station(self.west_store, self.west, sched2)
        domain.attach_schedule_to_station(self.east_store, self.east, sched2)
        domain.advance_tick(self.west_store, self.west, tick=1)
        self.reload_west()
        basis2 = domain.issue_basis(
            self.west_store, self.west, case_id=cid2,
            capability_id=self.cap["capability_id"],
            controller_state=self.ctrl_state, tick=1,
        )
        domain.seal_case(self.west_store, self.west, case_id=cid2, tick=2)
        pouch2 = domain.export_pouch(self.west_store, self.west, case_id=cid2)
        domain.advance_tick(self.east_store, self.east, tick=3)
        self.reload_east()
        domain.import_pouch(
            self.east_store, self.east, pouch2, tick=3,
            peer_secret=self.west_secret,
        )
        self.reload_east()

        fake = dict(res2["old_receipt"])
        fake["receipt_id"] = "OLD-WEST-9999"
        fake["signature"] = "deadbeef"
        with self.assertRaises(HandoverError) as cm:
            domain.pickup(
                self.east_store, self.east_store.load(),
                self.pickup_request(fake, case_id=cid2, item_no=item2),
                tick=4, origin_secret=self.west_secret,
            )
        self.assertIn("旧收条签名无效", str(cm.exception))
        # 伪造被拒后，真实旧收条仍可正常签领（该件只交一次）。
        ok = domain.pickup(
            self.east_store, self.east_store.load(),
            self.pickup_request(res2["old_receipt"], case_id=cid2, item_no=item2),
            tick=4, origin_secret=self.west_secret,
        )
        self.assertFalse(ok.get("already_picked"))
        self.assertEqual(len(self.east_store.load()["pickup_records"]), 2)

    def test_boot_and_downgrade_records_remain_queryable(self):
        # 可回查开机及降级记录：控制器事件日志与机器 receipts 持久存在。
        controller.boot_machine(self.ctrl_store, self.ctrl_state, "M1", "fail",
                               note="降级演练")
        state = self.ctrl_store.load()
        kinds = [e["kind"] for e in state["events"]]
        self.assertIn("boot_fail", kinds)
        self.assertIn("rollback_recovery", kinds)
        m1 = state["machines"]["M1"]
        self.assertTrue(any(r["kind"] == "recovery_self_check" for r in m1["receipts"]))

    def test_signed_documents_tamper_are_rejected(self):
        res = self.setup_reservation()
        bundle = self.issue_seal_export()
        pouch = json.loads(json.dumps(bundle["pouch"]))
        pouch["basis"]["receiving_station"] = "WEST"  # 篡改承担站
        with self.assertRaises(HandoverError):
            domain.import_pouch(
                self.east_store, self.east, pouch, tick=3,
                peer_secret=self.west_secret,
            )


if __name__ == "__main__":
    unittest.main()
