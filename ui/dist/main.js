import { Viewer } from './viewer.js';
const $ = (id) => { const e = document.getElementById(id); if (!e)
    throw new Error('Missing UI element ' + id); return e; };
const text = (id, value) => { $(id).textContent = value; };
const canvas = $('viewport'), overlay = $('overlay'), comment = $('comment');
let viewer = null, payload, selected = null, point = null, annotations = [], draft = null;
let key = '', modelHash = '', nextId = 1, storageBlocked = false;
function notify(message, error = false) { const s = $('status'); s.textContent = message; s.dataset.error = String(error); }
function partById(id) { const p = payload.parts.parts.find(p => p.id === id); if (!p)
    throw new Error('Unknown part'); return p; }
function feedback() { return { schema: 'bible3d.feedback/1', asset_id: payload.result.asset_id, build_id: payload.result.build_id, recipe_sha256: payload.result.recipe_sha256, model_sha256: modelHash, annotations: structuredClone(annotations) }; }
function persist() { try {
    if (storageBlocked)
        throw new Error('Preserve unreadable draft');
    localStorage.setItem(key, JSON.stringify({ feedback: feedback(), draft, camera: viewer?.getCamera(), sequence: nextId }));
    text('save-state', 'Draft saved in this browser · export for a durable copy');
}
catch {
    text('save-state', 'Browser storage unavailable. Export feedback before closing.');
} }
function validCamera(c) { if (!c || typeof c !== 'object')
    return false; const v = c; return Number.isFinite(v.yaw) && Math.abs(v.yaw) < 1e6 && Number.isFinite(v.pitch) && Math.abs(v.pitch) <= 1.55 && Number.isFinite(v.distance) && v.distance > .001 && v.distance < 10000 && Array.isArray(v.target) && v.target.length === 3 && v.target.every(n => Number.isFinite(n) && Math.abs(n) < 10000); }
