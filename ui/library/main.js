// DOM text-only presentation of local, read-only API data. No imported HTML.
const $ = id => document.getElementById(id);
const catalogCandidates = new Map();
const runCandidates = new Map();
function element(tag, css, content) {
  const node = document.createElement(tag);
  if (css) node.className = css;
  if (content !== undefined && content !== null) node.textContent = String(content);
  return node;
}
// Preview URLs come exclusively from the validated, allowlisted local run
// payload. Eager decoding avoids blank off-screen thumbnails in full-page
// captures; a failed image retains an explicit message and exact review link.
function showSavedPerspective(container, url, alt, missingText) {
  // A fixture without a saved render retains the simple, visible
  // text-only placeholder from the previously accepted library.
  if (!url) {
    container.dataset.previewState = 'missing';
    container.textContent = missingText;
    return;
  }
  const message = element('span', 'preview-message', 'Loading saved perspective…');
  container.dataset.previewState = 'loading';
  container.replaceChildren(message);

  const image = document.createElement('img');
  image.alt = alt;
  image.loading = 'eager'; // At most eight explicitly selected saved runs.
  image.decoding = 'async';
  const unavailable = () => {
    container.dataset.previewState = 'unavailable';
    message.textContent = 'Saved perspective unavailable. Open exact review.';
  };
  const ready = () => {
    if (container.dataset.previewState === 'loading') {
      container.dataset.previewState = 'ready';
    }
  };
  image.addEventListener('error', unavailable, { once: true });
  image.addEventListener('load', () => {
    if (typeof image.decode === 'function') {
      image.decode().then(ready, unavailable);
    } else {
      ready();
    }
  }, { once: true });
  image.src = url;
  container.append(image);
}
async function json(url, signal) {
  const response = await fetch(url, { cache: 'no-store', signal });
  if (!response.ok) throw new Error('Local library data is unavailable (' + response.status + ')');
  return response.json();
}
function assetCard(record) {
  const card = element('article', 'asset-card');
  const thumb = element('div', 'thumb');
  showSavedPerspective(thumb, record.preview_url,
    'Saved build perspective preview of ' + record.title,
    'No saved Blender perspective render');
  const body = element('div', 'card-body');
  body.append(element('span', 'tag', record.classification.replaceAll('_', ' ')));
  body.append(element('h3', '', record.title));
  body.append(element('p', '', record.mode === 'fixture'
    ? 'Synthetic review fixture only; never a Blender production run.'
    : 'Saved and validated asset. Its historical, visual and rights reviews remain separate.'));
  const dl = element('dl');
  for (const [key, value] of [['Build',record.build_id], ['Parts',record.parts], ['Interpretation',record.interpretation], ['Editorial',record.editorial], ['Rights',record.rights], ['Reader',record.reader_import]]) {
    dl.append(element('dt', '', key), element('dd', '', value));
  }
  body.append(dl);
  const candidate = runCandidates.get(record.index);
  if (candidate) {
    body.append(element('p','candidate-hint','Catalog ' + candidate.catalog_id +
      ' · ' + candidate.catalog_status + ' · exact model candidate only, not approved.'));
    const jump = element('button', 'planning-focus', 'View planning record');
    jump.type = 'button';
    jump.addEventListener('click', () => focusPlanningRecord(candidate.catalog_id));
    body.append(jump);
  }
  const link = element('a', '', 'Open exact build review →');
  link.href = record.review_url;
  link.target = '_blank';
  link.rel = 'noopener';
  body.append(link);
  card.append(thumb, body);
  return card;
}
function studioCard(report) {
  const card = element('article', 'asset-card');
  card.append(element('div', 'thumb', 'Studio transport verified · no Bible3D import'));
  const body = element('div', 'card-body');
  body.append(element('span', 'tag', 'External unreviewed candidate'), element('h3', '', report.asset_id));
  body.append(element('p', '', 'Exact Studio ZIP inspected, but not installed in this library. No verified Bible source, publication, or consumer approval.'));
  const dl = element('dl');
  for (const [key, value] of [['Parts',report.parts], ['Image views',report.views], ['Consumer',report.consumer_acceptance], ['Import',report.library_import]]) {
    dl.append(element('dt', '', key), element('dd', '', value));
  }
  body.append(dl); card.append(body);
  return card;
}
function studyPreviewCard(record) {
  const card = element('article', 'asset-card');
  card.append(element('div', 'thumb', 'Study preview-only ZIP · no Reader import'));
  const body = element('div', 'card-body');
  body.append(element('span', 'tag', 'Preview only · not Reader accepted'));
  body.append(element('h3', '', record.asset_id));
  body.append(element('p', '', 'Archive image bytes checked; no historical, visual, rights, editorial, consumer or publication approval. No import or promotion action is available.'));
  const dl = element('dl');
  for (const [key, value] of [['Reader target (unbound)', record.target_id],
                               ['Image SHA-256', record.image_sha256],
                               ['Editorial', record.editorial],
                               ['Visual', record.visual],
                               ['Rights', record.rights],
                               ['Consumer', record.consumer],
                               ['Reader binding', record.reader_binding],
                               ['Import', record.library_import],
                               ['Publication', record.publication]]) {
    dl.append(element('dt', '', key), element('dd', '', value));
  }
  body.append(dl);
  card.append(body);
  return card;
}
function syncMilestoneButtons() {
  const selected = $('phase').value;
  for (const button of document.querySelectorAll('#milestone-list .milestone-card')) {
    button.setAttribute('aria-pressed', String(button.dataset.phase === selected));
  }
}
function selectMilestone(phase) {
  $('query').value = '';
  $('category').value = '';
  $('phase').value = phase;
  loadPlanning();
  $('planning-title').scrollIntoView({ block: 'start' });
}
function focusPlanningRecord(catalogId) {
  $('query').value = catalogId;
  $('phase').value = '';
  $('category').value = '';
  loadPlanning();
  $('planning-title').scrollIntoView({ block: 'start' });
}
function renderCoverage(coverage) {
  const region = $('milestone-list');
  region.replaceChildren();
  if (!coverage || coverage.schema !== 'bible3d.planning-coverage/1' || coverage.status !== 'PASS' || !Array.isArray(coverage.phases)) {
    $('milestone-status').textContent = 'Planning coverage unavailable; no completion claims.';
    return;
  }
  $('milestone-status').textContent = coverage.total_planning_records.toLocaleString() +
    ' planned records · ' + coverage.bound_candidate_records +
    ' exact recipe candidate binding(s) · book-register audit ' +
    coverage.book_register.coverage_audit + '. No produced assets inferred.';
  for (const phase of coverage.phases) {
    // A real button keeps every phase discoverable by keyboard or touch.
    const card = element('button', 'milestone-card');
    card.type = 'button';
    card.dataset.phase = phase.phase;
    card.setAttribute('aria-controls', 'catalog-list');
    card.setAttribute('aria-label', 'Browse ' + phase.phase + ' planning records');
    card.addEventListener('click', () => selectMilestone(phase.phase));
    card.append(element('span', 'milestone-phase', phase.phase));
    card.append(element('strong', 'milestone-count', phase.planning_records.toLocaleString()));
    card.append(element('span', 'milestone-caption', 'planned records'));
    const backlog = phase.status_counts?.Backlog ?? 0;
    card.append(element('span', 'milestone-status', backlog + ' backlog · ' +
      phase.candidate_bindings + ' candidate mapping(s); not approved'));
    region.append(card);
  }
  syncMilestoneButtons();
}

