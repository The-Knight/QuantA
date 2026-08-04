# QuantA — A股量化分析工具

A股多因子量化分析与回测平台，集数据获取、技术分析、基本面分析、多因子评分、策略回测和 Web 可视化于一体。

## 功能特性

### 数据层
- **多数据源冗余**：AKShare + 腾讯财经 API（沪深 K 线）+ 新浪财经（北交所 K 线）+ 东财行业板块/资金流
- **增量更新**：每个交易日 16:30 自动更新 K 线，支持 `--backfill` 回补模式（防"最近 N 条"接口限制导致的历史缺口）
- **历史资金流**：全市场 5527 只近 60 交易日主力资金流历史（新浪源，今日快照为东财 5 级分级）
- **行业字段**：496 个行业板块全覆盖（99.8%），支持行业筛选
- **SQLite 存储**：5 张核心表（stocks / daily_kline / capital_flow / financials / backtest_results），批量 UPSERT 幂等写入

### 分析引擎
- **技术指标**：MA/EMA/MACD/RSI/KDJ/布林带/量比，纯 Pandas/NumPy 实现，无需 TA-Lib
- **基本面因子**：PE/PB/ROE/营收增速/利润增速，百分位排名评分（低 PE/PB 高分、高 ROE/增速高分）
- **A股特色因子**：主力资金流入、换手率异常、量价配合
- **多因子评分**：3σ 缩尾 + Z-Score 标准化，8 因子加权综合评分（资金流因子权重最高 1.5）

### 策略回测（近实盘引擎）
- **预设策略**：双均线金叉、MACD 金叉、RSI 超卖反弹、买入持有基准
- **无前视偏差**：信号次日开盘价成交（`trade_on="next_open"`，兼容旧 `"close"` 模式）
- **风险控制**：固定百分比止损 / 止盈 / 移动止盈，止损优先于策略信号，每笔卖出记录触发原因
- **完整成本模型**：佣金（含最低 5 元）+ 卖出印花税 0.05% + 双向过户费 + 滑点
- **组合回测**：多股等权组合（手选或按评分自动选 Top N），评估分散化效果
- **绩效指标**：总收益率、年化收益率、最大回撤、夏普比率、胜率、盈亏比

### Web 界面
- **首页**：指数行情（上证/深证/创业板/沪深300/中证500）+ 涨幅榜/跌幅榜/成交额榜（各 Top 20）+ 快捷入口
- **个股详情**：K 线图 + 技术指标切换 + 资金流向图 + 基本面数据
- **多因子选股器**：自定义行业筛选 + 8 因子权重调节 + CSV 导出
- **策略回测**：参数配置（含止损/止盈/移动止盈）+ 净值曲线 + 交易明细（含卖出原因）
- **回测历史**：历史回测记录列表 + 净值曲线回看，形成"回测→对比→调参"闭环
- **数据库概览**：各表记录数统计
- **排行榜**：完整版 Top 500，三榜 Tab 切换

### 运维
- **调度器独立运行**：`scripts/run_scheduler.py` 常驻进程（与 Web 解耦），实时缓存 30s / K线 16:30 / 财务周五 18:00 / 数据巡检周五 18:05
- **开机自启**：注册 HKCU Run，登录自动运行（免手动维护）
- **数据健康巡检**：`scripts/check_data_health.py` 每日覆盖/新鲜度/资金流/行业四重检查，退出码 0/1 可挂调度
- **单元测试**：`tests/` 25 个用例锁定引擎行为防回归

## 技术栈

| 层 | 技术 |
|---|---|
| 数据获取 | AKShare、腾讯财经、新浪财经、东方财富 |
| 数据存储 | SQLite + SQLAlchemy ORM |
| 后端 | FastAPI + Uvicorn + APScheduler |
| 前端 | Jinja2 + Bootstrap 5 + ECharts 5 (CDN) |
| 指标计算 | pandas / numpy 纯计算 |
| 测试 | pytest |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 初始化数据库并导入股票列表
python scripts/init_db.py --with-import

# 3. 拉取 K 线数据（腾讯数据源，速度快；北交所自动走新浪源）
python scripts/update_kline_tencent.py

# 4. 历史资金流回填（一次性，约 16 分钟；每日快照走 update_capital_flow.py）
python scripts/backfill_capital_flow_sina.py

# 5. 拉取财务数据
python scripts/fetch_financials.py

# 6. 启动调度器（常驻，数据自动更新，可注册开机自启）
python scripts/run_scheduler.py

