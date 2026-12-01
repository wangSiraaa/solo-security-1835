# 馆际移交：西馆停电后，东馆的影印领取单还能不能兑现

本文档说明在原有“馆内终端双槽更新控制器”之外新增的**馆际移交**子系统
（代码在 [`museum_update/handover/`](museum_update/handover/)，
测试在 [`tests/test_handover.py`](tests/test_handover.py)，
演练脚本 [`scripts/handover_demo.py`](scripts/handover_demo.py)，
实际输出见 [`records/handover-demo.md`](records/handover-demo.md)）。

## 1. 题目映射

| 题面（馆/影印） | 实现（终端/组件） |
| --- | --- |
| 西馆、东馆两台离线终端 | 两个独立持久状态目录 `WEST` / `EAST`，各有 HMAC 站点密钥、班钟、JSON+JSONL 台账 |
| 终端原来能校验更新并查询实机已换用的组件 | 复用 `museum_update` 控制器状态；`resolve_component_credential` 读现役槽、最近合格开机回执并验签 |
| 每批影印件只有一份 | 以 `item_no` 为唯一键的保管台账；同件号跨案/重复交付被拒 |
| 预约方交具名单（案号、指定领件人、领取截止拍） | `reservation-add` 的 `case_id/item_no/designated_recipient/deadline_tick` |
| 发单站凭本次真机接班凭据 + 组件获准的移交能力出具交割依据 | `basis-issue`：校验能力签名/状态/绑定摘要 + 真机第 6 代合格回执 |
| 交割依据含案号、承担站、有效时段、承办身份 | `museum-handover-basis/v2` 签名文书，含 `case_id/receiving_station/valid_window/承办身份` |
| 尚在候用区的一代不能签 | 仅写入/试启/失败/回退的槽没有“最近 pass 的现役回执”，`basis-issue` 拒绝 |
| 领件窗口持本柜清验过的原件编号、现场领件人、旧收条 | `pickup` 三要素 + 旧收条 HMAC 验签 + 身份/截止/保管状态闸门 |
| 只有确有当前承担资格、手中确有该件、未交过，才签一次 | `pickup` 的窗口/依据/件保管/状态/唯一回执五道闸 |
| 答复半途丢失后找回已签收条；不能再耗另一份同编号影印件 | `pickup` 幂等返回原 `PICK-*`；`receipt-resend`；同件号第二张签收不可能产生 |
| 两种办法只做一种 | **选用办法二（预切互不相交时段）**，见下 |
| 前站末拍已办却失联单：只认可核未交证或实物保管证明，否则留案；候办通知不算已交 | `nondelivery-cert` / `claim --kind nondelivery_cert|physical_custody` / `retain` |
| 演练四情境 | `scripts/handover_demo.py` 四个 `drill1..4` + 12 个单元测试 |

## 2. 为什么选办法二，而不是办法一

题面给了两种交割办法，要求只做一种：

- **办法一（逐笔确认 + 移出方先封存办理权 + 双方逐笔确认凭据）**：两站本拍都可通时能马上办；封存后若确认遗失，要能查明谁仍无权交付。代价是承担逐案送达的等待，且强依赖切班当时两站连通。
- **办法二（馆际柜事先给两站互不相交的办理时段，切班凭对齐班钟和各自领取回执，无须切班当时联络；不能为急单提前接班）**：代价是留给原站的时间。

本项目的既有底座是**离线终端 + 逻辑班次时钟 + 持久回执 + 掉电续跑**，
没有实时网络与消息总线。办法二与这套底座同构：时段由馆际柜离线预切并随
排期副本分发到两站，切班只比对各自对齐的班钟和签名回执，天然支持
“西馆停电、东馆按预排窗口独立判断能否兑现”这一开场问题。
因此实现并演练**办法二**。办法一的“封存后查明谁无权交付”在本实现里也保留了
等价能力（`seal` 后 `authority_at` 明确返回移出方办理权已撤销），但不实现
逐笔在线确认通道。

## 3. 时段与班拍：什么时候能办，哪一拍解释暂不能办

每案在馆际柜登记一条排期，两个闭区间**互不相交**（重叠直接拒绝登记）：