function renderRevisions(report) {
  const region = $('revision-list');
  region.replaceChildren();
  if (!report || report.schema !== 'bible3d.revision-browser/1') {
    $('revision-status').textContent = 'Validated revision information unavailable; no comparisons presented.';
    return;
  }
  $('revision-status').textContent = report.real_runs + ' real selected ' + (report.real_runs === 1 ? 'build' : 'builds') + ', ' + report.comparisons +
    ' comparison pairs. Order reflects your explicitly selected runs, not chronology or editorial approval.';
  if (!report.groups.length) {
    region.append(element('p', 'empty', 'No real saved builds selected for revision browsing. Synthetic fixtures and Studio transport candidates are excluded.'));
    return;
  }
  for (const group of report.groups) {
    const section = element('article', 'revision-group');
    section.append(element('h3', '', group.asset_id + ' · ' + group.hypothesis_id));
    section.append(element('p', 'version-explainer', 'Only selected, validated builds of this exact asset and hypothesis. Distinct interpretations remain separate.'));
    const candidates = element('div', 'version-candidates');
    for (const item of group.runs) {
      const column = element('div', 'version-candidate');
      const preview = element('div', 'version-preview');
      showSavedPerspective(preview, item.preview_url,
        'Saved perspective for build ' + item.build_id,
        'No saved perspective render');
      column.append(preview, element('p', 'mono', 'Build: ' + item.build_id));
      const link = element('a', 'version-open', 'Open exact review');
      link.href = item.review_url;
      link.target = '_blank';
      link.rel = 'noopener';
      column.append(link);
      candidates.append(column);
    }
    section.append(candidates);
    if (!group.comparisons.length) {
      section.append(element('p', 'version-explainer', 'No compatible pair selected. Add a second verified --run with this exact asset and hypothesis to compare; no version history is inferred.'));
    }
    for (const compared of group.comparisons) {
      const details = element('details', 'version-diff');
      const changeCount = compared.geometry_changed.length + compared.added_parts.length + compared.removed_parts.length;
      details.append(element('summary', '', 'Compare builds ' + compared.left_build_id.slice(-8) + ' vs ' + compared.right_build_id.slice(-8) + ' · ' + changeCount + ' geometry part changes'));
      const list = element('dl', 'diff-stats');
      for (const [key,value] of [['Recipe identity', compared.same_recipe ? 'Same' : 'Different'],
                                 ['Exported GLB bytes', compared.same_model_bytes ? 'Same' : 'Different'],
                                 ['Geometry changed',compared.geometry_changed.length],
                                 ['Parts added',compared.added_parts.length],
                                 ['Parts removed',compared.removed_parts.length],
                                 ['Recorded parent relationship',compared.recorded_parent_relationship],
                                 ['Visual comparison',compared.visual_comparison],
                                 ['Approval',compared.review_acceptance]]) {
        list.append(element('dt', '', key), element('dd', '', value));
      }
      details.append(list);
      for (const [name,parts] of [['Changed part IDs',compared.geometry_changed],
                                  ['Added part IDs',compared.added_parts],
                                  ['Removed part IDs',compared.removed_parts]]) {
        if (parts.length) details.append(element('p', 'mono', name + ': ' + parts.join(', ')));
      }
      section.append(details);
    }
    region.append(section);
  }
}

