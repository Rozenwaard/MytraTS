import { FileSource, PMTiles } from 'pmtiles';
import { mobileApiUrl } from './client';

export type MapPackMeta = {
	slug: string;
	title: string;
	size: number;
	url: string;
};

const SELECTED = 'mytra.map.pack';
const IDB_NAME = 'mytra-map-packs';
const IDB_STORE = 'packs';

type StoredMapPack = {
	slug: string;
	blob: Blob;
	size: number;
	updatedAt: number;
};

function openPackDb(): Promise<IDBDatabase> {
	return new Promise((resolve, reject) => {
		const req = indexedDB.open(IDB_NAME, 1);
		req.onupgradeneeded = () => {
			const db = req.result;
			if (!db.objectStoreNames.contains(IDB_STORE)) {
				db.createObjectStore(IDB_STORE, { keyPath: 'slug' });
			}
		};
		req.onsuccess = () => resolve(req.result);
		req.onerror = () => reject(req.error);
	});
}

function idbGet(slug: string): Promise<StoredMapPack | null> {
	return openPackDb().then(
		(db) =>
			new Promise<StoredMapPack | null>((resolve, reject) => {
				const tx = db.transaction(IDB_STORE, 'readonly');
				const req = tx.objectStore(IDB_STORE).get(slug);
				req.onsuccess = () => {
					db.close();
					resolve((req.result as StoredMapPack | undefined) ?? null);
				};
				req.onerror = () => {
					db.close();
					reject(req.error);
				};
			})
	);
}

