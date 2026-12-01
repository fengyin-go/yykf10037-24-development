# 应急救灾协同台

指挥部、救援队和物资中心协同管理灾害事件、调度救援队伍、调配应急物资、跟踪人员搜救并记录灾后损失与恢复进展。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 灾害事件 | `disaster_event` | 灾害 | 灾害名称、灾害类型、发生地点 |
| 队伍调度 | `team_deploy` | 调度单 | 队伍名称、出动人数、装备清单 |
| 物资调配 | `material_alloc` | 调配单 | 物资名称、调配数量、来源站点 |
| 搜救跟踪 | `search_rescue` | 搜救记录 | 搜救区域、搜救对象、搜救状态 |
| 物资储备 | `supply_station` | 储备站 | 站点名称、站点位置、物资品类 |
| 医疗救治 | `first_aid` | 救治记录 | 伤者姓名、伤情类别、救治措施 |
| 通信保障 | `comm_tower` | 通信站 | 站点位置、覆盖范围、设备类型 |
| 灾民安置 | `affiliate` | 安置记录 | 安置点名称、容纳人数、已安置人数 |
| 损失评估 | `damage` | 损失单 | 评估区域、评估对象、损失类型 |
| 恢复重建 | `restore` | 重建方案 | 方案编号、重建区域、重建内容 |
| 志愿者调配 | `volunteer` | 志愿者 | 姓名、特长、调配岗位 |
| 预警发布 | `warning` | 预警 | 预警编号、预警类型、发布范围 |
| 区域巡逻 | `patrol` | 巡逻记录 | 巡逻区域、巡逻人员、巡逻时间 |
| 社会捐赠 | `donation` | 捐赠记录 | 捐赠方、捐赠内容、评估价值 |
| 避难场所 | `shelter` | 场所 | 场所名称、场所类型、容纳人数 |
| 交通调度 | `transport` | 交通单 | 车辆编号、车辆类型、出发地点 |
| 善后工作 | `aftermath` | 善后记录 | 涉及家庭、善后事项、处理进展 |
| 演练管理 | `training` | 演练记录 | 演练主题、参演单位、演练日期 |
| 技术支撑 | `tech_support` | 支撑记录 | 技术类型、支撑事项、投入设备 |
| 对外联络 | `liaison` | 联络记录 | 联络对象、联络事项、联络方式 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 社会捐赠批量召回与召回交割单

社会捐赠（`donation`）同一批次的多条分拨可在「社会捐赠」工作台点
「批量召回与交割单」进入 `/donation-recall` 办理。该功能不新增通用业务模块，
而是使用三张内部领域表（不计入 20 个业务模块与运营概览）：

| 内部表 | 作用 |
| --- | --- |
| `donation_allocation` | 同一捐赠批次的逐车分拨明细（车辆、数量、交接地点、签收/回执、已收回数量） |
| `donation_recall_order` | 召回交割单及逐车办理结果（办理中/已中断/已办结） |
| `donation_recall_event` | 召回与签收相遇的事件流水，按交割单或分拨均可回查 |

专项接口挂在 `backend/app/routers/donation_recall.py`，领域逻辑在
`backend/app/services/donation_recall.py`，**注册顺序先于通用资源路由**，
否则会被 `/api/{module}` 抢先匹配：

- `GET  /api/donation-recall/allocations` 分拨池（未办分拨可多选，已签收不可勾选）
- `POST /api/donation-recall/orders` 多选未办分拨批量召回，出具召回交割单
- `POST /api/donation-recall/orders/{id}/verify` 库房/收货点逐车核实能否召回（数量按分拨原单封顶）
- `POST /api/donation-recall/orders/{id}/suspend|resume` 批量办理中断/恢复，逐车结果保留可继续核对
- `POST /api/donation-recall/signoff` 补来签收凭据登记有效签收，与召回相遇自动撤销可重新分配数量
- `GET  /api/donation-recall/allocations/{id}/events` 分拨维度流水回查
- `GET  /api/donation-recall/available-share` 确实收回 / 已再分配 / 可用份额
- `POST /api/donation-recall/reallocations` 用确实收回的实物另行分配（生成物资调配草稿单）

关键业务口径：

- 已签收分拨保留原去向和签收凭据，不能召回；未签收分拨逐条核实，结论分
  「已确认可召回 / 不可召回 / 签收在先不可召回」。
- 同一分项不能既有有效签收又被确认可重新分配；相遇结果写入事件流水，全程可回查。
- 库房实物即使补过多次收回手续，可重新分配数量只入账一次（按分拨数量封顶）。
- 只有**已办结**交割单核实的收回量才进入可用份额；办理中/已中断先挂账。
- 物资调配对「社会捐赠召回」来源的调配单，在「确认签收」时硬核对可用份额
  （见 `material_alloc.py`），社会捐赠只能用确实收回的实物另行分配。
