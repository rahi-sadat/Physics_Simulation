// SPDX-License-Identifier: AGPL-3.0-only
export interface GraphSeries {
  label: string;
  unit: string;
  values: number[];
  color: string;
  dash: number[];
}

export interface GraphOptions {
  /** Draw each curve only up to `time`, with a dot at its head: the graph grows as it plays. */
  live?: boolean;
  /** Put the series side by side instead of stacked. */
  columns?: boolean;
  /** Text and axis colour; defaults to the canvas's CSS colour. */
  ink?: string;
  /**
   * Match the bitmap to the canvas's on-screen width (its CSS must fix the width),
   * so text keeps its size on a phone; a narrow canvas stacks the series.
   */
  fit?: boolean;
}

export function drawGraphs(
  canvas: HTMLCanvasElement,
  times: readonly number[],
  series: GraphSeries[],
  time: number,
  numeric: (value: number, places: number) => string = (value, places) =>
    value.toFixed(places),
  font = "sans-serif",
  options: GraphOptions = {},
) {
  const ctx = canvas.getContext("2d")!;
  const n = Math.max(1, series.length);
  let width = canvas.width,
    height = canvas.height,
    columns = !!options.columns;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (options.fit && canvas.clientWidth > 0) {
    const dpr = window.devicePixelRatio || 1;
    width = canvas.clientWidth;
    columns = columns && width / n >= 220;
    height = columns ? 200 : n * 130;
    const w = Math.round(width * dpr),
      h = Math.round(height * dpr);
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  ctx.clearRect(0, 0, width, height);
  const ink =
    options.ink ||
    (canvas.isConnected && getComputedStyle(canvas).color) ||
    "#102b44";
  const cw = columns ? width / n : width,
    ch = columns ? height : height / n;
  const duration = times.at(-1) || 1;
  series.forEach((line, index) => {
    const left = columns ? index * cw : 0,
      top = columns ? 0 : index * ch;
    const x0 = left + 52,
      x1 = left + cw - 14,
      y0 = top + 28,
      y1 = top + ch - 22;
    const min = Math.min(0, ...line.values),
      max = Math.max(0, ...line.values, min + 1e-8),
      span = max - min || 1;
    const X = (t: number) => x0 + ((x1 - x0) * t) / duration,
      Y = (v: number) => y1 - ((y1 - y0) * (v - min)) / span;
    ctx.font = `13px ${font}`;
    ctx.fillStyle = ink;
    ctx.globalAlpha = 1;
    ctx.fillText(`${line.label} (${line.unit})`, left + 8, top + 17);
    // light grid, then axes
    ctx.globalAlpha = 0.14;
    ctx.strokeStyle = ink;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let k = 1; k < 4; k++) {
      const y = y0 + ((y1 - y0) * k) / 4;
      ctx.moveTo(x0, y);
      ctx.lineTo(x1, y);
    }
    ctx.stroke();
    ctx.globalAlpha = 0.55;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x0, y1);
    ctx.lineTo(x1, y1);
    if (min < 0 && max > 0) {
      ctx.moveTo(x0, Y(0));
      ctx.lineTo(x1, Y(0));
    }
    ctx.stroke();
    ctx.globalAlpha = 0.8;
    ctx.font = `11px ${font}`;
    ctx.fillText(numeric(max, 2), left + 4, y0 + 9);
    ctx.fillText(numeric(min, 2), left + 4, y1);
    ctx.fillText(`${numeric(duration, 2)} s`, x1 - 44, top + ch - 5);
    ctx.globalAlpha = 1;
    // the curve
    ctx.strokeStyle = line.color;
    ctx.lineWidth = 2;
    ctx.setLineDash(options.live ? [] : line.dash);
    ctx.beginPath();
    let head: [number, number] | null = null;
    for (let i = 0; i < line.values.length; i++) {
      if (options.live && times[i] > time) {
        // finish exactly at the current time
        const a = i - 1;
        if (a >= 0) {
          const f = (time - times[a]) / (times[i] - times[a] || 1);
          const v = line.values[a] + (line.values[i] - line.values[a]) * f;
          ctx.lineTo(X(time), Y(v));
          head = [X(time), Y(v)];
        }
        break;
      }
      const p: [number, number] = [X(times[i]), Y(line.values[i])];
      if (i === 0) ctx.moveTo(...p);
      else ctx.lineTo(...p);
      head = p;
    }
    ctx.stroke();
    ctx.setLineDash([]);
    if (options.live && head) {
      ctx.fillStyle = line.color;
      ctx.beginPath();
      ctx.arc(head[0], head[1], 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 0.25;
      ctx.beginPath();
      ctx.arc(head[0], head[1], 9, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
    } else {
      ctx.setLineDash([2, 3]);
      ctx.strokeStyle = ink;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(X(time), y0);
      ctx.lineTo(X(time), y1);
      ctx.stroke();
      ctx.setLineDash([]);
    }
  });
}