function planningRow(item) {
  const row = element('article','planning-record');
  row.dataset.catalogId = item.id;
  row.append(element('h3', '', item.title));
  row.append(element('div','meta', item.id + ' · ' + item.phase + ' · ' + item.category + ' · ' + item.status));
  // The canonical catalog record is not a model. Show its available details
  // on deliberate click; never fabricate source, technical or review claims.
  const fields = [['Physical kind', item.kind],
                  ['Technical gate', item.technical_gate],
                  ['Research locator seed', item.research_locator_seed]]
                 .filter(([, value]) => (typeof value === 'string' || typeof value === 'number') && String(value).length);
  if (fields.length) {
    const details = element('details', 'planning-details');
    details.append(element('summary', '', 'View planning details'));
    const definition = element('dl');
    for (const [key,value] of fields) {
      definition.append(element('dt', '', key), element('dd', '', value));
    }
    details.append(definition);
    row.append(details);
  }
  const candidate = catalogCandidates.get(item.id);
  if (candidate && candidate.disposition === 'CANDIDATE_UNREVIEWED') {
    const note = element('div','candidate-hint');
    note.append(element('p','',candidate.selected_runs.length +
      ' selected validated build candidate(s). Planning status remains ' +
      item.status + '; editorial and rights approval NOT_ESTABLISHED.'));
    for (const run of candidate.selected_runs) {
      if (!Number.isInteger(run.index) || run.index < 0 || run.index > 7 ||
          run.review_url !== 'runs/' + run.index + '/') continue;
      const link = element('a','','Open exact build ' + run.build_id.slice(-8) + ' →');
      link.href = run.review_url;link.target = '_blank';link.rel = 'noopener';
      note.append(link);
    }
    row.append(note);
  }
  return row;
}

