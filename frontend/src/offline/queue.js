const DB_NAME = "emaram_offline_v1";
const STORE_NAME = "pending_uploads";

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function getCookie(name) {
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[2]) : "";
}

async function ensureCsrf() {
  if (!getCookie("csrftoken")) {
    await fetch("/api/auth/csrf/", { credentials: "include" });
  }
}

export function generateIdempotencyId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `offline-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export async function enqueueUpload({ url, label, fields = {}, files = [] }) {
  const db = await openDb();
  const id = generateIdempotencyId();
  const record = {
    id,
    url,
    label: label || url,
    fields,
    files: files.map((f) => ({
      fieldName: f.fieldName,
      name: f.file.name || "photo.jpg",
      type: f.file.type || "image/jpeg",
      blob: f.file
    })),
    createdAt: new Date().toISOString(),
    lastError: ""
  };

  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put(record);
    tx.oncomplete = () => resolve(record);
    tx.onerror = () => reject(tx.error);
  });
}

export async function listPendingUploads() {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => {
      const items = (req.result || []).sort((a, b) =>
        (a.createdAt || "").localeCompare(b.createdAt || "")
      );
      resolve(items);
    };
    req.onerror = () => reject(req.error);
  });
}

export async function countPendingUploads() {
  const items = await listPendingUploads();
  return items.length;
}

export async function markUploaded(id) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(id);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function updateItemError(item, message) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put({ ...item, lastError: message });
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function syncPendingUploads() {
  const items = await listPendingUploads();
  let uploadedCount = 0;

  for (const item of items) {
    const form = new FormData();
    for (const [k, v] of Object.entries(item.fields || {})) {
      form.append(k, String(v));
    }
    for (const f of item.files || []) {
      form.append(f.fieldName, f.blob, f.name);
    }

    try {
      await ensureCsrf();
      const res = await fetch(item.url, {
        method: "POST",
        headers: {
          "Idempotency-Key": item.id,
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: form,
        credentials: "include"
      });
      if (res.ok) {
        await markUploaded(item.id);
        uploadedCount += 1;
      } else {
        const data = await res.json().catch(() => ({}));
        await updateItemError(item, data.detail || `HTTP ${res.status}`);
        break;
      }
    } catch (err) {
      await updateItemError(item, err?.message || "Network unavailable");
      break;
    }
  }

  const remaining = await countPendingUploads();
  return { uploadedCount, remaining };
}
