
/**
 * ECharts chart wrappers for the quant analysis tool.
 */

function renderKlineChart(domId, data, overlayType, subChartType) {
  var dom = document.getElementById(domId);
  if (!dom) return;
  var chart = echarts.init(dom);

  var dates = data.dates || [];
  var ohlc = data.ohlc || [];
  var volumes = data.volumes || [];
  var pctChanges = data.pct_changes || [];

  var series = [
    {
      name: "K线",
      type: "candlestick",
      data: ohlc,
      itemStyle: {color: "#e53935", color0: "#43a047", borderColor: "#e53935", borderColor0: "#43a047"},
    }
  ];

  if (overlayType === "ma") {
    [["ma5","5日均线"],["ma10","10日均线"],["ma20","20日均线"],["ma60","60日均线"]].forEach(function(pair, i) {
      var key = pair[0], cname = pair[1];
      var colors = ["#f57c00","#1976d2","#9c27b0","#00897b"];
      if (data[key]) series.push({name: cname, type: "line", data: data[key], smooth: true, lineStyle: {width: 1}, symbol: "none", itemStyle: {color: colors[i]}});
    });
  } else if (overlayType === "boll") {
    [["boll_upper","上轨"],["boll_mid","中轨"],["boll_lower","下轨"]].forEach(function(pair, i) {
      var key = pair[0], cname = pair[1];
      var colors = ["#e53935","#1976d2","#43a047"];
      var styles = ["dashed","solid","dashed"];
      if (data[key]) series.push({name: cname, type: "line", data: data[key], smooth: true, lineStyle: {width: 1, type: styles[i]}, symbol: "none", itemStyle: {color: colors[i]}});
    });
  }

  var subSeries = [];
  var subGrid = {left:60, right:20, top:"68%", height:"22%"};

  if (subChartType === "macd" && data.dif) {
    subSeries.push(
      {name:"DIF", type:"line", data:data.dif, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#1976d2"}},
      {name:"DEA", type:"line", data:data.dea, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#f57c00"}},
      {name:"MACD", type:"bar", data:data.macd, xAxisIndex:1, yAxisIndex:1,
       itemStyle:{color: function(p) { return p.value >= 0 ? "#e53935" : "#43a047"; }}}
    );
  } else if (subChartType === "rsi" && data.rsi6) {
    subSeries.push(
      {name:"RSI(6)", type:"line", data:data.rsi6, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1.2}, symbol:"none", itemStyle:{color:"#9c27b0"}},
      {name:"RSI(12)", type:"line", data:data.rsi12, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#00897b"}}
    );
  } else if (subChartType === "kdj" && data.k) {
    subSeries.push(
      {name:"K值", type:"line", data:data.k, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#1976d2"}},
      {name:"D值", type:"line", data:data.d, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#f57c00"}},
      {name:"J值", type:"line", data:data.j, xAxisIndex:1, yAxisIndex:1, lineStyle:{width:1}, symbol:"none", itemStyle:{color:"#9c27b0"}}
    );
  }

  chart.setOption({
    tooltip: {
      trigger:"axis",
      axisPointer:{type:"cross"},
      formatter: function(params) {
        var lines = [];
        for (var i = 0; i < params.length; i++) {
          var p = params[i];
          if (!p || p.componentType !== "series") continue;
          var name = p.seriesName || "";
          var val = p.value;
          if (val === undefined || val === null) continue;
          if (p.seriesType === "candlestick") {
            var idx = p.dataIndex;
            var candle = ohlc[idx];
            if (candle) {
              var d = dates[idx] || "";
              var v = volumes[idx] || 0;
              var pc = pctChanges[idx] || 0;
              lines.push("<b>" + d + "</b>");
              lines.push("开盘: " + candle[0].toFixed(2));
              lines.push("收盘: " + candle[1].toFixed(2));
              lines.push("最低: " + candle[2].toFixed(2));
              lines.push("最高: " + candle[3].toFixed(2));
              lines.push("成交量: " + v.toFixed(0));
              lines.push("涨跌幅: " + (pc >= 0 ? "+" : "") + pc.toFixed(2) + "%");
            }
          } else if (typeof val === "number") {
            lines.push(name + ": " + val.toFixed(2));
          } else if (Array.isArray(val) && val.length >= 2) {
            lines.push(name + ": " + val[1].toFixed(2));
          }
        }
        return lines.join("<br/>");
      }
    },
    legend: {data: series.concat(subSeries).map(function(s){return s.name;}), top:5, textStyle:{fontSize:11}},
    axisPointer: {link:[{xAxisIndex:"all"}]},
    grid: [{left:60, right:20, top:40, height:"55%"}, subGrid],
    xAxis: [
      {type:"category", data:dates, gridIndex:0, axisLabel:{fontSize:10}, boundaryGap:true},
      {type:"category", data:dates, gridIndex:1, axisLabel:{show:false}, boundaryGap:true},
    ],
    yAxis: [{scale:true, gridIndex:0}, {scale:true, gridIndex:1}],
    dataZoom: [
      {type:"inside", xAxisIndex:[0,1], start:60, end:100},
      {type:"slider", xAxisIndex:[0,1], bottom:5, height:20},
    ],
    series: series.concat(subSeries),
  }, true);
  window.addEventListener("resize", function(){ chart.resize(); });
}


function renderFlowChart(domId, data) {
  var dom = document.getElementById(domId);
  if (!dom) return;
  var chart = echarts.init(dom);
  chart.setOption({
    tooltip: {trigger:"axis"},
    legend: {data:["主力","超大单","大单"], top:5},
    grid: {left:60, right:20, top:35, bottom:30},
    xAxis: {type:"category", data:data.dates, axisLabel:{fontSize:10, rotate:30}},
    yAxis: {type:"value", name:"元", axisLabel:{formatter: function(v) { return (v/10000).toFixed(0) + "万"; }}},
    series: [
      {name:"主力", type:"bar", data:data.main_net, itemStyle:{color:"#1976d2"}},
      {name:"超大单", type:"bar", data:data.super_large, itemStyle:{color:"#e53935"}},
      {name:"大单", type:"bar", data:data.large, itemStyle:{color:"#f57c00"}},
    ],
  });
  window.addEventListener("resize", function(){ chart.resize(); });
}


/**
 * Render minute (time-sharing) chart with price line + volume bars
 */
function renderMinuteChart(domId, data) {
  var dom = document.getElementById(domId);
  if (!dom) return;
  var chart = echarts.init(dom);

  var times = data.times || [];
  var prices = data.prices || [];
  var volumes = data.volumes || [];
  var prevClose = data.prev_close;

  // Format times for display: "0930" -> "09:30"
  var displayTimes = times.map(function(t) {
    if (t.length === 4) return t.slice(0,2) + ":" + t.slice(2);
    return t;
  });

  // Calculate avg price line (VWAP) - volumes are in 手(lots), 1 lot = 100 shares
  var totalAmount = 0, totalShares = 0;
  var avgPrices = [];
  for (var i = 0; i < prices.length; i++) {
    totalAmount += (data.amounts && data.amounts[i]) || 0;
    totalShares += (volumes[i] || 0) * 100; // convert 手 to 股
    avgPrices.push(totalShares > 0 ? Math.round(totalAmount / totalShares * 100) / 100 : prices[i]);
  }

  // Format volumes
  var volTexts = volumes.map(function(v) {
    if (v >= 10000) return (v / 10000).toFixed(1) + "万";
    return v;
  });

  // Price color based on prev close
  var priceColor = prevClose ? (prices[prices.length-1] >= prevClose ? "#e53935" : "#43a047") : "#1976d2";

  chart.setOption({
    animation: false,
    tooltip: {
      trigger: "axis",
      formatter: function(params) {
        if (!params || !params.length) return "";
        var idx = params[0].dataIndex;
        var lines = ["<b>" + displayTimes[idx] + "</b>"];
        for (var i = 0; i < params.length; i++) {
          var p = params[i];
          if (p.seriesName === "价格") {
            var chg = prevClose ? ((p.value - prevClose) / prevClose * 100).toFixed(2) : "--";
            lines.push("价格: " + p.value.toFixed(2) + " (" + (chg >= 0 ? "+" : "") + chg + "%)");
          } else if (p.seriesName === "均价") {
            lines.push("均价: " + p.value.toFixed(2));
          } else if (p.seriesName === "成交量") {
            lines.push("成交量: " + volTexts[idx]);
          }
        }
        return lines.join("<br/>");
      }
    },
    legend: {data: ["价格", "均价"], top: 5, textStyle: {fontSize: 11}, selected: {"价格": true, "均价": true}},
    grid: [{left: 60, right: 20, top: 40, height: "55%"}, {left: 60, right: 20, top: "70%", height: "22%"}],
    xAxis: [
      {type: "category", data: displayTimes, gridIndex: 0, axisLabel: {fontSize: 10}, boundaryGap: false},
      {type: "category", data: displayTimes, gridIndex: 1, axisLabel: {show: false}, boundaryGap: false}
    ],
    yAxis: [
      {
        type: "value", gridIndex: 0, scale: true,
        axisLabel: {fontSize: 10},
        splitLine: {lineStyle: {type: "dashed"}},
        // Show prev close reference line
      },
      {
        type: "value", gridIndex: 1, scale: true,
        axisLabel: {fontSize: 10, formatter: function(v) { return (v/10000).toFixed(0) + "万"; }},
        splitLine: {show: false}
      }
    ],
    series: [
      {
        name: "价格", type: "line", data: prices, xAxisIndex: 0, yAxisIndex: 0,
        symbol: "none", lineStyle: {width: 1.5, color: priceColor},
        markLine: prevClose ? {
          silent: true, symbol: "none",
          lineStyle: {type: "dashed", color: "#999", width: 1},
          data: [{yAxis: prevClose}],
          label: {formatter: "昨收 {c}", fontSize: 10}
        } : undefined
      },
      {
        name: "均价", type: "line", data: avgPrices, xAxisIndex: 0, yAxisIndex: 0,
        symbol: "none", lineStyle: {width: 1, color: "#f57c00", type: "dashed"}
      },
      {
        name: "成交量", type: "bar", data: volumes, xAxisIndex: 1, yAxisIndex: 1,
        itemStyle: {
          color: function(p) {
            var idx = p.dataIndex;
            return idx > 0 && prices[idx] >= prices[idx-1] ? "#e53935" : "#43a047";
          }
        }
      }
    ]
  });
  window.addEventListener("resize", function() { chart.resize(); });
}
