import { draw } from './assets/knit.js';
import { showThreads } from './cuff.js';

const $ = (id) => document.getElementById(id);
const copy = (id, value) => { $(id).textContent = value; };
const name = (value) => value[0].toUpperCase() + value.slice(1);
const pct = (frame) => Math.round(frame.confidence * 100) + '%';
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const samples = ['Red reindeer', 'Green tree', 'Green reindeer', 'Red tree'];
const verdicts = { block: 'DO NOT SHIP', promote: 'PROMOTE', keep: 'KEEP REFERENCE' };
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
let sample = 0;
let suite = null;
let needsRefresh = null;
let run = null;
let retrieval = null;
let preview = null;
let previewRequest = null;
let starting = true;
let busy = false;

function select(group, index) {
  Array.from($(group).children).forEach((button, i) =>
    button.setAttribute('aria-pressed', String(i === index)),
  );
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
samples.forEach((s, i) => {
  const b = document.createElement('button');
  b.title = s;
  b.setAttribute('aria-label', s);
  b.onclick = () => choose(i);
  const glyph = s.endsWith('reindeer')
    ? 'M14 14v-4m14 4v-4M12 11l4 3v3h10v-3l4-3M15 17l2 9h8l2-9Z'
    : 'M21 10l-5 8h2l-4 6h14l-4-6h2Z M21 23v5';
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('viewBox', '0 0 42 38');
  for (const [d, fill, stroke, width] of [
    ['M14 3 8 5 1 21 8 25 11 19 11 34 31 34 31 19 34 25 41 21 34 5 28 3Q21 10 14 3Z',
      s.startsWith('Green') ? '#008972' : '#ed3057', '#30164a', '1.7'],
    [glyph, '#fffae2', '#fffae2', '2'],
    ['M12 30h18', 'none', '#ffd764', '1.6'],
  ]) {
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', d);
    path.setAttribute('fill', fill);
    path.setAttribute('stroke', stroke);
    path.setAttribute('stroke-width', width);
    path.setAttribute('stroke-linejoin', 'round');
    svg.append(path);
  }
  const caption = document.createElement('span');
  caption.textContent = s;
  b.append(svg, caption);
  $('samples').append(b);
});

function showMode(mode, activity) {
  const live = mode === 'live';
  copy('mode', live ? 'Live · Fly Sprite' : 'Offline sample');
  $('mode').classList.toggle('matched', live);
  copy('source', (live ? 'Fly Sprite · ' : 'Offline sample · ') + activity);
  copy('guideMode', live
    ? 'Live repairs query Pinecone through the native Sprites connector. Shape-only fitting runs on the Sprite CPU. Reviews are saved for this browser.'
    : 'The offline sample fits on the CPU and uses local cosine search for repairs. Reviews are saved for this browser.');
}

function savedDate(receipt) {
  const date = new Date(receipt.saved_at);
  return Number.isFinite(date.valueOf()) ? dateFormat.format(date) : '';
}

function setSuite(data) {
  if (!Number.isSafeInteger(data?.revision) || data.revision < 0 ||
      (data.receipt !== null && data.receipt?.version !== 2)) {
    throw new Error('Knitpick returned an incomplete saved review. Please retry.');
  }
  suite = data;
  needsRefresh = null;
  const receipt = suite.receipt;
  $('last').hidden = $('reset').hidden = !receipt;
  if (receipt) {
    const date = savedDate(receipt);
    $('last').replaceChildren('Last saved · ' + verdicts[receipt.verdict]);
    if (date) {
      const time = document.createElement('time');
      time.dateTime = receipt.saved_at;
      time.textContent = date;
      $('last').append(time);
    }
  } else {
    $('last').replaceChildren();
  }
}

async function refreshSuite() {
  setSuite(await fetchData('/api/v2/suite'));
}

function fail(error) {
  const message = error.message?.length < 180
    ? error.message
    : 'Could not complete the review. Please retry.';
  copy('alert', message);
  $('alert').hidden = false;
}

function render(frame, title = 'Model’s guess', { swap = false, lost = 0, unravel = false } = {}) {
  const canvas = $('sweater');
  draw(canvas, frame, lost);
  showThreads($('threads'), frame.yarn, lost, unravel && !reducedMotion.matches);
  canvas.setAttribute('aria-label',
    frame.yarn + ' sweater with a ' + frame.motif + ' and ' + frame.trim + ' trim' +
    (lost ? '. Sleeve cuff with ' + lost + (lost === 1 ? ' broken stitch' : ' broken stitches') : ''),
  );
  canvas.hidden = $('tag').hidden = false;
  canvas.classList.remove('swap');
  if (swap) {
    void canvas.offsetWidth;
    canvas.classList.add('swap');
  }
  copy('tagTitle', title);
  copy('guess', name(frame.prediction) + ' · ' + pct(frame));
}

function updateControls() {
  $('go').disabled = starting || busy || Boolean(previewRequest);
  $('last').disabled = $('reset').disabled = starting || busy;
  $('again').disabled = $('shape').disabled = $('proof').disabled = busy;
  for (const button of $('samples').children) button.disabled = starting || busy;
}

function challengerSample(saved) {
  const active = saved.verdict === 'promote' ? saved.challenger : saved.reference;
  return active.kind === 'shape-only' ? sample : 1 - active.sample;
}

function previewHint() {
  if (sample >= 2) return 'Start by checking the original guess.';
  const saved = suite?.receipt;
  if (!saved) return 'See what the repair fixes and breaks.';
  return 'Previewing the original model. The review tests the ' +
    samples[challengerSample(saved)].toLowerCase() + ' repair against your saved model.';
}

function goLabel(value) {
  $('go').querySelector('span').textContent = value;
}

async function choose(index, focus = false) {
  previewRequest?.abort();
  const controller = new AbortController();
  previewRequest = controller;
  sample = index;
  preview = null;
  run = null;
  $('sweater').removeAttribute('aria-label');
  $('sweater').hidden = $('tag').hidden = $('threads').hidden = true;
  select('samples', index);
  $('results').hidden = $('steps').hidden = $('alert').hidden = true;
  $('challenge').hidden = $('samples').hidden = false;
  $('go').onclick = () => review('compare', $('go'));
  goLabel('Pull the thread');
  $('headline').replaceChildren(
    ...[
      ['Reindeer,', 'or just red?'],
      ['A tree,', 'or just green?'],
      ['Antlers', 'in green?'],
      ['A tree', 'in disguise?'],
    ][index].flatMap((part, i) => (i ? [document.createElement('br'), ' ' + part] : [part])),
  );
  copy('premise', index < 2
    ? 'Change only the yarn. Will my model still see a ' + (index ? 'tree' : 'reindeer') + '?'
    : 'I changed the yarn. Will my model get the shape right?');
  copy('hint', previewHint());
  updateControls();
  try {
    const data = await fetchData('/api/preview?sample=' + index, { controller });
    if (previewRequest !== controller) return;
    preview = data;
    render(data.original);
    showMode(data.mode, 'Preview · No retrieval lookups');
  } catch (error) {
    if (previewRequest !== controller) return;
    copy('mode', 'Preview unavailable'); $('mode').classList.remove('matched');
    fail(error);
    $('go').onclick = () => choose(index, true);
    goLabel('Retry preview');
  } finally {
    if (previewRequest === controller) {
      previewRequest = null;
      updateControls();
      if (focus && document.activeElement === document.body) $('go').focus();
    }
  }
}

function swapped(pair) {
  return ['yarn', 'trim'].filter((key) => pair.original[key] !== pair.changed[key]).join(' and ');
}

function loadFlip() {
  if (!preview.changed) return;
  render(preview.changed, 'After swapping ' + swapped(preview), { swap: true });
  goLabel('Checking the repair…');
  copy('hint', 'Same shape. The model now guesses ' + preview.changed.prediction + '.');
}

async function review(action, trigger) {
  if (busy || starting || (action === 'compare' && !preview)) return;
  const reviewSample = action === 'shape-only' ? run.sample : sample;
  const restoreFocus = trigger === document.activeElement;
  const progress = $('progress');
  busy = true;
  updateControls();
  $('alert').hidden = true;
  let flipTimer;
  let flippedAt;
  function flip() {
    if (flippedAt !== undefined) return;
    flippedAt = performance.now();
    loadFlip();
  }
  if (action === 'compare') {
    render(preview.original);
    goLabel('Pulling the thread…');
    copy('hint', 'Checking the original guess.');
  } else {
    progress.textContent = action === 'reset' ? 'Resetting the saved review…' : 'Fitting the shape-only model…';
    progress.hidden = false;
  }

  let restart = false;
  let resultShown = false;
  let posted = false;
  async function reconcile(error) {
    // Keep the original revision until a suite read confirms what can be retried.
    const revision = suite.revision;
    needsRefresh = error;
    try {
      await refreshSuite();
    } catch {
      if (error.status === 404) {
        fail(new Error('The review session is unavailable. Could not reopen the suite. Please retry.'));
      } else if (error.status === 409) {
        fail(new Error('The review changed. Could not refresh the saved review. Please retry.'));
      } else {
        fail(error);
      }
      return true;
    }

    const sessionUnavailable = error.status === 404;
    if (!sessionUnavailable && error.status !== 409 && suite.revision === revision) return false;
    if (suite.receipt) {
      previewRequest?.abort();
      previewRequest = null;
      results(suite.receipt);
      resultShown = true;
    } else {
      restart = true;
    }
    const message = sessionUnavailable
      ? 'The previous review session was unavailable. The suite has been reopened.'
      : 'The saved review was refreshed.';
    fail(new Error(message));
    return true;
  }
  try {
    if (needsRefresh && await reconcile(needsRefresh)) return;
    if (!suite) await refreshSuite();
    const revision = suite.revision;
    const previous = suite.receipt;
    const reusedReference = Boolean(previous);
    const showFlip = action === 'compare' && preview.changed &&
      (!previous || challengerSample(previous) === reviewSample);
    if (showFlip) flipTimer = setTimeout(flip, 380);
    if (action === 'compare' && reusedReference) copy('hint', previewHint());
    posted = true;
    const data = await fetchData('/api/v2/reviews', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sample: reviewSample, revision, action }),
    });
    clearTimeout(flipTimer);
    if (showFlip) {
      flip();
      if (!reducedMotion.matches) await sleep(Math.max(0, flippedAt + 800 - performance.now()));
    }
    if (data?.receipt?.version === 1 && data.revision === revision && action === 'compare') {
      results(data.receipt, { fresh: true });
      resultShown = true;
    } else if (data?.revision === revision + 1 &&
               (action === 'reset' ? data.receipt === null : data.receipt?.version === 2)) {
      if (action === 'reset') restart = true;
      else {
        results(data.receipt, { fresh: true, reusedReference });
        resultShown = true;
      }
      setSuite(data);
    } else {
      throw new Error('Knitpick returned an incomplete review. Please retry.');
    }
  } catch (error) {
    clearTimeout(flipTimer);
    const recoverable = posted && (!error.status || error.status === 404 || error.status === 409);
    if (!recoverable || !(await reconcile(error))) fail(error);
  } finally {
    clearTimeout(flipTimer);
    if (action === 'compare' && !resultShown && !restart) {
      render(preview.original);
      $('challenge').hidden = $('samples').hidden = false;
      $('results').hidden = $('steps').hidden = true;
      goLabel('Retry review');
      copy('hint', previewHint());
    }
    progress.hidden = true;
    busy = false;
    updateControls();
    if (restart) {
      const message = $('alert').hidden ? '' : $('alert').textContent;
      await choose(0, restoreFocus);
      if (message) {
        const previewError = $('alert').hidden ? '' : ' ' + $('alert').textContent;
        copy('alert', message + previewError);
        $('alert').hidden = false;
      }
    } else if (restoreFocus && (document.activeElement === document.body || document.activeElement === trigger)) {
      (resultShown ? $('outcome') : trigger).focus();
    }
  }
}

