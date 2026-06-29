# A股量化分析工具 — 项目功能分析报告

## 一、项目概述

这是一个 **A股多因子量化分析与回测平台**，基于 Python 构建，采用模块化分层设计。技术栈：**Python + SQLAlchemy (SQLite) + AKShare/腾讯财经API + FastAPI + Pandas/NumPy + ECharts 5**。

项目包含 **35个Python文件**，覆盖数据获取、技术分析、基本面分析、多因子评分、策略回测和 Web 可视化全流程。

---

## 二、项目架构

```
量化/
├── config.py              # 全局配置中心
├── database.py            # 数据库引擎与会话管理
├── models.py              # ORM 数据模型（5张核心表）
├── start.bat              # Windows 一键启动脚本
├── requirements.txt       # Python 依赖（17个包）
├── quant.db               # SQLite 数据库（运行时生成）
│
├── analysis/              # 分析引擎层
│   ├── ashare.py          #   A股特色因子（资金流、换手率、量价）
│   ├── fundamental.py     #   基本面因子（PE/PB/ROE/营收/利润）
│   ├── technical.py       #   技术指标（MA/EMA/MACD/RSI/KDJ/BOLL）
│   └── scoring.py         #   多因子评分系统（缩尾+Z-Score标准化）
│
├── data/                  # 数据层
│   ├── fetcher.py         #   AKShare 数据获取封装（7个函数）
│   ├── importer.py        #   首次数据导入
│   └── updater.py         #   增量数据更新引擎
│
├── strategy/              # 策略层
│   ├── presets.py          #   4个预设策略（双均线/MACD/RSI/买入持有）
│   └── backtest.py        #   回测引擎（含绩效指标计算）
│
├── web/                   # Web 应用层
│   ├── app.py             #   FastAPI 入口
│   ├── routers/
│   │   ├── api.py         #   6个 REST API 端点
│   │   └── pages.py       #   4个页面路由
│   ├── templates/         #   5个 Jinja2 HTML 模板
│   └── static/js/
│       └── charts.js      #   ECharts 图表封装（K线+资金流）
│
├── scripts/               # 运维脚本（12个独立脚本）
└── data_cache/            # 本地 JSON 缓存（K线+股票列表）
```

---

## 三、各模块详细功能

### 3.1 核心配置 (`config.py`)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| 数据库路径 | `quant.db` | SQLite 数据库文件 |
| API请求间隔 | 0.5秒 | 控制 AKShare 调用频率 |
| 历史数据年限 | 3年 | 默认拉取K线的时间范围 |
| 手续费 | 0.03% | 买卖双向收取 |
| 滑点 | 0.1% | 买入加价、卖出减价 |
| 初始资金 | 100万元 | 回测初始资金 |
| 评分权重 | 8因子 | 主力资金流(1.5) > ROE/PE/PB等(1.0) > 量价(0.5) |
| Web地址 | 127.0.0.1:8000 | 本地Web服务 |

### 3.2 数据库模型 (`models.py`) — 5张核心表

| 表名 | 主键 | 用途 |
|------|------|------|
| `stocks` | code (6位) | 股票基本信息：代码、名称、市场(sh/sz/bj)、行业 |
| `daily_kline` | (code, date) | 日K线：开高低收、成交量/额、换手率、振幅、涨跌幅 |
| `capital_flow` | (code, date) | 资金流向：主力净流入、超大单/大单/中单/小单净流入 |
| `financials` | (code, report_date) | 财务数据：PE_TTM、PB、ROE、营收/利润同比增长、毛利率、EPS、BPS |
| `backtest_results` | id (自增) | 回测结果存档：策略名、参数、收益率、最大回撤、夏普比率、权益曲线 |

### 3.3 数据获取层 (`data/`)

**`fetcher.py`** — 基于 AKShare 封装的 7 个数据获取函数：

| 函数 | 功能 | 数据源 |
|------|------|--------|
| `fetch_stock_list()` | 全A股股票列表 | `ak.stock_zh_a_spot_em()` |
| `fetch_kline(code)` | 个股日K线（前复权） | `ak.stock_zh_a_hist()` |
| `fetch_capital_flow(code)` | 个股资金流向 | `ak.stock_individual_fund_flow()` |
| `fetch_zt_pool(date)` | 涨停板池 | `ak.stock_zt_pool_em()` |
| `fetch_north_fund()` | 北向资金历史 | `ak.stock_hsgt_hist_em()` |
| `fetch_market_pe()` | 全市场TTM PE | `ak.stock_a_ttm_lyr()` |
| `fetch_market_pb()` | 全市场PB | `ak.stock_a_all_pb()` |

**`updater.py`** — 增量更新引擎：查找DB中每只股票的最新日期，只拉取新数据，使用 `ON CONFLICT DO UPDATE` 实现 upsert。

