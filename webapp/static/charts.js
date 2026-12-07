"use strict";
// Biểu đồ ECharts cho màn Tiến độ, chép và chỉnh từ dashboard Company OS (D:\vietlinhai-company-os\dashboard\src):
//   theme-echarts.js (theme "vietlinhai"), charts.js (chart, glowLine, donut, countUp), mau.js (cột "bóng kính": toMau).
// Khác bản gốc: chỉ bản Sáng (đường không phát sáng), màu và chữ đọc từ biến CSS của app.css (app không có tokens.css),
// không dùng import (app.js là script thường) nên gói vào một đối tượng Charts.
const Charts = (() => {
  const token = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const HEX = /^#[0-9a-f]{6}$/i;
  const so = (hex, i) => parseInt(hex.slice(i, i + 2), 16);
  // Pha a → b theo t (0..1), trả #rrggbb.
  const tron = (a, b, t) => !HEX.test(a) || !HEX.test(b) ? a
    : "#" + [1, 3, 5].map(i => Math.round(so(a, i) + (so(b, i) - so(a, i)) * t).toString(16).padStart(2, "0")).join("");
  const alpha = (hex, a) => `rgba(${so(hex, 1)},${so(hex, 3)},${so(hex, 5)},${a})`;

  let themed = false;
  function registerTheme() {
    const t = token;
    const axis = {
      axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { color: t("--mute"), fontFamily: t("--f-mono"), fontSize: 11 },
      splitLine: { lineStyle: { color: t("--line-2"), type: [3, 5] } },
    };
    echarts.registerTheme("vietlinhai", {
      color: ["--sk-pv", "--sk-gt", "--sk-doc", "--sk-tu", "--pa"].map(t),
      backgroundColor: "transparent",
      textStyle: { fontFamily: t("--f-sans"), color: t("--ink") },
      grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
      categoryAxis: { ...axis, axisLine: { show: true, lineStyle: { color: t("--line") } }, splitLine: { show: false } },
      valueAxis: axis,
      tooltip: {
        backgroundColor: t("--surface"), borderColor: t("--line"),
        textStyle: { color: t("--ink"), fontSize: 12, fontFamily: t("--f-sans") },
        extraCssText: `border-radius:8px;box-shadow:${t("--sh-2")};`,
      },
      line: { symbol: "none", smooth: 0.35, lineStyle: { width: 2 } },
    });
    themed = true;
  }

  const live = new Set();
  function chart(el, option) {
    if (!el) return null;
    if (!themed) registerTheme();
    const c = echarts.init(el, "vietlinhai", { renderer: "canvas" });
    c.setOption({ animation: !reducedMotion(), animationDuration: 900, animationEasing: "cubicOut", ...option });
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(el);
    live.add({ c, ro });
    return c;
  }
  function disposeAll() {
    for (const { c, ro } of live) { ro.disconnect(); c.dispose(); }
    live.clear();
  }

  // Cột "bóng kính": gradient dọc tông sáng → tông chuẩn, vệt sáng nửa trên, quầng sáng cùng màu. name: biến CSS, tông sáng ở name-2.
  function gloss(name) {
    const c = token(name), c2 = token(name + "-2") || tron(c, "#ffffff", 0.55), trang = "#ffffff";
    const giua = t => tron(c2, c, Math.min(1, t / 0.75));
    return {
      color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: tron(c2, trang, 0.5) }, { offset: 0.46, color: tron(giua(0.46), trang, 0.1) },
        { offset: 0.52, color: giua(0.52) }, { offset: 0.75, color: c }, { offset: 1, color: c }]),
      shadowBlur: 12, shadowColor: alpha(c, 0.4),
    };
  }

  // Đường cong mượt, vùng tô gradient nhạt dần xuống trục.
  function glowLine(name, data, color, { width = 3 } = {}) {
    return {
      name, type: "line", data, smooth: 0.35, symbol: "none", showSymbol: false,
      lineStyle: { width, color }, itemStyle: { color },
      areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: alpha(color, 0.18) }, { offset: 1, color: alpha(color, 0) }]) },
      emphasis: { focus: "series" },
    };
  }

  // Donut: tổng ở giữa. parts: [{ name, value, color }]
  function donut(el, parts, { tong = null, nhan = "Tổng" } = {}) {
    const ds = parts.filter(p => p.value > 0), sum = ds.reduce((a, p) => a + p.value, 0);
    return chart(el, {
      tooltip: { trigger: "item", formatter: p => `${p.name}: <b>${p.value}</b> (${Math.round(p.percent)}%)` },
      title: {
        text: String(tong ?? sum), subtext: nhan, left: "center", top: "center", itemGap: 2,
        textStyle: { color: token("--ink"), fontSize: 30, fontWeight: 700, fontFamily: token("--f-mono") },
        subtextStyle: { color: token("--ink-2"), fontSize: 12, fontFamily: token("--f-sans") },
      },
      series: [{ type: "pie", radius: ["66%", "92%"], avoidLabelOverlap: true, padAngle: ds.length > 1 ? 2 : 0, itemStyle: { borderRadius: 6 },
        label: { show: false }, data: ds.map(p => ({ name: p.name, value: p.value, itemStyle: { color: p.color } })) }],
    });
  }

  // Số đếm lên ~0,9 giây (phần tử có data-n, data-dec).
  function countUp(root) {
    const els = [...root.querySelectorAll("[data-n]")];
    if (!els.length || reducedMotion()) return;
    const ms = 900, start = performance.now(), targets = els.map(el => Number(el.dataset.n));
    const fmt = (el, v) => { el.textContent = v.toLocaleString("vi-VN", { maximumFractionDigits: Number(el.dataset.dec || 0) }); };
    const step = now => {
      const k = Math.min(1, (now - start) / ms), e = 1 - Math.pow(1 - k, 3);
      els.forEach((el, i) => fmt(el, Math.round(targets[i] * e)));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  return { token, alpha, chart, disposeAll, gloss, glowLine, donut, countUp };
})();
