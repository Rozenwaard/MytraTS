<script lang="ts">
	import { onMount } from 'svelte';
	import L from 'leaflet';
	import 'leaflet/dist/leaflet.css';
	import { leafletLayer } from 'protomaps-leaflet';
	import { loadMapPack } from '$lib/mobile/map-pack';

	let { lat, lng, color = '#22c55e' }: { lat: number; lng: number; color?: string } = $props();

	let el: HTMLDivElement;
	let map = $state.raw<L.Map | null>(null);
	let marker = $state.raw<L.CircleMarker | null>(null);

	onMount(() => {
		(window as any).L = L;
		let destroyed = false;
		(async () => {
			const m = L.map(el, {
				zoomControl: false,
				attributionControl: false,
				dragging: false,
				touchZoom: false,
				doubleClickZoom: false,
				scrollWheelZoom: false,
				boxZoom: false,
				keyboard: false
			}).setView([lat, lng], 14);
			const pm = await loadMapPack();
			if (destroyed) return;
			leafletLayer({ url: pm as any, flavor: 'light', lang: 'ru', maxDataZoom: 13 }).addTo(m);
			map = m;
			marker = L.circleMarker([lat, lng], {
				radius: 8,
				color: '#7c2d12',
				weight: 2,
				fillColor: color,
				fillOpacity: 0.95
			}).addTo(m);
		})();

		return () => {
			destroyed = true;
			map?.remove();
			map = null;
			marker = null;
		};
	});

	$effect(() => {
		const mk = marker;
		if (mk) {
			mk.setLatLng([lat, lng]);
			mk.setStyle({ fillColor: color });
			map?.panTo([lat, lng]);
		}
	});
</script>

<div bind:this={el} class="h-40 w-full rounded-md"></div>
