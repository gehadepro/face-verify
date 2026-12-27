// "My checks": the visitor's own photos and results, kept only in this browser tab.
// Each entry is encrypted (AES-GCM) in IndexedDB. The key is in sessionStorage: it survives a refresh and goes when the
// tab closes, after which the entries can't be read. Leftovers of closed tabs are deleted at the next visit.
// It does not protect against someone using the open tab.

const DB = "my-checks", STORE = "checks", MAX = 20;
const enc = new TextEncoder(), dec = new TextDecoder();

const wait = r => new Promise((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
const b64 = u8 => btoa(String.fromCharCode(...u8));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const lockName = tab => `my-checks-${tab}`;

function readAsDataUrl(blob) {
  return new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(r.error); r.readAsDataURL(blob); });
}
/** data: URL -> Blob, without fetch (the page only allows connections to our own server). */
export function dataUrlToBlob(url) {
  const [head, body] = url.split(",");
  return new Blob([unb64(body)], { type: head.slice(5).split(";")[0] });
}
async function thumbnail(blob) {
  try {
    const bmp = await createImageBitmap(blob), k = Math.min(1, 160 / Math.max(bmp.width, bmp.height)), c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.7);
  } catch { return ""; }
}

export class MyChecks {
  static async open() {
    const m = new MyChecks();
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true }).createIndex("tab", "tab");
    m.db = await wait(req);
    let raw = sessionStorage.getItem("mcKey");
    m.tab = sessionStorage.getItem("mcTab");
    if (!raw || !m.tab) {
      raw = b64(crypto.getRandomValues(new Uint8Array(32))); m.tab = crypto.randomUUID();
      sessionStorage.setItem("mcKey", raw); sessionStorage.setItem("mcTab", m.tab);
    }
    m.key = await crypto.subtle.importKey("raw", unb64(raw), "AES-GCM", false, ["encrypt", "decrypt"]);
    // A lock held while this tab is open tells other tabs not to delete its entries
    if (navigator.locks) await new Promise(ok => navigator.locks.request(lockName(m.tab), { mode: "shared" }, () => { ok(); return new Promise(() => {}); }).catch(ok));
    m.cleaning = m.cleanUp().catch(() => {});
    return m;
  }

  store(mode) { return this.db.transaction(STORE, mode).objectStore(STORE); }

  /** Deletes entries of tabs that are closed. Looks twice, a few seconds apart, so a tab being refreshed is left alone. */
  async cleanUp(pause = 3000) {
    const others = async () => {
      const open = navigator.locks ? new Set((await navigator.locks.query()).held.map(l => l.name)) : null;
      const all = await wait(this.store("readonly").getAll());
      return new Set(all.filter(e => e.tab !== this.tab && (open ? !open.has(lockName(e.tab)) : Date.now() - e.at > 864e5)).map(e => e.id));
    };
    const first = await others();
    if (!first.size) return;
    await new Promise(ok => setTimeout(ok, pause));
    const second = await others(), s = this.store("readwrite");
    for (const id of first) if (second.has(id)) s.delete(id);
  }

  async seal(value) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    return { iv, data: await crypto.subtle.encrypt({ name: "AES-GCM", iv }, this.key, enc.encode(JSON.stringify(value))) };
  }
  async unseal({ iv, data }) { return JSON.parse(dec.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv }, this.key, data))); }

  /** photos: {name: Blob}. title and tone (ok | warn | bad | grey) are what the list shows. */
  async add({ kind, title, tone, photos, result, live = null }) {
    const names = Object.keys(photos), thumbs = [], full = {};
    for (const n of names) { thumbs.push(await thumbnail(photos[n])); full[n] = await readAsDataUrl(photos[n]); }
    const at = Date.now();
    const head = await this.seal({ kind, title, tone, thumbs, at }), body = await this.seal({ kind, photos: full, result, live });
    await wait(this.store("readwrite").add({ tab: this.tab, at, head, body }));
    const ids = await this.ids();
    if (ids.length > MAX) { const s = this.store("readwrite"); ids.slice(0, ids.length - MAX).forEach(id => s.delete(id)); }
  }

  ids() { return wait(this.store("readonly").index("tab").getAllKeys(this.tab)); }

  async list() {
    const all = await wait(this.store("readonly").index("tab").getAll(this.tab)), out = [];
    for (const e of all.reverse()) { try { out.push({ id: e.id, ...await this.unseal(e.head) }); } catch { /* other key: skip */ } }
    return out;
  }

  async get(id) {
    const e = await wait(this.store("readonly").get(id));
    return e && e.tab === this.tab ? this.unseal(e.body) : null;
  }

  remove(id) { return wait(this.store("readwrite").delete(id)); }
  async clear() { const ids = await this.ids(), s = this.store("readwrite"); await Promise.all(ids.map(id => wait(s.delete(id)))); }
}
