# 馆际移交演练：西馆停电后，东馆手里的影印领取单能否兑现

本记录由 `scripts/handover_demo.py` 实际调用 `python3 -m museum_update handover ...` 生成。自选**办法二**：馆际柜预切两站互不相交办理时段，切班凭对齐班钟与各自回执，不要求切班当时联络。

## 自动核对点

- ✅ 第2拍提前接班被 WindowClosed 拒绝
- ✅ 东馆签发领取回执
- ✅ 领取回执绑定指定领件人林晚
- ✅ 东馆案状态=picked_up
- ✅ 原件状态=已领走且保管人=林晚
- ✅ 东馆只签了一张领取回执
- ✅ 重放返回 already_picked 且回执号相同
- ✅ 重放后仍只有一张签收
- ✅ 领取后第4拍已无站持有办理权
- ✅ M1 失败后已回退
- ✅ 控制器记录 M1 现役槽回到 a/第5代
- ✅ 能力状态=revoked
- ✅ 拒绝原因指明能力已撤销
- ✅ 东馆以无交割依据拒绝收单
- ✅ 时间线含 boot_fail 与 rollback_recovery
- ✅ 改领件人被身份绑定闸门拒绝
- ✅ 拒绝后东馆案仍 handed_over、无签收、件未交
- ✅ 林晚本人签领成功
- ✅ 沈澈始终未拿到件（保管人=林晚）
- ✅ 分支A：东馆已持久签发
- ✅ 西馆视角：自己已封存、无办理权
- ✅ 东馆视角：物件已领走
- ✅ 重发的签收号与原签一致
- ✅ 重开/重发后签收总数不增
- ✅ 未交证载明联单曾导出但在途遗失
- ✅ 西馆第6拍已无办理权（封存生效）
- ✅ 物件仍在西馆候用区
- ✅ 候办通知不能充当未交证（被拒绝，不得交付）
- ✅ 东馆留案状态=retained
- ✅ 补交割状态=claimed_proof
- ✅ 分支B最终林晚签领成功
- ✅ 东馆案最终=picked_up

## 实际命令与输出

### 西馆馆内终端初始化（M1 第六代已合格接班、未烧桥）

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/handover-demo/ctrl-west/controller-state.json
```

### 1. 馆际柜启用办法二

`$ python3 -m museum_update --state-dir <state> handover bureau-init --bureau-dir /workspace/state/handover-demo/bureau --force`

```text
🏛️ 馆际柜已启用交割办法二：disjoint_windows_v2（两站预切互不相交时段）
   状态: /workspace/state/handover-demo/bureau/controller-state.json
```

### 2. 西馆（发单站/移出方）移交终端初始化

`$ python3 -m museum_update --state-dir <state> handover init WEST --label 西馆 --bureau-dir /workspace/state/handover-demo/bureau --force`

```text
🏛️ 站点 WEST（西馆）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/west/controller-state.json
```

### 3. 东馆（领件窗口/承接站）移交终端初始化

`$ python3 -m museum_update --state-dir <state> handover init EAST --label 东馆 --bureau-dir /workspace/state/handover-demo/bureau --force`

```text
🏛️ 站点 EAST（东馆）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/east/controller-state.json
```

### 4. 导出两站 HMAC 密钥环，供离线联单/旧收条跨站验签

`$ python3 -m museum_update --state-dir <state> handover keyring --station-dir /workspace/state/handover-demo/west --station-dir /workspace/state/handover-demo/east --out /workspace/state/handover-demo/work/keyring.json`

```text
🔑 密钥环已写出: /workspace/state/handover-demo/work/keyring.json（含 EAST, WEST）
```

### 5. 馆际柜凭 M1 第六代 reader 组件批准移交能力 CAP-READER-G6

`$ python3 -m museum_update --state-dir <state> handover capability-grant --bureau-dir /workspace/state/handover-demo/bureau --transfer-class photocopy-handover --machine M1 --component-path components/reader.pack --component-digest sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329 --set-digest sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb --generation 6 --json`

```text
{
  "bureau_id": "BUREAU",
  "capability_id": "CAP-photocopy-handover-M1-001",
  "component_digest": "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329",
  "component_path": "components/reader.pack",
  "generation": 6,
  "granted_at": "2026-12-01T15:51:54+00:00",
  "granted_by": "bureau-registry",
  "machine": "M1",
  "schema": "museum-handover-capability/v2",
  "set_digest": "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb",
  "signature": "bbe474d84a673f39b441738ee5641106cdec2373d2f9c6d78df5a08e44ada19a",
  "status": "active",
  "transfer_class": "photocopy-handover"
}
```

### 6. 西馆登记并验签该能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/work/cap.json`

```text
✅ WEST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### 7. 东馆同样持有该获准能力（用于复核承担资格）

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/work/cap.json`

```text
✅ EAST 已登记并验签能力 CAP-photocopy-handover-M1-001
```


## 演练一：条件齐备，东馆可交

### 8. 馆际柜为案 CASE-D1 预切互不相交时段：西窗1-2 / 东窗3-4

`$ python3 -m museum_update --state-dir <state> handover schedule-add --bureau-dir /workspace/state/handover-demo/bureau --case-id CASE-D1 --origin WEST --receiving EAST --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json`

```text
{
  "case_id": "CASE-D1",
  "method": "disjoint_windows_v2",
  "note": "",
  "origin_station": "WEST",
  "origin_window": {
    "end": 2,
    "start": 1
  },
  "receiving_station": "EAST",
  "receiving_window": {
    "end": 4,
    "start": 3
  },
  "scheduled_at": "2026-12-01T15:51:54+00:00",
  "schema": "museum-handover-schedule/v2"
}
```

### 9. 西馆持有案 CASE-D1 排期副本（离线可查班钟）

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/work/sched-CASE-D1.json`

```text
🗓️ WEST 已持有案 CASE-D1 的时段副本
```

### 10. 东馆持有案 CASE-D1 排期副本

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/work/sched-CASE-D1.json`

```text
🗓️ EAST 已持有案 CASE-D1 的时段副本
```

### 11. 西馆收案 CASE-D1 具名单并签发旧收条

`$ python3 -m museum_update --state-dir <state> handover reservation-add --input /workspace/state/handover-demo/work/res-CASE-D1.json --json`

```text
{
  "old_receipt": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D1",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "issued_at": "2026-12-01T15:51:54+00:00",
    "issued_tick": 0,
    "item_no": "COPY-D1-0001",
    "note": "预约方凭此旧收条到领件窗口兑取唯一影印件",
    "receipt_id": "OLD-WEST-0001",
    "schema": "museum-old-receipt/v2",
    "signature": "8f3737131de416c0a6c262262173974f7adce0f878a38f7a6214d145ebb5fe52",
    "station": "WEST",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  },
  "reservation": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D1",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "item_no": "COPY-D1-0001",
    "old_receipt_id": "OLD-WEST-0001",
    "receiving_station": "EAST",
    "registered_at": "2026-12-01T15:51:54+00:00",
    "schema": "museum-reservation/v2",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  }
}
```

### 12. 演练一：西馆第1拍出具依据

`$ python3 -m museum_update --state-dir <state> handover basis-issue --case-id CASE-D1 --capability-id CAP-photocopy-handover-M1-001 --controller-state /workspace/state/handover-demo/ctrl-west --tick 1`

```text
📜 交割依据 BASIS-CASE-D1-01 已出具：案 CASE-D1
   承担站=EAST；有效时段=移出{'start': 1, 'end': 2} 承接{'start': 3, 'end': 4}；承办=origin-desk
```

### 13. 西馆第2拍封存

`$ python3 -m museum_update --state-dir <state> handover seal --case-id CASE-D1 --tick 2`

