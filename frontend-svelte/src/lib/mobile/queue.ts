import { mobileApi, MobileApiError } from './client';
import { uploadPhotoBlob } from './photo-upload';

// Офлайн-очередь (IndexedDB): неотправленные отчёты и фото, повтор при reconnect.

const DB_NAME = 'rks-offline';
const DB_VERSION = 2;

function openDb(): Promise<IDBDatabase> {
	return new Promise((resolve, reject) => {
		const req = indexedDB.open(DB_NAME, DB_VERSION);
		req.onupgradeneeded = () => {
			const db = req.result;
			if (!db.objectStoreNames.contains('reports')) db.createObjectStore('reports', { keyPath: 'id', autoIncrement: true });
			if (!db.objectStoreNames.contains('photos')) db.createObjectStore('photos', { keyPath: 'id', autoIncrement: true });
			if (!db.objectStoreNames.contains('localPhotos')) db.createObjectStore('localPhotos', { keyPath: 'key' });
		};
		req.onsuccess = () => resolve(req.result);
		req.onerror = () => reject(req.error);
	});
}

function txPut(store: string, value: Record<string, unknown>): Promise<void> {
	return openDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(store, 'readwrite');
				tx.objectStore(store).add(value);
				tx.oncomplete = () => {
					db.close();
					resolve();
				};
				tx.onerror = () => {
					db.close();
					reject(tx.error);
				};
			})
	);
}

function txPutValue(store: string, value: Record<string, unknown>): Promise<void> {
	return openDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(store, 'readwrite');
				tx.objectStore(store).put(value);
				tx.oncomplete = () => {
					db.close();
					resolve();
				};
				tx.onerror = () => {
					db.close();
					reject(tx.error);
				};
			})
	);
}

function txAll<T>(store: string): Promise<T[]> {
	return openDb().then(
		(db) =>
			new Promise<T[]>((resolve, reject) => {
				const tx = db.transaction(store, 'readonly');
				const req = tx.objectStore(store).getAll();
				req.onsuccess = () => {
					db.close();
					resolve((req.result ?? []) as T[]);
				};
				req.onerror = () => {
					db.close();
					reject(req.error);
				};
			})
	);
}

function txDelete(store: string, id: number): Promise<void> {
	return openDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(store, 'readwrite');
				tx.objectStore(store).delete(id);
				tx.oncomplete = () => {
					db.close();
					resolve();
				};
				tx.onerror = () => {
					db.close();
					reject(tx.error);
				};
			})
	);
}

function txDeleteKey(store: string, key: string): Promise<void> {
	return openDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(store, 'readwrite');
				tx.objectStore(store).delete(key);
				tx.oncomplete = () => {
					db.close();
					resolve();
				};
				tx.onerror = () => {
					db.close();
					reject(tx.error);
				};
			})
	);
}

interface QueuedReport {
	id?: number;
	payload: Record<string, unknown>;
	queuedAt: string;
}
interface QueuedPhoto {
	id?: number;
	client_op_id: string;
	task_number: string;
	photo_type?: string;
	caption?: string;
	blob: Blob;
	queuedAt: string;
}
interface LocalPhoto {
	key: string;
	task_number: string;
	caption: string;
	blob: Blob;
	updatedAt: string;
}

export async function enqueueReport(payload: Record<string, unknown>): Promise<void> {
	await txPut('reports', { payload, queuedAt: new Date().toISOString() });
}

export async function enqueuePhoto(op: {
	client_op_id: string;
	task_number: string;
	blob: Blob;
	photo_type?: string;
	caption?: string;
}): Promise<void> {
	await txPut('photos', { ...op, queuedAt: new Date().toISOString() });
}

// Локальный кэш превью: не даёт галерее опустеть после перезапуска, даже если
// фото уже ушло на сервер и было удалено из очереди отправки.
export async function cacheLocalPhoto(taskNumber: string, caption: string, blob: Blob): Promise<void> {
	const tag = caption.trim();
	if (!tag) return;
	await txPutValue('localPhotos', {
		key: `${taskNumber}::${tag}`,
		task_number: taskNumber,
		caption: tag,
		blob,
		updatedAt: new Date().toISOString()
	});
}

