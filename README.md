# 联窗 · 城郊大巴寄存行李开仓接驳

岚西快线有两辆城郊客车。集体器材同行时由中途站和终点分别接件，原纸单只记件数，短停时未清查、错仓或漏扫之后会以整车名义结转。本服务把同车、站序、真实仓格、逐件号码和时段检查绑定，向终点服务台提供一次性收件签。数据均为合成演示。

| 角色 | 工作 |
|---|---|
| operator | 寄存登记和逐件标记，中途提交计时或签开仓 |
| admin | 登录历史计时，可作为中途见证人或独立终点签收人 |
| viewer | 查询站序、模型曲线、寄存组与签收 |

1. 09:40 查 `BLUE-L18`、车号 `COACH-48`，登记四件同组行李进 `BAY-L`。
2. 09:45 对照 `BEND-MID` 的时窗及 `LAKE-END` 的终点站序。
3. 09:48 运行过去同仓同件数档的清查用时，看到条件完成概率和预留秒数。
4. 10:06 中途确认为左仓，四件清查后 10:10 合仓。
5. 10:55 到 `LAKE-END`，核对同一车号及四枚标签。
6. 10:57 如漏一件，先按已到的三枚实收标签签部分回单，第四件仍挂在原寄存单上。
7. 10:58 与中途见证不同的终点站员签一次交敛；90 分钟后欠件随同线下一班 `COACH-50` 补到，并回原单再签，重试同一 `terminal_ref` 只回放不重复签。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

查 `docker compose port gateway 80`、`GET /health` 和 `GET /openapi.json`。 `POST /auth/login` 传 `username`、`password` 后使用 Bearer Token。演示账户 `admin`、`operator`、`viewer` 的密码分别为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

查 `GET /coach-trips/BLUE-L18`。 `POST /bag-groups` 建寄存组，再在其子路径 `/timing` 提交时窗估计，`GET /jobs/{id}` 查结果。用 `/bag-groups/{code}/hatch` 与 `/terminal` 登两份独立实证，`GET /bag-groups/{code}` 查案卷。

`POST /bag-groups/{code}/terminal` 支持分批签收：`accepted_tags` 只列本次实到标签，并带 `carrier_plate` 记每件实际承运车号（补件必须走同线车，如晚 90 分钟的 `BLUE-L20 / COACH-50`）。已到件先签、欠件继续挂原单；同一 `terminal_ref` 重试返回 200 回放原回单且不重复签，新回单不得包含已签标签。回单含本次件数 `batch_bag_count`、原单欠件 `outstanding_bags` 和逐件承运车号；案卷的 `terminal_summary`、`terminal_deliveries` 与 `bag_trace` 可查每件去向和最终结果。终点站员仍须与中途开仓见证人不同。

| 技术 | 用处 |
|---|---|
| Python 3.12 / FastAPI | 编车、仓格、时序和追踪 |
| Python 时长统计 | 右截尾条件完成估计 |
| PostgreSQL | 袋标、容量、站时和一次交敛 |
| Redis / Nginx | worker 心跳、网关 |
| Docker Compose | 五服务 |

`.env.example` 包含三端口、数据库、JWT、seed 设置。初次可覆写 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`。本机在 `backend/` 安装依赖，设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，启动 `uvicorn main:app` 和 `python -m core.queue_worker`。

以 30 秒区间的在险数和完成数估计条件危险率，右截尾观察贡献区间在险而不算完成。平滑后累乘未完成率，取得中位和八成完成预留秒数。附近件数档样本不足时退回同仓，历史太少或时窗不足会持留。业务独立核查实际仓号、起止、停站和标签全集。 `StopRole` 位于 `backend/domain/contracts.py`、迁移 010。MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                     FastAPI 应用、业务处理和后台任务
│   ├── main.py                  应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile               构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt         Python 依赖清单
│   ├── core/                    运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py            读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py       登录和身份查询接口
│   │   ├── jobs.py              后台任务入队与状态查询
│   │   └── queue_worker.py      从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                  大巴停站、行李舱格、逐件清点和终点签收
│   │   ├── routes.py            业务 API 的路由入口
│   │   ├── coach_book.py        按班次查找车辆、停站顺序及实际仓格
│   │   ├── bag_manifest.py      登记行李件号和舱位关联
│   │   ├── handling_hazard.py   用离散时间模型估算站内交接完成情况
│   │   ├── terminal_receipt.py  核对站序和开仓清点并生成收件签
│   │   ├── tasks.py             为 worker 注册本项目的异步任务
│   │   └── seed.py              准备业务演示数据
│   ├── migrations/              按编号执行的 PostgreSQL 迁移，覆盖车辆行李托管和开仓接驳凭证
│   │   └── 001_core.sql         创建账号、审计事件和任务队列表
│   └── scripts/                 演示环境初始化命令
│       └── seed_demo.py         初始化演示账号并导入业务样例
├── gateway/                     Nginx 网关配置
│   └── default.conf             转发 HTTP 请求到 API，并限制登录频率
├── .env.example                 本地启动所需的环境变量示例
└── docker-compose.yml           编排网关、API、worker、PostgreSQL 与 Redis
```
