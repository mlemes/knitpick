// Sleeve-local coordinates shared by the knit and the pulled yarn.
const stitchSlots = [13, -8, 32, -28];
const cuffEnd = 351;
let animation;

export function cuffGaps(lost) {
  return stitchSlots.slice(0, lost).sort((a, b) => a - b);
}

export function rightSleeve(context) {
  context.translate(468, 94);
  context.rotate(-0.365);
}

export function brokenOutline(context, gaps) {
  context.moveTo(-37, 311);
  context.lineTo(36, 311);
  context.quadraticCurveTo(43, 311, 43, 318);
  context.lineTo(43, cuffEnd - 5);
  context.quadraticCurveTo(43, cuffEnd, 38, cuffEnd);
  for (const x of [...gaps].reverse()) {
    context.lineTo(x + 8, cuffEnd);
    context.quadraticCurveTo(x + 5, 344, x + 5, 334);
    context.quadraticCurveTo(x + 3, 322, x, 323);
    context.quadraticCurveTo(x - 6, 324, x - 5, 335);
    context.lineTo(x - 7, cuffEnd - 2);
    context.lineTo(x - 9, cuffEnd);
  }
  context.lineTo(-37, cuffEnd);
  context.quadraticCurveTo(-44, cuffEnd, -44, cuffEnd - 7);
  context.lineTo(-44, 318);
  context.quadraticCurveTo(-44, 311, -37, 311);
  context.closePath();
}

export function showThreads(canvas, yarn, lost, animate) {
  cancelAnimationFrame(animation);
  const gaps = cuffGaps(lost);
  canvas.hidden = !gaps.length;
  if (!gaps.length) return;
  const context = canvas.getContext('2d');
  const colors = yarn === 'red' ? ['#631537', '#f84468', '#ff9c99'] :
    ['#093e43', '#009c84', '#76dbc0'];
  const start = performance.now();

  function paint(time) {
    context.setTransform(2, 0, 0, 2, 0, 0);
    context.clearRect(0, 0, 640, 540);
    rightSleeve(context);
    context.lineCap = 'round';
    context.lineJoin = 'round';
    gaps.forEach((x, i) => {
      const progress = animate ? Math.max(0, Math.min(1, (time - start - i * 75) / 620)) : 1;
      const length = 1 - (1 - progress) ** 3;
      const tail = (27 + (i % 2) * 12) * length;
      const curl = (13 + (i % 2) * 6) * length;
      context.beginPath();
      context.moveTo(x - 4, 330);
      context.bezierCurveTo(x + curl / 2, 335, x - curl, 341 + tail / 2, x - curl, 344 + tail / 2);
      context.bezierCurveTo(x - curl, 347 + tail, x + curl, 340 + tail, x + curl / 2, 333 + tail);
      context.quadraticCurveTo(x + curl / 5, 330 + tail, x - curl / 4, 337 + tail);
      for (const [index, width] of [6, 3.7, 1.3].entries()) {
        context.strokeStyle = colors[index];
        context.lineWidth = width;
        context.stroke();
      }
    });
    if (animate && time - start < 620 + (gaps.length - 1) * 75) {
      animation = requestAnimationFrame(paint);
    }
  }

  paint(start);
}