```text
🔒 WEST 已封存案 CASE-D1 的办理权（SEAL-CASE-D1 @ 第2拍）
```

### 14. 导出联单

`$ python3 -m museum_update --state-dir <state> handover pouch-export --case-id CASE-D1 --out /workspace/state/handover-demo/work/pouch-CASE-D1.json`

```text
📦 联单已导出: /workspace/state/handover-demo/work/pouch-CASE-D1.json（POUCH-CASE-D1）
```

### 15. 反例：东馆想在第2拍（承接窗口第3拍才开始）提前接手 → 退出码3

`$ python3 -m museum_update --state-dir <state> handover pouch-import /workspace/state/handover-demo/work/pouch-CASE-D1.json --tick 2 --keyring /workspace/state/handover-demo/work/keyring.json`

```text
⏳ 暂不能办理: 暂不能接手馆际移交：第 2 拍早于本站 receiving 窗口起点第 3 拍；不能提前接班/办理急单
```

### 16. 第3拍东馆窗口开启，验签接手

`$ python3 -m museum_update --state-dir <state> handover pouch-import /workspace/state/handover-demo/work/pouch-CASE-D1.json --tick 3 --keyring /workspace/state/handover-demo/work/keyring.json --json`

```text
{
  "basis_id": "BASIS-CASE-D1-01",
  "case_id": "CASE-D1",
  "created_at": "2026-12-01T15:51:54+00:00",
  "handed_over_tick": 3,
  "item_no": "COPY-D1-0001",
  "origin_station": "WEST",
  "pickup_receipt_id": null,
  "pouch_id": "POUCH-CASE-D1",
  "receiving_station": "EAST",
  "seal_id": "SEAL-CASE-D1",
  "sealed": true,
  "state": "handed_over"
}
```

### 17. 第4拍三要素齐全，签一次领走

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/work/pick-d1.json --tick 4 --keyring /workspace/state/handover-demo/work/keyring.json --json`

```text
{
  "already_picked": false,
  "pickup_receipt": {
    "basis_id": "BASIS-CASE-D1-01",
    "batch_id": "BATCH-7",
    "case_id": "CASE-D1",
    "designated_recipient": "林晚",
    "item_no": "COPY-D1-0001",
    "old_receipt_id": "OLD-WEST-0001",
    "on_site_recipient": "林晚",
    "one_time_delivery": true,
    "pickup_station": "EAST",
    "receipt_id": "PICK-EAST-0001",
    "schema": "museum-pickup-receipt/v2",
    "signature": "bab892355740c7b7196601cf9f2011db19b1b787313f541e3f4602c7e64b85b5",
    "signed_at": "2026-12-01T15:51:54+00:00",
    "signed_tick": 4
  }
}
```

### 18. 领取答复重放：幂等找回已签收条

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/work/pick-d1.json --tick 4 --keyring /workspace/state/handover-demo/work/keyring.json --json`

```text
{
  "already_picked": true,
  "pickup_receipt": {
    "basis_id": "BASIS-CASE-D1-01",
    "batch_id": "BATCH-7",
    "case_id": "CASE-D1",
    "designated_recipient": "林晚",
    "item_no": "COPY-D1-0001",
    "old_receipt_id": "OLD-WEST-0001",
    "on_site_recipient": "林晚",
    "one_time_delivery": true,
    "pickup_station": "EAST",
    "receipt_id": "PICK-EAST-0001",
    "schema": "museum-pickup-receipt/v2",
    "signature": "bab892355740c7b7196601cf9f2011db19b1b787313f541e3f4602c7e64b85b5",
    "signed_at": "2026-12-01T15:51:54+00:00",
    "signed_tick": 4
  }
}
```

### 19. 复查东馆视角办理权与物件

`$ python3 -m museum_update --state-dir <state> handover inspect --case-id CASE-D1 --tick 4 --json`

```text
{
  "capabilities": [
    {
      "capability_id": "CAP-photocopy-handover-M1-001",
      "component_path": "components/reader.pack",
      "generation": 6,
      "machine": "M1",
      "status": "active",
      "transfer_class": "photocopy-handover"
    }
  ],
  "cases": [
    {
      "authority_now": {
        "authority": null,
        "case_id": "CASE-D1",
        "case_state": "picked_up",
        "explanation": "该案已签一次领走，交割权终结；重放只能找回回执",
        "schedule": {
          "case_id": "CASE-D1",
          "method": "disjoint_windows_v2",
          "note": "",
          "origin_station": "WEST",
          "origin_window": {
            "end": 2,
            "start": 1
          },
          "receiving_station": "EAST",
          "receiving_window": {
            "end": 4,
            "start": 3
          },
          "scheduled_at": "2026-12-01T15:51:54+00:00",
          "schema": "museum-handover-schedule/v2"
        },
        "tick": 4
      },
      "basis_id": "BASIS-CASE-D1-01",
      "case_id": "CASE-D1",
      "item_custody": "picked_up",
      "item_custody_station": "林晚",
      "item_no": "COPY-D1-0001",
      "origin_station": "WEST",
      "pickup_receipt_id": "PICK-EAST-0001",
      "receiving_station": "EAST",
      "state": "picked_up"
    }
  ],
  "items": [
    {
      "batch_id": "BATCH-7",
      "case_id": "CASE-D1",
      "custody": "picked_up",
      "custody_station": "林晚",
      "item_no": "COPY-D1-0001",
      "movements": [
        {
          "action": "pouch_imported",
          "at_tick": 3,
          "pouch_id": "POUCH-CASE-D1"
        },
        {
          "action": "picked_up",
          "at_tick": 4,
          "receipt_id": "PICK-EAST-0001"
        }
      ],
      "registered_at": "2026-12-01T15:51:54+00:00",
      "title": "西馆停电后待兑影印件（每批仅一份）"
    }
  ],
  "label": "东馆",
  "method": "disjoint_windows_v2",
  "pickup_receipts": [
    {
      "basis_id": "BASIS-CASE-D1-01",
      "batch_id": "BATCH-7",
      "case_id": "CASE-D1",
      "designated_recipient": "林晚",
      "item_no": "COPY-D1-0001",
      "old_receipt_id": "OLD-WEST-0001",
      "on_site_recipient": "林晚",
      "one_time_delivery": true,
      "pickup_station": "EAST",
      "receipt_id": "PICK-EAST-0001",
      "schema": "museum-pickup-receipt/v2",
      "signature": "bab892355740c7b7196601cf9f2011db19b1b787313f541e3f4602c7e64b85b5",
      "signed_at": "2026-12-01T15:51:54+00:00",
      "signed_tick": 4
    }
  ],
  "recent_events": [
    {
      "kind": "station_init",
      "message": "东馆（EAST）启用馆际移交终端；信任馆际柜授权与对站签名。",
      "seq": 1,
      "shift": 0
    },
    {
      "kind": "capability_registered",
      "message": "登记获准移交能力 CAP-photocopy-handover-M1-001（photocopy-handover @ M1）。",
      "seq": 2,
      "shift": 0
    },
    {
      "kind": "schedule_loaded",
      "message": "收到馆际柜排期：案 CASE-D1 本站时段 班3-4",
      "seq": 3,
      "shift": 0
    },
    {
      "kind": "handover_accepted",
      "message": "承接站 EAST 在第 3 拍核验联单通过并接手案 CASE-D1；原件 COPY-D1-0001 现由本柜清验保管，等待指定领件人领取。",
      "seq": 4,
      "shift": 0
    },
    {
      "kind": "pickup_signed",
      "message": "领件窗口 EAST 核验原件 COPY-D1-0001、现场领件人 林晚 与旧收条 OLD-WEST-0001 通过，签发领取回执 PICK-EAST-0001；该件唯一交割完成，此后同案重放只找回此条。",
      "seq": 5,
      "shift": 0
    },
    {
      "kind": "pickup_replay",
      "message": "案 CASE-D1 领取答复曾丢失：找回已签收条 PICK-EAST-0001，不重复交付。",
      "seq": 6,
      "shift": 0
    }
  ],
  "station_id": "EAST",
  "tick": 4
}
```


