// Keep one modal owner. Neither an old tab nor a delayed response may restore
// or open a different edit from the one visible when History was requested.
export function initProjectVersions({document, api, snapshot, flush, pause, reopen, refresh, notice}) {
  const trigger = document.getElementById('projectVersions');
  const library = document.getElementById('projectsDialog');
  if (!trigger || !library) return;

  function node(tag, text='', className='') {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (className) el.className = className;
    return el;
  }
  function button(text, onClick, type='ghost') {
    const el = node('button', text, 'button compact ' + type);
    el.type = 'button';
    el.addEventListener('click', onClick);
    return el;
  }
  const dialog = node('dialog', '', 'sheet-dialog version-dialog');
  dialog.setAttribute('aria-labelledby','versionsTitle');
  const shell = node('div', '', 'dialog-shell');
  const header = node('header'), title = node('h2', 'Version history');
  title.id = 'versionsTitle';
  const back = button('Close', () => dialog.close());
  header.append(title, back);
  const owner = node('strong');
  owner.dir = 'auto';
  const message = node('p', '', 'version-status');
  message.setAttribute('role', 'status');
  const body = node('section');
  shell.append(header, owner, message, body);
  dialog.append(shell);
  document.body.append(dialog);
  let session = null, busy = false;
  const current = s => s === session && dialog.open && library.open &&
    snapshot().view === s.view && snapshot().project?.id === s.id;
  const changed = 'This edit changed. Reopen the project and check the saved version before continuing.';

  function requireSaved(s) {
    const view = snapshot();
    if (!current(s) || view.project.revision !== s.revision) throw Error(changed);
    if (view.busy || !view.saved) throw Error('Finish processing and save or discard outstanding edits first.');
  }
  async function run(s, operation) {
    if (busy || !current(s)) return;
    busy = true;
    dialog.setAttribute('aria-busy', 'true');
    const buttons = [...dialog.querySelectorAll('button:not(:disabled), input')];
    buttons.forEach(el => { el.disabled = true; });
    message.classList.remove('project-action-error');
    try {
      await operation();
    } catch (error) {
      if (session === s) {
        message.textContent = error.message || 'Check the project before trying again.';
        message.classList.add('project-action-error');
        dialog.scrollTop = 0;
      }
    } finally {
      busy = false;
      buttons.forEach(el => { el.disabled = false; });
      dialog.setAttribute('aria-busy', 'false');
    }
  }
  function list(s, result, status='') {
    requireSaved(s);
    if (result.project_id !== s.id || result.revision !== s.revision) throw Error(changed);
    message.textContent = status + (result.unreadable ? ' Some damaged versions could not be listed.' : '');
    const form = node('form');
    const label = node('label', 'Name this version');
    const input = node('input');
    input.required = true;
    input.maxLength = 64;
    input.placeholder = 'Before the final trim';
    input.autocomplete = 'off';
    input.dir = 'auto';
    label.append(input);
    const save = node('button','Save version','button primary');
    save.type = 'submit';
    save.disabled = result.versions.filter(row => row.kind === 'named').length >= result.named_limit;
    form.append(label, save);
    form.addEventListener('submit', event => {
      event.preventDefault();
      const name = input.value.trim();
      if (!name) { input.focus(); return; }
      run(s, async () => {
        requireSaved(s);
        message.textContent = 'Saving version…';
        const updated = await api(s.path, {method:'POST',body:JSON.stringify({expected_revision:s.revision, name})});
        list(s, updated, 'Version saved on this computer.');
      });
    });
    const details = node('p', 'Keep up to ' + result.named_limit + ' named versions and the last ' +
      result.automatic_limit + ' safety versions before AI replacements or restores. Versions share the original files. Replacing or removing media can prevent a restore. Deleting the project deletes its history.');
    body.replaceChildren(form, details);
    if (save.disabled) body.append(node('p','Delete a named version to free a slot.'));
    if (!result.versions.length) body.append(node('p','No versions yet. Save one before experimenting with this edit.'));
    for (const row of result.versions) {
      const card = node('article'), copy = node('div'), name = node('strong', row.name);
      name.dir = 'auto';
      copy.append(name, node('small', (row.kind === 'safety' ? 'Safety · ' : '') + new Date(row.created_at).toLocaleString() + ' · Rev ' + row.revision +
        ' · ' + Number(row.duration).toFixed(1) + ' s'));
      card.append(copy);
      for (const action of ['Restore', 'Delete']) {
        const choice = button(action, () => confirmChoice(s, result, row, action));
        choice.setAttribute('aria-label', action + ' ' + row.name + ', revision ' + row.revision);
        card.append(choice);
      }
      body.append(card);
    }
    dialog.scrollTop = 0;
  }
  function confirmChoice(s, result, row, action) {
    const restore = action === 'Restore';
    const title = node('h3', action + ' “' + row.name + '” from revision ' + row.revision + '?');
    const explanation = restore ?
      'Replace the timeline, transcript, markers and settings. Current media, project name and past exports stay. Undo starts fresh. Your current edit will be saved as a safety version first.' :
      'Permanently delete this saved version. The open edit and media files stay unchanged.';
    const cancel = button('Cancel', () => run(s, () => {
      list(s, result);
      body.querySelector('input')?.focus({preventScroll:true});
    }));
    const confirm = button(restore ? 'Restore version' : 'Delete version', () => run(s, async () => {
      requireSaved(s);
      const path = s.path + '/' + encodeURIComponent(row.id) + (restore ? '/restore' : '');
      message.textContent = restore ? 'Saving the current edit and restoring…' : 'Deleting version…';
      const updated = await api(path, {method:restore ? 'POST' : 'DELETE',
        body:JSON.stringify({expected_revision:s.revision, confirm:true})});
      if (!restore) return list(s, updated, 'Version deleted.');
      requireSaved(s);
      if (updated.project_id !== s.id || updated.revision !== s.revision + 1) throw Error(changed);
      // Keep the modal over the editor until the new project state is installed.
      body.replaceChildren();
      message.textContent = 'Opening the restored edit…';
      let reopened;
      try { reopened = await reopen(s.id); }
      catch { throw Error('Restored on disk. Reopen this project before editing.'); }
      if (!reopened || reopened.id !== s.id) throw Error('Restored on disk. Reopen this project before editing.');
      dialog.close();
      library.close();
      notice('Version restored. Your previous edit is in Version history.');
      refresh().catch(() => notice('Reopen Projects to refresh the project list.'));
    }), 'danger');
    const actions = node('div', '', 'version-actions');
    actions.append(cancel, confirm);
    message.textContent = '';
    body.replaceChildren(title, node('p', explanation), actions);
    dialog.scrollTop = 0;
    cancel.focus();
  }
  dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
  dialog.addEventListener('close', () => { session = null; body.replaceChildren(); });
  trigger.addEventListener('click', () => {
    const {project, view} = snapshot();
    if (!library.open || !project?.draft || busy || dialog.open) return;
    pause();
    const s = session = {id:project.id, view, path:'/api/projects/' + encodeURIComponent(project.id) + '/versions'};
    owner.textContent = project.display_name || project.name;
    message.textContent = 'Checking saved edits…';
    body.replaceChildren();
    dialog.showModal();
    run(s, async () => {
      if (snapshot().busy || !await flush()) throw Error('Finish processing and save or discard outstanding edits first.');
      s.revision = snapshot().project?.revision;
      requireSaved(s);
      list(s, await api(s.path));
    });
  });
}
