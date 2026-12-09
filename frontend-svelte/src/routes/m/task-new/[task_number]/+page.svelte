<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { getToken, loadMobileAuth } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import type { MobileTask, SyncResponse } from '$lib/mobile/types';
	import PointMap from '$lib/components/mobile/point-map.svelte';
	import { Button } from '$lib/components/ui/button';
	import { takePhoto, type TakenPhoto } from '$lib/mobile/photo';
	import { getPosition } from '$lib/mobile/geo';
	import { addDoneTask } from '$lib/mobile/doneCache';
	import { displayWorkType } from '$lib/mobile/worktype';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';

	// Прототип новой карточки «Проверка»: этап «Состояние объекта».
	const taskNumber = $derived(page.params.task_number ?? '');

	let task = $state<MobileTask | null>(null);
	let error = $state('');
	let clientOpId = $state('');
	let photos = $state<TakenPhoto[]>([]);
	let puLat = $state<number | null>(null);
	let puLng = $state<number | null>(null);

	// Основные переключатели этапа (по умолчанию «он»).
	let addrFound = $state(true);
	let present = $state(true);
	let connected = $state(true);
	let inspection = $state(true);

	// Доп. опции (не влияют на ход проверки).
	let mkd = $state(false); // Сети МКД — по умолчанию офф
	let inOperation = $state(true); // Эксплуатируется
	let domestic = $state(true); // Бытовое назначение (ФЛ — он, ЮЛ — офф)

	// Диалог для И4 «Объект отключен».
	let offDialog = $state(false);
	let noAccess = $state(false); // И5
	let highPu = $state(false); // И6

	let outcome = $state<'none' | 'ready' | 'impossible'>('none');
	let acting = $state(false);

	const isFl = $derived(!(task?.fl_yul ?? '').includes('ЮЛ'));
	const anyOff = $derived(!addrFound || !present || !connected || !inspection);

	const offReasons = $derived.by(() => {
		const r: string[] = [];
		if (!addrFound) r.push('Адрес не найден (И2)');
		if (!present) r.push('Объект отсутствует (И3)');
		if (!connected) {
			let s = 'Объект отключен (И4)';
			if (noAccess) s += ' · Нет доступа (И5)';
			if (highPu) s += ' · ПУ на высоте (И6)';
			r.push(s);
		}
		if (!inspection) r.push('Осмотр ПУ невозможен');
		return r;
	});

	// Требуется фото: И2–И6, «Эксплуатируется»-офф, «Бытовое»-офф для ФЛ.
	const needPhoto = $derived(
		!addrFound ||
			!present ||
			!connected ||
			!inspection ||
			!inOperation ||
			(!domestic && isFl)
	);

	const photoDone = $derived(photos.length > 0);

	onMount(async () => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		loadMobileAuth();
		clientOpId = crypto.randomUUID();
		try {
			const data = await mobileApi<SyncResponse>('/api/m/1/sync');
			task = data.tasks.find((t) => t.task_number === taskNumber) ?? null;
			if (!task) error = 'Задание не найдено';
			puLat = task?.lat ?? null;
			puLng = task?.lng ?? null;
			domestic = !(task?.fl_yul ?? '').includes('ЮЛ');
		} catch (err) {
			error = err instanceof MobileApiError ? err.message : 'Ошибка загрузки задания';
		}
	});

	function toggleConnected() {
		connected = !connected;
		if (!connected) {
			offDialog = true;
		} else {
			noAccess = false;
			highPu = false;
		}
	}

	function startCheck() {
		outcome = 'ready';
	}

	async function makeImpossible() {
		if (connected && !inspection) {
			// И-ветка «Осмотр ПУ невозможен» — по ТЗ не определена, показываем диалог причин.
			offDialog = true;
		}
		outcome = 'impossible';
	}

	async function addPhoto() {
		if (!task || acting) return;
		acting = true;
		try {
			const geo = await getPosition();
			const p = await takePhoto(clientOpId, taskNumber, task, geo, 'object');
			if (p) photos = [...photos, p];
		} finally {
			acting = false;
		}
	}

	function submitReport() {
		if (!task) return;
		addDoneTask(task, 0);
		goto('/m/tasks');
	}

	function back() {
		goto('/m/tasks');
	}
