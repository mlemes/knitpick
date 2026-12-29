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
let sample = 0,
  run = null,
  preview,
  busy = false,
  mode,
  version = 0;
const offline = () => mode === 'offline';
function select(el, n) {
  Array.from($(el).children).forEach((b, i) => b.setAttribute('aria-pressed', String(i === n)));
}
async function fetchData(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(url, { signal: controller.signal, ...options });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'No response. Please try again.');
    return data;
  } finally {
    clearTimeout(timer);
  }
}
function render(frame, title = 'Model’s guess') {
  draw($('sweater'), frame);
  $('sweater').setAttribute(
    'aria-label',
    frame.yarn + ' sweater with a ' + frame.motif + ' and ' + frame.trim + ' trim',
  );
  $('sweater').classList.remove('swap');
  void $('sweater').offsetWidth;
  $('sweater').classList.add('swap');
  $('tag').hidden = false;
  copy('tagTitle', title);
  copy('guess', name(frame.prediction) + ' · ' + pct(frame));
}
function showMode(value) {
  mode = value;
  copy('mode', offline() ? 'Offline sample' : 'Live · Fly Sprite');
  $('mode').classList.toggle('live', !offline());
  copy(
    'source',
    offline() ? 'Local cosine search · Synthetic data' : 'Fly Sprite + Pinecone · Synthetic data',
  );
  copy(
    'guideMode',
    offline()
      ? 'Offline sample. Local cosine search replaces the live connector.'
      : 'The agent runs on a Fly Sprite. Its native Pinecone connector supplies repair examples and SQLite saves the evidence here for this browser.',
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
async function choose(index) {
  if (busy) return;
  const generation = ++version;
  sample = index;
  preview = null;
  select('samples', index);
  $('results').hidden = $('steps').hidden = $('alert').hidden = true;
  $('challenge').hidden = $('samples').hidden = false;
  $('go').disabled = true;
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
      ? 'My model thinks it sees a ' +
          (index ? 'tree' : 'reindeer') +
          '. Watch my agent change the yarn, catch the mistake and retrain the model.'
      : 'The yarn is already swapped. Will Knitpick flag a bad starting guess before it tries a repair?',
  );
  copy(
    'hint',
    index < 2
      ? 'Knitpick tests three ways to fool the model.'
      : 'Knitpick checks the original guess first.',
  );
  try {
    const data = await fetchData('/api/preview?sample=' + index);
    if (version !== generation) return;
    preview = data;
    render(data.original);
    showMode(data.mode);
  } catch (e) {
    if (version !== generation) return;
    fail(e);
    $('go').onclick = () => choose(index);
    $('go').querySelector('span').textContent = 'Retry connection';
  } finally {
    if (version === generation) $('go').disabled = false;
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
  $('samples').append(b);
});
function lock(v) {
  busy = v;
  for (const b of document.querySelectorAll('#samples button,#go,#last')) b.disabled = v;
}
async function pull() {
  if (busy) return;
  if (!preview) return choose(sample);
  lock(true);
  $('alert').hidden = true;
  const label = $('go').querySelector('span');
  label.textContent = 'Testing the stitches…';
  copy('hint', 'Checking the shape, color and trim.');
  let shownAt;
  function showFlip(pair) {
    if (!pair.changed || shownAt !== undefined) return;
    shownAt = performance.now();
    render(pair.changed, 'After swapping ' + swapped(pair));
    label.textContent = 'Same shape. Wrong guess!';
    copy(
      'hint',
      pair === preview
        ? 'The model saw a ' + pair.changed.prediction + '. Waiting for the repair…'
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
    if (run.changed && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      showFlip(run);
      await sleep(Math.max(0, shownAt + 1800 - performance.now()));
    }
    results();
  } catch (e) {
    showFlip(preview);
    fail(e);
    label.textContent = 'Retry experiment';
    copy(
      'hint',
      preview.changed ? 'The preview caught a shortcut. No repair result.' : 'No result was substituted.',
    );
  } finally {
    lock(false);
  }
}
function swapped(pair = run) {
  return ['yarn', 'trim'].filter((key) => pair.original[key] !== pair.changed[key]).join(' and ');
}
function results() {
  ++version;
  sample = run.sample;
  $('alert').hidden = $('challenge').hidden = $('samples').hidden = true;
  $('steps').hidden = $('results').hidden = false;
  $('steps').replaceChildren();
  $('scores').replaceChildren();
  const labels = ['Original', 'Swapped', 'Retrained'];
  [run.original, run.changed, run.repaired].forEach((f, i) => {
    if (!f) return;
    const b = document.createElement('button');
    b.textContent = labels[i];
    b.onclick = () => {
      select('steps', i);
      render(f, ['First guess', 'Wrong guess', 'New guess'][i]);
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
  copy(
    'summary',
    run.status === 'keep'
      ? 'A ' +
          run.changed.yarn +
          ' ' +
          run.changed.motif +
          ' fooled the model. Knitpick retrained it with ' +
          run.retrieval.ids.length +
          ' examples from ' +
          retrieved +
          '. Now it gets both colors right for this ' +
          run.changed.motif +
          '.'
      : run.reason,
  );
  if (run.scores) {
    const caption = document.createElement('b');
    caption.textContent = 'Correct predictions on unseen sweaters';
    $('scores').append(caption);
    for (const [key, title] of [
      ['baseline', 'Original'],
      ['random', 'Random repair'],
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
  $('info').showModal();
}
btn('about', () => dialog(true));
btn('again', () => choose((sample + 1) % 4));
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
    'Observed — ' +
      name(run.original.prediction) +
      ' at ' +
      pct(run.original) +
      (run.changed
        ? ' became ' +
          run.changed.prediction +
          ' at ' +
          pct(run.changed) +
          ' after swapping ' + swapped() + '. The 24 × 24 shape stayed identical.'
        : '.'),
  );
  if (run.scores) {
    const b = run.scores.by_motif;
    add(
      'Tested — ' +
        run.retrieval.ids.length +
        ' similar examples against the same number chosen at random. The validation set has 48 new shapes in two colors.',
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
        ' of 48. The other motif can still be fooled.',
    );
    if (run.sample === 0 || run.sample === 1) {
      add(
        'Separate audit — the targeted repair scored 72/96. Training on shape alone scored 96/96. Keep this regression case, but drop color and trim for this task.',
      );
    }
    const d = document.createElement('details'),
      summary = document.createElement('summary');
    summary.textContent =
      (run.mode === 'live' ? 'Native Pinecone' : 'Offline cosine search') + ' · show retrieved IDs';
    d.append(summary, run.retrieval.ids.join(', '));
    card.append(d);
  }
  add('Decision — ' + run.reason);
  add('Saved on the server for this browser. Use the JSON file for independent local replay.');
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
  if (busy) return;
  lock(true);
  try {
    run = await fetchData('/api/runs/' + encodeURIComponent(localStorage.getItem('knitpick-last')));
    results();
    showMode(run.mode);
  } catch (e) {
    fail(e);
  } finally {
    lock(false);
  }
});
try {
  $('last').hidden = !localStorage.getItem('knitpick-last');
} catch {}
choose(0);
