/**
 * Lightweight zero-dependency Canvas charts for Admin Dashboard & Sales Reports
 */
(function () {
  window.renderRevenueBarChart = function (canvasId, labels, retailData, wholesaleData, posData) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;

    function draw() {
      const ctx = canvas.getContext("2d");
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.parentElement.getBoundingClientRect();
      const width = Math.max(320, Math.floor(rect.width || canvas.parentElement.clientWidth || 640));
      const height = 270;
      canvas.width = width * dpr;
      canvas.height = height * dpr;
      canvas.style.width = width + "px";
      canvas.style.height = height + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      ctx.clearRect(0, 0, width, height);
      const pad = { top: 24, right: 16, bottom: 42, left: 54 };
      const plotW = width - pad.left - pad.right;
      const plotH = height - pad.top - pad.bottom;

      const totals = labels.map((_, i) => (retailData[i] || 0) + (wholesaleData[i] || 0) + (posData[i] || 0));
      const maxVal = Math.max(100, ...totals) * 1.15;

      // Grid lines
      ctx.strokeStyle = "#e2e8f0";
      ctx.fillStyle = "#64748b";
      ctx.font = "11px sans-serif";
      ctx.textAlign = "right";
      for (let s = 0; s <= 4; s++) {
        const y = pad.top + plotH - (plotH * s) / 4;
        const val = Math.round((maxVal * s) / 4);
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(width - pad.right, y);
        ctx.stroke();
        ctx.fillText(val >= 1000 ? (val / 1000).toFixed(1) + "k" : String(val), pad.left - 8, y + 4);
      }

      const barGroupW = plotW / Math.max(1, labels.length);
      const barW = Math.max(8, Math.min(26, barGroupW * 0.56));
      const labelStep = Math.max(1, Math.ceil((labels.length * 48) / Math.max(1, plotW)));

      labels.forEach((lbl, i) => {
        const x = pad.left + i * barGroupW + (barGroupW - barW) / 2;
        const rH = ((retailData[i] || 0) / maxVal) * plotH;
        const wH = ((wholesaleData[i] || 0) / maxVal) * plotH;
        const pH = ((posData[i] || 0) / maxVal) * plotH;

        let yCursor = pad.top + plotH;

        if (rH > 0) {
          yCursor -= rH;
          ctx.fillStyle = "#2563eb";
          ctx.fillRect(x, yCursor, barW, rH);
        }
        if (wH > 0) {
          yCursor -= wH;
          ctx.fillStyle = "#0f2747";
          ctx.fillRect(x, yCursor, barW, wH);
        }
        if (pH > 0) {
          yCursor -= pH;
          ctx.fillStyle = "#059669";
          ctx.fillRect(x, yCursor, barW, pH);
        }

        if (i % labelStep === 0) {
          ctx.fillStyle = "#475569";
          ctx.font = "10.5px sans-serif";
          ctx.textAlign = "center";
          ctx.fillText(lbl, x + barW / 2, pad.top + plotH + 18);
        }
      });
    }

    draw();
    window.addEventListener("resize", draw);
  };

  window.renderDonutChart = function (canvasId, segments) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const size = 220;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    canvas.style.width = size + "px";
    canvas.style.height = size + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const total = segments.reduce((acc, s) => acc + s.value, 0);
    const cx = size / 2;
    const cy = size / 2;
    const radius = 84;
    const inner = 52;

    if (total <= 0) {
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fillStyle = "#e2e8f0";
      ctx.fill();
      ctx.beginPath();
      ctx.arc(cx, cy, inner, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      return;
    }

    let angle = -Math.PI / 2;
    segments.forEach((seg) => {
      if (seg.value <= 0) return;
      const slice = (seg.value / total) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, radius, angle, angle + slice);
      ctx.closePath();
      ctx.fillStyle = seg.color;
      ctx.fill();
      angle += slice;
    });

    ctx.beginPath();
    ctx.arc(cx, cy, inner, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();

    ctx.fillStyle = "#0f2747";
    ctx.font = "bold 18px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(String(total), cx, cy + 4);
    ctx.fillStyle = "#64748b";
    ctx.font = "11px sans-serif";
    ctx.fillText("Total", cx, cy + 19);
  };
})();