function validation(receipt) {
  const { before, after, total, gained, lost } = receipt.validation;
  const label = document.createElement('div');
  label.className = 'score-label';
  label.textContent = 'Validation · Reference → challenger';
  const score = document.createElement('strong');
  score.className = 'score-total';
  score.textContent = before + '/' + total + ' → ' + after + '/' + total;
  const deltas = document.createElement('div');
  deltas.className = 'deltas';
  for (const [text, className] of [['+' + gained + ' fixed', 'gain'], ['-' + lost + ' broken', 'loss']]) {
    const span = document.createElement('span');
    span.className = className;
    span.textContent = text;
    deltas.append(span);
  }
  $('scores').append(label, score, deltas);
}

function protectedChanges(receipt) {
  return receipt.cases.flatMap(({ sample, expected, before, after }) =>
    before.flatMap((prediction, variant) => {
      if (prediction === after[variant]) return [];
      const original = samples[sample];
      const green = original.startsWith('Green');
      const yarn = (variant ? !green : green) ? 'green' : 'red';
      const version = variant ? 'Swapped ' + expected : 'Original ' + expected;
      const lost = prediction === expected;
      if (!lost && after[variant] !== expected) return [];
      return [{
        lost,
        sweater: yarn + ' ' + expected,
        predictionAfter: after[variant],
        text: version + ' (' + original.toLowerCase() + ' pair) · ' +
          name(prediction) + ' → ' + name(after[variant]),
      }];
    }),
  ).sort((a, b) => Number(b.lost) - Number(a.lost));
}

