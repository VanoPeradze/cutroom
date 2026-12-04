// Add media that is already on this computer, without sending it through the
// browser. Same drive: the project links the file (no copy, no extra space).
// Presentation only: the existing import queue owns projects and progress.

const KIND_LABEL = { video: "Video", audio: "Audio", image: "Image" };

export function formatSize(bytes) {
  const value = Number(bytes) || 0;
  if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(1)} GB`;
  if (value >= 1024 ** 2) return `${Math.round(value / 1024 ** 2)} MB`;
  return `${Math.max(1, Math.round(value / 1024))} KB`;
}

/** A File-like object the upload flow imports from its path on this computer. */
export function localFile(row) {
  const types = { video: "video/*", audio: "audio/*", image: "image/*" };
  return { name: row.name, size: Number(row.size) || 0, type: types[row.kind] || "", lastModified: (Number(row.modified) || 0) * 1000, localPath: row.path };
}

export function initLocalImport({ document: doc = document, api, heading, importFiles, remember = window.localStorage } = {}) {
  if (!heading || !api || !importFiles) return null;
  const make = (tag, className = "", text = "") => { const node = doc.createElement(tag); if (className) node.className = className; if (text) node.textContent = text; return node; };
  const opener = make("button", "shelf-add local-import-open", "Computer");
  opener.type = "button"; opener.setAttribute("aria-label", "Add from this computer");
  opener.title = "Add files already on this computer without uploading them. On the same drive nothing is copied and no extra space is used.";
  heading.append(opener);

  const dialog = make("dialog", "sheet-dialog local-browser");
  dialog.setAttribute("aria-labelledby", "localBrowserTitle");
  const form = make("form", "local-browser-form"); form.method = "dialog";
  const header = make("header", "local-browser-header");
  const title = make("h2", "", "Add from this computer"); title.id = "localBrowserTitle";
  const note = make("p", "local-browser-note", "Files stay where they are. On the same drive CUTROOM links them, so nothing is copied; on another drive they are copied locally, without uploading.");
  header.append(title, note);
  const body = make("div", "local-browser-body");
  const places = make("nav", "local-browser-places"); places.setAttribute("aria-label", "Places");
  const main = make("section", "local-browser-main");
  const bar = make("div", "local-browser-bar");
  const up = make("button", "button ghost compact", "Up"); up.type = "button";
  const where = make("span", "local-browser-path"); where.setAttribute("dir", "auto");
  bar.append(up, where);
  const list = make("ul", "local-browser-list"); list.setAttribute("role", "listbox"); list.setAttribute("aria-multiselectable", "true");
  const status = make("p", "local-browser-status"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  main.append(bar, list, status);
  body.append(places, main);
  const footer = make("footer", "local-browser-actions");
  const cancel = make("button", "button ghost", "Cancel"); cancel.type = "button";
  const add = make("button", "button primary", "Add"); add.type = "button"; add.disabled = true;
  footer.append(cancel, add);
  form.append(header, body, footer);
  dialog.append(form);
  doc.body.append(dialog);

  let current = null, selected = new Map(), loading = 0;
  const syncAdd = () => {
    add.disabled = !selected.size;
    add.textContent = selected.size > 1 ? `Add ${selected.size} files` : "Add";
  };

  async function show(path) {
    const ticket = ++loading;
    status.textContent = "Loading…";
    try {
      const data = await api(`/api/local-files?path=${encodeURIComponent(path)}`);
      if (ticket !== loading) return;
      current = data;
      try { remember?.setItem("cutroom-local-browser-folder-v1", data.path); } catch {}
      where.textContent = data.path;
      up.disabled = !data.parent;
      list.replaceChildren();
      for (const folder of data.folders) {
        const item = make("li", "local-browser-folder");
        const button = make("button", "", folder.name); button.type = "button"; button.setAttribute("dir", "auto");
        button.addEventListener("click", () => show(folder.path));
        item.append(button); list.append(item);
      }
      for (const file of data.files) {
        const item = make("li", "local-browser-file"); item.setAttribute("role", "option");
        const label = make("label");
        const box = make("input"); box.type = "checkbox"; box.checked = selected.has(file.path);
        item.setAttribute("aria-selected", String(box.checked));
        box.addEventListener("change", () => {
          if (box.checked) selected.set(file.path, file); else selected.delete(file.path);
          item.setAttribute("aria-selected", String(box.checked)); syncAdd();
        });
        const name = make("span", "local-browser-name", file.name); name.setAttribute("dir", "auto");
        const meta = make("span", "local-browser-meta", `${KIND_LABEL[file.kind] || ""} · ${formatSize(file.size)}`);
        label.append(box, name, meta); item.append(label); list.append(item);
      }
      status.textContent = !data.folders.length && !data.files.length ? "No folders or media files here."
        : data.truncated ? "Showing the first 2,000 items." : "";
    } catch (error) {
      if (ticket === loading) status.textContent = error?.message || "This folder is not available.";
    }
  }

  async function open() {
    selected = new Map(); current = null; syncAdd();
    if (!dialog.open) dialog.showModal();
    try {
      const data = await api("/api/local-files");
      places.replaceChildren();
      for (const place of data.roots || []) {
        const button = make("button", "button ghost compact", place.label); button.type = "button"; button.title = place.path;
        button.addEventListener("click", () => show(place.path));
        places.append(button);
      }
      let last = null;
      try { last = remember?.getItem("cutroom-local-browser-folder-v1"); } catch {}
      const start = last || data.roots?.find(place => place.label === "Videos" || place.label === "Movies")?.path || data.roots?.[0]?.path;
      if (start) await show(start).then(() => { if (!current && data.roots?.[0]) return show(data.roots[0].path); });
    } catch (error) {
      status.textContent = error?.message || "CUTROOM cannot list this computer's folders.";
    }
  }

  opener.addEventListener("click", () => { void open(); });
  up.addEventListener("click", () => { if (current?.parent) show(current.parent); });
  cancel.addEventListener("click", () => dialog.close());
  add.addEventListener("click", () => {
    const files = [...selected.values()].map(localFile);
    dialog.close();
    if (files.length) importFiles(files);
  });
  return { open, element: dialog, opener };
}
