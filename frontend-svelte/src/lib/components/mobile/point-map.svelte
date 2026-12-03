<script lang="ts">
	import { onMount } from 'svelte';
	import L from 'leaflet';
	import 'leaflet/dist/leaflet.css';
	import { leafletLayer } from 'protomaps-leaflet';
	import { loadMapPackForPoint } from '$lib/mobile/map-pack';

	let { lat, lng, color = '#22c55e' }: { lat: number; lng: number; color?: string } = $props();

	let el: HTMLDivElement;
	let map = $state.raw<L.Map | null>(null);
	let marker = $state.raw<L.CircleMarker | null>(null);
	let mapError = $state('');
	let cleanupResize: (() => void) | null = null;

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
				keyboard: false,
				maxZoom: 13,
				minZoom: 0
			}).setView([lat, lng], 13);
			const pm = await loadMapPackForPoint(lat, lng);
			if (destroyed) return;
			leafletLayer({ url: pm as any, flavor: 'light', lang: 'ru', maxDataZoom: 13 }).addTo(m);
			const resize = () => m.invalidateSize();
			setTimeout(resize, 0);
			setTimeout(resize, 250);
			const ro = new ResizeObserver(resize);
			ro.observe(el);
			cleanupResize = () => ro.disconnect();
			map = m;
			marker = L.circleMarker([lat, lng], {
				radius: 8,
				color: '#7c2d12',
				weight: 2,
				fillColor: color,
				fillOpacity: 0.95
			}).addTo(m);
		})().catch((e) => {
			if (!destroyed) mapError = e instanceof Error ? e.message : 'Ошибка карты';
		});

		return () => {
			destroyed = true;
			cleanupResize?.();
			cleanupResize = null;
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

<div class="relative h-40 w-full rounded-md">
	<div bind:this={el} class="h-full w-full rounded-md"></div>
	{#if mapError}
		<div class="absolute inset-0 flex items-center justify-center rounded-md bg-background/90 p-3 text-center text-xs text-destructive">
			{mapError}
		</div>
	{/if}
</div>