## 演练二：组件回退且不再承办该类交割，旧依据不能收单

### 20. 馆际柜为案 CASE-D2 预切互不相交时段：西窗1-2 / 东窗3-4

`$ python3 -m museum_update --state-dir <state> handover schedule-add --bureau-dir /workspace/state/handover-demo/bureau --case-id CASE-D2 --origin WEST --receiving EAST --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json`

```text
{
  "case_id": "CASE-D2",
  "method": "disjoint_windows_v2",
  "note": "",
  "origin_station": "WEST",
  "origin_window": {
    "end": 2,
    "start": 1
  },
  "receiving_station": "EAST",
  "receiving_window": {
    "end": 4,
    "start": 3
  },
  "scheduled_at": "2026-12-01T15:51:54+00:00",
  "schema": "museum-handover-schedule/v2"
}
```

### 21. 西馆持有案 CASE-D2 排期副本（离线可查班钟）

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/work/sched-CASE-D2.json`

```text
🗓️ WEST 已持有案 CASE-D2 的时段副本
```

### 22. 东馆持有案 CASE-D2 排期副本

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/work/sched-CASE-D2.json`

```text
🗓️ EAST 已持有案 CASE-D2 的时段副本
```

### 23. 西馆收案 CASE-D2 具名单并签发旧收条

`$ python3 -m museum_update --state-dir <state> handover reservation-add --input /workspace/state/handover-demo/work/res-CASE-D2.json --json`

```text
{
  "old_receipt": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D2",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "issued_at": "2026-12-01T15:51:54+00:00",
    "issued_tick": 0,
    "item_no": "COPY-D2-0002",
    "note": "预约方凭此旧收条到领件窗口兑取唯一影印件",
    "receipt_id": "OLD-WEST-0002",
    "schema": "museum-old-receipt/v2",
    "signature": "d087ab1a5ae8f8201076c7f90e61874b882e49df2bae17ae4c0022a86bf90459",
    "station": "WEST",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  },
  "reservation": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D2",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "item_no": "COPY-D2-0002",
    "old_receipt_id": "OLD-WEST-0002",
    "receiving_station": "EAST",
    "registered_at": "2026-12-01T15:51:54+00:00",
    "schema": "museum-reservation/v2",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  }
}
```

### 西馆真机 M1 第六代失败，自动回退第五代

`$ python3 -m museum_update --state-dir <state> boot M1 --result fail --note 演练二：reader 所在第六代自检失败回退`

```text
↩️ 试启失败后已按持久回退条件恢复到旧槽，恢复自检通过。
# M1（甲机 / JIA-0001）

- 当前状态: **第六代自检失败，已原地恢复到第五代** (`rolled_back_gen5`)
- 解释: M1 最终实际运行第 5 代（失败后已恢复）；尚未烧桥。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=a, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=failed, last_result=fail, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 0
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败:
  - 班0 b槽/第6代 回执 R-M1-0002: 演练二：reader 所在第六代自检失败回退

## 历次试启动/恢复回执
- R-M1-0001 班0 b槽 第6代 trial=pass (sig 9c9c363c8f8c…)；起点前已见到的甲机第一次试启合格回执
- R-M1-0002 班0 b槽 第6代 boot_self_check=fail (sig e3939c881098…)；演练二：reader 所在第六代自检失败回退
- R-M1-0003 班0 a槽 第5代 recovery_self_check=pass (sig 92309b61b195…)；控制器切回旧槽后的恢复自检

## 班次时间线
- 班0 #2 [trial_pass] 甲机第六代第一次试启自检通过，已登记接班；回旧版的桥仍在。
- 班0 #3 [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
- 班0 #4 [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
```

### 24. 西馆撤销第六代 reader 移交能力

`$ python3 -m museum_update --state-dir <state> handover capability-revoke CAP-photocopy-handover-M1-001 --by west-desk --reason M1 回退第五代，reader 移交能力停用，不再承办该类交割 --json`

```text
{
  "bureau_id": "BUREAU",
  "capability_id": "CAP-photocopy-handover-M1-001",
  "component_digest": "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329",
  "component_path": "components/reader.pack",
  "generation": 6,
  "granted_at": "2026-12-01T15:51:54+00:00",
  "granted_by": "bureau-registry",
  "machine": "M1",
  "revoke_reason": "M1 回退第五代，reader 移交能力停用，不再承办该类交割",
  "revoked_at": "2026-12-01T15:51:54+00:00",
  "revoked_by": "west-desk",
  "schema": "museum-handover-capability/v2",
  "set_digest": "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb",
  "signature": "bbe474d84a673f39b441738ee5641106cdec2373d2f9c6d78df5a08e44ada19a",
  "status": "revoked",
  "transfer_class": "photocopy-handover"
}
```

### 25. 演练二核心：回退后凭旧能力出具依据 → 退出码2

`$ python3 -m museum_update --state-dir <state> handover basis-issue --case-id CASE-D2 --capability-id CAP-photocopy-handover-M1-001 --controller-state /workspace/state/handover-demo/ctrl-west --tick 1 --json`

```text
{
  "error": "rejected",
  "message": "移交能力 CAP-photocopy-handover-M1-001 已revoked（M1 回退第五代，reader 移交能力停用，不再承办该类交割）；该组件已不再承办此类交割，不能出具依据"
}
错误: 移交能力 CAP-photocopy-handover-M1-001 已revoked（M1 回退第五代，reader 移交能力停用，不再承办该类交割）；该组件已不再承办此类交割，不能出具依据
```