function idbPut(pack: StoredMapPack): Promise<void> {
	return openPackDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(IDB_STORE, 'readwrite');
				tx.objectStore(IDB_STORE).put(pack);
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

function idbDelete(slug: string): Promise<void> {
	return openPackDb().then(
		(db) =>
			new Promise<void>((resolve, reject) => {
				const tx = db.transaction(IDB_STORE, 'readwrite');
				tx.objectStore(IDB_STORE).delete(slug);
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

function idbKeys(): Promise<string[]> {
	return openPackDb().then(
		(db) =>
			new Promise<string[]>((resolve, reject) => {
				const tx = db.transaction(IDB_STORE, 'readonly');
				const req = tx.objectStore(IDB_STORE).getAllKeys();
				req.onsuccess = () => {
					db.close();
					resolve((req.result as string[]) ?? []);
				};
				req.onerror = () => {
					db.close();
					reject(req.error);
				};
			})
	);
}

export function selectedMapPack(): string {
	return localStorage.getItem(SELECTED) || 'vsevolozhsk';
}

export function setSelectedMapPack(slug: string) {
	localStorage.setItem(SELECTED, slug);
}

export async function fetchMapPacks(): Promise<MapPackMeta[]> {
	const res = await fetch(mobileApiUrl('/api/maps/manifest'));
	if (!res.ok) throw new Error('Не удалось получить список карт');
	const data = (await res.json()) as { packs: MapPackMeta[] };
	return data.packs ?? [];
}

export async function cachedMapPackSize(slug: string): Promise<number | null> {
	try {
		const pack = await idbGet(slug);
		return pack?.size && pack.size > 0 ? pack.size : null;
	} catch {
		return null;
	}
}

export async function installedMapPacks(): Promise<Set<string>> {
	try {
		return new Set(await idbKeys());
	} catch {
		return new Set();
	}
}

export async function downloadMapPack(pack: MapPackMeta, onProgress?: (ratio: number) => void): Promise<void> {
	const url = mobileApiUrl(pack.url);
	const res = await fetch(url);
	if (!res.ok) throw new Error(`Не удалось скачать карту ${pack.title}`);
	const total = Number(res.headers.get('content-length') || pack.size || 0);
	const reader = res.body?.getReader();
	let received = 0;
	const chunks: Uint8Array[] = [];
	if (reader) {
		for (;;) {
			const { done, value } = await reader.read();
			if (done) break;
			chunks.push(value);
			received += value.byteLength;
			if (total) onProgress?.(Math.min(1, received / total));
		}
	}
	const blob = reader
		? new Blob(chunks as BlobPart[], { type: 'application/octet-stream' })
		: await res.blob();
	await idbPut({ slug: pack.slug, blob, size: blob.size, updatedAt: Date.now() });
	instances.delete(pack.slug);
	onProgress?.(1);
}

export async function deleteMapPack(slug: string): Promise<void> {
	instances.delete(slug);
	await idbDelete(slug);
}

let manifestSizes: { at: number; sizes: Map<string, number> } | null = null;

async function expectedPackSizes(): Promise<Map<string, number>> {
	if (manifestSizes && Date.now() - manifestSizes.at < 30000) return manifestSizes.sizes;
	try {
		const packs = await fetchMapPacks();
		const sizes = new Map(packs.map((p) => [p.slug, p.size]));
		manifestSizes = { at: Date.now(), sizes };
		return sizes;
	} catch {
		return new Map();
	}
}

async function packIsStale(slug: string, expected: Map<string, number>): Promise<boolean> {
	const cached = await cachedMapPackSize(slug);
	const want = expected.get(slug);
	return cached != null && want != null && cached !== want;
}

export async function loadMapPackForPoint(lat: number, lng: number): Promise<PMTiles> {
	const selected = selectedMapPack();
	const installed = await installedMapPacks();
	const expected = await expectedPackSizes();
	const candidates = [...new Set([selected, ...installed])];
	for (const slug of candidates) {
		if (await packIsStale(slug, expected)) continue;
		try {
			const pm = await loadMapPack(slug);
			const h = await pm.getHeader();
			if (lat >= h.minLat && lat <= h.maxLat && lng >= h.minLon && lng <= h.maxLon) return pm;
		} catch {
			/* пробуем следующий пакет */
		}
	}
	if (await packIsStale(selected, expected)) {
		throw new Error('Карта устарела после обновления. Откройте «Настройки → Карты» и скачайте пакет заново.');
	}
	return loadMapPack(selected);
}

export async function loadMapPackForPoints(points: { lat: number; lng: number }[]): Promise<PMTiles> {
	const selected = selectedMapPack();
	const installed = await installedMapPacks();
	const candidates = [...new Set([selected, ...installed])];
	let best: { pm: PMTiles; score: number } | null = null;
	for (const slug of candidates) {
		try {
			const pm = await loadMapPack(slug);
			const h = await pm.getHeader();
			const score = points.filter((p) =>
				p.lat >= h.minLat && p.lat <= h.maxLat && p.lng >= h.minLon && p.lng <= h.maxLon
			).length;
			if (!best || score > best.score) best = { pm, score };
		} catch {
			/* пробуем следующий пакет */
		}
	}
	return best?.pm ?? loadMapPack(selected);
}

export async function loadMapPacksForPoints(points: { lat: number; lng: number }[]): Promise<PMTiles[]> {
	const installed = await installedMapPacks();
	const expected = await expectedPackSizes();
	const candidates = [...new Set([selectedMapPack(), ...installed])];
	const out: PMTiles[] = [];
	for (const slug of candidates) {
		if (await packIsStale(slug, expected)) continue;
		try {
			const pm = await loadMapPack(slug);
			const h = await pm.getHeader();
			if (points.some((p) => p.lat >= h.minLat && p.lat <= h.maxLat && p.lng >= h.minLon && p.lng <= h.maxLon)) {
				out.push(pm);
			}
		} catch {
			/* пакет не скачан */
		}
	}
	if (out.length === 0) {
		const selected = selectedMapPack();
		if (await packIsStale(selected, expected)) {
			throw new Error('Карта устарела после обновления. Откройте «Настройки → Карты» и скачайте пакет заново.');
		}
		out.push(await loadMapPack(selected));
	}
	return out;
}

// Один экземпляр пакета на сеанс.
const instances = new Map<string, Promise<PMTiles>>();

export function loadMapPack(slug = selectedMapPack()): Promise<PMTiles> {
	const cached = instances.get(slug);
	if (cached) return cached;
	const promise = (async () => {
		let blob: Blob | null = null;
		try {
			const stored = await idbGet(slug);
			if (stored?.blob) blob = stored.blob;
		} catch {
			blob = null;
		}
		if (!blob) throw new Error('Карта не скачана. Откройте «Настройки → Карты» и скачайте пакет.');
		return new PMTiles(new FileSource(new File([blob], `${slug}.pmtiles`)));
	})().catch((e) => {
		instances.delete(slug);
		throw e;
	});
	instances.set(slug, promise);
	return promise;
}
