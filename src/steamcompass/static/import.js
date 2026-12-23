'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const root = byId('file-import');
  if (!root || !window.fetch || !window.File?.prototype.arrayBuffer || !window.AbortSignal?.timeout) return;
  const input = byId('collection'), start = byId('check-file'), cancel = byId('cancel-file');
  const message = byId('file-message'), progress = byId('file-progress');
  const filter = byId('review-filter'), search = byId('review-search');
  const confirm = byId('confirm-file'), apply = byId('apply-file'), resolve = byId('resolve');
  const labels = {added:'Additions', updated:'Updates', conflicts:'Conflicts',
    unchanged:'Unchanged', duplicates:'Duplicates', rejected:'Rejected'};
  const errors = {
    invalid:'Check the CSV header or JSON structure, version 1 schema and 20,000-game limit.',
    expired:'Preview expired. Confirm your password if needed and preview the file again.',
    changed:'Library records changed after review. Preview the file again to compare current data.',
    busy:'Another import is active. Wait a moment and try again.',
    denied:'Check your sign-in, profile consent and administrator access. Reload before trying again.',
    failed:'The request could not be verified. Check your connection and storage, then preview again.'
  };
  let draft = '', uploading = false, cancelled = false, summary, matches = [], page = 0;
  const size = 25;
  root.hidden = false;

  async function send(intent, fields = {}) {
    const response = await fetch('/library/import/file?profile=' + root.dataset.profile, {
      method:'POST', mode:'same-origin', redirect:'manual', referrerPolicy:'origin',
      signal:AbortSignal.timeout(intent === 'commit' ? 120000 : 30000),
      body:new URLSearchParams({csrf:root.dataset.csrf, intent, draft, ...fields})
    });
    if ([0, 401, 403].includes(response.status)) throw new Error('denied');
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    return result;
  }

  function show(text) {
    message.textContent = text;
    message.focus();
  }

  function reset(text) {
    draft = '';
    summary = null;
    matches = [];
    byId('differences').replaceChildren();
    byId('review').hidden = progress.hidden = cancel.hidden = true;
    byId('file-input').hidden = byId('small-import').hidden = false;
    cancel.disabled = input.disabled = start.disabled = false;
    show(text);
  }

  async function discard() {
    cancel.disabled = true;
    if (draft) {
      try { await send('cancel'); } catch { /* Unconfirmed previews expire on the server. */ }
    }
    reset('No changes saved. Choose a file to start again.');
  }

  cancel.onclick = () => {
    if (!uploading) return discard();
    cancelled = true;
    cancel.disabled = true;
    message.textContent = 'Cancelling preview…';
  };
  input.onchange = () => {
    start.disabled = !input.files.length;
    message.textContent = '';
  };
  start.onclick = async () => {
    const file = input.files[0];
    const format = file?.name.split('.').pop().toLowerCase();
    if (!file?.size || file.size > 4194304 || !['csv','json'].includes(format)) {
      show('Choose a nonempty .csv or .json file up to 4 MiB.');
      return;
    }
    cancel.textContent = 'Cancel preview';
    start.disabled = input.disabled = uploading = true;
    byId('small-import').hidden = true;
    progress.hidden = cancel.hidden = cancelled = false;
    progress.max = file.size;
    progress.value = 0;
    message.textContent = 'Preparing your preview…';
    try {
      const first = await send('begin', {format, size:file.size});
      draft = first.draft;
      for (let offset = 0; offset < file.size && !cancelled; offset += first.chunk) {
        const bytes = new Uint8Array(await file.slice(offset, offset + first.chunk).arrayBuffer());
        const data = btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_');
        progress.value = (await send('append', {offset, data})).offset;
      }
      if (!cancelled) {
        message.textContent = 'Comparing records with this profile…';
        summary = await send('preview');
      }
      if (cancelled) return await discard();
      review();
    } catch (error) {
      reset(errors[error.message] || errors.failed);
    } finally {
      uploading = false;
    }
  };

  function review() {
    const {counts, rows, issues, lower} = summary;
    byId('file-input').hidden = progress.hidden = true;
    byId('review').hidden = false;
    message.textContent = '';
    const heading = byId('review-title');
    heading.textContent = (rows.length + issues.length).toLocaleString() + ' records · Profile ' + root.dataset.profile;
    const totals = byId('totals');
    totals.replaceChildren();
    filter.replaceChildren(new Option('All games', 'all'));
    for (const [kind, title] of Object.entries(labels)) {
      const tile = document.createElement(counts[kind] ? 'button' : 'div'), value = document.createElement('strong');
      value.textContent = counts[kind].toLocaleString();
      tile.append(value, title);
      totals.append(tile);
      if (counts[kind]) {
        tile.onclick = () => {
          filter.value = ['duplicates','rejected'].includes(kind) ? 'issues' : kind;
          search.value = '';
          refresh();
          byId('differences').focus();
        };
      }
      if (counts[kind] && ['duplicates','rejected','conflicts'].includes(kind)) tile.className = 'attention';
      if (counts[kind] && !['duplicates','rejected'].includes(kind)) filter.add(new Option(title, kind));
    }
    if (issues.length) filter.add(new Option('File problems', 'issues'));
    filter.value = issues.length ? 'issues' : counts.conflicts ? 'conflicts' : 'all';
    search.value = '';
    byId('totals-hint').hidden = !(rows.length + issues.length);
    const possible = counts.added + counts.updated + lower;
    byId('approval').hidden = !!issues.length || !possible;
    byId('resolution-options').hidden = !lower;
    confirm.checked = false;
    resolve.value = 'keep';
    cancel.textContent = issues.length || !possible ? 'Choose another file' : 'Cancel preview';
    const notice = byId('resolution');
    if (issues.length) {
      notice.textContent = 'No changes saved. Fix all listed records and duplicate AppIDs, then preview again. Records are numbered from 1 after the header.';
    } else if (!possible) {
      notice.textContent = 'No changes to apply. ' + (counts.conflicts ? 'Same-time or newer observations are protected.' : 'Your library is up to date for this file.');
    } else {
      notice.textContent = 'Only listed changes apply. Omitted games and personal edits stay in place. Confirm within ten minutes of starting.' +
        (lower ? ' Games with lower values are skipped unless you choose to replace them below.' : '') +
        (counts.conflicts > lower ? ' Same-time or newer observations are always protected.' : '');
    }
    refresh();
    updateApproval();
    heading.focus();
  }

  function refresh() {
    const query = search.value.trim().toLowerCase();
    const rows = filter.value === 'issues'
      ? summary.issues.map(([number, reason]) => ['issue', number, '', reason]) : summary.rows;
    matches = rows.filter(([kind, id, name, detail]) =>
      (filter.value === 'all' || kind === 'issue' || kind === filter.value) &&
      (!query || [id, name, detail].join(' ').toLowerCase().includes(query)));
    page = 0;
    render();
  }
  function render() {
    const list = byId('differences'), index = page * size;
    list.replaceChildren();
    for (const [kind, id, name, detail] of matches.slice(index, index + size)) {
      const row = document.createElement('div'), badge = document.createElement('strong');
      const title = document.createElement('b'), changes = document.createElement('span');
      badge.textContent = labels[kind] || 'Check';
      title.textContent = kind === 'issue' ? 'Record ' + id : (name || 'AppID') + ' · ' + id;
      changes.textContent = detail;
      row.append(badge, title, changes);
      list.append(row);
    }
    list.scrollTop = 0;
    byId('record-range').textContent = matches.length ?
      (index + 1) + '–' + Math.min(index + size, matches.length) + ' of ' + matches.length : 'No results';
    byId('prev-records').disabled = !page;
    byId('next-records').disabled = index + size >= matches.length;
  }
  filter.onchange = search.oninput = refresh;
  byId('prev-records').onclick = () => { page--; render(); };
  byId('next-records').onclick = () => { page++; render(); };

  function updateApproval() {
    const count = summary.counts.added + summary.counts.updated + (resolve.value === 'replace' ? summary.lower : 0);
    apply.disabled = !confirm.checked || !count;
    apply.textContent = 'Import ' + count.toLocaleString() + (count === 1 ? ' game' : ' games');
  }
  resolve.onchange = () => { confirm.checked = false; updateApproval(); };
  confirm.onchange = updateApproval;
  apply.onclick = async () => {
    apply.disabled = cancel.disabled = confirm.disabled = resolve.disabled = true;
    show('Saving your library in one transaction…');
    try {
      const result = await send('commit', {confirm:'yes', resolve:resolve.value});
      byId('review').hidden = cancel.hidden = true;
      byId('file-success').hidden = false;
      summary = null;
      matches = [];
      draft = input.value = '';
      byId('differences').replaceChildren();
      show(result.processed.toLocaleString() + (result.processed === 1 ? ' game saved.' : ' games saved.') +
        ' Your notes, tags and backlog are preserved.');
    } catch (error) {
      reset((errors[error.message] || errors.failed) + ' If the result is uncertain, preview the same file to check which games were saved.');
    } finally {
      confirm.disabled = resolve.disabled = false;
    }
  };
})();
