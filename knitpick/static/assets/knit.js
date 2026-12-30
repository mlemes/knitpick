import { brokenOutline, cuffGaps, rightSleeve } from '../cuff.js';

// The palette and trim surround the *same* 24 × 24 occupancy map used by the model.
const palettes = {
  red: ['#ac1247', '#ec254e', '#ff4766', '#7a1d41', '#ffcb60'],
  green: ['#006362', '#00937c', '#29b296', '#075253', '#ffd568'],
};
const cream = '#fff5da',
  ink = '#321847';
const snow = [
  '001000100',
  '000101000',
  '101010101',
  '010111010',
  '001111100',
  '010111010',
  '101010101',
  '000101000',
  '001000100',
];
function tile(x, y) {
  const k = (x + 1100) % 11;
  const j = (y + 100) % 10;
  return k < 9 && j < 9 && snow[j][k] === '1';
}

export function draw(canvas, frame, lost = 0) {
  const c = canvas.getContext('2d');
  const [shade, base, high, rib, gold] = palettes[frame.yarn];
  const band = frame.trim === 'light' ? cream : rib;
  c.setTransform(2, 0, 0, 2, 0, 0);
  c.clearRect(0, 0, 640, 540);
  c.lineJoin = 'round';
  c.lineCap = 'round';
  function fill(path, color, stroke, width = 3) {
    const p = new Path2D(path);
    c.fillStyle = color;
    c.fill(p);
    if (stroke) {
      c.lineWidth = width;
      c.strokeStyle = stroke;
      c.stroke(p);
    }
    return p;
  }
  function line(d, color, width) {
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke(new Path2D(d));
  }
  function stitch(x, y, w, h, color) {
    const d =
      'M' +
      (x - w * 0.29) +
      ' ' +
      (y - h * 0.29) +
      ' l' +
      w * 0.29 +
      ' ' +
      h * 0.63 +
      ' l' +
      w * 0.29 +
      ' ' +
      -h * 0.63;
    line(d, color, w * 0.45);
  }
  function stitches(x, y, w, h, cols, rows, tint) {
    const dx = w / cols,
      dy = h / rows;
    for (let j = 0; j < rows; j++)
      for (let i = 0; i < cols; i++) {
        stitch(x + (i + 0.5) * dx, y + (j + 0.5) * dy, dx, dy, tint(i, j));
      }
  }
  function cuff(x, y, w, h, gaps = []) {
    c.beginPath();
    if (gaps.length) brokenOutline(c, gaps);
    else c.roundRect(x, y, w, h, 7);
    c.fillStyle = rib;
    c.fill();
    c.lineWidth = 3;
    c.strokeStyle = ink;
    c.stroke();
    c.save();
    c.clip();
    for (let i = 5; i < w - 2; i += 6) {
      line('M' + (x + i) + ' ' + (y + 3) + 'v' + (h - 6), base, 3.5);
      line('M' + (x + i - 1) + ' ' + (y + 4) + 'v' + (h - 9), high, 1);
    }
    c.fillStyle = band;
    c.fillRect(x + 2, y + 6, w - 4, 4);
    c.fillStyle = gold;
    c.fillRect(x + 2, y + 13, w - 4, 2);
    c.restore();
  }
  // Each sleeve has its own direction of knitting. Cuffs and body cast small seams.
  for (const side of [-1, 1]) {
    c.save();
    c.translate(320, 0);
    c.scale(side, 1);
    c.translate(-320, 0);
    rightSleeve(c);
    const sleeve =
      'M-73 2 Q-2-34 39 35 Q57 70 52 118 L47 300 Q48 317 37 319 L-37 319 Q-51 317-51 300 L-65 125Z';
    const p = fill(sleeve, shade, ink, 4);
    c.save();
    c.clip(p);
    stitches(-63, -3, 120, 330, 18, 47, (x, y) => {
      if ([11, 15, 27, 31, 39, 41].includes(y)) return band;
      if ([13, 29].includes(y)) return x % 2 ? gold : base;
      if (y >= 17 && y <= 25 && tile(x - 4, y - 17)) return cream;
      if (y > 32 && y < 39 && Math.abs((x % 6) - 3) === y - 34) return gold;
      return (x + 5 * y) % 29 === 0 ? high : base;
    });
    const shading = c.createLinearGradient(-58, 0, 57, 0);
    shading.addColorStop(0, '#24002c88');
    shading.addColorStop(0.5, '#24002c00');
    shading.addColorStop(1, '#24002c28');
    c.fillStyle = shading;
    c.fillRect(-68, -10, 125, 350);
    c.restore();
    cuff(-44, 311, 87, 40, side === 1 ? cuffGaps(lost) : []);
    c.restore();
  }
  const torso =
    'M249 55 Q320 92 391 55 L472 83 Q493 89 489 115 L475 208 L480 441 Q480 461 463 464 L177 464 Q160 461 160 441 L165 208 L151 115 Q147 89 168 83Z';
  const panel = fill(torso, shade, ink, 4);
  c.save();
  c.clip(panel);
  // Central motif spans 24 double stitches, from x=200 to x=440.
  stitches(140, 47, 360, 420, 72, 74, (x, y) => {
    if (y < 19 || y > 60) {
      const v = y > 60 ? y - 61 : y - 6;
      if (v === 0 || v === 12 || v === 2 || v === 10) return band;
      if (v === 1 || v === 11) return x % 2 === 0 ? gold : shade;
      if (v > 2 && v < 10) {
        const d = Math.abs(((x + 4) % 10) - 5);
        if (d + Math.abs(v - 6) === 3) return cream;
        if (d === 0 && v === 6) return gold;
        if (d === 5 && v === 6) return band;
        return rib;
      }
    }
    if (y > 18 && y < 61) {
      const row = Math.floor(((y - 19) * 24) / 42),
        col = Math.floor((x - 12) / 2);
      if (row < 24 && frame.rows[row]?.[col] === '1') return cream;
      if ((x < 16 || x >= 56) && tile(x - 1, y - 1) && y % 20 >= 1 && y % 20 < 10) return band;
      if (((x + 3) % 8 === 0 && y % 8 === 0) || ((x + 7) % 8 === 0 && y % 8 === 4)) return high;
    }
    return (x * 7 + y * 31) % 17 === 0 ? high : base;
  });
  const shadow = c.createLinearGradient(160, 0, 480, 0);
  shadow.addColorStop(0, '#2d05304a');
  shadow.addColorStop(0.09, '#2d053000');
  shadow.addColorStop(0.87, '#2d053000');
  shadow.addColorStop(1, '#2d05304a');
  c.fillStyle = shadow;
  c.fillRect(140, 40, 360, 430);
  c.restore();
  cuff(165, 452, 310, 43);
  fill('M241 53 Q317 33 399 53 Q391 104 320 108 Q248 104 241 53Z', rib, ink);
  fill('M242 51 Q320 91 398 51 L402 73 Q385 121 320 123 Q255 121 238 73Z', shade, ink);
  for (let i = -13; i <= 13; i++) {
    const k = i / 13,
      q = k * k;
    line(
      'M' + (320 + 75 * k) + ' ' + (74 - 18 * q) + 'L' + (320 + 78 * k) + ' ' + (119 - 45 * q),
      base,
      4,
    );
  }
  line('M242 54Q320 95 398 54', ink, 3);
  line('M242 71Q258 116 320 117Q382 116 398 71', band, 4);
}