function retrievalActivity(receipt, fresh, reusedReference) {
  if (receipt.action === 'shape-only') {
    return (fresh ? 'Shape-only' : 'Saved shape-only') + ' CPU fit · Zero lookups for the fit';
  }
  if (!fresh) return 'Saved review · No fresh lookups';
  const ids = receipt.version === 2
    ? receipt.challenger.ids.length + (reusedReference ? 0 : receipt.reference.ids.length)
    : receipt.retrieval.ids.length;
  if (!ids) return 'Trial · No retrieval lookups';
  return receipt.mode === 'live'
    ? 'Native Sprites → Pinecone · ' + ids + ' fresh IDs'
    : 'Local cosine search · ' + ids + ' fresh IDs';
}

function results(receipt, { fresh = false, reusedReference = false } = {}) {
  run = receipt;
  retrieval = { fresh, reusedReference };
  const v2 = receipt.version === 2;
  $('challenge').hidden = $('samples').hidden = $('alert').hidden = true;
  $('results').hidden = $('steps').hidden = false;
  $('steps').replaceChildren();
  $('scores').replaceChildren();
  $('cases').replaceChildren();
  $('verdict').hidden = $('audit').hidden = $('shape').hidden = $('cases').hidden = !v2;
  const date = v2 ? savedDate(receipt) : '';
  $('reviewDate').hidden = !date;
  if (date) {
    $('reviewDate').dateTime = receipt.saved_at;
    copy('reviewDate', 'Saved ' + date);
  }
  showMode(receipt.mode, retrievalActivity(receipt, fresh, reusedReference));
  const frames = [receipt.original, receipt.changed, receipt.repaired];
  const labels = ['Original', 'Swapped', 'Repaired'];
  const titles = [
    v2 ? 'Baseline · ' + samples[receipt.reference.sample] : 'First guess',
    receipt.changed ? 'After swapping ' + swapped(receipt) : '',
    v2 ? 'Reference before decision' : 'Repair candidate',
  ];
  frames.forEach((frame, i) => {
    if (!frame) return;
    const button = document.createElement('button');
    const step = $('steps').children.length;
    for (const value of [labels[i], name(frame.prediction), pct(frame)]) {
      const span = document.createElement('span');
      span.textContent = value;
      button.append(span);
    }
    button.onclick = () => {
      select('steps', step);
      render(frame, titles[i], { lost: v2 ? receipt.lost : 0 });
    };
    $('steps').append(button);
  });
  select('steps', $('steps').children.length - 1);
  const finalFrame = frames.findLastIndex(Boolean);
  render(frames[finalFrame], titles[finalFrame], { lost: v2 ? receipt.lost : 0, unravel: fresh });

  if (!v2) {
    copy('outcome', {
      baseline_error: 'Wrong from the start.',
      no_flip: 'No shortcut found.',
      reject: 'Repair rejected.',
    }[receipt.status] || 'Review incomplete.');
    copy('summary', receipt.reason + (suite?.receipt ? ' Your last saved review is still available.' : ''));
    return;
  }

  const tied = receipt.validation.before === receipt.validation.after;
  const shapeOnly = receipt.action === 'shape-only';
  copy('verdict', verdicts[receipt.verdict]);
  $('verdict').dataset.verdict = receipt.verdict;
  copy('outcome', tied && receipt.lost ? 'Same score. What broke?' :
    receipt.verdict === 'block' ? 'A stitch slipped.' :
    shapeOnly && receipt.verdict === 'promote' ? 'Shape holds up.' :
    receipt.verdict === 'promote' ? 'The challenger passed.' : 'The reference stays.');
  validation(receipt);
  const changes = protectedChanges(receipt);
  const losses = changes.filter((change) => change.lost);
  copy('summary', receipt.lost
    ? 'The update called ' + new Intl.ListFormat('en').format(
      losses.map((change) => 'a ' + change.sweater + ' a ' + change.predictionAfter),
    ) + '. I kept the previous model. ' +
      (receipt.lost === 1
        ? 'One loose stitch means one saved prediction broke.'
        : receipt.lost + ' loose stitches mean ' + receipt.lost + ' saved predictions broke.')
    : receipt.verdict === 'promote'
      ? 'The new model fixed the target pair without losing a protected prediction. I promoted it.'
      : 'I kept the old model. ' + receipt.reason);

  for (const change of changes) {
    const item = document.createElement('li');
    const marker = document.createElement('strong');
    marker.className = change.lost ? 'loss' : 'gain';
    marker.textContent = change.lost ? 'Broke' : 'Fixed';
    item.append(marker, ' ', change.text);
    $('cases').append(item);
  }
  $('cases').hidden = !$('cases').children.length;
  $('shape').hidden = shapeOnly;
  $('audit').replaceChildren();
  const auditLabel = document.createElement('strong');
  auditLabel.textContent = 'Separate synthetic audit';
  $('audit').append(auditLabel, ' · Shape only scored 96/96. Nearest matches and random picks filtered by motif and yarn tied at 72/96.');
}

