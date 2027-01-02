/* SiteAudit Local · 手机端 IndexedDB 封装（无构建依赖）
 *
 * 数据库：siteaudit_mobile (v1)
 * 对象仓库：
 *   tasks  keyPath=record_id  -> {record_id, meta, prev_unclosed_ncs, cached_at, updated_at, dirty, synced_at, source_origin}
 *   items  keyPath=id         -> id = "<record_id>::<item_no>"，按 record_id 索引
 *   ncs    keyPath=id         -> id = "<record_id>::<nc_id>"，按 record_id 索引
 *   photos keyPath=id         -> id = "<record_id>::<nc_id>::<kind>::<photo_id>"，value 含 Blob
 *          kind: before | after | prev
 * 说明：签名按签字人记录存入 task.meta.signers[role]（[{id, name, image}]），并保留 meta.signature_manifest 供回传按 id 合并；
 *      照片元数据由 photos 仓库重建为 nc.photos_before / rectification.photos_after / prev.onsite_review.photos。
 */
(function () {
  const DB_NAME = 'siteaudit_mobile';
  const DB_VERSION = 1;
  const STORES = ['tasks', 'items', 'ncs', 'photos'];
  let dbPromise = null;

  function openDB() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      if (!('indexedDB' in window)) {
        reject(new Error('当前浏览器不支持 IndexedDB，无法离线保存。'));
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains('tasks')) {
          db.createObjectStore('tasks', { keyPath: 'record_id' });
        }
        ['items', 'ncs', 'photos'].forEach((name) => {
          if (!db.objectStoreNames.contains(name)) {
            const store = db.createObjectStore(name, { keyPath: 'id' });
            store.createIndex('record_id', 'record_id', { unique: false });
          }
        });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error('打开 IndexedDB 失败'));
      req.onblocked = () => reject(new Error('IndexedDB 被其他页面占用，请关闭重复的标签页后重试'));
    });
    return dbPromise;
  }

  function txDone(tx) {
    return new Promise((resolve, reject) => {
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error('IndexedDB 事务失败'));
      tx.onabort = () => reject(tx.error || new Error('IndexedDB 事务被中止'));
    });
  }

  function reqResult(req) {
    return new Promise((resolve, reject) => {
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }

  function keyRange(recordId) {
    return IDBKeyRange.bound(recordId + '::', recordId + '::￿');
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function photoMeta(row) {
    return {
      id: row.photo_id,
      filename: row.filename,
      mime: row.mime || 'image/jpeg',
      path: 'images/' + row.filename,
      caption: row.caption || '',
    };
  }

  const DB = {
    openDB,

    async getTaskRow(recordId) {
      const db = await openDB();
      const tx = db.transaction(['tasks'], 'readonly');
      return reqResult(tx.objectStore('tasks').get(recordId));
    },

    /**
     * 保存整条记录的元数据/检查项/NC（不触碰 photos 仓库）。
     * flags: {dirty, synced_at, source_origin} 可选；未提供时沿用已有值。
     */
    async saveRecord(record, flags) {
      const db = await openDB();
      const recordId = record.meta.record_id;
      const existing = await DB.getTaskRow(recordId);
      const now = new Date().toISOString();
      const prev = clone(record.prev_unclosed_ncs || []);
      prev.forEach((p) => {
        if (p.onsite_review) p.onsite_review.photos = [];
      });
      const taskRow = {
        record_id: recordId,
        meta: clone(record.meta),
        prev_unclosed_ncs: prev,
        cached_at: (existing && existing.cached_at) || now,
        updated_at: now,
        dirty: flags && flags.dirty !== undefined ? flags.dirty : (existing ? existing.dirty : true),
        synced_at: flags && flags.synced_at !== undefined ? flags.synced_at : ((existing && existing.synced_at) || ''),
        source_origin: flags && flags.source_origin !== undefined ? flags.source_origin : ((existing && existing.source_origin) || ''),
      };
      const tx = db.transaction(['tasks', 'items', 'ncs'], 'readwrite');
      const tasks = tx.objectStore('tasks');
      const items = tx.objectStore('items');
      const ncs = tx.objectStore('ncs');
      tasks.put(taskRow);
      items.delete(keyRange(recordId));
      ncs.delete(keyRange(recordId));
      (record.checklist_items || []).forEach((item, idx) => {
        items.put(Object.assign({}, clone(item), {
          id: recordId + '::' + String(item.item_no).padStart(5, '0'),
          record_id: recordId,
          order: idx,
        }));
      });
      (record.nc_records || []).forEach((nc, idx) => {
        const clean = clone(nc);
        clean.photos_before = [];
        clean.photos_after = [];
        if (clean.rectification) clean.rectification.photos_after = [];
        ncs.put(Object.assign(clean, {
          id: recordId + '::' + nc.nc_id,
          record_id: recordId,
          order: idx,
        }));
      });
      await txDone(tx);
      return taskRow;
    },

    async loadRecord(recordId) {
      const db = await openDB();
      const tx = db.transaction(['tasks', 'items', 'ncs', 'photos'], 'readonly');
      const tasks = tx.objectStore('tasks');
      const itemsStore = tx.objectStore('items');
      const ncsStore = tx.objectStore('ncs');
      const photosStore = tx.objectStore('photos');
      const [task, items, ncs, photoRows] = await Promise.all([
        reqResult(tasks.get(recordId)),
        reqResult(itemsStore.index('record_id').getAll(recordId)),
        reqResult(ncsStore.index('record_id').getAll(recordId)),
        reqResult(photosStore.index('record_id').getAll(recordId)),
      ]);
      if (!task) return null;
      items.sort((a, b) => (a.order || 0) - (b.order || 0));
      ncs.sort((a, b) => (a.order || 0) - (b.order || 0));
      const cleanItems = items.map((it) => {
        const copy = Object.assign({}, it);
        delete copy.id;
        delete copy.record_id;
        delete copy.order;
        return copy;
      });
      const photosByNc = {};
      photoRows.forEach((row) => {
        const key = row.nc_id + '::' + row.kind;
        (photosByNc[key] = photosByNc[key] || []).push(row);
      });
      const cleanNcs = ncs.map((row) => {
        const copy = Object.assign({}, row);
        delete copy.id;
        delete copy.record_id;
        delete copy.order;
        const before = (photosByNc[row.nc_id + '::before'] || []).map(photoMeta);
        const after = (photosByNc[row.nc_id + '::after'] || []).map(photoMeta);
        copy.photos_before = before;
        if (!copy.rectification) copy.rectification = { measures: '', finish_date: '', photos_after: [], resp_sign: '' };
        copy.rectification.photos_after = after;
        return copy;
      });
      const prev = (task.prev_unclosed_ncs || []).map((p) => {
        const copy = clone(p);
        if (!copy.onsite_review) copy.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
        copy.onsite_review.photos = (photosByNc[copy.nc_id + '::prev'] || []).map(photoMeta);
        return copy;
      });
      const record = {
        schema_version: task.meta.schema_version || '1.0',
        meta: task.meta,
        checklist_items: cleanItems,
        nc_records: cleanNcs,
        prev_unclosed_ncs: prev,
      };
      if (!record.meta.schema_version) record.meta.schema_version = '1.0';
      return {
        record,
        task: {
          record_id: task.record_id,
          dirty: !!task.dirty,
          cached_at: task.cached_at,
          updated_at: task.updated_at,
          synced_at: task.synced_at || '',
          source_origin: task.source_origin || '',
        },
      };
    },

    async listTasks() {
      const db = await openDB();
      const tx = db.transaction(['tasks'], 'readonly');
      const rows = await reqResult(tx.objectStore('tasks').getAll());
      rows.sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
      return rows;
    },

    async deleteTask(recordId) {
      const db = await openDB();
      const tx = db.transaction(STORES, 'readwrite');
      tx.objectStore('tasks').delete(recordId);
      ['items', 'ncs', 'photos'].forEach((name) => {
        tx.objectStore(name).delete(keyRange(recordId));
      });
      await txDone(tx);
    },

    async putPhoto(recordId, ncId, kind, photo, blob) {
      const db = await openDB();
      const tx = db.transaction(['photos'], 'readwrite');
      tx.objectStore('photos').put({
        id: recordId + '::' + ncId + '::' + kind + '::' + photo.id,
        record_id: recordId,
        nc_id: ncId,
        kind,
        photo_id: photo.id,
        filename: photo.filename,
        mime: photo.mime || 'image/jpeg',
        caption: photo.caption || '',
        blob,
        created_at: new Date().toISOString(),
      });
      await txDone(tx);
    },

    async deletePhoto(recordId, ncId, kind, photoId) {
      const db = await openDB();
      const tx = db.transaction(['photos'], 'readwrite');
      tx.objectStore('photos').delete(recordId + '::' + ncId + '::' + kind + '::' + photoId);
      await txDone(tx);
    },

    async deletePhotosForNc(recordId, ncId) {
      const db = await openDB();
      const tx = db.transaction(['photos'], 'readwrite');
      const store = tx.objectStore('photos');
      const rows = await reqResult(store.index('record_id').getAll(recordId));
      rows.filter((r) => r.nc_id === ncId).forEach((r) => store.delete(r.id));
      await txDone(tx);
    },

    async getPhotoRows(recordId) {
      const db = await openDB();
      const tx = db.transaction(['photos'], 'readonly');
      return reqResult(tx.objectStore('photos').index('record_id').getAll(recordId));
    },
  };

  window.SiteAuditDB = DB;
})();