**`importer.py`** — 首次导入：从 AKShare 获取股票列表并写入数据库。

### 3.4 技术分析 (`analysis/technical.py`)

纯 Pandas/NumPy 实现，**无 TA-Lib 依赖**：

| 指标 | 参数 | 输出 |
|------|------|------|
| SMA 均线 | 5/10/20/60/120/250日 | MA5~MA250 |
| EMA 指数均线 | 12/26 | EMA12, EMA26 |
| MACD | fast=12, slow=26, signal=9 | DIF, DEA, MACD柱(×2) |
| RSI | 6/12/24 | RSI6, RSI12, RSI24 |
| KDJ | n=9, m1=3, m2=3 | K, D, J |
| 布林带 | n=20, k=2.0 | 上轨/中轨/下轨 |
| 成交量均线 | 5/10日 | 量比 = 当日量/5日均量 |

`calc_all_indicators()` — 一键计算所有指标，是 API 和回测的主要入口。

### 3.5 基本面分析 (`analysis/fundamental.py`)

5 个排名评分函数（百分位排名）：

| 函数 | 逻辑 | 说明 |
|------|------|------|
| `pe_score()` | 低PE高分 | 排除PE≤0的亏损股 |
| `pb_score()` | 低PB高分 | 排除PB≤0 |
| `roe_score()` | 高ROE高分 | 盈利能力越强越好 |
| `revenue_growth_score()` | 高营收增速高分 | 成长性 |
| `profit_growth_score()` | 高利润增速高分 | 成长性 |

`calc_dynamic_pe_pb()` — 基于最新财报动态计算 PE=收盘价/EPS_TTM, PB=收盘价/BPS。

### 3.6 A股特色因子 (`analysis/ashare.py`)

| 因子 | 计算逻辑 | 说明 |
|------|----------|------|
| 主力资金流入评分 | 最近5日主力净流入累计额排名 | 权重最高(1.5) |
| 换手率异常评分 | 3日均值/20日均值（短期/长期比值） | 交投活跃度 |
| 量价配合评分 | 5日价格变化率 × 5日成交量变化率 | 量价齐升信号 |

### 3.7 多因子评分系统 (`analysis/scoring.py`)

`compute_factor_scores()` 评分流程：
1. 取每只股票最新财务数据
2. 计算 8 个因子得分（基本面5个 + A股特色3个）
3. 对每个因子做 **3σ缩尾处理 (Winsorize)** 后 **Z-Score标准化**
4. 按权重加权求和得到 **综合得分 (composite_score)**
5. 按综合得分排名

### 3.8 策略引擎 (`strategy/`)

#### 4个预设策略 (`presets.py`)

| 策略 | 买入信号 | 卖出信号 |
|------|----------|----------|
| **双均线金叉** (dual_ma) | MA快线(5日)上穿MA慢线(20日) | MA快线下穿MA慢线 |
| **MACD金叉** (macd_cross) | DIF上穿DEA | DIF下穿DEA |
| **RSI超卖反弹** (rsi_reversal) | RSI(6)<20 | RSI(6)>80 |
| **买入持有** (buy_and_hold) | 第一天买入 | 永不卖出（基准策略） |

交叉检测核心函数 `_crossover()`：使用 `shift(1)` 对比前后日，金叉返回1，死叉返回-1。

#### 回测引擎 (`backtest.py`)

- **交易逻辑**：根据信号买入/卖出，买入全额投入（整数股数），买卖扣除手续费
- **滑点处理**：买入 `收盘价×(1+滑点)`，卖出 `收盘价×(1-滑点)`

**绩效指标计算**：

| 指标 | 计算方法 |
|------|----------|
| 总收益率 | (期末净值/期初资金 - 1) × 100% |
| 年化收益率 | (期末净值/期初资金)^(252/天数) - 1 |
| 最大回撤 | 峰值到谷底的最大跌幅 |
| 夏普比率 | 日均收益/日标准差 × √252 |
| 胜率 | 盈利交易次数/总卖出次数 |
| 盈亏比 | 平均盈利幅度/平均亏损幅度 |

### 3.9 Web 应用 (`web/`)

#### API 端点 (`routers/api.py`)

| 端点 | 方法 | 功能 |
|------|------|------|
| `/api/search` | GET | 股票搜索（代码或名称模糊匹配） |
| `/api/kline/{code}` | GET | K线+所有技术指标（ECharts格式） |
| `/api/fund_flow/{code}` | GET | 资金流向数据 |
| `/api/screen` | POST | 多因子选股（支持行业筛选、权重自定义） |
| `/api/backtest` | POST | 策略回测（结果存DB） |
| `/api/strategies` | GET | 可用策略列表及参数 |
| `/api/market_overview` | GET | 市场概览统计 |