const PAGE_SIZE = 24;
let pending = null;
let shownCount = 0;
let totalMatches = 0;
let nextOffset = null;
async function loadPlanning(append = false) {
  if (append && nextOffset === null) return;
  if (pending) pending.abort();
  const controller = new AbortController();
  pending = controller;
  const offset = append ? nextOffset : 0;
  const params = new URLSearchParams({limit:String(PAGE_SIZE), offset:String(offset)});
  for (const [name,id] of [['q','query'],['phase','phase'],['category','category']]) {
    const value = $(id).value.trim();
    if (value) params.set(name,value);
  }
  const list = $('catalog-list');
  const more = $('catalog-more');
  const status = $('catalog-status');
  if (!append) {
    list.replaceChildren();
    shownCount = 0;totalMatches = 0;nextOffset = null;
    syncMilestoneButtons();
  }
  more.hidden = true;
  more.disabled = true;
  list.setAttribute('aria-busy','true');
  status.classList.remove('error');
  status.textContent = append ? 'Loading more planning records…' : 'Searching planning records…';
  try {
    const r = await json('api/catalog?' + params.toString(), controller.signal);
    if (pending !== controller) return;
    // Require bounded, consistent page identities so a stale or malformed
    // response cannot append duplicates or masquerade as a built asset.
    const end = offset + r.returned;
    if (!Array.isArray(r.assets) || !Number.isInteger(r.matched) || r.matched < 0 ||
        !Number.isInteger(r.returned) || r.returned !== r.assets.length ||
        r.returned > PAGE_SIZE || r.offset !== offset || r.writes_performed !== false ||
        (append && (offset !== shownCount || r.matched !== totalMatches)) ||
        (r.next_offset === null ? end < r.matched :
          (!Number.isInteger(r.next_offset) || r.next_offset !== end || end >= r.matched))) {
      throw new Error('Unexpected planning page; reopen this library session.');
    }
    if (!append && !r.assets.length) {
      list.append(element('p','empty','No matching planning records. Adjust a filter or show all planning.'));
    }
    for (const item of r.assets) list.append(planningRow(item));
    shownCount = end;
    totalMatches = r.matched;
    nextOffset = r.next_offset;
    status.textContent = r.matched + ' planning records matched; showing ' +
      shownCount + ' of ' + r.matched + '. None implies a completed model.';
    more.hidden = nextOffset === null;
    if (!more.hidden) {
      more.textContent = 'Show next ' + Math.min(PAGE_SIZE, totalMatches - shownCount) + ' planning records';
    }
  } catch (e) {
    if (e.name !== 'AbortError' && pending === controller) {
      status.textContent = 'Planning search failed: ' + e.message;
      status.classList.add('error');
      more.hidden = !append;
      if (!append) list.append(element('p','empty','Planning records are unavailable. Existing assets are unchanged.'));
    }
  } finally {
    if (pending === controller) {
      pending = null;
      more.disabled = false;
      list.setAttribute('aria-busy','false');
    }
  }
}

async function start() {
  $('quick-altar').disabled = true;
  $('planning-search').addEventListener('submit', event => {event.preventDefault();loadPlanning();});
  $('phase').addEventListener('change', () => loadPlanning());
  $('category').addEventListener('change', () => loadPlanning());
  $('catalog-more').addEventListener('click', () => loadPlanning(true));
  $('quick-altar').addEventListener('click', () => {
    $('query').value = 'Bronze Altar';
    $('phase').value = 'M2';
    $('category').value = 'TAB';
    loadPlanning();
    $('planning-title').scrollIntoView({block:'start'});
  });
  $('clear-filters').addEventListener('click', () => {
    $('query').value = '';
    $('phase').value = '';
    $('category').value = '';
    loadPlanning();
  });
  try {
    const data = await json('api/library');
    $('planning-count').textContent = data.planning_records.toLocaleString();
    $('native-count').textContent = String(data.validated_saved_builds);
    $('fixture-count').textContent = String(data.synthetic_fixtures);
    for (const category of data.categories) {
      const option = document.createElement('option');
      option.value = category.code;
      option.textContent = category.name;
      $('category').append(option);
    }
    $('quick-altar').disabled = false;
    const candidateInfo = data.catalog_evidence;
    if (candidateInfo && candidateInfo.schema === 'bible3d.selected-catalog-evidence/1') {
      for (const match of candidateInfo.links) {
        if (match.disposition !== 'CANDIDATE_UNREVIEWED') continue;
        catalogCandidates.set(match.catalog_id, match);
        for (const run of match.selected_runs) runCandidates.set(run.index, match);
      }
    }
    renderCoverage(data.coverage);
    renderRevisions(data.revisions);
    const list = $('asset-list'); list.replaceChildren();
    for (const run of data.runs) list.append(assetCard(run));
    if (data.studio_candidate) list.append(studioCard(data.studio_candidate));
    if (data.study_preview_candidate) list.append(studyPreviewCard(data.study_preview_candidate));
    if (!data.runs.length && !data.studio_candidate && !data.study_preview_candidate) {
      list.append(element('p','empty','No explicit saved runs or transport candidates selected. Use --run, --study-preview or --studio-share with exact validation inputs.'));
    }
    $('asset-status').textContent = data.runs.length + ' explicitly supplied runs; ' +
      (data.studio_candidate ? 'one unimported Studio candidate; ' : 'no Studio candidate; ') +
      (data.study_preview_candidate ? 'one preview-only unapproved Study ZIP' : 'no Study preview') +
      '. No publication or content approval.';
  } catch (e) {
    $('asset-status').textContent = 'Library data unavailable: ' + e.message;
    $('asset-status').classList.add('error');
  }
  await loadPlanning();
}
start();