```text
西馆（移出/发单）窗口：origin_window   = [os, oe]   演练常用 [1,2]
东馆（承接/领件）窗口：receiving_window = [rs, re]   演练常用 [3,4]
```

班拍 `tick` 是对齐的逻辑班钟（复用控制器“班次”概念，可用 `tick --to N`
在演练中设定，真实运行由 `tick --by` 单调前进，**不可回拨**）。

`window_status` / `require_window` 给出确定性结论，CLI 用退出码区分：

| 动作 | 允许的拍 | 不在窗口时的解释（退出码 3） |
| --- | --- | --- |
| 西馆 `basis-issue` 出具依据 | `tick ∈ [os, oe]`，且 `tick ≤ 领取截止拍` | 早于起点：“早于本站 origin 窗口起点第 X 拍”；晚于终点：“已过…窗口截止第 Y 拍；本拍无权办理，须走遗留核验” |
| 西馆 `seal` 封存办理权 | `tick ∈ [os, oe]` | 同上 |
| 东馆 `pouch-import` 接手 | `tick ∈ [rs, re]` | 第 2 拍想接 `[3,4]` 的案：“早于本站 receiving 窗口起点第 3 拍；不能提前接班/办理急单” |
| 东馆 `pickup` 签领 | `tick ∈ [rs, re]` 且 `tick ≤ deadline_tick` | 窗口外/过截止分别给出对应说明；退出码 3 |
| 窗口外遗留核验（未交证/实物补交割后的签领） | 不再受预切窗口限制，但仍受 `deadline_tick` 与全部三要素/唯一性约束 | 过截止仍拒绝（退出码 3） |

`inspect --case-id ... --tick N` 的 `authority_now` 是纯查询，逐拍回答
“当前办理权在谁手里”：

- `N < os`：还没到移出方窗口，不能提前；
- `os ≤ N ≤ oe`：办理权在**西馆**（出具/封存）；
- `oe < N < rs`：两窗之间的空档，两站均无新办理权，联单应离线携行；
- `rs ≤ N ≤ re`：办理权在**东馆**（接手/领取）；
- `N > re`：两窗均结束，只能走遗留证明核验；
- 案已 `picked_up`：交割权终结，任何拍都不再有办理权，重放只找回回执；
- 西馆已 `sealed`：即使在西窗内，西馆对该案的交付权也已被自己封住。

### 对开场问题的直接回答

> 西馆停电后，东馆手里的影印领取单还能兑现吗？

**能，当且仅当**在西馆停电前，该案已经：① 具名单与旧收条齐备；
② 西馆在自己的窗口内凭当前有效组件凭据出具了绑定案号/东馆/时段/领件人的
交割依据并封存了西馆办理权；③ 签名联单（或其后的可核验未交证+实物）
到达东馆；④ 东馆在自己的窗口（或窗口外的遗留核验通道）内，由**具名单
指定的领件人本人**出示本柜清验的原件编号与旧收条。此时东馆按对齐班钟
独立判定，不需要西馆在线——这正是办法二“留给原站的时间”换来的离线韧性。

若西馆在出具/封存前就停电、或组件已回退不再承办该类交割、或领件人被
换成另一人、或联单丢失且无未交证/实物证明，则东馆**不能**沿旧单兑现：
要么明确拒绝并说明是哪一拍/哪条闸门，要么把案登记为 `retained` 留待核验。

## 4. 状态机与唯一交割

```text
reserved ──basis-issue(西窗+凭据+能力)──▶ basis_issued
   │                                         │ seal(西窗, 封办理权)
   │                                         ▼
   │                                      sealed ──pouch-export──▶ (签名联单离线)
   │                                         │
   │                    东馆 recv 窗内 pouch-import(验签+时段+同案未交接)
   │                                         ▼
   │                                    handed_over（件在东柜）
   │                                         │ pickup(原件号+现场人=指定人+旧收条)
   │                                         ▼
   │                                    picked_up（一张 PICK 回执，终结）
   │
   └─ 联单丢失且无证明 ──▶ retained（留案；候办通知无效）

联单丢失但西馆可出未交证 + 实物随证到达东柜 ──claim(nondelivery_cert)──▶ claimed_proof
联单丢失但东柜有清验实物保管证明 ──────────────claim(physical_custody)──▶ claimed_proof
claimed_proof ──pickup(三要素, 仍受截止拍约束)──▶ picked_up

任何已 picked_up 的重复请求 ──▶ 幂等返回原 PICK 回执（receipt-resend 同理），
                              绝不产生第二张签收、绝不消耗另一份同编号件。
```

