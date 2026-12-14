<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getToken } from '$lib/mobile/auth.svelte';
	import { mobileApi } from '$lib/mobile/client';
	import type { MobileTask, SyncResponse } from '$lib/mobile/types';
	import L from 'leaflet';
	import 'leaflet/dist/leaflet.css';
	import { leafletLayer } from 'protomaps-leaflet';
	import { loadMapPack, loadMapPacksForPoints } from '$lib/mobile/map-pack';

	// protomaps-leaflet использует глобальный L
	if (typeof window !== 'undefined') (window as any).L = L;

	let mapEl: HTMLDivElement;
	let loading = $state(true);
	let error = $state('');
	let shown = $state(0);
	let total = $state(0);
	let zoom = $state(0);
	let map: L.Map | null = null;
	const newTaskCard = import.meta.env.VITE_NEW_TASK_CARD === '1';

	const esc = (value: string | null | undefined) =>
		String(value ?? '').replace(/[&<>"']/g, (c) =>
			({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c
		);

	async function loadTasks(): Promise<MobileTask[]> {
		try {
			const data = await mobileApi<SyncResponse>('/api/m/1/sync');
			localStorage.setItem('rks.cache.sync', JSON.stringify(data));
			return data.tasks;
		} catch (e) {
			const cached = localStorage.getItem('rks.cache.sync');
			if (cached) return (JSON.parse(cached) as SyncResponse).tasks;
			throw e;
		}
	}

	onMount(() => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}

		let destroyed = false;

		(async () => {
			try {
				const tasks = await loadTasks();
				total = tasks.length;
				const points = tasks.filter((t) => t.lat != null && t.lng != null);
				shown = points.length;

				const m = L.map(mapEl, { zoomControl: false, attributionControl: true, maxZoom: 18 });
				zoom = m.getZoom();
				m.on('zoomend', () => (zoom = m.getZoom()));
				map = m;
				L.control.zoom({ position: 'bottomright' }).addTo(m);

				const requestedPack = page.url.searchParams.get('pack');
				const pms = requestedPack
					? [await loadMapPack(requestedPack)]
					: await loadMapPacksForPoints(points.map((p) => ({ lat: p.lat as number, lng: p.lng as number })));
				for (const pm of pms) leafletLayer({ url: pm as any, flavor: 'light', lang: 'ru', maxDataZoom: 15 }).addTo(m);
				if (requestedPack) {
					const h = await pms[0].getHeader();
					m.setView([h.centerLat, h.centerLon], 15);
				}

				const group = L.featureGroup().addTo(m);
				for (const t of points) {
					const corrected = t.coord_source === 'report';
					const marker = L.circleMarker([t.lat as number, t.lng as number], {
						radius: 7,
						color: corrected ? '#7c2d12' : '#14532d',
						weight: 2,
						fillColor: corrected ? '#FEA201' : '#22c55e',
						fillOpacity: 0.95
					});
					marker.bindPopup(
						`<div style="min-width:190px">
							<div style="font-weight:600;font-size:13px">${esc(t.task_number)}</div>
							<div style="font-size:12px;color:#444">${esc(t.work_type)}</div>
							<div style="font-size:12px;margin-top:2px">${esc(t.address)}</div>
							<button data-task="${esc(t.task_number)}" style="margin-top:8px;padding:4px 10px;border:0;border-radius:6px;background:#166534;color:#fff;font-size:12px">Открыть задание</button>
						</div>`
					);
					marker.on('popupopen', (e: any) => {
						const el = e.popup.getElement() as HTMLElement | null;
						el?.querySelector('button[data-task]')?.addEventListener('click', () => {
							const tn = el?.querySelector('button[data-task]')?.getAttribute('data-task') ?? '';
							if (tn) goto(`${newTaskCard ? '/m/task-new' : '/m/task'}/${encodeURIComponent(tn)}`);
						});
					});
					marker.addTo(group);
				}

				if (!requestedPack && points.length) {
					m.fitBounds(group.getBounds().pad(0.15), { maxZoom: 13 });
				} else if (!requestedPack) {
					m.setView([60.35, 30.6], 10);
				}
				if (!destroyed) loading = false;
			} catch (e) {
				if (!destroyed) {
					error = e instanceof Error ? e.message : 'Ошибка карты';
					loading = false;
				}
			}
		})();

		return () => {
			destroyed = true;
			map?.remove();
			map = null;
		};
	});
</script>

<div class="relative h-[calc(100vh-3.5rem)] w-full">
	<div bind:this={mapEl} class="h-full w-full"></div>

	<div class="absolute left-3 top-3 z-[500] flex gap-2">
		<button
			onclick={() => goto('/m/tasks')}
			class="rounded-md bg-white/95 px-3 py-2 text-sm font-medium shadow"
		>
			← Задания
		</button>
		{#if !loading && !error}
			<span class="rounded-md bg-white/95 px-3 py-2 text-xs shadow">{shown} из {total} на карте · z{zoom}</span>
		{/if}
	</div>

	{#if loading}
		<div class="absolute inset-0 z-[400] flex items-center justify-center bg-background/70">
			<div class="text-sm text-muted-foreground">Загрузка карты…</div>
		</div>
	{/if}
	{#if error}
		<div class="absolute inset-0 z-[400] flex items-center justify-center bg-background/90 p-6">
			<div class="text-center text-sm text-destructive">{error}</div>
		</div>
	{/if}
</div>
