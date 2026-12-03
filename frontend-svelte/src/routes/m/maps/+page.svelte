<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { getToken } from '$lib/mobile/auth.svelte';
	import {
		fetchMapPacks,
		installedMapPacks,
		cachedMapPackSize,
		downloadMapPack,
		deleteMapPack,
		selectedMapPack,
		setSelectedMapPack,
		type MapPackMeta
	} from '$lib/mobile/map-pack';
	import { toast } from '$lib/store/toast.svelte';

	let packs = $state<MapPackMeta[]>([]);
	let installed = $state<Set<string>>(new Set());
	let activeSlug = $state(selectedMapPack());
	let busy = $state<string | null>(null);
	let progress = $state(0);
	let error = $state('');

	async function refresh() {
		const next = await installedMapPacks();
		for (const pack of packs) {
			if (!next.has(pack.slug)) continue;
			const cachedSize = await cachedMapPackSize(pack.slug);
			if (cachedSize && cachedSize !== pack.size) next.delete(pack.slug);
		}
		installed = next;
	}

	onMount(() => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		(async () => {
			try {
				packs = await fetchMapPacks();
				await refresh();
			} catch (e) {
				error = e instanceof Error ? e.message : 'Ошибка карт';
			}
		})();
	});

	async function download(pack: MapPackMeta) {
		if (busy) return;
		busy = pack.slug;
		progress = 0;
		try {
			await downloadMapPack(pack, (r) => (progress = r));
			await refresh();
			setSelectedMapPack(pack.slug);
			activeSlug = pack.slug;
			toast(`Карта «${pack.title}» скачана и выбрана`);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка скачивания');
		} finally {
			busy = null;
		}
	}

	async function remove(pack: MapPackMeta) {
		if (!confirm(`Удалить карту «${pack.title}»?`)) return;
		await deleteMapPack(pack.slug);
		await refresh();
		if (selectedMapPack() === pack.slug) {
			setSelectedMapPack('vsevolozhsky');
			activeSlug = 'vsevolozhsky';
		}
	}

	function select(pack: MapPackMeta) {
		setSelectedMapPack(pack.slug);
		activeSlug = pack.slug;
		toast(`Активная карта: ${pack.title}`);
	}

	function mb(n: number) {
		return `${(n / 1024 / 1024).toFixed(1)} МБ`;
	}
</script>

<div class="p-4 pb-24">
	<div class="mb-4 flex items-center justify-between">
		<div>
			<div class="text-lg font-semibold">Карты</div>
			<div class="text-xs text-muted-foreground">Скачайте карту своего отделения</div>
		</div>
		<button class="text-sm text-primary" onclick={() => goto('/m/tasks')}>Закрыть</button>
	</div>

	{#if error}
		<p class="mb-3 text-sm text-destructive">{error}</p>
	{/if}

	<div class="space-y-2">
		{#each packs as pack (pack.slug)}
			<div class="rounded-xl border bg-card p-3">
				<div class="flex items-center gap-2">
					<div class="min-w-0 flex-1">
						<div class="font-semibold">{pack.title}</div>
						<div class="text-xs text-muted-foreground">{mb(pack.size)}</div>
					</div>
					{#if installed.has(pack.slug)}
						{#if activeSlug === pack.slug}
							<span class="rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700">Активна</span>
						{:else}
							<button class="rounded-md border px-3 py-1.5 text-sm" onclick={() => select(pack)}>Выбрать</button>
						{/if}
						<button class="rounded-md border px-2 py-1.5 text-xs" onclick={() => goto(`/m/map?pack=${encodeURIComponent(pack.slug)}`)}>Показать</button>
						<button class="rounded-md border px-2 py-1.5 text-xs text-destructive" onclick={() => remove(pack)}>Удалить</button>
					{:else}
						<button
							class="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground disabled:opacity-50"
							disabled={busy !== null}
							onclick={() => download(pack)}
						>
							{busy === pack.slug ? `${Math.round(progress * 100)}%` : 'Скачать'}
						</button>
					{/if}
				</div>
				{#if busy === pack.slug}
					<div class="mt-2 h-1.5 overflow-hidden rounded bg-muted">
						<div class="h-full bg-primary transition-all" style={`width:${Math.round(progress * 100)}%`}></div>
					</div>
				{/if}
			</div>
		{/each}
	</div>

	{#if !packs.length && !error}
		<p class="text-sm text-muted-foreground">Загрузка списка…</p>
	{/if}
</div>
