<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { getToken } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import { fetchPhotoBlobUrl } from '$lib/mobile/photo-upload';
	import { cacheLocalPhoto, localPhotosForTask } from '$lib/mobile/queue';
	import { getDoneTasks, markActPhotoUploaded } from '$lib/mobile/doneCache';
	import { takePhoto } from '$lib/mobile/photo';
	import { getPosition, warmPosition } from '$lib/mobile/geo';
	import { CameraStream } from '$lib/mobile/camera';
	import { latestPhotosByCaption } from '$lib/photo-gallery';
	import { Button } from '$lib/components/ui/button';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import X from '@lucide/svelte/icons/x';

	const taskNumber = $derived(page.params.task_number ?? '');

	type Report = Record<string, unknown>;
	type Photo = { id: number; photo_type: string; caption?: string | null; width?: number; height?: number; url: string };

	let report = $state<Report | null>(null);
	let photos = $state<Photo[]>([]);
	let loading = $state(true);
	let error = $state('');
	let photoIndex = $state<number | null>(null);
	let photoZoom = $state(1);
	let photoOffsetX = $state(0);
	let photoOffsetY = $state(0);
	let actPrompt = $state(false);
	let actUploading = $state(false);
	let photoSrc = $state<Record<number, string>>({});
	const finalTags = $derived.by(() => {
		try {
			return report?.final_photos ? (JSON.parse(String(report.final_photos)) as string[]) : null;
		} catch {
			return null;
		}
	});
	const visiblePhotos = $derived(
		latestPhotosByCaption(finalTags ? photos.filter((p) => finalTags.includes(p.caption ?? '')) : photos)
	);

	const doneEntry = $derived(getDoneTasks().find((d) => d.task_number === taskNumber));

	function backToDayReports() {
		const day = doneEntry?.completed_at?.slice(0, 10);
		if (day) goto(`/m/calendar?day=${encodeURIComponent(day)}&reports=1`);
		else goto('/m/calendar');
	}

	const BARS: [string, string][] = [
		['done_day', 'Дата работ'],
		['object_detected', 'Объект найден'],
		['object_present', 'Объект в наличии'],
		['object_in_operation', 'Объект эксплуатируется'],
		['object_purpose', 'Назначение использования'],
		['is_connected', 'Подключение'],
		['inspection_admitted', 'Осмотр ПУ возможен'],
		['connected_to_mkd', 'Сети МКД'],
		['no_access', 'Нет доступа'],
		['high_pu', 'ПУ на высоте'],
		['vpu_no_remote', 'ВПУ без пульта'],
		['meter_branch', 'Соответствие ПУ'],
		['meter_absent', 'ПУ отсутствует'],
		['new_vpu_installed', 'Установлен новый ПУ'],
		['meter_admission_result', 'Допуск нового ПУ'],
		['meter_rejection_reason', 'Причина недопуска'],
		['meter_installation_zone', 'Место установки ПУ'],
		['mpi_expired', 'Вышел срок МПИ'],
		['restore_account', 'Восстановить учёт'],
		['bypass', 'Подключение в обход ПУ'],
		['no_damage', 'ПУ без повреждений'],
		['damage_reasons', 'Повреждения ПУ'],
		['seals_ok', 'Пломбы в сохранности'],
		['seal_reasons', 'Повреждения пломб'],
		['binding_incorrect', 'Некорректная привязка'],
		['meter_high', 'ПУ установлен на высоте'],
		['final_meter_status', 'Наличие приборного учёта'],
		['meter_serial_number', 'Номер ПУ'],
		['instrumental_conclusion', 'Результат ИП'],
		['instrumental_violation', 'Выявлено нарушение ИП'],
		['instrumental_violation_type', 'Нарушение ИП'],
		['instrumental_phase', 'Фаза ТТ'],
		['instrumental_coefficient', 'Коэффициент трансформации'],
		['tariff_count', 'Число тарифов'],
		['t1', 'T1'],
		['t2', 'T2'],
		['t3', 'T3'],
		['co_executor', 'Соисполнитель'],
		['seal_place', 'Место пломбы'],
		['seal_type', 'Тип пломбы'],
		['seal_number', 'Номер пломбы'],
		['acts', 'Акты'],
		['norm', 'Норматив'],
		['scenario_fail_reason', 'Сценарий не выполнен'],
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
			if (low === 'не соответствует' || low === 'нет') return 'Не соответствует';
			return 'Соответствует';
		}
		if (key === 'norm') return `${raw} мин`;
		if (key === 'final_meter_status' || key === 'meter_high') return low === 'да' ? 'Да' : low === 'нет' ? 'Нет' : cap(raw);
		return cap(raw);
	}

	function photoLabel(type: string | null): string {
		return PHOTO_LABELS[type ?? ''] ?? type ?? 'Фото';
	}

	// Прямой <img src="http://..."> в WebView блокируется (mixed content),
	// поэтому тянем фото через нативный HTTP и показываем как blob-URL.
	async function loadPhotoBlobs() {
		const next: Record<number, string> = {};
		for (const p of photos) {
			try {
				next[p.id] = await fetchPhotoBlobUrl(p.url);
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

	function resetView() {
		photoZoom = 1;
		photoOffsetX = 0;
		photoOffsetY = 0;
	}

	function stepPhoto(delta: number) {
		if (photoIndex == null || visiblePhotos.length === 0) return;
		photoIndex = (photoIndex + delta + visiblePhotos.length) % visiblePhotos.length;
		resetView();
	}

	let gStart: { x: number; y: number; t: number } | null = null;
	let gPinch: { dist: number; zoom: number } | null = null;
	let gPan: { x: number; y: number; ox: number; oy: number } | null = null;

	function onPhotoTouchStart(e: TouchEvent) {
		if ((e.target as HTMLElement).closest('button')) return;
		if (e.touches.length === 2) {
			const a = e.touches[0];
			const b = e.touches[1];
			gPinch = { dist: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), zoom: photoZoom };
			gStart = null;
			gPan = null;
		} else if (e.touches.length === 1) {
			const t = e.touches[0];
			gStart = { x: t.clientX, y: t.clientY, t: Date.now() };
			gPan = photoZoom > 1 ? { x: t.clientX, y: t.clientY, ox: photoOffsetX, oy: photoOffsetY } : null;
		}
	}

	function onPhotoTouchMove(e: TouchEvent) {
		if ((e.target as HTMLElement).closest('button')) return;
		if (e.touches.length === 2 && gPinch) {
			const a = e.touches[0];
			const b = e.touches[1];
			const dist = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
			photoZoom = Math.min(5, Math.max(1, gPinch.zoom * (dist / (gPinch.dist || 1))));
			if (photoZoom <= 1) {
				photoOffsetX = 0;
				photoOffsetY = 0;
			}
			e.preventDefault();
		} else if (e.touches.length === 1 && gPan) {
			photoOffsetX = gPan.ox + (e.touches[0].clientX - gPan.x);
			photoOffsetY = gPan.oy + (e.touches[0].clientY - gPan.y);
			e.preventDefault();
		}
	}

	function onPhotoTouchEnd(e: TouchEvent) {
		if (e.touches.length > 0) return;
		if (gPinch) {
			gPinch = null;
			gStart = null;
			gPan = null;
			return;
		}
		if (gStart) {
			const t = e.changedTouches[0];
			const dx = (t?.clientX ?? gStart.x) - gStart.x;
			const dy = (t?.clientY ?? gStart.y) - gStart.y;
			const dt = Date.now() - gStart.t;
			if (photoZoom <= 1 && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.2) {
				stepPhoto(dx < 0 ? 1 : -1);
			} else if (Math.abs(dx) < 12 && Math.abs(dy) < 12 && dt < 300) {
				if (photoZoom > 1) resetView();
				else photoZoom = 2;
			}
			gStart = null;
			gPan = null;
		}
	}

	function wheelPhoto(e: WheelEvent) {
		e.preventDefault();
		photoOffsetY = Math.min(800, Math.max(-800, photoOffsetY - e.deltaY));
	}

	async function loadLocalReport(): Promise<boolean> {
		const entry = getDoneTasks().find((d) => d.task_number === taskNumber);
		if (!entry?.report) return false;
		report = entry.report as Report;
		try {
			const rows = await localPhotosForTask(taskNumber);
			for (const u of Object.values(photoSrc)) {
				try {
					URL.revokeObjectURL(u);
				} catch {
					/* ignore */
				}
			}
			const next: Record<number, string> = {};
			photos = rows.map((row, i) => {
				const id = i + 1;
				next[id] = URL.createObjectURL(row.blob);
				return { id, photo_type: 'general', caption: row.caption, url: '' };
			});
			photoSrc = next;
		} catch {
			photos = [];
			photoSrc = {};
		}
		return true;
	}

	async function uploadActPhoto() {
		actUploading = true;
		try {
			const geo = await getPosition();
			const p = await takePhoto(crypto.randomUUID(), taskNumber, doneEntry?.task ?? null, geo, 'act', '', async (blob) => {
				await cacheLocalPhoto(taskNumber, 'Акт', blob);
			});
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
		// Прогреваем гео и CameraX заранее: фото акта с отчёта должно открываться быстрее.
		warmPosition();
		void CameraStream.prewarm().catch(() => {});
		const entry = getDoneTasks().find((d) => d.task_number === taskNumber);
		const localLoaded = await loadLocalReport();
		if (localLoaded) {
			// Локальная копия — это исходный отчёт с телефона; серверный дубль не нужен.
			loading = false;
			if (entry?.actPhotoMissing) actPrompt = true;
			return;
		}
		if (typeof navigator !== 'undefined' && navigator.onLine === false) {
			error = 'Связи нет, а локальная копия отчёта ещё не сохранена';
			loading = false;
			if (entry?.actPhotoMissing) actPrompt = true;
			return;
		}
		try {
			const [rep, ph] = await Promise.all([
				mobileApi<{ report: Report | null }>(`/api/m/1/tasks/${encodeURIComponent(taskNumber)}/report`),
				mobileApi<{ photos: Photo[] }>(`/api/m/1/tasks/${encodeURIComponent(taskNumber)}/photos`)
			]);
			if (rep.report) report = rep.report;
			if ((ph.photos ?? []).length > 0) {
				photos = ph.photos ?? [];
				void loadPhotoBlobs();
			}
		} catch (err) {
			error = err instanceof MobileApiError ? err.message : 'Ошибка загрузки отчёта';
		} finally {
			loading = false;
			if (entry?.actPhotoMissing) actPrompt = true;
		}
	});
</script>

<div class="p-4 pb-24">
	<div class="mb-4 flex items-center gap-2">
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

		{#if visiblePhotos.length > 0}
			<h2 class="mb-2 mt-6 text-sm font-semibold text-muted-foreground">Фото · {visiblePhotos.length}</h2>
			<div class="grid grid-cols-3 gap-2">
				{#each visiblePhotos as photo, i (photo.id)}
					<button class="overflow-hidden rounded-lg border bg-muted/30" onclick={() => (photoIndex = i)}>
						{#if photoSrc[photo.id]}
							<img src={photoSrc[photo.id]} alt={photo.caption || photoLabel(photo.photo_type)} class="h-28 w-full object-cover" loading="lazy" />
						{:else}
							<div class="flex h-28 w-full items-center justify-center bg-muted/40">
								<span class="size-7 animate-spin rounded-full border-2 border-muted-foreground/25 border-t-primary" aria-label="Загрузка фото"></span>
							</div>
						{/if}
						<div class="truncate px-1 py-1 text-center text-xs text-muted-foreground">
							{photo.caption || photoLabel(photo.photo_type)}
						</div>
					</button>
				{/each}
			</div>
		{/if}
	{/if}
</div>

<button
	class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
	onclick={backToDayReports}
>
	<ChevronLeft class="size-4" /> Назад
</button>

{#if photoIndex != null && visiblePhotos[photoIndex]}
	<div class="fixed inset-0 z-[80] flex flex-col bg-black/95">
		<div class="pointer-events-none absolute inset-x-0 top-3 z-30 flex justify-center">
			<span class="rounded-full bg-black/60 px-4 py-1.5 text-base font-semibold text-white">
				{photoIndex + 1}/{visiblePhotos.length} · {visiblePhotos[photoIndex].caption || photoLabel(visiblePhotos[photoIndex].photo_type)}
			</span>
		</div>
		<div
			class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden"
			style="touch-action: none;"
			ontouchstart={onPhotoTouchStart}
			ontouchmove={onPhotoTouchMove}
			ontouchend={onPhotoTouchEnd}
			onwheel={wheelPhoto}
		>
			<img
				src={photoSrc[visiblePhotos[photoIndex].id]}
				alt={visiblePhotos[photoIndex].caption || photoLabel(visiblePhotos[photoIndex].photo_type)}
				class="h-full w-full select-none object-contain"
				style="transform: translate({photoOffsetX}px, {photoOffsetY}px) scale({photoZoom});"
				draggable="false"
			/>
		</div>
		<button
			type="button"
			class="absolute bottom-6 left-1/2 z-30 -translate-x-1/2 rounded-full bg-white/90 p-3 text-black shadow-lg"
			onclick={() => (photoIndex = null)}
			aria-label="Закрыть фото"
		>
			<X class="size-7" />
		</button>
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
