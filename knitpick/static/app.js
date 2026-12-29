import { draw } from './assets/knit.js';

const $ = (id) => document.getElementById(id);
const name = (s) => s[0].toUpperCase() + s.slice(1);
const pct = (f) => Math.round(f.confidence * 100) + '%';
const copy = (el, text) => {
  $(el).textContent = text;
};
const btn = (id, action) => {
  $(id).onclick = action;
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const samples = ['Red reindeer', 'Green tree', 'Green reindeer', 'Red tree'];
const audit =
  'In a separate test, random picks filtered by design and color tied the nearest matches at 72/96.';
let sample = 0,
  run = null,
  preview,
  previewRequest,
  busy = false,
  mode;
function select(el, n) {
  Array.from($(el).children).forEach((b, i) => b.setAttribute('aria-pressed', String(i === n)));
}
async function fetchData(url, { controller = new AbortController(), ...options } = {}) {
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    let data;
    try {
      data = await response.json();
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      throw new Error(
        'The proxy or sign-in page returned an unexpected response. Check access and retry.',
      );
    }
    controller.signal.throwIfAborted();
    if (!response.ok) {
      const error = new Error(data?.error || 'The server could not complete the request. Retry.');
      error.status = response.status;
      throw error;
    }
    return data;
  } catch (error) {
    if (controller.signal.aborted) throw new Error('The request timed out. Please retry.');
    if (error instanceof TypeError) {
      throw new Error('Could not reach Knitpick. Check your connection and retry.');
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
function clearPreview() {
  const canvas = $('sweater');
  canvas.hidden = $('tag').hidden = true;
  canvas.classList.remove('swap');
  canvas.removeAttribute('aria-label');
  const context = canvas.getContext('2d');
  context.resetTransform();
  context.clearRect(0, 0, canvas.width, canvas.height);
  copy('guess', '');
}
function render(frame, title = 'Model’s guess', animate = true) {
  const canvas = $('sweater');
  draw(canvas, frame);
  canvas.setAttribute(
    'aria-label',
    frame.yarn + ' sweater with a ' + frame.motif + ' and ' + frame.trim + ' trim',
  );
  canvas.hidden = $('tag').hidden = false;
  canvas.classList.remove('swap');
  if (animate) {
    void canvas.offsetWidth;
    canvas.classList.add('swap');
  }
  copy('tagTitle', title);
  copy('guess', name(frame.prediction) + ' · ' + pct(frame));
}
function showMode(value, receipt) {
  mode = value;
  const offline = value === 'offline';
  const matched = receipt?.retrieval.source === 'pinecone';
  copy('mode', offline ? 'Offline sample' : 'Fly Sprite');
  $('mode').classList.toggle('matched', matched);
  copy(
    'source',
    offline
      ? 'Local cosine search · Synthetic data'
      : matched
        ? receipt.retrieval.ids.length + ' Pinecone matches · Synthetic data'
        : 'Synthetic data · Repairs use Pinecone',
  );
  copy(
    'guideMode',
    offline
      ? 'Offline sample. Local cosine search replaces the live connector.'
      : 'Knitpick runs on a Fly Sprite. It asks Pinecone for examples through the native connector and saves the results for this browser.',
  );
}
function fail(error) {
  $('alert').hidden = false;
  copy(
    'alert',
    error.name === 'Error' && error.message?.length < 140
      ? error.message
      : 'Could not reach the agent. Please retry.',
  );
}
async function choose(index, restoreFocus = false) {
  if (busy) return;
  previewRequest?.abort();
  const controller = new AbortController();
  previewRequest = controller;
  sample = index;
  preview = null;
  clearPreview();
  if (mode) showMode(mode);
  select('samples', index);
  $('results').hidden = $('steps').hidden = $('alert').hidden = true;
  $('steps').replaceChildren();
  $('challenge').hidden = $('samples').hidden = false;
  updateControls();
  $('go').onclick = pull;
  $('go').querySelector('span').textContent = 'Pull the thread';
  $('headline').replaceChildren(
    ...[
      ['Reindeer,', 'or just red?'],
      ['A tree,', 'or just green?'],
      ['Antlers', 'in green?'],
      ['A tree', 'in disguise?'],
    ][index].flatMap((part, i) => (i ? [document.createElement('br'), ' ' + part] : [part])),
  );
  copy(
    'premise',
    index < 2
      ? 'My model calls this a ' +
          (index ? 'tree' : 'reindeer') +
          '. What happens if I change the yarn and keep every stitch in place?'
      : 'I’ve already changed the yarn. Can Knitpick tell that the first guess is wrong?',
  );
  copy(
    'hint',
    index < 2
      ? 'Knitpick tests the yarn, the trim and both together.'
      : 'Knitpick checks the original guess first.',
  );
  try {
    const data = await fetchData('/api/preview?sample=' + index, { controller });
    if (previewRequest !== controller) return;
    render(data.original);
    showMode(data.mode);
    preview = data;
  } catch (e) {
    if (previewRequest !== controller) return;
    clearPreview();
    if (!mode) copy('mode', 'Preview unavailable');
    fail(e);
    $('go').onclick = () => choose(index, document.activeElement === $('go'));
    $('go').querySelector('span').textContent = 'Retry connection';
  } finally {
    if (previewRequest === controller) {
      previewRequest = null;
      updateControls();
      if (restoreFocus && document.activeElement === document.body) $('go').focus();
    }
  }
}
samples.forEach((s, i) => {
  const b = document.createElement('button');
  b.title = s;
  b.setAttribute('aria-label', s);
  b.onclick = () => choose(i);
  const glyph = s.endsWith('reindeer')
    ? 'M14 14v-4m14 4v-4M12 11l4 3v3h10v-3l4-3M15 17l2 9h8l2-9Z'
    : 'M21 10l-5 8h2l-4 6h14l-4-6h2Z M21 23v5';
  b.innerHTML =
    '<svg aria-hidden="true" viewBox="0 0 42 38"><path d="M14 3 8 5 1 21 8 25 11 19 11 34 31 34 31 19 34 25 41 21 34 5 28 3Q21 10 14 3Z" fill="' +
    (s.startsWith('Green') ? '#008972' : '#ed3057') +
    '" stroke="#30164a" stroke-width="1.7" stroke-linejoin="round"/><path d="' +
    glyph +
    '" stroke="#fffae2" stroke-width="2" fill="#fffae2" stroke-linejoin="round"/><path d="M12 30h18" stroke="#ffd764" stroke-width="1.6"/></svg>';
  const caption = document.createElement('span');
  caption.textContent = s;
  b.append(caption);
  $('samples').append(b);
});
function updateControls() {
  $('go').disabled = $('last').disabled = busy || Boolean(previewRequest);
  $('again').disabled = $('proof').disabled = busy;
  for (const b of $('samples').children) b.disabled = busy;
}
async function pull() {
  if (busy || previewRequest || !preview) return;
  const restoreFocus = document.activeElement === $('go');
  busy = true;
  updateControls();
  $('alert').hidden = true;
  render(preview.original, 'Model’s guess', false);
  const label = $('go').querySelector('span');
  label.textContent = 'Testing the stitches…';
  copy('hint', 'Checking the shape, color and trim.');
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let shownAt;
  function showFlip(pair) {
    if (!pair.changed || shownAt !== undefined) return;
    shownAt = performance.now();
    render(pair.changed, 'After swapping ' + swapped(pair));
    label.textContent = 'Same shape. Wrong guess!';
    copy(
      'hint',
      pair === preview
        ? 'The model saw a ' + pair.changed.prediction + '. Waiting for the experiment…'
        : 'The model called this ' + pair.original.motif + ' a ' + pair.changed.prediction + '.',
    );
  }
  const timer = setTimeout(() => showFlip(preview), 800);
  try {
    run = await fetchData('/api/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sample }),
    }).finally(() => clearTimeout(timer));
    try {
      localStorage.setItem('knitpick-last', run.id);
      $('last').hidden = false;
    } catch {}
    if (run.changed && !reducedMotion.matches) {
      showFlip(run);
      await sleep(Math.max(0, shownAt + 1800 - performance.now()));
    }
    showMode(run.mode, run);
    results();
    if (restoreFocus && document.activeElement === document.body) $('outcome').focus();
  } catch (e) {
    showFlip(preview);
    fail(e);
    label.textContent = 'Retry experiment';
    copy(
      'hint',
      preview.changed
        ? 'The model changed its guess. The repair didn’t finish.'
        : 'No experiment result.',
    );
  } finally {
    busy = false;
    updateControls();
    if (restoreFocus && document.activeElement === document.body) $('go').focus();
  }
}
function swapped(pair = run) {
  return ['yarn', 'trim'].filter((key) => pair.original[key] !== pair.changed[key]).join(' and ');
}
function results() {
  sample = run.sample;
  $('alert').hidden = $('challenge').hidden = $('samples').hidden = true;
  $('steps').hidden = $('results').hidden = false;
  $('steps').replaceChildren();
  $('scores').replaceChildren();
  const labels = ['Original', 'Swapped', 'Retrained'];
  [run.original, run.changed, run.repaired].forEach((f, i) => {
    if (!f) return;
    const b = document.createElement('button');
    const step = $('steps').children.length;
    for (const value of [labels[i], name(f.prediction), pct(f)]) {
      const label = document.createElement('span');
      label.textContent = value;
      b.append(label);
    }
    b.onclick = () => {
      select('steps', step);
      render(f, ['First guess', 'Wrong guess', 'After retraining'][i]);
    };
    $('steps').append(b);
  });
  const lastStep = $('steps').lastChild;
  lastStep.click();
  const title = {
    keep: 'Shortcut caught!',
    reject: 'Repair rejected.',
    baseline_error: 'Wrong from the start.',
    no_flip: 'No shortcut found.',
  };
  copy('outcome', title[run.status]);
  const retrieved = run.retrieval.source === 'pinecone' ? 'Pinecone' : 'the offline sample';
  let summary = run.reason;
  if (run.status === 'keep') {
    const other = run.original.motif === 'reindeer' ? 'tree' : 'reindeer';
    const misses = 48 - run.scores.by_motif.matched[other];
    summary =
      'After ' +
      run.retrieval.ids.length +
      ' examples from ' +
      retrieved +
      ', the model gets this ' +
      run.original.motif +
      ' right in both colors.';
    if (misses > 0) {
      summary +=
        ' It still misses ' + misses + ' of 48 ' + (other === 'tree' ? 'trees.' : 'reindeer.');
    }
  }
  copy('summary', summary);
  $('audit').hidden = !run.scores || (run.sample !== 0 && run.sample !== 1);
  if (run.scores) {
    const caption = document.createElement('b');
    caption.textContent = 'Correct predictions on unseen sweaters';
    $('scores').append(caption);
    for (const [key, title] of [
      ['baseline', 'Original'],
      ['random', 'Random from all 192'],
      ['matched', 'Knitpick repair'],
    ]) {
      const bar = document.createElement('div');
      bar.className = 'bar';
      const label = document.createElement('span');
      label.textContent = title;
      const p = document.createElement('progress');
      p.max = run.scores.total;
      p.value = run.scores[key];
      p.setAttribute('aria-label', title);
      const value = document.createElement('span');
      value.textContent = p.value + '/' + p.max;
      bar.append(label, p, value);
      $('scores').append(bar);
    }
  }
}
function dialog(guide) {
  $('guide').hidden = !guide;
  $('evidence').hidden = guide;
  $('info').setAttribute('aria-labelledby', guide ? 'guideTitle' : 'evidenceTitle');
  $('info').showModal();
}
btn('about', () => dialog(true));
btn('again', () => choose((sample + 1) % samples.length, document.activeElement === $('again')));
btn('proof', () => {
  const card = $('details');
  card.replaceChildren();
  const add = (text) => {
    const p = document.createElement('p');
    p.textContent = text;
    card.append(p);
  };
  add(
    (run.mode === 'live' ? 'Sprite run' : 'Offline sample') +
      ' · ' +
      run.elapsed_ms +
      ' ms · ' +
      samples[run.sample],
  );
  add(
    name(run.original.prediction) +
      ' at ' +
      pct(run.original) +
      (run.changed
        ? ' changed to ' +
          run.changed.prediction +
          ' at ' +
          pct(run.changed) +
          ' after swapping ' +
          swapped() +
          '. The 24 × 24 shape stayed identical.'
        : '.'),
  );
  if (run.scores) {
    const b = run.scores.by_motif;
    add(
      'Knitpick compared ' +
        run.retrieval.ids.length +
        ' similar examples with a fixed random draw of eight from all 192 sweaters. The test covers 48 new shapes in both colors.',
    );
    add(
      'Reindeer ' +
        b.baseline.reindeer +
        ' → ' +
        b.matched.reindeer +
        ' of 48. Trees ' +
        b.baseline.tree +
        ' → ' +
        b.matched.tree +
        ' of 48.',
    );
    if (run.sample === 0 || run.sample === 1) {
      add(audit + ' Shape alone scored 96/96.');
    }
    const d = document.createElement('details'),
      summary = document.createElement('summary');
    summary.textContent =
      (run.mode === 'live' ? 'Native Pinecone' : 'Offline cosine search') + ' · show retrieved IDs';
    d.append(summary, run.retrieval.ids.join(', '));
    card.append(d);
  }
  add(
    run.status === 'keep'
      ? 'Knitpick kept this repair. Both colors passed and neither design lost accuracy.'
      : run.reason,
  );
  add(
    run.changed
      ? 'Test both patterns on your next model. Both should read ' +
          run.original.motif +
          '.'
      : 'Download the JSON to replay this run locally.',
  );
  dialog(false);
});
btn('download', () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(run, null, 2)], { type: 'application/json' }),
  );
  a.download = 'knitpick-' + run.id + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
});
btn('last', async () => {
  if (busy || previewRequest) return;
  const restoreFocus = document.activeElement === $('last');
  let id;
  busy = true;
  updateControls();
  $('alert').hidden = true;
  try {
    id = localStorage.getItem('knitpick-last');
    if (!id) {
      $('last').hidden = true;
      throw new Error('This browser no longer has a saved run. Try another sweater.');
    }
    run = await fetchData('/api/runs/' + encodeURIComponent(id));
    showMode(run.mode, run);
    results();
    if (restoreFocus && document.activeElement === document.body) $('outcome').focus();
  } catch (e) {
    if (e.status === 404) {
      // A different tab may have saved a newer run while this request was in flight.
      try {
        const current = localStorage.getItem('knitpick-last');
        if (current === id) localStorage.removeItem('knitpick-last');
        $('last').hidden = !current || current === id;
      } catch {}
    }
    fail(e);
  } finally {
    busy = false;
    updateControls();
    if (restoreFocus && document.activeElement === document.body) {
      const primary = $('results').hidden ? $('go') : $('again');
      ($('last').hidden ? primary : $('last')).focus();
    }
  }
});
try {
  $('last').hidden = !localStorage.getItem('knitpick-last');
} catch {}
copy('audit', audit);
choose(0);