# 7. 启动 Web 服务（默认不拉起调度器，避免双实例）
python -m uvicorn web.app:app --host 127.0.0.1 --port 8000
# 浏览器访问 http://127.0.0.1:8000
```

## 项目结构

```
quant/
├── config.py              # 全局配置
├── database.py            # 数据库引擎
├── models.py              # ORM 模型（5 张表）
├── scheduler.py           # 调度器（实时缓存/K线/财务/巡检）
├── requirements.txt       # Python 依赖
├── start.bat              # Windows 一键启动
│
├── analysis/              # 分析引擎
│   ├── technical.py       #   技术指标（MA/MACD/RSI/KDJ/BOLL）
│   ├── fundamental.py     #   基本面因子（PE/PB/ROE/增速）
│   ├── ashare.py          #   A股特色因子（资金流/换手率/量价）
│   └── scoring.py         #   多因子评分系统
│
├── data/                  # 数据层
│   ├── fetcher.py         #   AKShare 数据获取
│   ├── importer.py        #   数据导入
│   └── updater.py         #   增量更新
│
├── strategy/              # 策略层
│   ├── presets.py         #   预设策略
│   ├── backtest.py        #   回测引擎（次日开盘/风控/成本）
│   └── portfolio.py       #   等权组合回测
│
├── web/                   # Web 应用
│   ├── app.py             #   FastAPI 入口（QUANT_SCHEDULER 开关）
│   ├── routers/
│   │   ├── api.py         #   REST API
│   │   └── pages.py       #   页面路由
│   ├── templates/         #   HTML 模板
│   └── static/js/         #   ECharts 图表
│
├── scripts/               # 运维脚本
│   ├── init_db.py         #   数据库初始化
│   ├── update_kline_tencent.py  # 腾讯 K 线增量/回补（推荐）
│   ├── update_kline_eastmoney.py # 北交所 K 线（新浪源）
│   ├── update_capital_flow.py   # 东财资金流快照
│   ├── backfill_capital_flow_sina.py # 新浪历史资金流回填
│   ├── backfill_industry.py     # 行业字段回填
│   ├── check_data_health.py     # 数据健康巡检
│   ├── run_scheduler.py         # 独立调度器入口
│   └── ...
│
├── tests/                 # 单元测试（pytest）
├── data_cache/            # 本地 JSON 缓存
```

## 页面路由

| 路径 | 功能 |
|---|---|
| `/` | 首页：指数行情 + 涨跌幅/成交额排行 + 快捷入口 |
| `/stock/{code}` | 个股详情：K 线图 + 技术指标 + 资金流向 + 基本面 |
| `/screener` | 多因子选股器：行业筛选 + 权重自定义 + CSV 导出 |
| `/backtest` | 策略回测：参数配置（风控/成本）+ 净值曲线 + 交易明细 |
| `/backtest-history` | 回测历史：记录列表 + 净值曲线回看（别名 `/backtest_history`） |
| `/rankings` | 排行榜：Top 500，涨幅/跌幅/成交额 Tab 切换 |
| `/db-overview` | 数据库概览：各表记录数统计 |

## API 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/search?q=xxx` | 股票模糊搜索 |
| GET | `/api/kline/{code}` | K 线 + 技术指标 |
| GET | `/api/fund_flow/{code}` | 资金流向 |
| POST | `/api/screen` | 多因子选股 |
| POST | `/api/backtest` | 运行回测（trade_on / 止损止盈 / 成本参数） |
| POST | `/api/portfolio_backtest` | 组合回测（codes 手选或 top_n 自动选股） |
| GET | `/api/backtest_history` | 回测历史列表 |
| GET | `/api/backtest_history/{id}` | 回测详情（含净值曲线） |
| GET | `/api/strategies` | 可用策略列表 |
| GET | `/api/market_overview` | 市场概览（含排行榜） |
| GET | `/api/rankings?limit=500` | 完整排行榜数据 |
| GET | `/api/index_quotes` | 主要指数实时行情 |
| GET | `/api/db_overview` | 数据库统计信息 |

## 每日自动更新

调度器已与 Web 解耦为独立进程，登录系统后自动运行（注册于 HKCU Run）：

```bash
# 手动启动调度器（常驻；日常只需启动一次，或依赖开机自启）
python scripts/run_scheduler.py
```

| 任务 | 调度 | 说明 |
|---|---|---|
| 实时行情缓存 | 每 30 秒（盘中） | 腾讯源全市场快照 |
| K 线自动更新 | 每交易日 16:30 | 腾讯源（北交所走新浪） |
| 财务数据更新 | 每周五 18:00 | 财务 TTM 指标 |
| 数据健康巡检 | 每周五 18:05 | 4 项检查，异常写日志 |

手动更新命令：

```bash
# K 线增量（日常）
python scripts/update_kline_tencent.py
# K 线回补（数据落后超 10 交易日时使用，强制重拉 60 日覆盖）
python scripts/update_kline_tencent.py --backfill
# 北交所补数（腾讯源不含北交所时）
python scripts/update_kline_eastmoney.py --only-bj
# 资金流今日快照
python scripts/update_capital_flow.py
# 数据健康巡检（0=健康 / 1=异常）
python scripts/check_data_health.py
```

## License

MIT
