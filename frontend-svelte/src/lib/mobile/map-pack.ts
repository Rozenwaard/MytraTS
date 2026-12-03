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

// Один экземпляр пакета на сеанс. Сначала ищем скачанный кэш, потом встроенный район.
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
		if (!blob) {
			const resp = await fetch('/maps/vsevolozhsky.pmtiles');
			if (!resp.ok) throw new Error('Не удалось загрузить карту района');
			blob = await resp.blob();
		}
		return new PMTiles(new FileSource(new File([blob], `${slug}.pmtiles`)));
	})().catch((e) => {
		instances.delete(slug);
		throw e;
	});
	instances.set(slug, promise);
	return promise;
}