function dialog(guide) {
  $('guide').hidden = !guide;
  $('evidence').hidden = guide;
  $('info').setAttribute('aria-labelledby', guide ? 'guideTitle' : 'evidenceTitle');
  $('info').showModal();
}

function evidence() {
  const card = $('details');
  card.replaceChildren();
  const add = (text) => {
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    card.append(paragraph);
  };
  const saved = run.version === 2;
  const { fresh, reusedReference } = retrieval;
  $('download').hidden = !suite?.receipt;
  copy('evidenceTitle', saved ? 'Review evidence' : 'Trial evidence');
  add((run.mode === 'live' ? 'Fly Sprite · ' : 'Offline sample · ') +
    retrievalActivity(run, fresh, reusedReference));
  const models = saved ? [
    ['Reference', run.reference, run.reference_mode, fresh && !reusedReference],
    ['Challenger', run.challenger, run.mode, fresh],
  ] : run.retrieval.ids.length ? [
    ['Candidate', { kind: 'repair', sample: run.sample, ids: run.retrieval.ids }, run.mode, fresh],
  ] : [];
  for (const [label, model, mode, fetched] of models) {
    if (model.kind === 'shape-only') {
      add(label + ' · Shape only · Original 24 training sweaters with yarn and trim zeroed. ' +
        'Zero lookups for this fit.');
      continue;
    }
    const row = document.createElement('details');
    row.open = true;
    const heading = document.createElement('summary');
    heading.textContent = label + ' · ' + samples[model.sample] + ' repair';
    const provenance = document.createElement('p');
    const source = mode === 'live' ? 'native Sprites → Pinecone query' : 'offline local cosine search';
    const origin = fetched ? 'Fresh IDs' :
      fresh || run.action === 'shape-only' ? 'IDs from a prior review' : 'IDs in the saved review';
    provenance.textContent = model.ids.length + ' ' + origin.toLowerCase() + ' · ' + source +
      ' · Filters: true motif and swapped yarn color.';
    const ids = document.createElement('code');
    ids.textContent = model.ids.join(', ');
    row.append(heading, provenance, ids);
    card.append(row);
  }
  add(run.reason);
  if (saved) {
    add('The three predictions show the ' + samples[run.reference.sample].toLowerCase() +
      ' reference sample. The last prediction comes from the model in place before this decision.');
    const list = document.createElement('ul');
    for (const item of run.cases) {
      const row = document.createElement('li');
      row.textContent = samples[item.sample] + ' pair · both should read ' + item.expected +
        '. Original ' + item.before[0] + ' → ' + item.after[0] +
        '. Swapped ' + item.before[1] + ' → ' + item.after[1] + '.';
      list.append(row);
    }
    card.append(list);
  } else if (run.changed) {
    add('The ' + run.original.motif + ' kept its 24 × 24 shape. After swapping ' +
      swapped(run) + ', the prediction went from ' + run.original.prediction +
      ' to ' + run.changed.prediction + '.');
  }
  dialog(false);
}

$('about').onclick = () => dialog(true);
$('again').onclick = () => choose((run.sample + 1) % samples.length, true);
$('proof').onclick = evidence;
$('shape').onclick = () => review('shape-only', $('shape'));
$('reset').onclick = () => review('reset', $('reset'));
$('last').onclick = () => {
  previewRequest?.abort();
  previewRequest = null;
  results(suite.receipt);
  updateControls();
  $('outcome').focus();
};
$('download').onclick = () => {
  const receipt = suite?.receipt;
  if (!receipt) return;
  const a = document.createElement('a');
  const url = URL.createObjectURL(new Blob([JSON.stringify(receipt, null, 2)], { type: 'application/json' }));
  a.href = url;
  a.download = 'knitpick-review-' + suite.revision + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
};

Promise.all([choose(0), refreshSuite().catch(fail)]).then(() => {
  starting = false;
  if (suite?.receipt) results(suite.receipt);
  updateControls();
});