#### 页面路由 (`routers/pages.py`)

| 路由 | 页面 | 功能 |
|------|------|------|
| `/` | 首页 | 市场概览、统计卡片、热门个股 |
| `/stock/{code}` | 个股详情 | K线图+技术指标+资金流+基本面 |
| `/screener` | 选股器 | 多因子筛选+权重自定义+CSV导出 |
| `/backtest` | 回测 | 策略选择+参数配置+净值曲线+交易明细 |

#### 可视化 (`charts.js`)

- **K线主图**：ECharts candlestick，红涨绿跌，支持 MA/布林带叠加切换
- **副图切换**：MACD柱/DIF/DEA | RSI6/RSI12 | K/D/J
- **资金流向图**：柱状图（主力/超大单/大单净流入，单位自动转万元）
- **回测净值曲线**：折线图+面积填充

### 3.10 运维脚本 (`scripts/`)

| 脚本 | 功能 |
|------|------|
| `init_db.py` | 初始化数据库表，可选导入股票列表 |
| `fetch_stock_list.py` | 获取A股列表，存入 data_cache/stocks.json |
| `fetch_data.py` | 一站式数据拉取（代理补丁+导入+更新K线/资金流） |
| `update_data.py` | 每日数据增量更新 |
| `import_from_cache.py` | 从本地JSON缓存导入股票代码 |
| `import_klines.py` | 从 data_cache/klines/*.json 批量导入K线 |
| `update_kline_tencent.py` | **腾讯财经API** 快速增量更新K线（支持多线程） |
| `fetch_financials.py` | 从同花顺获取财务摘要，计算TTM EPS/PE/PB |
| `update_capital_flow.py` | 东方财富全市场资金流向快照并upsert |
| `migrate_indexes.py` | 为3张表创建性能索引 |
| `backfill_eps_bps.py` | 根据已有PE/PB和收盘价反推EPS/BPS |
| `refetch_eps_ttm.py` | 重新拉取THS财务数据，正确计算TTM EPS |

---

## 四、数据流全景

```
数据获取层                          数据存储层                     分析计算层
AKShare/Tencent API  ──→  SQLite                        ──→  technical.py (技术指标)
                              │                                fundamental.py (基本面因子)
                              │                                ashare.py (A股特色因子)
                              │                                scoring.py (多因子评分)
                              │
策略执行层                      │
presets.py (信号生成) ──→  backtest.py (回测引擎) ──→  结果存入 backtest_results 表
                                                                      │
Web展示层                                                              │
FastAPI + ECharts  ◄──────────────────────────────────────────────────┘
```

---

## 五、关键发现与特点

### 优势
1. **架构清晰**：数据层/分析层/策略层/Web层 分离，模块职责明确
2. **技术指标全面**：MA/EMA/MACD/RSI/KDJ/布林带/量比，均为纯Pandas/NumPy实现
3. **多因子评分科学**：3σ缩尾+Z-Score标准化，避免异常值干扰
4. **双数据源**：AKShare + 腾讯财经API，后者多线程速度快，适合全市场更新
5. **TTM EPS计算严谨**：正确实现滚动四季度EPS = 最近完整年度 + 最新一期 - 去年同期
6. **主力资金流权重最高(1.5)**：体现了对A股资金面的重视

### 已知局限
1. **无独立止损模块**：策略完全依靠信号反转退出交易，无固定百分比止损/追踪止损
2. **回测买入时机简化**：使用当日收盘价买入（注释提到次日开盘价但未实现）
3. **无通知/推送功能**：Telegram/邮件/微信均未实现，用户需主动查看
4. **无回测历史查询**：回测结果存入DB但无API/页面查询
5. **matplotlib 闲置**：已安装但代码中无任何引用
6. **代理清除代码重复**：多处脚本包含相同的代理清除补丁，未抽取为公共函数
7. **部分依赖闲置**：openpyxl、tabulate、pydantic-settings 已声明但未使用

### 依赖库（17个包）

| 状态 | 包名 |
|------|------|
| **核心使用** | akshare, pandas, numpy, fastapi, uvicorn, sqlalchemy, pydantic, jinja2, beautifulsoup4, lxml, requests, tqdm |
| **闲置** | matplotlib, openpyxl, tabulate, pydantic-settings |
| **重复声明** | jinja2 (大小写各一次) |

---

## 六、项目入口

- **主入口**：双击 `start.bat` 或运行 `python -m uvicorn web.app:app --host 127.0.0.1 --port 8000`，访问 `http://127.0.0.1:8000`
- **辅助入口**：`scripts/` 目录下 12 个独立运维脚本，按需手动执行

---

*本报告基于项目全文件逐一阅读分析生成，涵盖 35 个 Python 文件、5 个 HTML 模板、1 个 JS 图表文件及全部配置文件。*