export async function localPhotosForTask(
	taskNumber: string
): Promise<{ caption: string; blob: Blob; capturedAt?: number }[]> {
	const rows = await txAll<LocalPhoto>('localPhotos');
	return rows
		.filter((r) => r.task_number === taskNumber)
		.map((r) => {
			const capturedAt = Date.parse(r.updatedAt);
			return {
				caption: r.caption,
				blob: r.blob,
				capturedAt: Number.isFinite(capturedAt) ? capturedAt : undefined
			};
		});
}

export async function deleteLocalPhoto(taskNumber: string, caption: string): Promise<void> {
	await txDeleteKey('localPhotos', `${taskNumber}::${caption.trim()}`);
}

export async function clearLocalPhotosForTask(taskNumber: string): Promise<void> {
	const rows = await txAll<LocalPhoto>('localPhotos');
	for (const row of rows) {
		if (row.task_number === taskNumber) await txDeleteKey('localPhotos', row.key);
	}
}

// Фото, которые ещё лежат в очереди отправки (для превью, созданных до появления кэша).
export async function queuedPhotosForTask(
	taskNumber: string
): Promise<{ caption?: string; blob: Blob; capturedAt?: number }[]> {
	const rows = await txAll<QueuedPhoto>('photos');
	return rows
		.filter((r) => r.task_number === taskNumber)
		.map((r) => {
			const capturedAt = Date.parse(r.queuedAt);
			return {
				caption: r.caption,
				blob: r.blob,
				capturedAt: Number.isFinite(capturedAt) ? capturedAt : undefined
			};
		});
}

export async function queueCount(): Promise<{ reports: number; photos: number }> {
	const [r, p] = await Promise.all([txAll<QueuedReport>('reports'), txAll<QueuedPhoto>('photos')]);
	return { reports: r.length, photos: p.length };
}

// Пытается отправить всё накопленное. Возвращает число успешно отправленных.
let flushing = false;

export async function flushQueue(): Promise<{ reports: number; photos: number }> {
	if (typeof navigator !== 'undefined' && navigator.onLine === false) return { reports: 0, photos: 0 };
	if (flushing) return { reports: 0, photos: 0 };
	flushing = true;
	try {
		return await flushQueueInner();
	} finally {
		flushing = false;
	}
}

async function flushQueueInner(): Promise<{ reports: number; photos: number }> {
	// Сначала фото: отчёт нельзя отправлять, пока его фото ещё лежат в очереди.
	const photos = await txAll<QueuedPhoto>('photos');
	let ps = 0;
	for (const p of photos) {
		if (p.id == null) continue;
		try {
			await uploadPhotoBlob(p.client_op_id, p.task_number, p.blob, p.photo_type ?? 'general', p.caption ?? '');
			await txDelete('photos', p.id);
			ps++;
		} catch {
			/* офлайн — оставляем */
		}
	}

	const pendingPhotoClients = new Set(
		(await txAll<QueuedPhoto>('photos')).map((p) => p.client_op_id)
	);
	const reports = await txAll<QueuedReport>('reports');
	let rs = 0;
	for (const r of reports) {
		if (r.id == null) continue;
		const clientOpId = String(r.payload.client_op_id ?? '');
		if (clientOpId && pendingPhotoClients.has(clientOpId)) continue;
		try {
			await mobileApi('/api/m/1/reports', { method: 'POST', body: JSON.stringify(r.payload) });
			await txDelete('reports', r.id);
			rs++;
		} catch (e) {
			// Закрытое/переданное задание — дропаем; сетевая ошибка — оставляем на повтор.
			if (e instanceof MobileApiError && e.closed) {
				await txDelete('reports', r.id);
			}
		}
	}

	return { reports: rs, photos: ps };
}

// Автоповтор при появлении сети.
export function setupAutoFlush(): void {
	if (typeof window === 'undefined') return;
	window.addEventListener('online', () => {
		void flushQueue();
	});
	document.addEventListener('visibilitychange', () => {
		if (!document.hidden) void flushQueue();
	});
}
