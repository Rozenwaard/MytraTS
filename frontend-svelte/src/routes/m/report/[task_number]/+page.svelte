<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { getToken } from '$lib/mobile/auth.svelte';
	import { mobileApi, mobileApiUrl, MobileApiError } from '$lib/mobile/client';
	import { getDoneTasks, markActPhotoUploaded } from '$lib/mobile/doneCache';
	import { takePhoto } from '$lib/mobile/photo';
	import { getPosition } from '$lib/mobile/geo';
	import { Button } from '$lib/components/ui/button';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import X from '@lucide/svelte/icons/x';

	const taskNumber = $derived(page.params.task_number ?? '');

	type Report = Record<string, unknown>;
	type Photo = { id: number; photo_type: string; width?: number; height?: number; url: string };

	let report = $state<Report | null>(null);
	let photos = $state<Photo[]>([]);
	let loading = $state(true);
	let error = $state('');
	let photoIndex = $state<number | null>(null);
	let photoZoom = $state(1);
	let photoOffsetY = $state(0);
	let actPrompt = $state(false);
	let actUploading = $state(false);
	let photoSrc = $state<Record<number, string>>({});

	const doneEntry = $derived(getDoneTasks().find((d) => d.task_number === taskNumber));

	const BARS: [string, string][] = [
		['done_day', 'Дата работ'],
		['object_detected', 'Объект найден'],
		['object_present', 'Объект в наличии'],
		['object_in_operation', 'Объект эксплуатируется'],
		['object_purpose', 'Назначение использования'],
		['is_connected', 'Подключение'],
		['meter_installation_zone', 'Место установки ПУ'],
		['meter_high', 'ПУ установлен на высоте'],
		['instrumental_conclusion', 'Результат ИП'],
		['meter_branch', 'Соответствие ПУ'],
		['final_meter_status', 'Наличие приборного учёта'],
		['meter_serial_number', 'Номер ПУ'],
		['tariff_count', 'Число тарифов'],
		['t1', 'T1'],
		['t2', 'T2'],
		['t3', 'T3'],
		['seal_place', 'Место пломбы'],
		['seal_type', 'Тип пломбы'],
		['seal_number', 'Номер пломбы'],
		['acts', 'Акты'],
		['additional_works', 'Доп. работы'],
		['comment', 'Комментарий']
	];

	const PHOTO_LABELS: Record<string, string> = {
		general: 'Фото', object: 'Объект', meter: 'Прибор учёта', readings: 'Показания',
		act: 'Акт', nedopusk: 'Недопуск', connection: 'Подключение', seal: 'Пломба'
	};

	function reportText(v: unknown): string {
		if (v === null || v === undefined || v === '') return '';
		if (typeof v === 'object') {
			try { return JSON.stringify(v); } catch { return String(v); }
		}
		return String(v);
	}

	function display(key: string, value: unknown): string {
		const raw = reportText(value);
		if (!raw) return '';
		const low = raw.toLowerCase();
		const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
		if (key === 'object_detected') return low === 'да' ? 'Найден' : low === 'нет' ? 'Не найден' : cap(raw);
		if (key === 'object_present') return low === 'да' ? 'В наличии' : low === 'нет' ? 'Отсутствует' : cap(raw);
		if (key === 'object_in_operation') return low === 'да' ? 'Эксплуатируется' : low === 'нет' ? 'Не эксплуатируется' : cap(raw);
		if (key === 'is_connected') return low === 'да' ? 'Подключён' : low === 'нет' ? 'Не подключён' : cap(raw);
		if (key === 'meter_installation_zone') {
			if (low === 'perimeter') return 'В периметре потребителя';
			if (low === 'free_access') return 'В свободном доступе';
		}
		if (key === 'meter_branch') {
			if (low === 'absent') return 'ПУ отсутствует';
			if (low === 'replacement') return 'Самовольная замена';
			if (low === 'new_vpu') return 'Установлен новый ВПУ';
			return 'Соответствует ранее допущенному в эксплуатацию';
		}
		if (key === 'final_meter_status' || key === 'meter_high') return low === 'да' ? 'Да' : low === 'нет' ? 'Нет' : cap(raw);
		return cap(raw);
	}

	function photoLabel(type: string | null): string {
		return PHOTO_LABELS[type ?? ''] ?? type ?? 'Фото';
	}

	function photoUrl(p: Photo): string {
		return `${mobileApiUrl(p.url)}?token=${encodeURIComponent(getToken() ?? '')}`;
	}

	// Прямой <img src="http://..."> в WebView блокируется (mixed content),
	// поэтому тянем фото через fetch и показываем как blob-URL.
	async function loadPhotoBlobs() {
		const next: Record<number, string> = {};
		for (const p of photos) {
			try {
				const res = await fetch(photoUrl(p));
				if (!res.ok) continue;
				next[p.id] = URL.createObjectURL(await res.blob());
			} catch {
				/* пропускаем битое фото */
			}
		}
		for (const u of Object.values(photoSrc)) {
			try {
				URL.revokeObjectURL(u);
			} catch {
				/* ignore */
			}
		}
		photoSrc = next;
	}

	function stepPhoto(delta: number) {
		if (photoIndex == null || photos.length === 0) return;
		photoIndex = (photoIndex + delta + photos.length) % photos.length;
		photoZoom = 1;
		photoOffsetY = 0;
	}

	function togglePhotoZoom() {
		photoZoom = photoZoom > 1 ? 1 : 2;
		photoOffsetY = 0;
	}

	function wheelPhoto(e: WheelEvent) {
		e.preventDefault();
		photoOffsetY = Math.min(800, Math.max(-800, photoOffsetY - e.deltaY));
	}

	async function uploadActPhoto() {
		actUploading = true;
		try {
			const geo = await getPosition();
			const p = await takePhoto(crypto.randomUUID(), taskNumber, doneEntry?.task ?? null, geo, 'act');
			if (p) {
				markActPhotoUploaded(taskNumber);
				try {
					const ph = await mobileApi<{ photos: Photo[] }>(`/api/m/1/tasks/${encodeURIComponent(taskNumber)}/photos`);
					photos = ph.photos ?? [];
					await loadPhotoBlobs();
				} catch {
					/* фото не подтянулись — не критично */
				}
			}
		} catch (e) {
			error = e instanceof Error ? e.message : 'Ошибка фото';
		} finally {
			actUploading = false;
			actPrompt = false;
		}
	}

	onMount(async () => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		try {
			const [rep, ph] = await Promise.all([
				mobileApi<{ report: Report | null }>(`/api/m/1/tasks/${encodeURIComponent(taskNumber)}/report`),
				mobileApi<{ photos: Photo[] }>(`/api/m/1/tasks/${encodeURIComponent(taskNumber)}/photos`)
			]);
			report = rep.report;
			photos = ph.photos ?? [];
			void loadPhotoBlobs();
		} catch (err) {
			error = err instanceof MobileApiError ? err.message : 'Ошибка загрузки отчёта';
		} finally {
			loading = false;
			const entry = getDoneTasks().find((d) => d.task_number === taskNumber);
			if (entry?.actPhotoMissing) actPrompt = true;
		}
	});