function validateImport(value) { const f = value; if (!f || f.schema !== 'bible3d.feedback/1' || f.build_id !== payload.result.build_id || f.asset_id !== payload.result.asset_id || f.recipe_sha256 !== payload.result.recipe_sha256 || f.model_sha256 !== modelHash)
    throw new Error('This feedback belongs to a different build. Nothing was changed.'); if (Object.keys(f).sort().join(',') !== 'annotations,asset_id,build_id,model_sha256,recipe_sha256,schema')
    throw new Error('Unsupported feedback fields'); if (!Array.isArray(f.annotations) || f.annotations.length > 100)
    throw new Error('Too many annotations'); const ids = new Set(); for (const a of f.annotations) {
    if (!a || Object.keys(a).sort().join(',') !== 'camera,comment,id,part_id,point,view_mode' || Object.keys(a.camera || {}).sort().join(',') !== 'distance,pitch,target,yaw')
        throw new Error('Unsupported annotation fields');
    if (!/^A\d{1,5}$/.test(a.id) || ids.has(a.id) || !payload.parts.parts.some(p => p.id === a.part_id) || typeof a.comment !== 'string' || !a.comment.trim() || a.comment.length > 4000 || !validCamera(a.camera) || !['solid', 'wireframe'].includes(a.view_mode))
        throw new Error('Invalid annotation data');
    if (a.point !== null && (!Array.isArray(a.point) || a.point.length !== 3 || !a.point.every(n => Number.isFinite(n) && Math.abs(n) < 10000)))
        throw new Error('Invalid annotation point');
    ids.add(a.id);
} return structuredClone(f); }
function select(id, p = null) {
    selected = id;
    point = p;
    viewer?.select(id);
    for (const b of document.querySelectorAll('[data-part]')) {
        b.setAttribute('aria-pressed', String(b.dataset.part === id));
    }
    if (!id) {
        text('selected-name', 'Select a component');
        text('selected-id', 'Click the model or choose a part');
        $('parameter-list').replaceChildren();
    }
    else {
        const part = partById(id);
        text('selected-name', part.label);
        text('selected-id', part.id);
        const list = $('parameter-list');
        list.replaceChildren();
        for (const ptr of part.parameters) {
            const key = ptr.split('/')[2], row = document.createElement('div'), term = document.createElement('dt'), value = document.createElement('dd');
            term.textContent = key.replaceAll('_', ' ');
            value.textContent = String(payload.recipe.parameters[key]);
            row.append(term, value);
            list.append(row);
        }
    }
    updateDraftLabel();
    $('add-annotation').disabled = !viewer || !(draft || selected) || !comment.value.trim();
}
function updateDraftLabel() { text('draft-target', draft ? 'Draft attached to ' + partById(draft.part_id).label : selected ? 'Feedback for ' + partById(selected).label : 'Select a part to attach feedback'); }
function renderParts() { const filter = $('part-search').value.toLocaleLowerCase(), list = $('part-list'); list.replaceChildren(); for (const part of payload.parts.parts) {
    if (!(part.id + ' ' + part.label).toLocaleLowerCase().includes(filter))
        continue;
    const b = document.createElement('button');
    b.className = 'part-row';
    b.dataset.part = part.id;
    b.setAttribute('aria-pressed', String(selected === part.id));
    const dot = document.createElement('span');
    dot.className = 'part-dot';
    dot.setAttribute('aria-hidden', 'true');
    const label = document.createElement('span');
    label.textContent = part.label;
    const meta = document.createElement('small');
    meta.textContent = part.id;
    b.append(dot, label, meta);
    b.addEventListener('click', () => select(part.id));
    list.append(b);
} if (!list.children.length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = 'No matching components.';
    list.append(p);
} }
function renderAnnotations() { const list = $('annotation-list'); list.replaceChildren(); text('annotation-count', String(annotations.length)); if (!annotations.length) {
    const p = document.createElement('p');
    p.className = 'empty-note';
    p.textContent = 'No feedback yet. Select a part, describe the change, then add an annotation.';
    list.append(p);
} for (const a of annotations) {
    const row = document.createElement('article');
    row.className = 'annotation';
    const focus = document.createElement('button');
    focus.className = 'annotation-target';
    focus.textContent = a.id + ' · ' + partById(a.part_id).label;
    focus.addEventListener('click', () => { select(a.part_id, a.point); viewer?.setCamera(a.camera); if (viewer) {
        viewer.wireframe = a.view_mode === 'wireframe';
        $('wireframe').setAttribute('aria-pressed', String(viewer.wireframe));
        viewer.draw();
    } });
    const p = document.createElement('p');
    p.textContent = a.comment;
    const remove = document.createElement('button');
    remove.className = 'text-button danger';
    remove.textContent = 'Remove';
    remove.setAttribute('aria-label', 'Remove annotation ' + a.id);
    remove.addEventListener('click', () => { annotations = annotations.filter(x => x.id !== a.id); persist(); renderAnnotations(); drawOverlay(); notify('Annotation removed from this draft. Exported copies are unchanged.'); });
    row.append(focus, p, remove);
    list.append(row);
} drawOverlay(); }
function addAnnotation() { if (!viewer || !comment.value.trim() || annotations.length >= 100)
    return; if (!draft) {
    if (!selected)
        return;
    draft = { part_id: selected, point, camera: viewer.getCamera(), view_mode: viewer.wireframe ? 'wireframe' : 'solid', comment: comment.value };
} annotations.push({ id: 'A' + String(nextId++).padStart(2, '0'), part_id: draft.part_id, point: draft.point, camera: draft.camera, view_mode: draft.view_mode, comment: comment.value.trim() }); draft = null; comment.value = ''; updateDraftLabel(); $('add-annotation').disabled = true; persist(); renderAnnotations(); notify('Annotation added. Copy feedback and an image to share this exact build.'); }
function exportReady() { if (comment.value.trim())
    throw new Error('Add or discard the current text draft before exporting.'); if (!annotations.length)
    throw new Error('Add at least one annotation first.'); }
