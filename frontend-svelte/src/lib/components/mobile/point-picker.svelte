<script lang="ts">
	import { onMount } from 'svelte';
	import L from 'leaflet';
	import 'leaflet/dist/leaflet.css';
	import { leafletLayer } from 'protomaps-leaflet';
	import { loadMapPackForPoint } from '$lib/mobile/map-pack';
	import { Button } from '$lib/components/ui/button';

	let {
		lat,
		lng,
		onSave,
		onClose
	}: {
		lat: number;
		lng: number;
		onSave: (lat: number, lng: number) => void;
		onClose: () => void;
	} = $props();

	let el: HTMLDivElement;
	let map: L.Map | null = null;
	let marker: L.Marker | null = null;
	let curLat = $state(lat);
	let curLng = $state(lng);

	const icon = L.divIcon({
		className: '',
		html: '<div style="width:20px;height:20px;border-radius:50%;background:#FEA201;border:3px solid #7c2d12;box-shadow:0 0 0 5px rgba(254,162,1,.25)"></div>',
		iconSize: [20, 20],
		iconAnchor: [10, 10]
	});

	onMount(() => {
		(window as any).L = L;
		let destroyed = false;
		(async () => {
			const m = L.map(el, { zoomControl: true, maxZoom: 12 }).setView([lat, lng], 12);
			map = m;
			const pm = await loadMapPackForPoint(lat, lng);
			if (destroyed) return;
			leafletLayer({ url: pm as any, flavor: 'light', lang: 'ru', maxDataZoom: 13 }).addTo(m);
			const resize = () => m.invalidateSize();
			setTimeout(resize, 0);
			setTimeout(resize, 250);
			new ResizeObserver(resize).observe(el);
			marker = L.marker([lat, lng], { draggable: true, icon }).addTo(m);
			marker.on('dragend', () => {
				const p = marker?.getLatLng();
				if (p) {
					curLat = p.lat;
					curLng = p.lng;
				}
			});
			m.on('click', (e) => {
				curLat = e.latlng.lat;
				curLng = e.latlng.lng;
				marker?.setLatLng(e.latlng);
			});
		})();

		return () => {
			destroyed = true;
			map?.remove();
			map = null;
		};
	});
</script>

<div class="fixed inset-0 z-[1000] flex flex-col bg-background">
	<div class="flex items-center justify-between border-b px-4 py-3">
		<span class="text-sm font-semibold">Место ПУ</span>
		<button class="text-sm text-muted-foreground" onclick={onClose}>Отмена</button>
	</div>

	<div bind:this={el} class="min-h-0 flex-1"></div>

	<div class="space-y-2 border-t p-4">
		<p class="text-xs text-muted-foreground">Перетащите маркер или тапните по карте</p>
		<div class="text-xs text-muted-foreground">{curLat.toFixed(6)}, {curLng.toFixed(6)}</div>
		<Button class="w-full" onclick={() => onSave(curLat, curLng)}>Сохранить точку</Button>
	</div>
</div>
