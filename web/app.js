(() => {
  const state = { catalog: [], objects: [], frontier: [], activeType: '', search: '', selected: null, lifecycle: {} };
  const $ = (selector) => document.querySelector(selector);
  const byId = (id) => [...state.objects, ...state.catalog].find((item) => item.id === id || item.logical_id === id || item.version_id === id);
  const titleOf = (item) => item.title || item.label || item.statement || item.id;
  const typeOf = (item) => (item.type || item.kind || item.object_type || item.object || 'unknown').toLowerCase();
  const contentOf = (item) => item.content && typeof item.content === 'object' ? item.content : {};
  const summaryOf = (item) => {
    const content = contentOf(item);
    const direct = item.summary || item.description || item.statement || (typeof item.content === 'string' ? item.content : '');
    if (direct) return direct;
    for (const key of ['summary', 'statement', 'objective', 'definition', 'objection', 'purpose', 'target', 'role', 'method', 'assumption']) {
      if (typeof content[key] === 'string') return content[key];
    }
    return 'Structured record; open it to inspect the complete content.';
  };
  const statusOf = (item) => {
    const content = contentOf(item);
    return item.epistemic_state || item.status || content.status || content.outcome || item.metadata?.confidence || 'unreviewed';
  };
  const lifecycleOf = (item) => state.lifecycle[item.version_id] || state.lifecycle[item.id] || null;
  function rememberLifecycle(map) {
    if (!map || typeof map !== 'object') return;
    for (const [key, value] of Object.entries(map)) { if (value && typeof value === 'object') state.lifecycle[key] = value; }
  }
  function lifecycleBadges(life) {
    if (!life) return '';
    const badges = [];
    const reason = life.reason ? ` title="${escapeHtml(life.reason)}"` : '';
    if (life.status && life.status !== 'active') badges.push(`<span class="badge badge-${escapeHtml(life.status)}"${reason}>${escapeHtml(life.status)}</span>`);
    if (life.challenge_state) badges.push(`<span class="badge badge-challenge-${escapeHtml(life.challenge_state)}"${badges.length ? '' : reason}>challenge: ${escapeHtml(life.challenge_state)}</span>`);
    return badges.join('');
  }
  async function api(path, options) {
    const response = await fetch(path, options);
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || response.statusText);
    return body;
  }
  function setStatus(text, ok = false) { const el = $('#status'); el.textContent = text; el.classList.toggle('ok', ok); }
  function setMetric(id, value) { $(id).textContent = value; }
  function typeColor(type) { return ({ claim:'var(--green)',attempt:'var(--gold)',challenge:'var(--pink)',attestation:'var(--blue)',question:'var(--violet)',derivation:'var(--blue)',task:'var(--gold)' })[type] || 'var(--muted)'; }
  function filtered() {
    const needle = state.search.toLowerCase().trim();
    return state.objects.filter((item) => (!state.activeType || typeOf(item) === state.activeType) && (!needle || `${item.id} ${titleOf(item)} ${summaryOf(item)}`.toLowerCase().includes(needle)));
  }
  function renderFilters() {
    const types = [...new Set(state.objects.map(typeOf))].sort();
    const host = $('#type-filters'); host.innerHTML = '';
    [''].concat(types).forEach((type) => {
      const button = document.createElement('button');
      button.className = `filter ${state.activeType === type ? 'active' : ''}`;
      button.textContent = type || 'all';
      button.onclick = () => { state.activeType = type; renderFilters(); renderObjects(); };
      host.appendChild(button);
    });
  }
  function renderSummary(items) {
    const counts = items.reduce((memo,item) => { memo[typeOf(item)] = (memo[typeOf(item)] || 0) + 1; return memo; }, {});
    $('#evidence-summary').innerHTML = Object.entries(counts).sort().map(([type,count]) => `<span class="summary-chip"><b>${count}</b> ${escapeHtml(type)}</span>`).join('');
  }
  function renderObjects() {
    const items = filtered(); const grid = $('#object-grid'); const template = $('#card-template'); grid.innerHTML = '';
    items.forEach((item) => {
      const card = template.content.firstElementChild.cloneNode(true);
      card.dataset.id = item.id; card.classList.toggle('selected', item.id === state.selected);
      card.querySelector('.kind').textContent = typeOf(item); card.querySelector('.kind').style.color = typeColor(typeOf(item));
      card.querySelector('.state').textContent = statusOf(item); card.querySelector('h3').textContent = titleOf(item);
      card.querySelector('.summary').textContent = summaryOf(item); card.querySelector('.object-id').textContent = item.version_id || item.logical_id || item.id;
      const badgeHost = card.querySelector('.lifecycle-badges'); if (badgeHost) badgeHost.innerHTML = lifecycleBadges(lifecycleOf(item));
      card.onclick = () => select(item.id); card.onkeydown = (event) => { if (event.key === 'Enter' || event.key === ' ') select(item.id); };
      grid.appendChild(card);
    });
    $('#result-count').textContent = `${items.length} of ${state.objects.length} shown`;
    $('#empty').classList.toggle('hidden', items.length !== 0); renderSummary(items);
  }
  function renderFrontier() {
    const host = $('#frontier'); host.innerHTML = '';
    state.frontier.slice(0, 8).forEach((item) => {
      const button = document.createElement('button'); button.className = 'frontier-item';
      button.innerHTML = `<small>${escapeHtml(typeOf(item))}</small><strong>${escapeHtml(titleOf(item))}</strong>`;
      button.onclick = () => select(item.id); host.appendChild(button);
    });
    $('#frontier-count').textContent = state.frontier.length;
  }
  async function select(id) {
    let item = byId(id);
    if (!item) {
      try { item = await api(`/api/objects/${encodeURIComponent(id)}`); state.catalog.push(item); }
      catch (_) { return; }
    }
    state.selected = item.id; renderObjects();
    $('#detail-panel').innerHTML = `<div class="detail"><span class="kind" style="color:${typeColor(typeOf(item))}">${escapeHtml(typeOf(item))}</span><div id="detail-lifecycle" class="lifecycle-badges">${lifecycleBadges(lifecycleOf(item))}</div><h2>${escapeHtml(titleOf(item))}</h2><p class="detail-summary">${escapeHtml(summaryOf(item))}</p><section class="detail-section"><h3>Epistemic state</h3><div class="provenance"><div><span>Status</span><b>${escapeHtml(statusOf(item))}</b></div><div><span>Verification</span><b id="verification-summary">loading...</b></div></div></section><section class="detail-section"><h3>Provenance & version</h3><div class="provenance">${provenance(item)}</div></section><section class="detail-section"><h3>Connected research</h3><div id="relationships">Loading relationships...</div></section><section class="detail-section"><h3>Object record</h3><pre class="detail-block">${escapeHtml(JSON.stringify(item,null,2))}</pre></section></div>`;
    try { const graph = await api(`/api/objects/${encodeURIComponent(item.id)}/dependencies?depth=2`); rememberLifecycle(graph.lifecycle); renderRelationships(graph, item); }
    catch (_) { $('#relationships').textContent = 'Relationships unavailable.'; }
    if (!lifecycleOf(item)) {
      try { const life = await api(`/api/objects/${encodeURIComponent(item.version_id || item.id)}/lifecycle`); rememberLifecycle({ [life.version_id || item.version_id || item.id]: life }); } catch (_) {}
    }
    const detailBadges = $('#detail-lifecycle');
    if (detailBadges && state.selected === item.id) { detailBadges.innerHTML = lifecycleBadges(lifecycleOf(item)); renderObjects(); }
  }
  function provenance(item) {
    const rows = [['Logical ID',item.logical_id || item.id],['Version',item.version_id || item.id || '--'],['Created',item.created_at || item.timestamp || '--'],['Agent / run',item.metadata?.generated_by || item.actor || item.agent || '--']];
    return rows.map(([key,value]) => `<div><span>${escapeHtml(key)}</span><b title="${escapeHtml(String(value))}">${escapeHtml(String(value))}</b></div>`).join('');
  }
  function renderRelationships(graph, selected) {
    const host = $('#relationships'); const nodes = graph.nodes || graph.objects || []; const attestations = graph.attestations || [];
    const selectedRefs = new Set([selected.id, selected.version_id, selected.logical_id].filter(Boolean));
    const directAttestations = attestations.filter((item) => selectedRefs.has(item.subject));
    const other = nodes.filter((node) => node.id !== selected.id && node.version_id !== selected.id);
    const verification = $('#verification-summary');
    verification.textContent = directAttestations.length ? directAttestations.map((item) => `${item.kind}: ${item.verdict}`).join('; ') : 'no direct attestation';
    host.innerHTML = '';
    attestations.forEach((item) => { const row = document.createElement('div'); row.className = 'relationship'; row.textContent = `${selectedRefs.has(item.subject) ? 'direct' : 'context'} attestation / ${item.kind}: ${item.verdict}`; host.appendChild(row); });
    other.forEach((node) => { const button = document.createElement('button'); button.className = 'relationship'; button.textContent = `${typeOf(node)} / ${titleOf(node)}`; button.onclick = () => select(node.id); host.appendChild(button); });
    if (!attestations.length && !other.length) host.textContent = 'No linked objects in this local closure.';
  }
  function escapeHtml(value) { return String(value ?? '').replace(/[&<>'"]/g, (char) => ({ '&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;' })[char]); }
  async function resolveContext(question) {
    setStatus('resolving context...');
    try {
      const result = await api('/api/context', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({question, objective:'research overview', verification_floor:'unreviewed', budget:18}) });
      rememberLifecycle(result.lifecycle);
      const items = result.objects || result.context || [];
      if (items.length) { state.objects = items; state.catalog = merge(state.catalog, items); state.activeType = ''; state.search = ''; $('#search').value = ''; $('#view-title').textContent = 'Resolved context'; renderFilters(); renderObjects(); }
      setStatus('context resolved', true);
    } catch (error) { setStatus(`could not resolve: ${error.message}`); }
  }
  function merge(left, right) { const index = new Map([...left, ...right].map((item) => [item.id, item])); return [...index.values()]; }
  async function init() {
    try {
      const [health, objects, frontier, relations, attestations] = await Promise.all([api('/health'), api('/api/objects?limit=500'), api('/api/frontier'), api('/api/objects?type=relation&limit=500'), api('/api/objects?type=attestation&limit=500')]);
      state.catalog = objects.objects || []; state.objects = [...state.catalog]; state.frontier = frontier.frontier || [];
      setMetric('#metric-objects', state.objects.length); setMetric('#metric-claims', state.objects.filter((x) => typeOf(x) === 'claim').length);
      setMetric('#metric-evidence', (relations.objects || []).length + (attestations.objects || []).length); setMetric('#metric-frontier', state.frontier.length);
      renderFilters(); renderObjects(); renderFrontier(); setStatus(`online / API ${health.api_version}`, true);
    } catch (error) { setStatus(`offline / ${error.message}`); $('#result-count').textContent = 'The local store is unavailable.'; }
  }
  $('#search').addEventListener('input', (event) => { state.search = event.target.value; renderObjects(); });
  $('#clear-filter').onclick = () => { state.objects = [...state.catalog]; state.activeType=''; state.search=''; $('#search').value=''; $('#view-title').textContent='All research objects'; renderFilters(); renderObjects(); };
  $('#context-form').addEventListener('submit', (event) => { event.preventDefault(); const question = $('#question').value.trim(); if (question) resolveContext(question); });
  init();
})();