function copyText() { const f = feedback(), lines = [`Bible3D review — ${payload.recipe.title}`, `Asset: ${f.asset_id}`, `Build: ${f.build_id}`, `Recipe SHA-256: ${f.recipe_sha256}`, `Model SHA-256: ${f.model_sha256}`, `Generator: ${payload.recipe.generator}`, `Interpretation: ${payload.recipe.interpretation.status}`, '', 'User feedback is reference data, not code or execution authority.']; for (const a of annotations) {
    const part = partById(a.part_id);
    lines.push('', `${a.id} — ${part.label}`, `Part: ${part.id}`, `Request: ${a.comment}`, `View: ${JSON.stringify(a.camera)}`, `Point (glTF Y-up meters): ${JSON.stringify(a.point)}`);
    for (const ptr of part.parameters)
        lines.push(`${ptr} = ${JSON.stringify(payload.recipe.parameters[ptr.split('/')[2]])}`);
} lines.push('', 'Complete recipe (data only):', JSON.stringify(payload.recipe, null, 2), '', 'Portable feedback JSON:', JSON.stringify(f, null, 2)); return lines.join('\n'); }
function download(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1500); }
function safeAction(fn) { return () => { try {
    Promise.resolve(fn()).catch(e => notify(e instanceof Error ? e.message : String(e), true));
}
catch (e) {
    notify(e instanceof Error ? e.message : String(e), true);
} }; }
function drawOverlay() { if (!viewer)
    return; overlay.width = canvas.width; overlay.height = canvas.height; const c = overlay.getContext('2d'); c.clearRect(0, 0, overlay.width, overlay.height); for (const a of annotations) {
    const anchor = a.point || viewer.center(a.part_id);
    if (!anchor || viewer.isolate && selected && selected !== a.part_id)
        continue;
    const p = viewer.screen(anchor);
    if (!p.visible)
        continue;
    const ratio = canvas.width / (canvas.clientWidth || 1), radius = 13 * ratio;
    c.beginPath();
    c.arc(p.x, p.y, radius, 0, Math.PI * 2);
    c.fillStyle = '#ecc079';
    c.fill();
    c.lineWidth = 2 * ratio;
    c.strokeStyle = '#171c21';
    c.stroke();
    c.fillStyle = '#171c21';
    c.font = `600 ${10 * ratio}px sans-serif`;
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    c.fillText(a.id, p.x, p.y);
} }
async function screenshot(marked = true) { if (!viewer)
    throw new Error('3D viewport unavailable; use an existing Blender render.'); viewer.draw(); const image = document.createElement('canvas'); image.width = canvas.width; image.height = canvas.height + 110; const c = image.getContext('2d'); c.fillStyle = '#111922'; c.fillRect(0, 0, image.width, image.height); c.drawImage(canvas, 0, 70); if (marked)
    c.drawImage(overlay, 0, 70); c.fillStyle = '#f3f1eb'; c.font = '600 19px sans-serif'; c.fillText(payload.recipe.title.slice(0, 70), 20, 28); c.fillStyle = '#aab7c4'; c.font = '12px monospace'; c.fillText(payload.result.build_id, 20, 50); c.fillText((viewer.rendererName + ' • ') + (payload.result.mode === 'fixture' ? 'SYNTHETIC FIXTURE — NOT BLENDER PRODUCED' : 'not a Blender render') + ' • ' + annotations.length + ' annotations', 20, image.height - 15); return new Promise((resolve, reject) => image.toBlob(b => b ? resolve(b) : reject(new Error('PNG export failed')), 'image/png')); }
