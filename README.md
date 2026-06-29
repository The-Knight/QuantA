# QuantA — A股量化分析工具

A股多因子量化分析与回测平台，集数据获取、技术分析、基本面分析、多因子评分、策略回测和 Web 可视化于一体。

## 功能特性

### 数据层
- **多数据源**：AKShare + 腾讯财经 API + 同花顺财务数据
- **增量更新**：支持每日收盘后自动更新 K 线和资金流向数据
- **SQLite 存储**：5 张核心表（stocks / daily_kline / capital_flow / financials / backtest_results）

### 分析引擎
- **技术指标**：MA/EMA/MACD/RSI/KDJ/布林带/量比，纯 Pandas/NumPy 实现，无需 TA-Lib
- **基本面因子**：PE/PB/ROE/营收增速/利润增速，百分位排名评分
- **A股特色因子**：主力资金流入、换手率异常、量价配合
- **多因子评分**：3σ 缩尾 + Z-Score 标准化，8 因子加权综合评分

### 策略回测
- **预设策略**：双均线金叉、MACD 金叉、RSI 超卖反弹、买入持有基准
- **绩效指标**：总收益率、年化收益率、最大回撤、夏普比率、胜率、盈亏比
- **交易模拟**：含手续费、滑点的真实交易模拟

### Web 界面
- **首页**：指数行情（上证/深证/创业板/沪深300/中证500）+ 涨幅榜/跌幅榜/成交额榜（各 Top 20）+ 快捷入口
- **个股详情**：K 线图 + 技术指标切换 + 资金流向图 + 基本面数据
- **多因子选股器**：自定义行业筛选 + 8 因子权重调节 + CSV 导出
- **策略回测**：参数配置 + 净值曲线 + 交易明细
- **数据库概览**：各表记录数统计
- **排行榜**：完整版 Top 500，三榜 Tab 切换

## 技术栈

| 层 | 技术 |
|---|---|
| 数据获取 | AKShare、腾讯财经 API、同花顺 |
| 数据存储 | SQLite + SQLAlchemy ORM |
| 后端 | FastAPI + Uvicorn |
| 前端 | Jinja2 + Bootstrap 5 + ECharts 5 (CDN) |
| 指标计算 | pandas / numpy 纯计算 |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 初始化数据库并导入股票列表
python scripts/init_db.py --with-import

# 3. 拉取 K 线数据（腾讯数据源，速度快）
python scripts/update_kline_tencent.py

# 4. 拉取资金流向（AKShare，较慢）
python scripts/update_data.py 100

# 5. 拉取财务数据
python scripts/fetch_financials.py

# 6. 启动 Web 服务
python -m uvicorn web.app:app --reload --host 127.0.0.1 --port 8000
# 浏览器访问 http://127.0.0.1:8000
```

## 项目结构

```
quant/
├── config.py              # 全局配置
├── database.py            # 数据库引擎
├── models.py              # ORM 模型（5 张表）
├── requirements.txt       # Python 依赖
├── start.bat              # Windows 一键启动
│
├── analysis/              # 分析引擎
│   ├── technical.py       #   技术指标（MA/MACD/RSI/KDJ/BOLL）
│   ├── fundamental.py     #   基本面因子（PE/PB/ROE）
│   ├── ashare.py          #   A股特色因子（资金流/换手率/量价）
│   └── scoring.py         #   多因子评分系统
│
├── data/                  # 数据层
│   ├── fetcher.py         #   AKShare 数据获取
│   ├── importer.py        #   数据导入
│   └── updater.py         #   增量更新
│
├── strategy/              # 策略层
│   ├── presets.py          #   预设策略
│   └── backtest.py        #   回测引擎
│
├── web/                   # Web 应用
│   ├── app.py             #   FastAPI 入口
│   ├── routers/
│   │   ├── api.py         #   REST API
│   │   └── pages.py       #   页面路由
│   ├── templates/         #   HTML 模板
│   └── static/js/         #   ECharts 图表
│
├── scripts/               # 运维脚本
│   ├── init_db.py         #   数据库初始化
│   ├── fetch_data.py      #   一站式数据拉取
│   ├── update_kline_tencent.py  # 腾讯 K 线更新（推荐）
│   ├── update_data.py     #   AKShare 数据更新
│   ├── fetch_financials.py #  财务数据获取
│   └── ...
│
└── data_cache/            # 本地 JSON 缓存
```

## 页面路由

| 路径 | 功能 |
|---|---|
| `/` | 首页：指数行情 + 涨跌幅/成交额排行 + 快捷入口 |
| `/stock/{code}` | 个股详情：K 线图 + 技术指标 + 资金流向 + 基本面 |
| `/screener` | 多因子选股器：权重自定义 + CSV 导出 |
| `/backtest` | 策略回测：参数配置 + 净值曲线 + 交易明细 |
| `/rankings` | 排行榜：Top 500，涨幅/跌幅/成交额 Tab 切换 |
| `/db-overview` | 数据库概览：各表记录数统计 |

## API 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/search?q=xxx` | 股票模糊搜索 |
| GET | `/api/kline/{code}` | K 线 + 技术指标 |
| GET | `/api/fund_flow/{code}` | 资金流向 |
| POST | `/api/screen` | 多因子选股 |
| POST | `/api/backtest` | 运行回测 |
| GET | `/api/strategies` | 可用策略列表 |
| GET | `/api/market_overview` | 市场概览（含排行榜） |
| GET | `/api/rankings?limit=500` | 完整排行榜数据 |
| GET | `/api/index_quotes` | 主要指数实时行情 |
| GET | `/api/db_overview` | 数据库统计信息 |

## 每日自动更新

项目支持通过定时任务在每个交易日收盘后（16:30）自动更新 K 线数据。也可手动执行：

```bash
# 推荐：腾讯数据源（快速，全市场约 25 分钟）
python scripts/update_kline_tencent.py

# AKShare 数据源（更全面但较慢）
python scripts/update_data.py 100
```

## License

MIT
