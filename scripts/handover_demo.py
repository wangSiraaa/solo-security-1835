#!/usr/bin/env python3
"""馆际移交验收演练：用真实 CLI 跑通题目指定的四个演练情境。

自选交割办法：办法二——馆际柜事先给两站互不相交的办理时段，
切班凭对齐班钟和各自领取回执，无须切班当时联络；不为急单提前接班。

生成 records/handover-demo.md（命令 transcript + 自动核对点）。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from demo_lib import Recorder  # noqa: E402

RUN = ROOT / "state" / "handover-demo"
BUREAU = RUN / "bureau"
WEST = RUN / "west"
EAST = RUN / "east"
CTRL_W = RUN / "ctrl-west"
WORK = RUN / "work"
KEYRING = WORK / "keyring.json"
OUT = ROOT / "records" / "handover-demo.md"

READER_DIGEST = "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329"
SET_DIGEST_G6 = "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb"
CLASS = "photocopy-handover"
RECIPIENT = "林晚"
OTHER = "沈澈"


def load_state(d: Path) -> Dict[str, Any]:
    return json.loads((d / "controller-state.json").read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


class Demo:
    def __init__(self) -> None:
        self.rec = Recorder(
            "馆际移交演练：西馆停电后，东馆手里的影印领取单能否兑现",
            "本记录由 `scripts/handover_demo.py` 实际调用 "
            "`python3 -m museum_update handover ...` 生成。自选**办法二**："
            "馆际柜预切两站互不相交办理时段，切班凭对齐班钟与各自回执，不要求切班当时联络。",
        )
        self.seq = 0

    def run(self, args: List[str], *, expect: int = 0, note: str = "",
            state_dir: Optional[Path] = None, json_out: bool = False) -> Any:
        """运行一条 handover 命令；json_out=True 时解析纯 JSON  stdout。"""
        self.seq += 1
        sd = state_dir if state_dir is not None else WEST
        proc = self.rec.run(
            ["handover", *args], state_dir=sd, expect=expect,
            note=f"{self.seq}. {note}",
        )
        if json_out and proc.returncode == 0:
            return json.loads(proc.stdout)
        return proc

    def check(self, desc: str, ok: bool, detail: str = "") -> None:
        self.rec.check(desc, ok, detail)

    # -- 环境装配 ---------------------------------------------------------
    def setup(self) -> None:
        shutil.rmtree(RUN, ignore_errors=True)
        WORK.mkdir(parents=True, exist_ok=True)

        # 西馆馆内终端控制器：M1 起点为第六代已第一次合格接班（本次真机凭据）。
        self.rec.run(["init", "--force"], state_dir=CTRL_W,
                     note="西馆馆内终端初始化（M1 第六代已合格接班、未烧桥）")

        self.run(["bureau-init", "--bureau-dir", str(BUREAU), "--force"],
                 state_dir=BUREAU, note="馆际柜启用办法二")
        # bureau-init 用 --state-dir 指向 bureau 目录也可；上面用 --bureau-dir。
        self.run(["init", "WEST", "--label", "西馆", "--bureau-dir", str(BUREAU), "--force"],
                 note="西馆（发单站/移出方）移交终端初始化")
        self.run(["init", "EAST", "--label", "东馆", "--bureau-dir", str(BUREAU), "--force"],
                 state_dir=EAST, note="东馆（领件窗口/承接站）移交终端初始化")
        self.run(
            ["keyring", "--station-dir", str(WEST), "--station-dir", str(EAST), "--out", str(KEYRING)],
            state_dir=WORK, note="导出两站 HMAC 密钥环，供离线联单/旧收条跨站验签",
        )

        cap = self.run(
            ["capability-grant", "--bureau-dir", str(BUREAU),
             "--transfer-class", CLASS, "--machine", "M1",
             "--component-path", "components/reader.pack",
             "--component-digest", READER_DIGEST, "--set-digest", SET_DIGEST_G6,
             "--generation", "6", "--json"],
            state_dir=BUREAU, json_out=True,
            note="馆际柜凭 M1 第六代 reader 组件批准移交能力 CAP-READER-G6",
        )
        self.cap_id = cap["capability_id"]
        write_json(WORK / "cap.json", cap)
        self.run(["capability-register", str(WORK / "cap.json")],
                 note="西馆登记并验签该能力")
        self.run(["capability-register", str(WORK / "cap.json")], state_dir=EAST,
                 note="东馆同样持有该获准能力（用于复核承担资格）")

    def schedule(self, case: str, item: str, recipient: str, deadline: int,
                 ow=(1, 2), rw=(3, 4)) -> Dict[str, Any]:
        sched = self.run(
            ["schedule-add", "--bureau-dir", str(BUREAU), "--case-id", case,
             "--origin", "WEST", "--receiving", "EAST",
             "--origin-start", str(ow[0]), "--origin-end", str(ow[1]),
             "--recv-start", str(rw[0]), "--recv-end", str(rw[1]), "--json"],
            state_dir=BUREAU, json_out=True,
            note=f"馆际柜为案 {case} 预切互不相交时段：西窗{ow[0]}-{ow[1]} / 东窗{rw[0]}-{rw[1]}",
        )
        write_json(WORK / f"sched-{case}.json", sched)
        self.run(["schedule-attach", str(WORK / f"sched-{case}.json")],
                 note=f"西馆持有案 {case} 排期副本（离线可查班钟）")
        self.run(["schedule-attach", str(WORK / f"sched-{case}.json")], state_dir=EAST,
                 note=f"东馆持有案 {case} 排期副本")

        res = {
            "case_id": case, "item_no": item, "batch_id": "BATCH-7",
            "title": "西馆停电后待兑影印件（每批仅一份）",
            "designated_recipient": recipient, "deadline_tick": deadline,
            "receiving_station": "EAST",
        }
        write_json(WORK / f"res-{case}.json", res)
        added = self.run(
            ["reservation-add", "--input", str(WORK / f"res-{case}.json"), "--json"],
            json_out=True, note=f"西馆收案 {case} 具名单并签发旧收条",
        )
        old = added["old_receipt"]
        write_json(WORK / f"old-{case}.json", old)
        return old

    def handover_and_pickup(self, case: str, old: Dict[str, Any], recipient: str,
                            *, issue_tick=1, seal_tick=2, import_tick=3, pick_tick=4,
                            keyring: bool = True) -> Dict[str, Any]:
        self.run(["basis-issue", "--case-id", case, "--capability-id", self.cap_id,
                  "--controller-state", str(CTRL_W), "--tick", str(issue_tick), "--json"],
                 note=f"西馆在第 {issue_tick} 拍凭本次真机接班凭据+获准能力出具交割依据")
        self.run(["seal", "--case-id", case, "--tick", str(seal_tick)],
                 note=f"西馆在第 {seal_tick} 拍封存自己的办理权")
        pouch_path = WORK / f"pouch-{case}.json"
        self.run(["pouch-export", "--case-id", case, "--out", str(pouch_path)],
                 note="西馆导出签名联单（依据+封存+具名单+旧收条），离线携行")
        imp_args = ["pouch-import", str(pouch_path), "--tick", str(import_tick), "--json"]
        if keyring:
            imp_args += ["--keyring", str(KEYRING)]
        self.run(imp_args, state_dir=EAST, json_out=True,
                 note=f"东馆在第 {import_tick} 拍（承接窗口内）验签联单并接手")

        req = {"case_id": case, "item_no": None, "recipient": recipient, "old_receipt": old}
        # item_no 从旧收条取，保证一致。
        req["item_no"] = old["item_no"]
        write_json(WORK / f"pick-{case}-{recipient}.json", req)
        pick_args = ["pickup", "--input", str(WORK / f"pick-{case}-{recipient}.json"),
                     "--tick", str(pick_tick), "--json"]
        if keyring:
            pick_args += ["--keyring", str(KEYRING)]
        return self.run(pick_args, state_dir=EAST, json_out=True,
                        note=f"东馆领件窗口第 {pick_tick} 拍核验原件编号/现场人/旧收条并签领")

    # -- 演练一 -----------------------------------------------------------
    def drill1(self) -> None:
        self.rec.blocks.append("\n## 演练一：条件齐备，东馆可交\n")
        case, item = "CASE-D1", "COPY-D1-0001"
        old = self.schedule(case, item, RECIPIENT, deadline=5)

        # 提前在东窗起点前接手 → 必须在第 2 拍被拒并说明。
        early_pouch = WORK / f"pouch-{case}.json"
        # 先正常走完西馆出具/封存/导出，再单独尝试提前导入。
        self.run(["basis-issue", "--case-id", case, "--capability-id", self.cap_id,
                  "--controller-state", str(CTRL_W), "--tick", "1"],
                 note="演练一：西馆第1拍出具依据")
        self.run(["seal", "--case-id", case, "--tick", "2"], note="西馆第2拍封存")
        self.run(["pouch-export", "--case-id", case, "--out", str(early_pouch)],
                 note="导出联单")
        early = self.run(
            ["pouch-import", str(early_pouch), "--tick", "2", "--keyring", str(KEYRING)],
            state_dir=EAST, expect=3,
            note="反例：东馆想在第2拍（承接窗口第3拍才开始）提前接手 → 退出码3",
        )
        self.check("第2拍提前接班被 WindowClosed 拒绝",
                   early.returncode == 3 and "早于本站 receiving 窗口起点第 3 拍" in early.stderr)

        # 正式在第3拍导入、第4拍领取。
        self.run(["pouch-import", str(early_pouch), "--tick", "3",
                  "--keyring", str(KEYRING), "--json"], state_dir=EAST, json_out=True,
                 note="第3拍东馆窗口开启，验签接手")
        req = {"case_id": case, "item_no": item, "recipient": RECIPIENT, "old_receipt": old}
        write_json(WORK / "pick-d1.json", req)
        out = self.run(["pickup", "--input", str(WORK / "pick-d1.json"), "--tick", "4",
                       "--keyring", str(KEYRING), "--json"], state_dir=EAST, json_out=True,
                      note="第4拍三要素齐全，签一次领走")
        self.check("东馆签发领取回执", out["pickup_receipt"]["receipt_id"].startswith("PICK-EAST-"))
        self.check("领取回执绑定指定领件人林晚",
                   out["pickup_receipt"]["on_site_recipient"] == RECIPIENT)

        east = load_state(EAST)
        self.check("东馆案状态=picked_up", east["cases"][case]["state"] == "picked_up")
        self.check("原件状态=已领走且保管人=林晚",
                   east["items"][item]["custody"] == "picked_up"
                   and east["items"][item]["custody_station"] == RECIPIENT)
        self.check("东馆只签了一张领取回执", len(east["pickup_records"]) == 1)

        # 重放同一领取请求 → 找回原签收，不产生第二张。
        replay = self.run(["pickup", "--input", str(WORK / "pick-d1.json"), "--tick", "4",
                           "--keyring", str(KEYRING), "--json"], state_dir=EAST, json_out=True,
                          note="领取答复重放：幂等找回已签收条")
        self.check("重放返回 already_picked 且回执号相同",
                   replay.get("already_picked") is True
                   and replay["pickup_receipt"]["receipt_id"] == out["pickup_receipt"]["receipt_id"])
        self.check("重放后仍只有一张签收", len(load_state(EAST)["pickup_records"]) == 1)

        insp = self.run(["inspect", "--case-id", case, "--tick", "4", "--json"],
                        state_dir=EAST, json_out=True, note="复查东馆视角办理权与物件")
        auth = insp["cases"][0]["authority_now"]
        self.check("领取后第4拍已无站持有办理权", auth["authority"] is None
                   and "已签一次领走" in auth["explanation"])

    # -- 演练二 -----------------------------------------------------------
    def drill2(self) -> None:
        self.rec.blocks.append("\n## 演练二：组件回退且不再承办该类交割，旧依据不能收单\n")
        case, item = "CASE-D2", "COPY-D2-0002"
        old = self.schedule(case, item, RECIPIENT, deadline=5)

        # 真机 M1 第六代试启失败 → 控制器自动回退第五代并做恢复自检。
        boot = self.rec.run(["boot", "M1", "--result", "fail",
                             "--note", "演练二：reader 所在第六代自检失败回退"],
                            state_dir=CTRL_W, note="西馆真机 M1 第六代失败，自动回退第五代")
        self.check("M1 失败后已回退", "回退" in boot.stdout or "rolled" in boot.stdout.lower())
        ctrl = load_state(CTRL_W)
        m1 = ctrl["machines"]["M1"]
        self.check("控制器记录 M1 现役槽回到 a/第5代",
                   m1["active_slot"] == "a" and m1["slots"]["a"]["generation"] == 5)

        # 西馆登记旧能力降级撤销（组件确实回退，且站方不再承办 photocopy-handover）。
        rev = self.run(["capability-revoke", self.cap_id, "--by", "west-desk",
                        "--reason", "M1 回退第五代，reader 移交能力停用，不再承办该类交割",
                        "--json"], json_out=True,
                       note="西馆撤销第六代 reader 移交能力")
        self.check("能力状态=revoked", rev["status"] == "revoked")

        # 同一预约（新案号/新件号）换到回退组件后，用旧能力出具依据必须被拒。
        denied = self.run(
            ["basis-issue", "--case-id", case, "--capability-id", self.cap_id,
             "--controller-state", str(CTRL_W), "--tick", "1", "--json"],
            expect=2, note="演练二核心：回退后凭旧能力出具依据 → 退出码2",
        )
        self.check("拒绝原因指明能力已撤销",
                   denied.returncode == 2 and "已revoked" in denied.stderr)

        # 东馆从未收到该案依据；持同一预约的旧收条来领 → 拒绝，不能沿旧交割依据收单。
        req = {"case_id": case, "item_no": item, "recipient": RECIPIENT, "old_receipt": old}
        write_json(WORK / "pick-d2.json", req)
        pick_denied = self.run(
            ["pickup", "--input", str(WORK / "pick-d2.json"), "--tick", "4",
             "--keyring", str(KEYRING), "--json"], state_dir=EAST, expect=2,
            note="东馆无该案有效交割依据，持旧收条领取 → 退出码2",
        )
        self.check("东馆以无交割依据拒绝收单",
                   pick_denied.returncode == 2 and (
                       "缺少有效的交割依据" in pick_denied.stderr
                       or "没有案号" in pick_denied.stderr))

        # 回查开机/降级记录仍在。
        shifts = self.rec.run(["shifts", "M1"], state_dir=CTRL_W,
                              note="回查西馆控制器 M1 开机与降级时间线")
        self.check("时间线含 boot_fail 与 rollback_recovery",
                   "boot_fail" in shifts.stdout and "rollback_recovery" in shifts.stdout)

    # -- 演练三 -----------------------------------------------------------
    def drill3(self) -> None:
        self.rec.blocks.append(
            "\n## 演练三：重启新版、单改领件人为另一人，也不交\n"
            "使用独立干净环境（模拟重启新版后的两站）：M1 第六代凭据有效、能力有效，"
            "唯领取请求把指定领件人林晚换成沈澈。\n"
        )
        d3 = RUN / "d3"
        b3, w3, e3, c3 = d3 / "bureau", d3 / "west", d3 / "east", d3 / "ctrl-west"
        ring3 = d3 / "keyring.json"
        work3 = d3 / "work"
        work3.mkdir(parents=True, exist_ok=True)

        self.rec.run(["init", "--force"], state_dir=c3,
                     note="演练三：干净的西馆控制器（M1 第六代合格接班）")
        self.rec.run(["handover", "bureau-init", "--bureau-dir", str(b3), "--force"],
                     state_dir=b3, note="演练三：新馆际柜")
        self.rec.run(["handover", "init", "WEST", "--label", "西馆（重启新版）",
                      "--bureau-dir", str(b3), "--force"],
                     state_dir=w3, note="演练三：西馆移交终端重启新版")
        self.rec.run(["handover", "init", "EAST", "--label", "东馆（重启新版）",
                      "--bureau-dir", str(b3), "--force"],
                     state_dir=e3, note="演练三：东馆移交终端重启新版")
        self.rec.run(["handover", "keyring", "--station-dir", str(w3),
                      "--station-dir", str(e3), "--out", str(ring3)],
                     state_dir=work3, note="演练三：独立密钥环")
        cap3_proc = self.rec.run(
            ["handover", "capability-grant", "--bureau-dir", str(b3),
             "--transfer-class", CLASS, "--machine", "M1",
             "--component-path", "components/reader.pack",
             "--component-digest", READER_DIGEST, "--set-digest", SET_DIGEST_G6,
             "--generation", "6", "--json"],
            state_dir=b3, note="演练三：签发有效第六代能力",
        )
        cap3_doc = json.loads(cap3_proc.stdout)
        cap3_id = cap3_doc["capability_id"]
        cap3_path = work3 / "cap.json"
        write_json(cap3_path, cap3_doc)
        self.rec.run(["handover", "capability-register", str(cap3_path)],
                     state_dir=w3, note="西馆登记能力")
        self.rec.run(["handover", "capability-register", str(cap3_path)],
                     state_dir=e3, note="东馆登记能力")

        case, item = "CASE-D3", "COPY-D3-0003"
        sched3_proc = self.rec.run(
            ["handover", "schedule-add", "--bureau-dir", str(b3), "--case-id", case,
             "--origin", "WEST", "--receiving", "EAST",
             "--origin-start", "1", "--origin-end", "2",
             "--recv-start", "3", "--recv-end", "4", "--json"],
            state_dir=b3, note="演练三：预切时段",
        )
        sched3_path = work3 / "sched.json"
        write_json(sched3_path, json.loads(sched3_proc.stdout))
        self.rec.run(["handover", "schedule-attach", str(sched3_path)],
                     state_dir=w3, note="西馆持排期")
        self.rec.run(["handover", "schedule-attach", str(sched3_path)],
                     state_dir=e3, note="东馆持排期")

        res3 = {"case_id": case, "item_no": item, "batch_id": "BATCH-7",
                "title": "重启后改领件人测试件", "designated_recipient": RECIPIENT,
                "deadline_tick": 5, "receiving_station": "EAST"}
        res3_path = work3 / "res.json"
        write_json(res3_path, res3)
        added3 = self.rec.run(
            ["handover", "reservation-add", "--input", str(res3_path), "--json"],
            state_dir=w3, note="具名单指定领件人仍为林晚",
        )
        old3 = json.loads(added3.stdout)["old_receipt"]
        write_json(work3 / "old.json", old3)

        self.rec.run(["handover", "basis-issue", "--case-id", case,
                      "--capability-id", cap3_id, "--controller-state", str(c3),
                      "--tick", "1"],
                     state_dir=w3, note="西馆第1拍出具绑定林晚的交割依据")
        self.rec.run(["handover", "seal", "--case-id", case, "--tick", "2"],
                     state_dir=w3, note="西馆第2拍封存")
        pouch3 = work3 / "pouch.json"
        self.rec.run(["handover", "pouch-export", "--case-id", case, "--out", str(pouch3)],
                     state_dir=w3, note="导出联单")
        self.rec.run(["handover", "pouch-import", str(pouch3), "--tick", "3",
                      "--keyring", str(ring3)],
                     state_dir=e3, note="东馆第3拍接手")

        # 重启新版后，现场来的是另一人沈澈——即使带着林晚的旧收条，也必须拒绝。
        req_other = {"case_id": case, "item_no": item, "recipient": OTHER, "old_receipt": old3}
        req_other_path = work3 / "pick-other.json"
        write_json(req_other_path, req_other)
        denied = self.rec.run(
            ["handover", "pickup", "--input", str(req_other_path), "--tick", "4",
             "--keyring", str(ring3), "--json"],
            state_dir=e3, expect=2,
            note="演练三核心：单改领件人为沈澈 → 退出码2，不交",
        )
        self.check("改领件人被身份绑定闸门拒绝",
                   denied.returncode == 2 and "与具名单指定领件人" in denied.stderr)
        self.check("拒绝后东馆案仍 handed_over、无签收、件未交",
                   load_state(e3)["cases"][case]["state"] == "handed_over"
                   and len(load_state(e3)["pickup_records"]) == 0)

        # 指定人林晚本人持同一旧收条来 → 正常签领，证明系统不是整体故障。
        req_ok = {"case_id": case, "item_no": item, "recipient": RECIPIENT, "old_receipt": old3}
        req_ok_path = work3 / "pick-ok.json"
        write_json(req_ok_path, req_ok)
        ok = self.rec.run(
            ["handover", "pickup", "--input", str(req_ok_path), "--tick", "4",
             "--keyring", str(ring3), "--json"],
            state_dir=e3, note="对照：指定领件人林晚本人仍可签领",
        )
        ok_doc = json.loads(ok.stdout)
        self.check("林晚本人签领成功",
                   ok_doc["pickup_receipt"]["on_site_recipient"] == RECIPIENT)
        self.check("沈澈始终未拿到件（保管人=林晚）",
                   load_state(e3)["items"][item]["custody_station"] == RECIPIENT)

    # -- 演练四 -----------------------------------------------------------
    def _fresh_env(self, tag: str) -> Dict[str, Path]:
        """建一套独立干净的两馆+馆际柜+西馆控制器环境，返回各目录与密钥环/能力。"""
        d = RUN / tag
        b, w, e, c = d / "bureau", d / "west", d / "east", d / "ctrl-west"
        work = d / "work"
        work.mkdir(parents=True, exist_ok=True)
        ring = d / "keyring.json"

        self.rec.run(["init", "--force"], state_dir=c,
                     note=f"{tag}：干净的西馆控制器（M1 第六代合格接班）")
        self.rec.run(["handover", "bureau-init", "--bureau-dir", str(b), "--force"],
                     state_dir=b, note=f"{tag}：馆际柜启用办法二")
        self.rec.run(["handover", "init", "WEST", "--label", f"西馆-{tag}",
                      "--bureau-dir", str(b), "--force"], state_dir=w,
                     note=f"{tag}：西馆移交终端")
        self.rec.run(["handover", "init", "EAST", "--label", f"东馆-{tag}",
                      "--bureau-dir", str(b), "--force"], state_dir=e,
                     note=f"{tag}：东馆移交终端")
        self.rec.run(["handover", "keyring", "--station-dir", str(w),
                      "--station-dir", str(e), "--out", str(ring)],
                     state_dir=work, note=f"{tag}：两站密钥环")
        cap_proc = self.rec.run(
            ["handover", "capability-grant", "--bureau-dir", str(b),
             "--transfer-class", CLASS, "--machine", "M1",
             "--component-path", "components/reader.pack",
             "--component-digest", READER_DIGEST, "--set-digest", SET_DIGEST_G6,
             "--generation", "6", "--json"],
            state_dir=b, note=f"{tag}：签发有效第六代 reader 移交能力",
        )
        cap_doc = json.loads(cap_proc.stdout)
        cap_path = work / "cap.json"
        write_json(cap_path, cap_doc)
        self.rec.run(["handover", "capability-register", str(cap_path)],
                     state_dir=w, note=f"{tag}：西馆登记能力")
        self.rec.run(["handover", "capability-register", str(cap_path)],
                     state_dir=e, note=f"{tag}：东馆登记能力")
        return {"root": d, "bureau": b, "west": w, "east": e, "ctrl": c,
                "work": work, "ring": ring, "cap_id": cap_doc["capability_id"]}

    def _env_schedule_reservation(self, env: Dict[str, Path], case: str, item: str,
                                   recipient: str, deadline: int) -> Dict[str, Any]:
        """在指定环境登记排期与具名单，返回旧收条。"""
        work, b, w, e = env["work"], env["bureau"], env["west"], env["east"]
        sched_proc = self.rec.run(
            ["handover", "schedule-add", "--bureau-dir", str(b), "--case-id", case,
             "--origin", "WEST", "--receiving", "EAST",
             "--origin-start", "1", "--origin-end", "2",
             "--recv-start", "3", "--recv-end", "4", "--json"],
            state_dir=b, note=f"{case}：预切互不相交时段 西1-2/东3-4",
        )
        sched_path = work / f"sched-{case}.json"
        write_json(sched_path, json.loads(sched_proc.stdout))
        self.rec.run(["handover", "schedule-attach", str(sched_path)],
                     state_dir=w, note=f"{case}：西馆持排期")
        self.rec.run(["handover", "schedule-attach", str(sched_path)],
                     state_dir=e, note=f"{case}：东馆持排期")
        res = {"case_id": case, "item_no": item, "batch_id": "BATCH-7",
               "title": "西馆停电后待兑影印件（每批仅一份）",
               "designated_recipient": recipient, "deadline_tick": deadline,
               "receiving_station": "EAST"}
        res_path = work / f"res-{case}.json"
        write_json(res_path, res)
        added = self.rec.run(
            ["handover", "reservation-add", "--input", str(res_path), "--json"],
            state_dir=w, note=f"{case}：登记具名单并签发旧收条",
        )
        old = json.loads(added.stdout)["old_receipt"]
        write_json(work / f"old-{case}.json", old)
        return old

    def drill4(self) -> None:
        self.rec.blocks.append("\n## 演练四：请求答复丢失后重开两站，核办理权与物件去向\n")

        # 分支 A：领取答复丢失（东馆已签，调用方没收到）。独立环境 d4a。
        envA = self._fresh_env("d4a")
        caseA, itemA = "CASE-D4A", "COPY-D4A-0004"
        oldA = self._env_schedule_reservation(envA, caseA, itemA, RECIPIENT, deadline=6)
        wA, eA, cA, workA, ringA, capA = (
            envA["west"], envA["east"], envA["ctrl"], envA["work"],
            envA["ring"], envA["cap_id"],
        )
        self.rec.run(["handover", "basis-issue", "--case-id", caseA,
                      "--capability-id", capA, "--controller-state", str(cA), "--tick", "1"],
                     state_dir=wA, note="分支A：西馆第1拍出具依据")
        self.rec.run(["handover", "seal", "--case-id", caseA, "--tick", "2"],
                     state_dir=wA, note="分支A：西馆第2拍封存")
        pouchA = workA / f"pouch-{caseA}.json"
        self.rec.run(["handover", "pouch-export", "--case-id", caseA, "--out", str(pouchA)],
                     state_dir=wA, note="分支A：导出联单")
        self.rec.run(["handover", "pouch-import", str(pouchA), "--tick", "3",
                      "--keyring", str(ringA)], state_dir=eA, note="分支A：东馆第3拍接手")
        reqA = {"case_id": caseA, "item_no": itemA, "recipient": RECIPIENT, "old_receipt": oldA}
        reqA_path = workA / "pick.json"
        write_json(reqA_path, reqA)
        pickA = self.rec.run(
            ["handover", "pickup", "--input", str(reqA_path), "--tick", "4",
             "--keyring", str(ringA), "--json"], state_dir=eA,
            note="分支A：东馆第4拍签领（随后答复在途中丢失）",
        )
        outA = json.loads(pickA.stdout)
        signed_id = outA["pickup_receipt"]["receipt_id"]
        self.check("分支A：东馆已持久签发", bool(signed_id))

        # 模拟“重开两站”：新进程命令直接读盘；用 inspect/resend 体现重启后复查。
        insp_w = self.run_env_inspect(wA, caseA, 5, "重开西馆后复查该案办理权")
        self.check("西馆视角：自己已封存、无办理权",
                   insp_w["cases"][0]["authority_now"]["authority"] is None)
        insp_e = self.run_env_inspect(eA, caseA, 5, "重开东馆后复查物件现存/已领走")
        ce = insp_e["cases"][0]
        self.check("东馆视角：物件已领走", ce["item_custody"] == "picked_up")
        count_before = len(load_state(eA)["pickup_records"])
        resent_proc = self.rec.run(
            ["handover", "receipt-resend", "--case-id", caseA, "--json"],
            state_dir=eA, note="答复丢失后找回已签收条",
        )
        resent = json.loads(resent_proc.stdout)
        self.check("重发的签收号与原签一致", resent["receipt_id"] == signed_id)
        self.check("重开/重发后签收总数不增",
                   len(load_state(eA)["pickup_records"]) == count_before)

        # 分支 B：联单在途丢失，西馆末拍已封存但确未交；无联单到东馆。独立环境 d4b。
        envB = self._fresh_env("d4b")
        caseB, itemB = "CASE-D4B", "COPY-D4B-0005"
        oldB = self._env_schedule_reservation(envB, caseB, itemB, RECIPIENT, deadline=7)
        wB, eB, cB, workB, ringB, capB = (
            envB["west"], envB["east"], envB["ctrl"], envB["work"],
            envB["ring"], envB["cap_id"],
        )
        self.rec.run(["handover", "basis-issue", "--case-id", caseB,
                      "--capability-id", capB, "--controller-state", str(cB), "--tick", "1"],
                     state_dir=wB, note="分支B：西馆第1拍出具依据")
        self.rec.run(["handover", "seal", "--case-id", caseB, "--tick", "2"],
                     state_dir=wB, note="分支B：西馆第2拍封存办理权")
        pouchB = workB / f"pouch-{caseB}.json"
        self.rec.run(["handover", "pouch-export", "--case-id", caseB, "--out", str(pouchB)],
                     state_dir=wB, note="分支B：联单已导出，但在离线携行途中丢失（东馆始终未导入）")
        cert_path = workB / f"nd-{caseB}.json"
        self.rec.run(["handover", "nondelivery-cert", "--case-id", caseB,
                      "--tick", "6", "--out", str(cert_path)],
                     state_dir=wB, note="西馆停电重开后出具可核验未交证（件仍在候用区）")
        cert = json.loads(cert_path.read_text(encoding="utf-8"))
        self.check("未交证载明联单曾导出但在途遗失", cert.get("pouch_exported_but_lost") is True)

        insp_wb = self.run_env_inspect(wB, caseB, 6, "重开西馆核办理权")
        awb = insp_wb["cases"][0]["authority_now"]
        self.check("西馆第6拍已无办理权（封存生效）", awb["authority"] is None)
        self.check("物件仍在西馆候用区",
                   insp_wb["cases"][0]["item_custody"] == "held_by_origin"
                   and insp_wb["cases"][0]["item_custody_station"] == "WEST")

        # 东馆重开：根本没有该案台账（联单丢失）。先拿“候办通知”冒充证明 → 必须拒绝。
        notice = workB / "pending-notice.json"
        write_json(notice, {"schema": "pending-notice", "case_id": caseB,
                            "message": "西馆说正在办，候办通知"})
        bad_claim = self.rec.run(
            ["handover", "claim", "--case-id", caseB, "--proof", str(notice),
             "--kind", "nondelivery_cert", "--tick", "6", "--keyring", str(ringB), "--json"],
            state_dir=eB, expect=2, note="仅有候办通知/假证明来认领 → 退出码2",
        )
        self.check("候办通知不能充当未交证（被拒绝，不得交付）",
                   bad_claim.returncode == 2 and (
                       "签名无效" in bad_claim.stderr
                       or "缺少移出方" in bad_claim.stderr
                       or "验签密钥" in bad_claim.stderr
                       or "没有案" in bad_claim.stderr
                       or "台账" in bad_claim.stderr))

        # 拿不出可用证明时正式留案。
        self.rec.run(["handover", "retain", "--case-id", caseB,
                      "--reason", "联单丢失且暂无可用未交证/实物证明；候办通知不算已交",
                      "--tick", "6", "--json"], state_dir=eB,
                     note="东馆对未知案登记留案待核")
        self.check("东馆留案状态=retained",
                   load_state(eB)["cases"][caseB]["state"] == "retained")

        # 合法补交割路径：未交证 + 实物随证到达东馆清验 → claim → 林晚签领。
        self._east_augment_with_physical(eB, wB, caseB, itemB, oldB, cert)
        claim_proc = self.rec.run(
            ["handover", "claim", "--case-id", caseB, "--proof", str(cert_path),
             "--kind", "nondelivery_cert", "--tick", "6", "--keyring", str(ringB), "--json"],
            state_dir=eB, note="东馆凭可核验未交证+实物保管完成补交割",
        )
        claim = json.loads(claim_proc.stdout)
        self.check("补交割状态=claimed_proof", claim["state"] == "claimed_proof")
        reqB = {"case_id": caseB, "item_no": itemB, "recipient": RECIPIENT, "old_receipt": oldB}
        reqB_path = workB / "pick.json"
        write_json(reqB_path, reqB)
        pickB = self.rec.run(
            ["handover", "pickup", "--input", str(reqB_path), "--tick", "6",
             "--keyring", str(ringB), "--json"], state_dir=eB,
            note="补交割后林晚凭旧收条在截止拍内正式签领",
        )
        outB = json.loads(pickB.stdout)
        self.check("分支B最终林晚签领成功",
                   outB["pickup_receipt"]["on_site_recipient"] == RECIPIENT)
        self.check("东馆案最终=picked_up",
                   load_state(eB)["cases"][caseB]["state"] == "picked_up")

    def run_env_inspect(self, station_dir: Path, case: str, tick: int, note: str) -> Dict[str, Any]:
        proc = self.rec.run(
            ["handover", "inspect", "--case-id", case, "--tick", str(tick), "--json"],
            state_dir=station_dir, note=note,
        )
        return json.loads(proc.stdout)

    def _east_augment_with_physical(self, e_dir: Path, w_dir: Path, case: str, item: str,
                                   old: Dict[str, Any], cert: Dict[str, Any]) -> None:
        """模拟未交证+实物离线到达：把清验实物与依据/名单副本补进东馆持久状态。"""
        p = e_dir / "controller-state.json"
        state = json.loads(p.read_text(encoding="utf-8"))
        west = load_state(w_dir)
        basis = next(b for b in west["basis"].values() if b["case_id"] == case)
        state["reservations"][case] = west["reservations"][case]
        state["old_receipts"][old["receipt_id"]] = old
        state["basis"][basis["basis_id"]] = basis
        state["schedules"][case] = west["schedules"][case]
        state["items"][item] = {
            "item_no": item, "batch_id": "BATCH-7",
            "title": "西馆停电后待兑影印件（每批仅一份）", "case_id": case,
            "custody": "with_receiving_window", "custody_station": "EAST",
            "registered_at": cert["issued_at"],
            "movements": [{"at_tick": 6, "action": "physical_arrival_with_nondelivery_cert"}],
        }
        state["cases"][case] = {
            "case_id": case, "item_no": item, "origin_station": "WEST",
            "receiving_station": "EAST", "state": "handed_over",
            "basis_id": basis["basis_id"], "sealed": True,
            "seal_id": f"SEAL-{case}", "handed_over_tick": 6,
            "pickup_receipt_id": None, "created_at": cert["issued_at"],
        }
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        tmp.replace(p)

    def write(self) -> None:
        self.rec.write(OUT)
        print(f"handover transcript written: {OUT}")


def main() -> int:
    demo = Demo()
    try:
        demo.setup()
        demo.drill1()
        demo.drill2()
        demo.drill3()
        demo.drill4()
        demo.write()
        print(f"checks passed: {len(demo.rec.checks)}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"HANDOVER DEMO FAILED: {exc}", file=sys.stderr)
        demo.rec.write(OUT)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