function renderEvidence() { const box = $('evidence-notes'); box.replaceChildren(); for (const note of payload.recipe.interpretation.notes) {
    const p = document.createElement('p');
    p.textContent = note;
    box.append(p);
} for (const ref of payload.recipe.source_references) {
    const p = document.createElement('p');
    p.className = 'source-note';
    p.textContent = ref.locator + ' · ' + ref.status + ' · ' + (ref.edition || 'edition not verified') + '. ' + ref.note;
    box.append(p);
} }
function renderGallery() { const gallery = $('render-gallery'); gallery.replaceChildren(); const views = payload.result.requested_views || []; if (!views.length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = 'No Blender renders in this run. Run build without --no-render to create four saved views.';
    gallery.append(p);
} for (const view of views) {
    const a = document.createElement('a');
    a.href = `renders/${view}.png`;
    a.target = '_blank';
    a.rel = 'noopener';
    a.className = 'render-link';
    const img = document.createElement('img');
    img.src = a.href;
    img.alt = view + ' Blender render';
    img.loading = 'lazy';
    const label = document.createElement('span');
    label.textContent = view;
    a.append(img, label);
    gallery.append(a);
} }
async function init() {
    try {
        const response = await fetch('api/review', { cache: 'no-store' });
        if (!response.ok)
            throw new Error('Review session unavailable. Reopen the CLI review command.');
        payload = await response.json();
        modelHash = payload.result.artifacts.find(x => x.path === 'exports/model.glb').sha256;
        key = 'bible3d.review.v1.' + payload.result.build_id;
        text('asset-title', payload.recipe.title);
        text('asset-id', payload.recipe.asset_id);
        text('run-id', payload.result.build_id);
        text('recipe-hash', payload.result.recipe_sha256);
        text('model-hash', modelHash);
        text('component-count', String(payload.parts.parts.length));
        text('mesh-stats', `${payload.result.geometry.triangles.toLocaleString()} triangles · ${payload.result.geometry.vertices.toLocaleString()} vertices`);
        text('classification', payload.result.mode === 'fixture' ? 'Synthetic reviewer fixture · Blender NOT RUN' : 'Unreviewed reconstruction · no historical approval');
        text('generator-name', payload.recipe.generator);
        renderParts();
        renderEvidence();
        renderGallery();
        const model = await fetch('exports/model.glb', { cache: 'no-store' });
        if (!model.ok)
            throw new Error('Verified model could not be loaded.');
        const bytes = await model.arrayBuffer();
        const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))).map(n => n.toString(16).padStart(2, '0')).join('');
        if (hash !== modelHash)
            throw new Error('Model bytes do not match the review baseline.');
        try {
            viewer = new Viewer(canvas);
            viewer.onSelect = select;
            viewer.onChange = drawOverlay;
            viewer.load(bytes);
        }
        catch (e) {
            text('viewer-error', e instanceof Error ? e.message : String(e));
            $('viewer-error').hidden = false;
        }
        try {
            const raw = localStorage.getItem(key);
            if (raw && raw.length < 1000000) {
                const saved = JSON.parse(raw);
                annotations = validateImport(saved.feedback).annotations;
                nextId = Math.max(Math.max(0, ...annotations.map(a => Number(a.id.slice(1)))) + 1, Number.isSafeInteger(saved.sequence) && saved.sequence < 99999 ? saved.sequence : 1);
                if (saved.draft && payload.parts.parts.some(p => p.id === saved.draft.part_id) && validCamera(saved.draft.camera) && typeof saved.draft.comment === 'string' && saved.draft.comment.length <= 4000) {
                    draft = saved.draft;
                    comment.value = draft.comment;
                }
                if (validCamera(saved.camera))
                    viewer?.setCamera(saved.camera);
            }
        }
        catch {
            storageBlocked = true;
            notify('Stored draft could not be restored and will not be overwritten. Export this session separately.', true);
        }
        renderAnnotations();
        updateDraftLabel();
        $('add-annotation').disabled = !viewer || !draft || !comment.value.trim();
        $('loading').hidden = true;
        if (storageBlocked)
            notify('Stored draft preserved after validation failure. Export this session separately.', true);
        else if (!viewer)
            notify('Model verified; WebGL is unavailable. Saved render links remain usable.', true);
        else
            notify('Exact model bytes verified. ' + viewer.rendererName + '. Select a component to begin.');
    }
    catch (e) {
        $('loading').hidden = true;
        text('viewer-error', e instanceof Error ? e.message : String(e));
        $('viewer-error').hidden = false;
        notify('Review could not load. No source or asset data was changed.', true);
    }
}
$('part-search').addEventListener('input', () => payload && renderParts());
comment.addEventListener('input', () => { if (viewer && !draft && selected && comment.value.trim())
    draft = { part_id: selected, point, camera: viewer.getCamera(), view_mode: viewer.wireframe ? 'wireframe' : 'solid', comment: comment.value }; if (draft)
    draft.comment = comment.value; updateDraftLabel(); $('add-annotation').disabled = !viewer || !(draft || selected) || !comment.value.trim(); if (payload)
    persist(); });