</script>

<div class="p-4 pb-28">
	{#if !task}
		<div class="text-sm text-muted-foreground">{error || 'Загрузка…'}</div>
	{:else}
		<!-- Шапка задания -->
		<div class="mb-3">
			<div class="flex flex-wrap items-center gap-1.5">
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{taskNumber}</span>
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{displayWorkType(task.work_type)}</span>
				<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2.5 py-1 text-[15px] font-semibold text-white">{task.customer || 'РЛЭ'}</span>
			</div>
			<div class="mt-2 text-base font-semibold">{task.subscriber_name ?? '—'}</div>
			<div class="text-sm text-muted-foreground">{task.address ?? '—'}</div>
			{#if task.energy_object_code}
				<div class="mt-1 text-base font-medium text-muted-foreground">№ ЭО: {task.energy_object_code}</div>
			{/if}
			<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-base font-medium text-muted-foreground">
				{#if task.meter_model}<span>Тип ПУ: {task.meter_model}</span>{/if}
				{#if task.meter_serial}<span>№ ПУ: {task.meter_serial}</span>{/if}
			</div>
		</div>

		<!-- Этап: Состояние объекта -->
		<section class="rounded-xl border bg-card">
			<div class="border-b px-4 py-3 text-base font-semibold">Состояние объекта</div>

			{#if outcome === 'none'}
				<div class="space-y-1 p-3">
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {addrFound ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => (addrFound = !addrFound)} aria-pressed={addrFound}>
						<span>Адрес найден <span class="ml-1 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">XS</span></span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {addrFound ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-4 rounded-full bg-white shadow {addrFound ? 'translate-x-4' : 'translate-x-0.5'}"></span>
						</span>
					</button>
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {present ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => (present = !present)} aria-pressed={present}>
						<span>Объект в наличии <span class="ml-1 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">S</span></span>
						<span class="relative inline-flex h-6 w-10 shrink-0 items-center rounded-full {present ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-5 rounded-full bg-white shadow {present ? 'translate-x-4' : 'translate-x-0.5'}"></span>
						</span>
					</button>
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {connected ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={toggleConnected} aria-pressed={connected}>
						<span>Объект подключен <span class="ml-1 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">M</span></span>
						<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {connected ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-6 rounded-full bg-white shadow {connected ? 'translate-x-5' : 'translate-x-0.5'}"></span>
						</span>
					</button>
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {inspection ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => (inspection = !inspection)} aria-pressed={inspection}>
						<span>Осмотр ПУ возможен <span class="ml-1 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">L</span></span>
						<span class="relative inline-flex h-8 w-14 shrink-0 items-center rounded-full {inspection ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-7 rounded-full bg-white shadow {inspection ? 'translate-x-6' : 'translate-x-0.5'}"></span>
						</span>
					</button>

					{#if anyOff}
						<Button variant="destructive" class="mt-3 w-full" onclick={makeImpossible}>Невозможно провести проверку</Button>
					{:else}
						<Button class="mt-3 w-full" onclick={startCheck}>Начать проверку</Button>
					{/if}
				</div>
			{:else if outcome === 'ready'}
				<div class="p-3">
					<div class="flex h-14 items-center justify-between gap-3 rounded-lg border border-green-300 bg-green-50 px-3">
						<span class="shrink-0 text-sm font-semibold">И1 · Объект готов к проверке</span>
					</div>
				</div>
			{:else}
				<div class="p-3">
					<div class="flex h-14 items-center justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-3">
						<span class="shrink-0 text-sm font-semibold">Проверка невозможна</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{offReasons.join('; ')}</span>
					</div>
				</div>
			{/if}
		</section>

		<!-- Доп. опции (визуально отделены) -->
		{#if outcome !== 'impossible'}
			<section class="mt-3 rounded-xl border-2 border-blue-300 bg-blue-50 p-3">
				<div class="mb-2 text-sm font-semibold text-blue-900">Дополнительно (в отчёт, без влияния на ход проверки)</div>
				<div class="space-y-1">
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border border-blue-200 bg-white px-3 py-3 text-left text-sm" onclick={() => (mkd = !mkd)} aria-pressed={mkd}>
						<span>Сети МКД</span>
						<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {mkd ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-6 rounded-full bg-white shadow {mkd ? 'translate-x-5' : 'translate-x-0.5'}"></span>
						</span>
					</button>
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border border-blue-200 bg-white px-3 py-3 text-left text-sm" onclick={() => (inOperation = !inOperation)} aria-pressed={inOperation}>
						<span>Эксплуатируется</span>
						<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {inOperation ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-6 rounded-full bg-white shadow {inOperation ? 'translate-x-5' : 'translate-x-0.5'}"></span>
						</span>
					</button>
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border border-blue-200 bg-white px-3 py-3 text-left text-sm" onclick={() => (domestic = !domestic)} aria-pressed={domestic}>
						<span>Бытовое назначение <span class="text-xs text-muted-foreground">({isFl ? 'ФЛ' : 'ЮЛ'})</span></span>
						<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {domestic ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-6 rounded-full bg-white shadow {domestic ? 'translate-x-5' : 'translate-x-0.5'}"></span>
						</span>
					</button>
				</div>
			</section>
		{/if}

		<!-- Хвост отчёта (только при «невозможно») -->
		{#if outcome === 'impossible'}
			<div class="mt-3 rounded-xl border bg-card p-3">
				<div class="relative z-0 rounded-lg border p-3">
					<div class="mb-1 text-sm font-semibold">Место ПУ</div>
					{#if puLat != null && puLng != null}
						<PointMap lat={puLat} lng={puLng} color="#22c55e" />
					{:else}
						<div class="text-xs text-muted-foreground">Нет координат</div>
					{/if}
				</div>

				{#if needPhoto}
					<div class="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3">
						<div class="text-sm font-semibold">Требуется фото</div>
						<div class="mt-1 text-xs text-muted-foreground">
							Фото обязательно для И2–И6, «Эксплуатируется»-офф и «Бытовое»-офф (ФЛ).
						</div>
						<div class="mt-2 flex items-center gap-2">
							<Button variant="outline" class="flex-1" disabled={acting} onclick={addPhoto}>
								{photos.length > 0 ? '✓ Фото добавлено' : 'Добавить фото'}
							</Button>
						</div>
					</div>
				{/if}

				<Button class="mt-3 w-full" disabled={needPhoto && !photoDone} onclick={submitReport}>Утвердить отчёт</Button>
			</div>
		{/if}

		<!-- Следующий этап (заглушка) -->
		{#if outcome === 'ready'}
			<section class="mt-3 rounded-xl border bg-card">
				<div class="border-b px-4 py-3 text-base font-semibold">Состояние учёта</div>
				<div class="p-3 text-sm text-muted-foreground">Следующий этап — в разработке (пока прототип первого этапа).</div>
			</section>
		{/if}
	{/if}
</div>

<!-- Диалог И4 -->
{#if offDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Объект отключен — уточните причину</p>
			<div class="mt-3 space-y-1">
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {noAccess ? 'border-red-300 bg-red-50' : ''}" onclick={() => (noAccess = !noAccess)} aria-pressed={noAccess}>
					<span>Нет доступа (И5)</span>
					<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {noAccess ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-6 rounded-full bg-white shadow {noAccess ? 'translate-x-5' : 'translate-x-0.5'}"></span>
					</span>
				</button>
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {highPu ? 'border-red-300 bg-red-50' : ''}" onclick={() => (highPu = !highPu)} aria-pressed={highPu}>
					<span>ПУ на высоте (И6)</span>
					<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full {highPu ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-6 rounded-full bg-white shadow {highPu ? 'translate-x-5' : 'translate-x-0.5'}"></span>
					</span>
				</button>
			</div>
			<div class="mt-3 flex justify-end gap-2">
				<Button variant="outline" size="sm" onclick={() => (offDialog = false)}>Готово</Button>
			</div>
		</div>
	</div>
{/if}

<button
	class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
	onclick={back}
>
	<ChevronLeft class="size-4" /> Назад
</button>