### 26. 东馆无该案有效交割依据，持旧收条领取 → 退出码2

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/work/pick-d2.json --tick 4 --keyring /workspace/state/handover-demo/work/keyring.json --json`

```text
{
  "error": "rejected",
  "message": "领件窗口没有案号 CASE-D2 的交割记录：无权收单"
}
错误: 领件窗口没有案号 CASE-D2 的交割记录：无权收单
```

### 回查西馆控制器 M1 开机与降级时间线

`$ python3 -m museum_update --state-dir <state> shifts M1`

```text
班  序号  机器  结果     代次  事件 / 说明
--  ----  ----  -------  ----  ----------
0   2     M1    pass     6     [trial_pass] 甲机第六代第一次试启自检通过，已登记接班；回旧版的桥仍在。
0   3     M1    fail     6     [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
0   4     M1    pass           [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
```


## 演练三：重启新版、单改领件人为另一人，也不交
使用独立干净环境（模拟重启新版后的两站）：M1 第六代凭据有效、能力有效，唯领取请求把指定领件人林晚换成沈澈。

### 演练三：干净的西馆控制器（M1 第六代合格接班）

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/handover-demo/d3/ctrl-west/controller-state.json
```

### 演练三：新馆际柜

`$ python3 -m museum_update --state-dir <state> handover bureau-init --bureau-dir /workspace/state/handover-demo/d3/bureau --force`

```text
🏛️ 馆际柜已启用交割办法二：disjoint_windows_v2（两站预切互不相交时段）
   状态: /workspace/state/handover-demo/d3/bureau/controller-state.json
```

### 演练三：西馆移交终端重启新版

`$ python3 -m museum_update --state-dir <state> handover init WEST --label 西馆（重启新版） --bureau-dir /workspace/state/handover-demo/d3/bureau --force`

```text
🏛️ 站点 WEST（西馆（重启新版））移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d3/west/controller-state.json
```

### 演练三：东馆移交终端重启新版

`$ python3 -m museum_update --state-dir <state> handover init EAST --label 东馆（重启新版） --bureau-dir /workspace/state/handover-demo/d3/bureau --force`

```text
🏛️ 站点 EAST（东馆（重启新版））移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d3/east/controller-state.json
```

### 演练三：独立密钥环

`$ python3 -m museum_update --state-dir <state> handover keyring --station-dir /workspace/state/handover-demo/d3/west --station-dir /workspace/state/handover-demo/d3/east --out /workspace/state/handover-demo/d3/keyring.json`

```text
🔑 密钥环已写出: /workspace/state/handover-demo/d3/keyring.json（含 EAST, WEST）
```

### 演练三：签发有效第六代能力

`$ python3 -m museum_update --state-dir <state> handover capability-grant --bureau-dir /workspace/state/handover-demo/d3/bureau --transfer-class photocopy-handover --machine M1 --component-path components/reader.pack --component-digest sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329 --set-digest sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb --generation 6 --json`

```text
{
  "bureau_id": "BUREAU",
  "capability_id": "CAP-photocopy-handover-M1-001",
  "component_digest": "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329",
  "component_path": "components/reader.pack",
  "generation": 6,
  "granted_at": "2026-12-01T15:51:55+00:00",
  "granted_by": "bureau-registry",
  "machine": "M1",
  "schema": "museum-handover-capability/v2",
  "set_digest": "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb",
  "signature": "78aed78e54539f4feefb491f428faf211ed3a6f03957a901699e0a6c9319f20e",
  "status": "active",
  "transfer_class": "photocopy-handover"
}
```

### 西馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d3/work/cap.json`

```text
✅ WEST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### 东馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d3/work/cap.json`

```text
✅ EAST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### 演练三：预切时段

`$ python3 -m museum_update --state-dir <state> handover schedule-add --bureau-dir /workspace/state/handover-demo/d3/bureau --case-id CASE-D3 --origin WEST --receiving EAST --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json`

```text
{
  "case_id": "CASE-D3",
  "method": "disjoint_windows_v2",
  "note": "",
  "origin_station": "WEST",
  "origin_window": {
    "end": 2,
    "start": 1
  },
  "receiving_station": "EAST",
  "receiving_window": {
    "end": 4,
    "start": 3
  },
  "scheduled_at": "2026-12-01T15:51:55+00:00",
  "schema": "museum-handover-schedule/v2"
}
```

### 西馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d3/work/sched.json`

```text
🗓️ WEST 已持有案 CASE-D3 的时段副本
```

### 东馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d3/work/sched.json`

```text
🗓️ EAST 已持有案 CASE-D3 的时段副本
```

### 具名单指定领件人仍为林晚

`$ python3 -m museum_update --state-dir <state> handover reservation-add --input /workspace/state/handover-demo/d3/work/res.json --json`

```text
{
  "old_receipt": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D3",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "issued_at": "2026-12-01T15:51:55+00:00",
    "issued_tick": 0,
    "item_no": "COPY-D3-0003",
    "note": "预约方凭此旧收条到领件窗口兑取唯一影印件",
    "receipt_id": "OLD-WEST-0001",
    "schema": "museum-old-receipt/v2",
    "signature": "6f159e0057b1051ff81c67776be6baa3bd1a4c447774d24b03036bc1ccbb6392",
    "station": "WEST",
    "title": "重启后改领件人测试件"
  },
  "reservation": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D3",
    "deadline_tick": 5,
    "designated_recipient": "林晚",
    "item_no": "COPY-D3-0003",
    "old_receipt_id": "OLD-WEST-0001",
    "receiving_station": "EAST",
    "registered_at": "2026-12-01T15:51:55+00:00",
    "schema": "museum-reservation/v2",
    "title": "重启后改领件人测试件"
  }
}
```

### 西馆第1拍出具绑定林晚的交割依据

`$ python3 -m museum_update --state-dir <state> handover basis-issue --case-id CASE-D3 --capability-id CAP-photocopy-handover-M1-001 --controller-state /workspace/state/handover-demo/d3/ctrl-west --tick 1`

```text
📜 交割依据 BASIS-CASE-D3-01 已出具：案 CASE-D3
   承担站=EAST；有效时段=移出{'start': 1, 'end': 2} 承接{'start': 3, 'end': 4}；承办=origin-desk
```

### 西馆第2拍封存

`$ python3 -m museum_update --state-dir <state> handover seal --case-id CASE-D3 --tick 2`

```text
🔒 WEST 已封存案 CASE-D3 的办理权（SEAL-CASE-D3 @ 第2拍）
```

### 导出联单

`$ python3 -m museum_update --state-dir <state> handover pouch-export --case-id CASE-D3 --out /workspace/state/handover-demo/d3/work/pouch.json`

```text
📦 联单已导出: /workspace/state/handover-demo/d3/work/pouch.json（POUCH-CASE-D3）
```

### 东馆第3拍接手

`$ python3 -m museum_update --state-dir <state> handover pouch-import /workspace/state/handover-demo/d3/work/pouch.json --tick 3 --keyring /workspace/state/handover-demo/d3/keyring.json`

```text
📥 EAST 已核验联单并接手案 CASE-D3，状态=handed_over
```

### 演练三核心：单改领件人为沈澈 → 退出码2，不交

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/d3/work/pick-other.json --tick 4 --keyring /workspace/state/handover-demo/d3/keyring.json --json`

```text
{
  "error": "rejected",
  "message": "现场领件人 '沈澈' 与具名单指定领件人 '林晚' 不符；领取身份已在交割依据中绑定，不能沿旧依据为另一人收单"
}
错误: 现场领件人 '沈澈' 与具名单指定领件人 '林晚' 不符；领取身份已在交割依据中绑定，不能沿旧依据为另一人收单
```

### 对照：指定领件人林晚本人仍可签领

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/d3/work/pick-ok.json --tick 4 --keyring /workspace/state/handover-demo/d3/keyring.json --json`

```text
{
  "already_picked": false,
  "pickup_receipt": {
    "basis_id": "BASIS-CASE-D3-01",
    "batch_id": "BATCH-7",
    "case_id": "CASE-D3",
    "designated_recipient": "林晚",
    "item_no": "COPY-D3-0003",
    "old_receipt_id": "OLD-WEST-0001",
    "on_site_recipient": "林晚",
    "one_time_delivery": true,
    "pickup_station": "EAST",
    "receipt_id": "PICK-EAST-0001",
    "schema": "museum-pickup-receipt/v2",
    "signature": "98f3261e9e90a2e9cca45c6fa951d04a0f9a25354097300d03b7dfca2396a4a0",
    "signed_at": "2026-12-01T15:51:55+00:00",
    "signed_tick": 4
  }
}
```


## 演练四：请求答复丢失后重开两站，核办理权与物件去向

### d4a：干净的西馆控制器（M1 第六代合格接班）

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/handover-demo/d4a/ctrl-west/controller-state.json
```

### d4a：馆际柜启用办法二

`$ python3 -m museum_update --state-dir <state> handover bureau-init --bureau-dir /workspace/state/handover-demo/d4a/bureau --force`

```text
🏛️ 馆际柜已启用交割办法二：disjoint_windows_v2（两站预切互不相交时段）
   状态: /workspace/state/handover-demo/d4a/bureau/controller-state.json
```

### d4a：西馆移交终端

`$ python3 -m museum_update --state-dir <state> handover init WEST --label 西馆-d4a --bureau-dir /workspace/state/handover-demo/d4a/bureau --force`

```text
🏛️ 站点 WEST（西馆-d4a）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d4a/west/controller-state.json
```

### d4a：东馆移交终端

`$ python3 -m museum_update --state-dir <state> handover init EAST --label 东馆-d4a --bureau-dir /workspace/state/handover-demo/d4a/bureau --force`

```text
🏛️ 站点 EAST（东馆-d4a）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d4a/east/controller-state.json
```

### d4a：两站密钥环

`$ python3 -m museum_update --state-dir <state> handover keyring --station-dir /workspace/state/handover-demo/d4a/west --station-dir /workspace/state/handover-demo/d4a/east --out /workspace/state/handover-demo/d4a/keyring.json`

```text
🔑 密钥环已写出: /workspace/state/handover-demo/d4a/keyring.json（含 EAST, WEST）
```

### d4a：签发有效第六代 reader 移交能力

`$ python3 -m museum_update --state-dir <state> handover capability-grant --bureau-dir /workspace/state/handover-demo/d4a/bureau --transfer-class photocopy-handover --machine M1 --component-path components/reader.pack --component-digest sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329 --set-digest sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb --generation 6 --json`

```text
{
  "bureau_id": "BUREAU",
  "capability_id": "CAP-photocopy-handover-M1-001",
  "component_digest": "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329",
  "component_path": "components/reader.pack",
  "generation": 6,
  "granted_at": "2026-12-01T15:51:55+00:00",
  "granted_by": "bureau-registry",
  "machine": "M1",
  "schema": "museum-handover-capability/v2",
  "set_digest": "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb",
  "signature": "f17ccdb00a25f6b6fb6c57584d5448c25835e1b0d6498e46fb6b5c4201963011",
  "status": "active",
  "transfer_class": "photocopy-handover"
}
```

### d4a：西馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d4a/work/cap.json`

```text
✅ WEST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### d4a：东馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d4a/work/cap.json`

```text
✅ EAST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### CASE-D4A：预切互不相交时段 西1-2/东3-4

`$ python3 -m museum_update --state-dir <state> handover schedule-add --bureau-dir /workspace/state/handover-demo/d4a/bureau --case-id CASE-D4A --origin WEST --receiving EAST --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json`

```text
{
  "case_id": "CASE-D4A",
  "method": "disjoint_windows_v2",
  "note": "",
  "origin_station": "WEST",
  "origin_window": {
    "end": 2,
    "start": 1
  },
  "receiving_station": "EAST",
  "receiving_window": {
    "end": 4,
    "start": 3
  },
  "scheduled_at": "2026-12-01T15:51:55+00:00",
  "schema": "museum-handover-schedule/v2"
}
```

### CASE-D4A：西馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d4a/work/sched-CASE-D4A.json`

```text
🗓️ WEST 已持有案 CASE-D4A 的时段副本
```

### CASE-D4A：东馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d4a/work/sched-CASE-D4A.json`

```text
🗓️ EAST 已持有案 CASE-D4A 的时段副本
```

### CASE-D4A：登记具名单并签发旧收条

`$ python3 -m museum_update --state-dir <state> handover reservation-add --input /workspace/state/handover-demo/d4a/work/res-CASE-D4A.json --json`

```text
{
  "old_receipt": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4A",
    "deadline_tick": 6,
    "designated_recipient": "林晚",
    "issued_at": "2026-12-01T15:51:55+00:00",
    "issued_tick": 0,
    "item_no": "COPY-D4A-0004",
    "note": "预约方凭此旧收条到领件窗口兑取唯一影印件",
    "receipt_id": "OLD-WEST-0001",
    "schema": "museum-old-receipt/v2",
    "signature": "3ea1fc232dfb47ac36a9e4fceb0a9f2064e77a26d27a60c0adacc22a079a8512",
    "station": "WEST",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  },
  "reservation": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4A",
    "deadline_tick": 6,
    "designated_recipient": "林晚",
    "item_no": "COPY-D4A-0004",
    "old_receipt_id": "OLD-WEST-0001",
    "receiving_station": "EAST",
    "registered_at": "2026-12-01T15:51:55+00:00",
    "schema": "museum-reservation/v2",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  }
}
```

### 分支A：西馆第1拍出具依据

`$ python3 -m museum_update --state-dir <state> handover basis-issue --case-id CASE-D4A --capability-id CAP-photocopy-handover-M1-001 --controller-state /workspace/state/handover-demo/d4a/ctrl-west --tick 1`

```text
📜 交割依据 BASIS-CASE-D4A-01 已出具：案 CASE-D4A
   承担站=EAST；有效时段=移出{'start': 1, 'end': 2} 承接{'start': 3, 'end': 4}；承办=origin-desk
```

### 分支A：西馆第2拍封存

`$ python3 -m museum_update --state-dir <state> handover seal --case-id CASE-D4A --tick 2`

```text
🔒 WEST 已封存案 CASE-D4A 的办理权（SEAL-CASE-D4A @ 第2拍）
```

### 分支A：导出联单

`$ python3 -m museum_update --state-dir <state> handover pouch-export --case-id CASE-D4A --out /workspace/state/handover-demo/d4a/work/pouch-CASE-D4A.json`

```text
📦 联单已导出: /workspace/state/handover-demo/d4a/work/pouch-CASE-D4A.json（POUCH-CASE-D4A）
```

### 分支A：东馆第3拍接手

`$ python3 -m museum_update --state-dir <state> handover pouch-import /workspace/state/handover-demo/d4a/work/pouch-CASE-D4A.json --tick 3 --keyring /workspace/state/handover-demo/d4a/keyring.json`

```text
📥 EAST 已核验联单并接手案 CASE-D4A，状态=handed_over
```

### 分支A：东馆第4拍签领（随后答复在途中丢失）

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/d4a/work/pick.json --tick 4 --keyring /workspace/state/handover-demo/d4a/keyring.json --json`

```text
{
  "already_picked": false,
  "pickup_receipt": {
    "basis_id": "BASIS-CASE-D4A-01",
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4A",
    "designated_recipient": "林晚",
    "item_no": "COPY-D4A-0004",
    "old_receipt_id": "OLD-WEST-0001",
    "on_site_recipient": "林晚",
    "one_time_delivery": true,
    "pickup_station": "EAST",
    "receipt_id": "PICK-EAST-0001",
    "schema": "museum-pickup-receipt/v2",
    "signature": "ed3aa252bdc063f32c4085bb6d706eaa7a67396c4ed3422a5221e6ea44999492",
    "signed_at": "2026-12-01T15:51:55+00:00",
    "signed_tick": 4
  }
}
```

### 重开西馆后复查该案办理权

`$ python3 -m museum_update --state-dir <state> handover inspect --case-id CASE-D4A --tick 5 --json`

```text
{
  "capabilities": [
    {
      "capability_id": "CAP-photocopy-handover-M1-001",
      "component_path": "components/reader.pack",
      "generation": 6,
      "machine": "M1",
      "status": "active",
      "transfer_class": "photocopy-handover"
    }
  ],
  "cases": [
    {
      "authority_now": {
        "authority": null,
        "case_id": "CASE-D4A",
        "case_state": "sealed",
        "explanation": "移出方 WEST 已在第 2 拍封存办理权，该站此后无权交付",
        "schedule": {
          "case_id": "CASE-D4A",
          "method": "disjoint_windows_v2",
          "note": "",
          "origin_station": "WEST",
          "origin_window": {
            "end": 2,
            "start": 1
          },
          "receiving_station": "EAST",
          "receiving_window": {
            "end": 4,
            "start": 3
          },
          "scheduled_at": "2026-12-01T15:51:55+00:00",
          "schema": "museum-handover-schedule/v2"
        },
        "tick": 5
      },
      "basis_id": "BASIS-CASE-D4A-01",
      "case_id": "CASE-D4A",
      "item_custody": "held_by_origin",
      "item_custody_station": "WEST",
      "item_no": "COPY-D4A-0004",
      "origin_station": "WEST",
      "pickup_receipt_id": null,
      "receiving_station": "EAST",
      "state": "sealed"
    }
  ],
  "items": [
    {
      "batch_id": "BATCH-7",
      "case_id": "CASE-D4A",
      "custody": "held_by_origin",
      "custody_station": "WEST",
      "digest": null,
      "item_no": "COPY-D4A-0004",
      "movements": [
        {
          "action": "basis_issued",
          "at_tick": 1,
          "basis_id": "BASIS-CASE-D4A-01"
        },
        {
          "action": "origin_authority_sealed",
          "at_tick": 2,
          "seal": "SEAL-CASE-D4A"
        }
      ],
      "registered_at": "2026-12-01T15:51:55+00:00",
      "title": "西馆停电后待兑影印件（每批仅一份）"
    }
  ],
  "label": "西馆-d4a",
  "method": "disjoint_windows_v2",
  "pickup_receipts": [],
  "recent_events": [
    {
      "kind": "station_init",
      "message": "西馆-d4a（WEST）启用馆际移交终端；信任馆际柜授权与对站签名。",
      "seq": 1,
      "shift": 0
    },
    {
      "kind": "capability_registered",
      "message": "登记获准移交能力 CAP-photocopy-handover-M1-001（photocopy-handover @ M1）。",
      "seq": 2,
      "shift": 0
    },
    {
      "kind": "schedule_loaded",
      "message": "收到馆际柜排期：案 CASE-D4A 本站时段 班1-2",
      "seq": 3,
      "shift": 0
    },
    {
      "kind": "reservation_registered",
      "message": "具名单 CASE-D4A 已收：原件 COPY-D4A-0004，指定领件人=林晚，领取截止第 6 拍；旧收条 OLD-WEST-0001 已签。",
      "seq": 4,
      "shift": 0
    },
    {
      "kind": "basis_issued",
      "message": "已出具交割依据 BASIS-CASE-D4A-01：案 CASE-D4A，承担站=EAST，有效时段 移出班1-2/承接班3-4，承办=origin-desk，指定领件人=林晚。",
      "seq": 5,
      "shift": 0
    },
    {
      "kind": "origin_sealed",
      "message": "移出方 WEST 已在第 2 拍封存案 CASE-D4A 的办理权；即使联单随后遗失，也能凭此查明该站仍无权交付。",
      "seq": 6,
      "shift": 0
    },
    {
      "kind": "pouch_exported",
      "message": "案 CASE-D4A 签名联单已导出（含依据 BASIS-CASE-D4A-01 与封存）；联单可经离线介质/人工携行，途中丢失不改变任何一方持久台账。",
      "seq": 7,
      "shift": 0
    }
  ],
  "station_id": "WEST",
  "tick": 5
}
```

### 重开东馆后复查物件现存/已领走

`$ python3 -m museum_update --state-dir <state> handover inspect --case-id CASE-D4A --tick 5 --json`

```text
{
  "capabilities": [
    {
      "capability_id": "CAP-photocopy-handover-M1-001",
      "component_path": "components/reader.pack",
      "generation": 6,
      "machine": "M1",
      "status": "active",
      "transfer_class": "photocopy-handover"
    }
  ],
  "cases": [
    {
      "authority_now": {
        "authority": null,
        "case_id": "CASE-D4A",
        "case_state": "picked_up",
        "explanation": "该案已签一次领走，交割权终结；重放只能找回回执",
        "schedule": {
          "case_id": "CASE-D4A",
          "method": "disjoint_windows_v2",
          "note": "",
          "origin_station": "WEST",
          "origin_window": {
            "end": 2,
            "start": 1
          },
          "receiving_station": "EAST",
          "receiving_window": {
            "end": 4,
            "start": 3
          },
          "scheduled_at": "2026-12-01T15:51:55+00:00",
          "schema": "museum-handover-schedule/v2"
        },
        "tick": 5
      },
      "basis_id": "BASIS-CASE-D4A-01",
      "case_id": "CASE-D4A",
      "item_custody": "picked_up",
      "item_custody_station": "林晚",
      "item_no": "COPY-D4A-0004",
      "origin_station": "WEST",
      "pickup_receipt_id": "PICK-EAST-0001",
      "receiving_station": "EAST",
      "state": "picked_up"
    }
  ],
  "items": [
    {
      "batch_id": "BATCH-7",
      "case_id": "CASE-D4A",
      "custody": "picked_up",
      "custody_station": "林晚",
      "item_no": "COPY-D4A-0004",
      "movements": [
        {
          "action": "pouch_imported",
          "at_tick": 3,
          "pouch_id": "POUCH-CASE-D4A"
        },
        {
          "action": "picked_up",
          "at_tick": 4,
          "receipt_id": "PICK-EAST-0001"
        }
      ],
      "registered_at": "2026-12-01T15:51:55+00:00",
      "title": "西馆停电后待兑影印件（每批仅一份）"
    }
  ],
  "label": "东馆-d4a",
  "method": "disjoint_windows_v2",
  "pickup_receipts": [
    {
      "basis_id": "BASIS-CASE-D4A-01",
      "batch_id": "BATCH-7",
      "case_id": "CASE-D4A",
      "designated_recipient": "林晚",
      "item_no": "COPY-D4A-0004",
      "old_receipt_id": "OLD-WEST-0001",
      "on_site_recipient": "林晚",
      "one_time_delivery": true,
      "pickup_station": "EAST",
      "receipt_id": "PICK-EAST-0001",
      "schema": "museum-pickup-receipt/v2",
      "signature": "ed3aa252bdc063f32c4085bb6d706eaa7a67396c4ed3422a5221e6ea44999492",
      "signed_at": "2026-12-01T15:51:55+00:00",
      "signed_tick": 4
    }
  ],
  "recent_events": [
    {
      "kind": "station_init",
      "message": "东馆-d4a（EAST）启用馆际移交终端；信任馆际柜授权与对站签名。",
      "seq": 1,
      "shift": 0
    },
    {
      "kind": "capability_registered",
      "message": "登记获准移交能力 CAP-photocopy-handover-M1-001（photocopy-handover @ M1）。",
      "seq": 2,
      "shift": 0
    },
    {
      "kind": "schedule_loaded",
      "message": "收到馆际柜排期：案 CASE-D4A 本站时段 班3-4",
      "seq": 3,
      "shift": 0
    },
    {
      "kind": "handover_accepted",
      "message": "承接站 EAST 在第 3 拍核验联单通过并接手案 CASE-D4A；原件 COPY-D4A-0004 现由本柜清验保管，等待指定领件人领取。",
      "seq": 4,
      "shift": 0
    },
    {
      "kind": "pickup_signed",
      "message": "领件窗口 EAST 核验原件 COPY-D4A-0004、现场领件人 林晚 与旧收条 OLD-WEST-0001 通过，签发领取回执 PICK-EAST-0001；该件唯一交割完成，此后同案重放只找回此条。",
      "seq": 5,
      "shift": 0
    }
  ],
  "station_id": "EAST",
  "tick": 5
}
```

### 答复丢失后找回已签收条

`$ python3 -m museum_update --state-dir <state> handover receipt-resend --case-id CASE-D4A --json`

```text
{
  "basis_id": "BASIS-CASE-D4A-01",
  "batch_id": "BATCH-7",
  "case_id": "CASE-D4A",
  "designated_recipient": "林晚",
  "item_no": "COPY-D4A-0004",
  "old_receipt_id": "OLD-WEST-0001",
  "on_site_recipient": "林晚",
  "one_time_delivery": true,
  "pickup_station": "EAST",
  "receipt_id": "PICK-EAST-0001",
  "schema": "museum-pickup-receipt/v2",
  "signature": "ed3aa252bdc063f32c4085bb6d706eaa7a67396c4ed3422a5221e6ea44999492",
  "signed_at": "2026-12-01T15:51:55+00:00",
  "signed_tick": 4
}
```

### d4b：干净的西馆控制器（M1 第六代合格接班）

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/handover-demo/d4b/ctrl-west/controller-state.json
```

### d4b：馆际柜启用办法二

`$ python3 -m museum_update --state-dir <state> handover bureau-init --bureau-dir /workspace/state/handover-demo/d4b/bureau --force`

```text
🏛️ 馆际柜已启用交割办法二：disjoint_windows_v2（两站预切互不相交时段）
   状态: /workspace/state/handover-demo/d4b/bureau/controller-state.json
```

### d4b：西馆移交终端

`$ python3 -m museum_update --state-dir <state> handover init WEST --label 西馆-d4b --bureau-dir /workspace/state/handover-demo/d4b/bureau --force`

```text
🏛️ 站点 WEST（西馆-d4b）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d4b/west/controller-state.json
```

### d4b：东馆移交终端

`$ python3 -m museum_update --state-dir <state> handover init EAST --label 东馆-d4b --bureau-dir /workspace/state/handover-demo/d4b/bureau --force`

```text
🏛️ 站点 EAST（东馆-d4b）移交终端已初始化，班钟=第 0 拍
   状态: /workspace/state/handover-demo/d4b/east/controller-state.json
```

### d4b：两站密钥环

`$ python3 -m museum_update --state-dir <state> handover keyring --station-dir /workspace/state/handover-demo/d4b/west --station-dir /workspace/state/handover-demo/d4b/east --out /workspace/state/handover-demo/d4b/keyring.json`

```text
🔑 密钥环已写出: /workspace/state/handover-demo/d4b/keyring.json（含 EAST, WEST）
```

### d4b：签发有效第六代 reader 移交能力

`$ python3 -m museum_update --state-dir <state> handover capability-grant --bureau-dir /workspace/state/handover-demo/d4b/bureau --transfer-class photocopy-handover --machine M1 --component-path components/reader.pack --component-digest sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329 --set-digest sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb --generation 6 --json`

```text
{
  "bureau_id": "BUREAU",
  "capability_id": "CAP-photocopy-handover-M1-001",
  "component_digest": "sha256:3cd4bbcf18c7155619a2eebd55db1f6692934ab1f338c01566dca803f982b329",
  "component_path": "components/reader.pack",
  "generation": 6,
  "granted_at": "2026-12-01T15:51:56+00:00",
  "granted_by": "bureau-registry",
  "machine": "M1",
  "schema": "museum-handover-capability/v2",
  "set_digest": "sha256:c168f6d09fc1ba24326da1b000bb264f02204193d784e0d68d77e3b29436e0eb",
  "signature": "c8fb87e5f5ce6f4d94588d4ab76d4078b05a07fb4f749e33c46124b8f4173877",
  "status": "active",
  "transfer_class": "photocopy-handover"
}
```

### d4b：西馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d4b/work/cap.json`

```text
✅ WEST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### d4b：东馆登记能力

`$ python3 -m museum_update --state-dir <state> handover capability-register /workspace/state/handover-demo/d4b/work/cap.json`

```text
✅ EAST 已登记并验签能力 CAP-photocopy-handover-M1-001
```

### CASE-D4B：预切互不相交时段 西1-2/东3-4

`$ python3 -m museum_update --state-dir <state> handover schedule-add --bureau-dir /workspace/state/handover-demo/d4b/bureau --case-id CASE-D4B --origin WEST --receiving EAST --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json`

```text
{
  "case_id": "CASE-D4B",
  "method": "disjoint_windows_v2",
  "note": "",
  "origin_station": "WEST",
  "origin_window": {
    "end": 2,
    "start": 1
  },
  "receiving_station": "EAST",
  "receiving_window": {
    "end": 4,
    "start": 3
  },
  "scheduled_at": "2026-12-01T15:51:56+00:00",
  "schema": "museum-handover-schedule/v2"
}
```

### CASE-D4B：西馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d4b/work/sched-CASE-D4B.json`

```text
🗓️ WEST 已持有案 CASE-D4B 的时段副本
```

### CASE-D4B：东馆持排期

`$ python3 -m museum_update --state-dir <state> handover schedule-attach /workspace/state/handover-demo/d4b/work/sched-CASE-D4B.json`

```text
🗓️ EAST 已持有案 CASE-D4B 的时段副本
```

### CASE-D4B：登记具名单并签发旧收条

`$ python3 -m museum_update --state-dir <state> handover reservation-add --input /workspace/state/handover-demo/d4b/work/res-CASE-D4B.json --json`

```text
{
  "old_receipt": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4B",
    "deadline_tick": 7,
    "designated_recipient": "林晚",
    "issued_at": "2026-12-01T15:51:56+00:00",
    "issued_tick": 0,
    "item_no": "COPY-D4B-0005",
    "note": "预约方凭此旧收条到领件窗口兑取唯一影印件",
    "receipt_id": "OLD-WEST-0001",
    "schema": "museum-old-receipt/v2",
    "signature": "2ba75b5364420511ba40552d9988dad5c7be1055bb0d39890f915fa5fa2b10f0",
    "station": "WEST",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  },
  "reservation": {
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4B",
    "deadline_tick": 7,
    "designated_recipient": "林晚",
    "item_no": "COPY-D4B-0005",
    "old_receipt_id": "OLD-WEST-0001",
    "receiving_station": "EAST",
    "registered_at": "2026-12-01T15:51:56+00:00",
    "schema": "museum-reservation/v2",
    "title": "西馆停电后待兑影印件（每批仅一份）"
  }
}
```

### 分支B：西馆第1拍出具依据

`$ python3 -m museum_update --state-dir <state> handover basis-issue --case-id CASE-D4B --capability-id CAP-photocopy-handover-M1-001 --controller-state /workspace/state/handover-demo/d4b/ctrl-west --tick 1`

```text
📜 交割依据 BASIS-CASE-D4B-01 已出具：案 CASE-D4B
   承担站=EAST；有效时段=移出{'start': 1, 'end': 2} 承接{'start': 3, 'end': 4}；承办=origin-desk
```

### 分支B：西馆第2拍封存办理权

`$ python3 -m museum_update --state-dir <state> handover seal --case-id CASE-D4B --tick 2`

```text
🔒 WEST 已封存案 CASE-D4B 的办理权（SEAL-CASE-D4B @ 第2拍）
```

### 分支B：联单已导出，但在离线携行途中丢失（东馆始终未导入）

`$ python3 -m museum_update --state-dir <state> handover pouch-export --case-id CASE-D4B --out /workspace/state/handover-demo/d4b/work/pouch-CASE-D4B.json`

```text
📦 联单已导出: /workspace/state/handover-demo/d4b/work/pouch-CASE-D4B.json（POUCH-CASE-D4B）
```

### 西馆停电重开后出具可核验未交证（件仍在候用区）

`$ python3 -m museum_update --state-dir <state> handover nondelivery-cert --case-id CASE-D4B --tick 6 --out /workspace/state/handover-demo/d4b/work/nd-CASE-D4B.json`

```text
📄 未交证 ND-CASE-D4B 已出具：COPY-D4B-0005 仍在 WEST 候用区
```

### 重开西馆核办理权

`$ python3 -m museum_update --state-dir <state> handover inspect --case-id CASE-D4B --tick 6 --json`

```text
{
  "capabilities": [
    {
      "capability_id": "CAP-photocopy-handover-M1-001",
      "component_path": "components/reader.pack",
      "generation": 6,
      "machine": "M1",
      "status": "active",
      "transfer_class": "photocopy-handover"
    }
  ],
  "cases": [
    {
      "authority_now": {
        "authority": null,
        "case_id": "CASE-D4B",
        "case_state": "sealed",
        "explanation": "移出方 WEST 已在第 2 拍封存办理权，该站此后无权交付",
        "schedule": {
          "case_id": "CASE-D4B",
          "method": "disjoint_windows_v2",
          "note": "",
          "origin_station": "WEST",
          "origin_window": {
            "end": 2,
            "start": 1
          },
          "receiving_station": "EAST",
          "receiving_window": {
            "end": 4,
            "start": 3
          },
          "scheduled_at": "2026-12-01T15:51:56+00:00",
          "schema": "museum-handover-schedule/v2"
        },
        "tick": 6
      },
      "basis_id": "BASIS-CASE-D4B-01",
      "case_id": "CASE-D4B",
      "item_custody": "held_by_origin",
      "item_custody_station": "WEST",
      "item_no": "COPY-D4B-0005",
      "origin_station": "WEST",
      "pickup_receipt_id": null,
      "receiving_station": "EAST",
      "state": "sealed"
    }
  ],
  "items": [
    {
      "batch_id": "BATCH-7",
      "case_id": "CASE-D4B",
      "custody": "held_by_origin",
      "custody_station": "WEST",
      "digest": null,
      "item_no": "COPY-D4B-0005",
      "movements": [
        {
          "action": "basis_issued",
          "at_tick": 1,
          "basis_id": "BASIS-CASE-D4B-01"
        },
        {
          "action": "origin_authority_sealed",
          "at_tick": 2,
          "seal": "SEAL-CASE-D4B"
        }
      ],
      "registered_at": "2026-12-01T15:51:56+00:00",
      "title": "西馆停电后待兑影印件（每批仅一份）"
    }
  ],
  "label": "西馆-d4b",
  "method": "disjoint_windows_v2",
  "pickup_receipts": [],
  "recent_events": [
    {
      "kind": "station_init",
      "message": "西馆-d4b（WEST）启用馆际移交终端；信任馆际柜授权与对站签名。",
      "seq": 1,
      "shift": 0
    },
    {
      "kind": "capability_registered",
      "message": "登记获准移交能力 CAP-photocopy-handover-M1-001（photocopy-handover @ M1）。",
      "seq": 2,
      "shift": 0
    },
    {
      "kind": "schedule_loaded",
      "message": "收到馆际柜排期：案 CASE-D4B 本站时段 班1-2",
      "seq": 3,
      "shift": 0
    },
    {
      "kind": "reservation_registered",
      "message": "具名单 CASE-D4B 已收：原件 COPY-D4B-0005，指定领件人=林晚，领取截止第 7 拍；旧收条 OLD-WEST-0001 已签。",
      "seq": 4,
      "shift": 0
    },
    {
      "kind": "basis_issued",
      "message": "已出具交割依据 BASIS-CASE-D4B-01：案 CASE-D4B，承担站=EAST，有效时段 移出班1-2/承接班3-4，承办=origin-desk，指定领件人=林晚。",
      "seq": 5,
      "shift": 0
    },
    {
      "kind": "origin_sealed",
      "message": "移出方 WEST 已在第 2 拍封存案 CASE-D4B 的办理权；即使联单随后遗失，也能凭此查明该站仍无权交付。",
      "seq": 6,
      "shift": 0
    },
    {
      "kind": "pouch_exported",
      "message": "案 CASE-D4B 签名联单已导出（含依据 BASIS-CASE-D4B-01 与封存）；联单可经离线介质/人工携行，途中丢失不改变任何一方持久台账。",
      "seq": 7,
      "shift": 0
    },
    {
      "kind": "nondelivery_cert_issued",
      "message": "移出方为案 CASE-D4B 出具可核验未交证 ND-CASE-D4B；承接站可凭此或实物保管证明补交割，否则留案。",
      "seq": 8,
      "shift": 0
    }
  ],
  "station_id": "WEST",
  "tick": 6
}
```

### 仅有候办通知/假证明来认领 → 退出码2

`$ python3 -m museum_update --state-dir <state> handover claim --case-id CASE-D4B --proof /workspace/state/handover-demo/d4b/work/pending-notice.json --kind nondelivery_cert --tick 6 --keyring /workspace/state/handover-demo/d4b/keyring.json --json`

```text
{
  "error": "rejected",
  "message": "本站没有案 CASE-D4B 台账，无法凭证明认领"
}
错误: 本站没有案 CASE-D4B 台账，无法凭证明认领
```

### 东馆对未知案登记留案待核

`$ python3 -m museum_update --state-dir <state> handover retain --case-id CASE-D4B --reason 联单丢失且暂无可用未交证/实物证明；候办通知不算已交 --tick 6 --json`

```text
{
  "basis_id": null,
  "case_id": "CASE-D4B",
  "created_at": "2026-12-01T15:51:56+00:00",
  "item_no": null,
  "origin_station": null,
  "pickup_receipt_id": null,
  "receiving_station": "EAST",
  "retain_reason": "联单丢失且暂无可用未交证/实物证明；候办通知不算已交",
  "retained_tick": 6,
  "sealed": false,
  "state": "retained",
  "unknown_to_station": true
}
```

### 东馆凭可核验未交证+实物保管完成补交割

`$ python3 -m museum_update --state-dir <state> handover claim --case-id CASE-D4B --proof /workspace/state/handover-demo/d4b/work/nd-CASE-D4B.json --kind nondelivery_cert --tick 6 --keyring /workspace/state/handover-demo/d4b/keyring.json --json`

```text
{
  "basis_id": "BASIS-CASE-D4B-01",
  "case_id": "CASE-D4B",
  "claimed_tick": 6,
  "created_at": "2026-12-01T15:51:56+00:00",
  "handed_over_tick": 6,
  "item_no": "COPY-D4B-0005",
  "origin_station": "WEST",
  "pickup_receipt_id": null,
  "proof_id": "ND-CASE-D4B",
  "proof_kind": "nondelivery_cert",
  "receiving_station": "EAST",
  "seal_id": "SEAL-CASE-D4B",
  "sealed": true,
  "state": "claimed_proof"
}
```

### 补交割后林晚凭旧收条在截止拍内正式签领

`$ python3 -m museum_update --state-dir <state> handover pickup --input /workspace/state/handover-demo/d4b/work/pick.json --tick 6 --keyring /workspace/state/handover-demo/d4b/keyring.json --json`

```text
{
  "already_picked": false,
  "pickup_receipt": {
    "basis_id": "BASIS-CASE-D4B-01",
    "batch_id": "BATCH-7",
    "case_id": "CASE-D4B",
    "designated_recipient": "林晚",
    "item_no": "COPY-D4B-0005",
    "old_receipt_id": "OLD-WEST-0001",
    "on_site_recipient": "林晚",
    "one_time_delivery": true,
    "pickup_station": "EAST",
    "receipt_id": "PICK-EAST-0001",
    "schema": "museum-pickup-receipt/v2",
    "signature": "1d656ab12caeec5b0a9615be05d5032f40b555ceafd69b67c3e643efb9b427fa",
    "signed_at": "2026-12-01T15:51:56+00:00",
    "signed_tick": 6
  }
}
```
