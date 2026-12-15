// SPDX-License-Identifier: AGPL-3.0-only
// Lessons live in this browser (IndexedDB): nothing is uploaded. Export and import as a
// file to move them between computers.
import type { Lesson } from "./model";

const DB = "living-physics";
const STORE = "lessons";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE))
        request.result.createObjectStore(STORE, { keyPath: "id" });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const request = work(db.transaction(STORE, mode).objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } finally {
    db.close();
  }
}

export const lessonStore = {
  async list(): Promise<Lesson[]> {
    const all = await run<Lesson[]>("readonly", (s) => s.getAll() as IDBRequest<Lesson[]>);
    return all.sort((a, b) => b.updated.localeCompare(a.updated));
  },
  get: (id: string) => run<Lesson | undefined>("readonly", (s) => s.get(id) as IDBRequest<Lesson | undefined>),
  async put(lesson: Lesson) {
    lesson.updated = new Date().toISOString();
    await run("readwrite", (s) => s.put(lesson));
  },
  remove: (id: string) => run("readwrite", (s) => s.delete(id)),
};
