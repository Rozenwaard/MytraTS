import { FileSource, PMTiles } from 'pmtiles';
import { mobileApiUrl } from './client';

export type MapPackMeta = {
	slug: string;
	title: string;
	size: number;
	url: string;
};

const CACHE = 'mytra-map-packs';
const SELECTED = 'mytra.map.pack';

export function selectedMapPack(): string {
	return localStorage.getItem(SELECTED) || 'vsevolozhsky';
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
	if (typeof caches === 'undefined') return null;
	const cache = await caches.open(CACHE);
	const resp = await cache.match(mobileApiUrl(`/api/maps/${slug}.pmtiles`));
	if (!resp) return null;
	const n = Number(resp.headers.get('content-length') || 0);
	return Number.isFinite(n) && n > 0 ? n : null;
}

export async function installedMapPacks(): Promise<Set<string>> {
	if (typeof caches === 'undefined') return new Set();
	const cache = await caches.open(CACHE);
	const keys = await cache.keys();
	const out = new Set<string>();
	for (const key of keys) {
		const m = /\/api\/maps\/([^/]+)\.pmtiles$/.exec(key.url);
		if (m) out.add(m[1]);
	}
	return out;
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
	const cache = await caches.open(CACHE);
	await cache.put(url, new Response(blob, {
		headers: { 'Content-Type': 'application/octet-stream', 'Content-Length': String(blob.size) }
	}));
	onProgress?.(1);
}

export async function deleteMapPack(slug: string): Promise<void> {
	const cache = await caches.open(CACHE);
	await cache.delete(mobileApiUrl(`/api/maps/${slug}.pmtiles`));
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
			if (typeof caches !== 'undefined') {
				const resp = await caches.match(mobileApiUrl(`/api/maps/${slug}.pmtiles`));
				if (resp) blob = await resp.blob();
			}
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