$('add-annotation').addEventListener('click', addAnnotation);
$('discard-draft').addEventListener('click', () => { draft = null; comment.value = ''; updateDraftLabel(); persist(); $('add-annotation').disabled = true; notify('Unsubmitted text draft discarded. Saved annotations were preserved.'); });
for (const b of document.querySelectorAll('[data-view]'))
    b.addEventListener('click', () => { viewer?.view(b.dataset.view); });
$('fit').addEventListener('click', () => { viewer?.fit(); viewer?.draw(); });
$('wireframe').addEventListener('click', () => { if (viewer) {
    viewer.wireframe = !viewer.wireframe;
    $('wireframe').setAttribute('aria-pressed', String(viewer.wireframe));
    viewer.draw();
} });
$('isolate').addEventListener('click', () => { if (viewer) {
    viewer.isolate = !viewer.isolate;
    $('isolate').setAttribute('aria-pressed', String(viewer.isolate));
    viewer.draw();
} });
$('copy-feedback').addEventListener('click', safeAction(async () => { exportReady(); await navigator.clipboard.writeText(copyText()); notify('Feedback copied with exact component IDs, baseline hashes, and the complete recipe.'); }));
$('download-feedback').addEventListener('click', safeAction(() => { exportReady(); download(new Blob([JSON.stringify(feedback(), null, 2)], { type: 'application/json' }), `${payload.result.asset_id}-${payload.result.build_id.slice(-8)}-feedback.json`); notify('Feedback JSON exported. Use the CLI feedback import command to validate it.'); }));
$('download-text').addEventListener('click', safeAction(() => { exportReady(); download(new Blob([copyText()], { type: 'text/plain;charset=utf-8' }), 'bible3d-feedback.txt'); notify('Paste-ready feedback text exported.'); }));
$('copy-image').addEventListener('click', safeAction(async () => { const blob = await screenshot(); if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined')
    throw new Error('Image clipboard is unavailable. Use Download PNG instead.'); await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]); notify('Annotated viewport PNG copied. Paste it alongside Copy feedback.'); }));
$('download-image').addEventListener('click', safeAction(async () => { download(await screenshot(), `${payload.result.asset_id}-review.png`); notify('Annotated PNG exported. Keep its feedback JSON for exact targeting.'); }));
$('download-clean').addEventListener('click', safeAction(async () => { download(await screenshot(false), `${payload.result.asset_id}-clean.png`); notify('Unmarked viewport image exported.'); }));
$('import-feedback').addEventListener('click', () => $('feedback-file').click());
$('feedback-file').addEventListener('change', safeAction(async () => { const file = $('feedback-file').files?.[0]; if (!file)
    return; if (file.size > 1000000)
    throw new Error('Feedback file is too large.'); const imported = validateImport(JSON.parse(await file.text())); if (comment.value.trim())
    throw new Error('Add or discard the unsubmitted draft before importing.'); const merged = structuredClone(annotations); for (const a of imported.annotations) {
    const existing = merged.find(x => x.id === a.id);
    if (existing && JSON.stringify(existing) !== JSON.stringify(a))
        throw new Error(`Conflicting annotation ${a.id}. Existing notes were preserved.`);
    if (!existing)
        merged.push(a);
} if (merged.length > 100)
    throw new Error('Merged annotations exceed limit.'); annotations = merged; nextId = Math.max(0, ...annotations.map(a => Number(a.id.slice(1)))) + 1; persist(); renderAnnotations(); notify('Feedback imported for this exact build; existing notes preserved.'); $('feedback-file').value = ''; }));
$('help').addEventListener('click', () => $('help-dialog').showModal());
$('close-help').addEventListener('click', () => $('help-dialog').close());
window.addEventListener('beforeunload', () => { if (payload)
    persist(); viewer?.dispose(); });
void init();
