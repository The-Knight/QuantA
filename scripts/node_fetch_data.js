// Node.js: fetch A-share kline from Tencent QQ Finance API
// Reads stock list from local cache. Run: node scripts/node_fetch_data.js [stock_limit]
const fs = require('fs');
const path = require('path');

const DATA_DIR = path.join(__dirname, '..', 'data_cache');
const KLINE_DIR = path.join(DATA_DIR, 'klines');
if (!fs.existsSync(KLINE_DIR)) fs.mkdirSync(KLINE_DIR, {recursive: true});

const DELAY = 500;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const AGENT = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'};

// Tencent QQ Finance response columns:
// [date, open, close, high, low, volume(lots), {}, amplitude%, amount(wan), '']
function parseRecords(records, code) {
  return records.map(r => ({
    code: code,
    date: r[0],
    open: +r[1],
    close: +r[2],
    high: +r[3],
    low: +r[4],
    volume: typeof r[5] === 'number' ? r[5] : (typeof r[5] === 'string' ? parseFloat(r[5]) : 0),
    amount: typeof r[8] === 'number' ? r[8] * 10000 : (typeof r[8] === 'string' ? parseFloat(r[8]) * 10000 : 0),
    turnover_rate: 0,
    amplitude: typeof r[7] === 'number' ? r[7] : 0,
    pct_change: 0
  }));
}

async function fetchQQKline(code, market) {
  const symbol = (market === 'sh' ? 'sh' : 'sz') + code;
  const thisYear = new Date().getFullYear();
  let allData = [];

  for (const year of [thisYear - 2, thisYear - 1, thisYear]) {
    const url = 'https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get'
      + '?_var=kline_dayqfq' + year
      + '&param=' + symbol + ',day,' + year + '-01-01,' + (year+1) + '-12-31,640,qfq'
      + '&r=0.8205';
    try {
      const resp = await fetch(url, {headers: AGENT});
      const raw = await resp.text();
      const m = raw.match(/=\{(.*)/);
      if (!m) continue;
      const obj = JSON.parse('{' + m[1]);
      const sd = obj?.data?.[symbol] || {};
      const dayKey = sd.day ? 'day' : (sd.qfqday ? 'qfqday' : null);
      if (!dayKey) continue;
      const records = parseRecords(sd[dayKey], code);
      if (records.length > 0) allData = allData.concat(records);
    } catch(e) { /* skip year */ }
  }

  // Dedup by date and sort ascending
  const seen = new Set();
  const unique = [];
  for (const r of allData) {
    if (!seen.has(r.date)) { seen.add(r.date); unique.push(r); }
  }
  unique.sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0);

  // Calculate pct_change
  for (let j = 1; j < unique.length; j++) {
    const pc = unique[j-1].close;
    unique[j].pct_change = pc > 0 ? ((unique[j].close - pc) / pc) * 100 : 0;
  }
  unique[0].pct_change = 0;

  return unique;
}

async function main() {
  const limit = parseInt(process.argv[2]) || 100;
  const offset = parseInt(process.argv[3]) || 0;
  const cacheFile = path.join(DATA_DIR, 'stocks.json');
  if (!fs.existsSync(cacheFile)) {
    console.error('Error: stocks.json not found. Run python scripts/import_from_cache.py first.');
    process.exit(1);
  }
  const allStocks = JSON.parse(fs.readFileSync(cacheFile, 'utf-8'));
  console.log('[1/3] Stocks in cache: ' + allStocks.length);

  const stocks = allStocks.slice(offset, offset + limit);
  console.log('[2/3] Fetching kline for ' + stocks.length + ' stocks via QQ Finance API...');

  let kCount = 0, okCount = 0;
  for (let i = 0; i < stocks.length; i++) {
    const s = stocks[i];
    try {
      const kl = await fetchQQKline(s.code, s.market);
      if (kl && kl.length > 0) {
        fs.writeFileSync(path.join(KLINE_DIR, s.code + '.json'), JSON.stringify(kl));
        kCount += kl.length;
        okCount++;
      }
    } catch(e) { /* skip */ }
    if ((i+1) % 20 === 0 || i === stocks.length - 1) {
      console.log('  -> ' + (i+1) + '/' + stocks.length + ' done (' + okCount + ' ok, ' + kCount + ' rows)');
    }
    await sleep(DELAY);
  }
  console.log('[3/3] Done! Files: ' + okCount + ', Total kline rows: ' + kCount);
}

main().catch(e => { console.error(e); process.exit(1); });