关键不变量（由 [`tests/test_handover.py`](tests/test_handover.py) 固化）：

1. **同件唯一**：`item_no` 全链一个保管台账；东馆 `pickup` 有
   `case.state` 闸门 + `pickup_records` 以回执号为键，重复请求只找回。
2. **身份绑定**：领件人在具名单→依据 `承办身份`→旧收条→领取请求四处一致；
   重启新版后改名为另一人，或篡改旧收条（签名失效），都被拒。
3. **能力随真机**：能力绑定组件字节摘要与整套摘要、代次、真机号；
   M1 第六代失败回退第五代后，`resolve_component_credential` 代次/摘要不符，
   且站点可 `capability-revoke`；旧能力不能再出新依据，旧依据不能给新案收单。
4. **时段不重叠、不可提前**：排期重叠拒绝；窗口外动作退出码 3 并解释拍点。
5. **丢单可恢复但不臆造**：未交证必须由移出方签名且台账证明“已封存、
   件仍在候用区”；补交割还要求实物确在承接柜；只有候办通知一律拒绝并留案。
6. **持久化与审计**：每次转换原子写 `controller-state.json` 并追加
   `journal.jsonl`（经 `Store.add_event`），重启后从磁盘即可复查
   “谁占有办理权、物件现存还是已领走、开机/降级记录”。

## 5. 命令速览

```bash
export PYTHONPATH=/workspace
H="python3 -m museum_update handover"
S=/tmp/ho

# 信任根与两站
python3 -m museum_update handover bureau-init --bureau-dir $S/bureau --force
python3 -m museum_update handover init WEST --label 西馆 --state-dir $S/west \
  --bureau-dir $S/bureau --force
python3 -m museum_update handover init EAST --label 东馆 --state-dir $S/east \
  --bureau-dir $S/bureau --force
python3 -m museum_update handover keyring --station-dir $S/west \
  --station-dir $S/east --out $S/keyring.json

# 馆际柜签发组件移交能力（摘要取自 packages/gen6/approval.json 与现役槽）
python3 -m museum_update handover capability-grant --bureau-dir $S/bureau \
  --transfer-class photocopy-handover --machine M1 \
  --component-path components/reader.pack \
  --component-digest sha256:3cd4…b329 \
  --set-digest sha256:c168…e0eb --generation 6 --json > $S/cap.json
python3 -m museum_update handover capability-register $S/cap.json --state-dir $S/west
python3 -m museum_update handover capability-register $S/cap.json --state-dir $S/east

# 排期（西 1-2 / 东 3-4）并装入两站
python3 -m museum_update handover schedule-add --bureau-dir $S/bureau \
  --case-id CASE-001 --origin WEST --receiving EAST \
  --origin-start 1 --origin-end 2 --recv-start 3 --recv-end 4 --json > $S/sched.json
python3 -m museum_update handover schedule-attach $S/sched.json --state-dir $S/west
python3 -m museum_update handover schedule-attach $S/sched.json --state-dir $S/east

# 具名单 → 旧收条
cat > $S/res.json <<'JSON'
{"case_id":"CASE-001","item_no":"COPY-NO-0001","batch_id":"BATCH-7",
 "title":"西馆停电批次影印件","designated_recipient":"林晚",
 "deadline_tick":5,"receiving_station":"EAST"}
JSON
python3 -m museum_update handover reservation-add --state-dir $S/west \
  --input $S/res.json --json > $S/res-out.json

# 西馆窗口内出依据、封存、导出联单
python3 -m museum_update handover basis-issue --state-dir $S/west \
  --case-id CASE-001 --capability-id CAP-photocopy-handover-M1-001 \
  --controller-state /path/to/ctrl-west --tick 1
python3 -m museum_update handover seal --state-dir $S/west --case-id CASE-001 --tick 2
python3 -m museum_update handover pouch-export --state-dir $S/west \
  --case-id CASE-001 --out $S/pouch.json

# 东馆窗口内验单接手、三要素签领
python3 -m museum_update handover pouch-import $S/pouch.json --state-dir $S/east \
  --keyring $S/keyring.json --tick 3
python3 -m museum_update handover pickup --state-dir $S/east \
  --keyring $S/keyring.json --input $S/pick.json --tick 4

# 丢答复找回 / 丢联单遗留核验 / 复查
python3 -m museum_update handover receipt-resend --state-dir $S/east --case-id CASE-001
python3 -m museum_update handover nondelivery-cert --state-dir $S/west \
  --case-id CASE-001 --tick 6 --out $S/nd.json
python3 -m museum_update handover claim --state-dir $S/east --case-id CASE-001 \
  --proof $S/nd.json --kind nondelivery_cert --tick 6 --keyring $S/keyring.json
python3 -m museum_update handover retain --state-dir $S/east --case-id CASE-001 \
  --reason "联单丢失且无可用证明" --tick 6
python3 -m museum_update handover inspect --state-dir $S/east --case-id CASE-001 --tick 4
```