</script>

<div class="p-4 pb-24">
	<div class="mb-4 flex items-center gap-2">
		<button class="rounded-full border border-slate-300 bg-white/95 p-2" onclick={() => goto('/m/tasks')} aria-label="Назад">
			<ChevronLeft class="size-5" />
		</button>
		<h1 class="text-lg font-semibold">Отчёт · {taskNumber}</h1>
	</div>

	{#if error}
		<p class="mb-3 rounded-md bg-amber-50 p-2 text-sm text-amber-700">{error}</p>
	{/if}

	{#if loading}
		<p class="text-sm text-muted-foreground">Загрузка…</p>
	{:else if !report}
		<p class="text-sm text-muted-foreground">Отчёта нет.</p>
	{:else}
		<div class="space-y-1.5">
			{#each BARS as [key, label]}
				{@const value = display(key, report[key])}
				{#if value}
					<div class="flex items-center justify-between gap-4 rounded-md border border-l-4 border-l-[#85956e] px-3 py-2 text-sm">
						<span class="text-muted-foreground">{label}</span>
						<span class="text-right font-medium">{value}</span>
					</div>
				{/if}
			{/each}
		</div>

		{#if photos.length > 0}
			<h2 class="mb-2 mt-6 text-sm font-semibold text-muted-foreground">Фото · {photos.length}</h2>
			<div class="grid grid-cols-3 gap-2">
				{#each photos as photo, i (photo.id)}
					<button class="overflow-hidden rounded-lg border bg-muted/30" onclick={() => (photoIndex = i)}>
						<img src={photoSrc[photo.id]} alt={photoLabel(photo.photo_type)} class="h-28 w-full object-cover" loading="lazy" />
					</button>
				{/each}
			</div>
		{/if}
	{/if}
</div>

{#if photoIndex != null && photos[photoIndex]}
	<button type="button" class="fixed inset-0 z-[60] bg-black/80" aria-label="Закрыть фото" onclick={() => (photoIndex = null)}></button>
	<div class="fixed inset-0 z-[70] flex flex-col bg-black/95">
		<div class="relative h-12 shrink-0 text-white">
			<span class="absolute left-[25vw] top-1/2 -translate-y-1/2 text-base font-semibold">{photoIndex + 1}/{photos.length}</span>
			<Button variant="secondary" size="icon" class="absolute right-[25vw] top-1/2 -translate-y-1/2" onclick={() => (photoIndex = null)} aria-label="Закрыть">
				<X class="size-5" />
			</Button>
		</div>
		<div class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden px-16 py-2" onwheel={wheelPhoto}>
			<img
				src={photoSrc[photos[photoIndex].id]}
				alt={photoLabel(photos[photoIndex].photo_type)}
				class="relative z-10 max-h-full max-w-full cursor-zoom-in object-contain transition-transform"
				style="transform: translateY({photoOffsetY}px) scale({photoZoom})"
				onclick={togglePhotoZoom}
			/>
			{#if photos.length > 1}
				<Button variant="secondary" size="icon" class="absolute left-[25vw] top-1/2 size-12 -translate-y-1/2" onclick={() => stepPhoto(-1)} aria-label="Предыдущее фото">
					<ChevronLeft class="size-10" />
				</Button>
				<Button variant="secondary" size="icon" class="absolute right-[25vw] top-1/2 size-12 -translate-y-1/2" onclick={() => stepPhoto(1)} aria-label="Следующее фото">
					<ChevronRight class="size-10" />
				</Button>
			{/if}
		</div>
	</div>
{/if}

{#if actPrompt}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-5 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between gap-3">
				<p class="text-lg font-semibold leading-tight">Добавить фото акта?</p>
				<div class="flex shrink-0 items-center gap-2">
					<Button variant="outline" size="sm" onclick={() => (actPrompt = false)}>Нет</Button>
					<Button size="sm" disabled={actUploading} onclick={uploadActPhoto}>{actUploading ? '…' : 'Да'}</Button>
				</div>
			</div>
		</div>
	</div>
{/if}