> 退出码约定：`0` 成功；`2` 业务/签名/身份/资格拒绝（`CtlError`）；
> `3` 当前班拍不在授权时段（`WindowClosedError`，stderr 给出“哪一拍、为什么”）。
> 所有写命令在 `--json` 时只向 stdout 输出纯 JSON，便于脚本串接。

## 6. 四个演练的实际结论（详见 records/handover-demo.md）

1. **演练一（条件齐备）**：西馆第 1 拍出依据、第 2 拍封存；东馆第 2 拍
   提前导入被退出码 3 拒绝并说明“早于承接窗口起点第 3 拍”；第 3 拍接手、
   第 4 拍林晚凭原件号+旧收条签领，回执 `PICK-EAST-*`，件状态 `picked_up`。
   重放同一领取返回同一条签收、签收数不增。**东馆可交。**
2. **演练二（组件回退不再承办）**：M1 第六代自检失败自动回退第五代
   （控制器时间线含 `boot_fail`/`rollback_recovery`），西馆撤销旧能力；
   同一预约换件后用旧能力出依据被拒（“已 revoked”），东馆无依据持旧收条
   领取被拒。**不能沿旧交割依据收单。**
3. **演练三（重启新版+改领件人）**：独立干净环境中，沈澈持林晚旧收条
   在第 4 拍领取被身份闸门拒绝（退出码 2），案仍 `handed_over`、无签收；
   林晚本人随后签领成功，件保管人=林晚。**改人也不交。**
4. **演练四（答复丢失后重开两站）**：
   - 分支 A：领取已签但答复丢失，重开后 `inspect` 显示东馆件已 `picked_up`、
     第 5 拍无站持有办理权；`receipt-resend` 找回同一 `PICK` 回执，签收数不增。
   - 分支 B：联单导出后在途丢失、东馆从未导入；重开西馆查明其第 2 拍已封存、
     第 6 拍无办理权、件仍在西馆候用区；西馆出签名未交证（含
     `pouch_exported_but_lost`）。东馆先拿“候办通知”认领被拒，正式 `retain`；
     待未交证+实物随证到达并清验后 `claim` 为 `claimed_proof`，林晚在截止拍内
     签领，案终态 `picked_up`。

## 7. 边界说明

与既有控制器一致，这里的 HMAC 站点密钥、密钥环分发、离线联单携行和“实物
清验登记”都是本地模拟，用来把**状态机、时段承诺、唯一交割与审计**做完整；
真实部署需要馆际柜签名证书体系、对站公钥/密钥分发、防重放与可靠的实物
交接条码/照片存证。办法二不解决“两站时钟被恶意回拨”，因此班钟单调前进
且演练用显式拍点；真实系统应使用可信同步时钟或馆际柜签发的班拍令牌。
