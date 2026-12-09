<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { getToken, loadMobileAuth } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import type { MobileTask, SyncResponse } from '$lib/mobile/types';
	import PointMap from '$lib/components/mobile/point-map.svelte';
	import PointPicker from '$lib/components/mobile/point-picker.svelte';
	import { takePhoto, type TakenPhoto } from '$lib/mobile/photo';
	import { CameraStream } from '$lib/mobile/camera';
	import { getPosition, warmPosition } from '$lib/mobile/geo';
	import { addDoneTask } from '$lib/mobile/doneCache';
	import { displayWorkType } from '$lib/mobile/worktype';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';

	// Прототип новой карточки «Проверка»: этап «Состояние объекта».
	const taskNumber = $derived(page.params.task_number ?? '');

	let task = $state<MobileTask | null>(null);
	let error = $state('');
	let clientOpId = $state('');
	let puLat = $state<number | null>(null);
	let puLng = $state<number | null>(null);
	let puAdjusted = $state(false);
	let pickerOpen = $state(false);

	// Основные переключатели этапа (по умолчанию «он»).
	let addrFound = $state(true);
	let present = $state(true);
	let connected = $state(true);
	let inspection = $state(true);

	// Доп. опции (не влияют на ход проверки).
	let mkd = $state(false);
	let inOperation = $state(true);
	let domestic = $state(true);

	// Диалог для «Осмотр ПУ возможен» офф.
	let offDialog = $state(false);
	let noAccess = $state(false);
	let highPu = $state(false);

	let outcome = $state<'none' | 'ready' | 'impossible'>('none');
	let acting = $state(false);
	let photosByTag = $state<Record<string, TakenPhoto>>({});

	const isFl = $derived(!(task?.fl_yul ?? '').includes('ЮЛ'));

	// Причины (для БД — все; для резюме — первая).
	const reasons = $derived.by(() => {
		const r: string[] = [];
		if (!addrFound) r.push('Адрес не найден');
		if (!present) r.push('Объект отсутствует');
		if (!connected) r.push('Объект отключен');
		if (!inspection) {
			if (noAccess) r.push('Нет доступа');
			if (highPu) r.push('ПУ на высоте');
			if (!noAccess && !highPu) r.push('Осмотр ПУ невозможен');
		}
		return r;
	});
	const anyOff = $derived(reasons.length > 0);
	const primaryReason = $derived(reasons[0] ?? '');

	// Фото нужны: И2–И6, «Эксплуатируется»-офф, «Бытовое»-офф для ФЛ.
	const requiredTags = $derived.by(() => {
		const t: string[] = [];
		if (!addrFound) t.push('Адрес не найден');
		if (!present) t.push('Объект отсутствует');
		if (!connected) t.push('Объект отключен');
		if (!inspection) {
			if (noAccess) t.push('Нет доступа');
			if (highPu) t.push('ПУ на высоте');
			if (!noAccess && !highPu) t.push('Осмотр ПУ невозможен');
		}
		if (!inOperation) t.push('Не эксплуатируется');
		if (!domestic && isFl) t.push('Небытовое назначение');
		return t;
	});
	const missingTags = $derived(requiredTags.filter((t) => !photosByTag[t]));

	onMount(async () => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		loadMobileAuth();
		clientOpId = crypto.randomUUID();
		// Лайфхак из рабочей мобилки: греем гео и камеру заранее, иначе первый вызов камеры долгий.
		warmPosition();
		void CameraStream.prewarm().catch(() => {});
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

	async function takeTagPhoto(tag: string) {
		if (!task || acting) return;
		acting = true;
		try {
			const geo = await getPosition();
			const p = await takePhoto(clientOpId, taskNumber, task, geo, 'object', tag);
			if (p) photosByTag = { ...photosByTag, [tag]: p };
		} finally {
			acting = false;
		}
	}

	function setAddr(v: boolean) {
		addrFound = v;
		if (!v) void takeTagPhoto('Адрес не найден');
	}
	function setPresent(v: boolean) {
		present = v;
		if (!v) void takeTagPhoto('Объект отсутствует');
	}
	function setConnected(v: boolean) {
		connected = v;
		if (!v) void takeTagPhoto('Объект отключен');
	}
	function setInspection(v: boolean) {
		inspection = v;
		if (!v) {
			offDialog = true;
		} else {
			noAccess = false;
			highPu = false;
		}
	}
	function setInOperation(v: boolean) {
		inOperation = v;
		if (!v) void takeTagPhoto('Не эксплуатируется');
	}
	function setDomestic(v: boolean) {
		domestic = v;
		if (!v && isFl) void takeTagPhoto('Небытовое назначение');
	}
	function closeDialog() {
		offDialog = false;
		if (!inspection) {
			if (noAccess && !photosByTag['Нет доступа']) void takeTagPhoto('Нет доступа');
			if (highPu && !photosByTag['ПУ на высоте']) void takeTagPhoto('ПУ на высоте');
		}
	}

	function startCheck() {
		if (missingTags.length > 0) return;
		outcome = 'ready';
	}
	function makeImpossible() {
		outcome = 'impossible';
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
				<div class="p-3">
					<div class="space-y-2">
						<!-- зелёные (основные) -->
						<div class="space-y-1">
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {addrFound ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => setAddr(!addrFound)} aria-pressed={addrFound}>
								<span>Адрес найден</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {addrFound ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {addrFound ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {present ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => setPresent(!present)} aria-pressed={present}>
								<span>Объект в наличии</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {present ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {present ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {connected ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => setConnected(!connected)} aria-pressed={connected}>
								<span>Объект подключен</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {connected ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {connected ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {inspection ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50'}" onclick={() => setInspection(!inspection)} aria-pressed={inspection}>
								<span>Осмотр ПУ возможен</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {inspection ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {inspection ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
						</div>

						<!-- синие (доп.) -->
						<div class="space-y-1 rounded-lg border-2 border-blue-300 bg-blue-50 p-1.5">
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => (mkd = !mkd)} aria-pressed={mkd}>
								<span>Сети МКД</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {mkd ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {mkd ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => setInOperation(!inOperation)} aria-pressed={inOperation}>
								<span>Эксплуатируется</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {inOperation ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {inOperation ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-14 w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => setDomestic(!domestic)} aria-pressed={domestic}>
								<span>Бытовое назначение</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {domestic ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {domestic ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
						</div>
					</div>

					{#if missingTags.length > 0}
						<div class="mt-2 text-xs text-amber-700">Нужно фото: {missingTags.join(', ')}</div>
					{/if}

					{#if anyOff}
						<button class="mt-3 flex h-14 w-full items-center justify-center rounded-lg border border-red-700 bg-red-600 px-3 text-base font-semibold text-white" onclick={makeImpossible}>Невозможно провести проверку</button>
					{:else}
						<button class="mt-3 flex h-14 w-full items-center justify-center rounded-lg border border-green-700 bg-green-600 px-3 text-base font-semibold text-white disabled:opacity-50" disabled={missingTags.length > 0} onclick={startCheck}>Начать проверку</button>
					{/if}
				</div>
			{:else if outcome === 'ready'}
				<div class="p-3">
					<div class="flex h-14 items-center justify-center gap-3 rounded-lg border border-green-300 bg-green-50 px-3">
						<span class="text-sm font-semibold">Объект готов к проведению проверки</span>
					</div>
				</div>
			{:else}
				<div class="p-3">
					<div class="flex h-14 items-center justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-3">
						<span class="shrink-0 text-base font-semibold">Проверка невозможна</span>
						<span class="line-clamp-2 text-right text-sm text-muted-foreground">{primaryReason}</span>
					</div>
				</div>
			{/if}
		</section>

		<!-- Хвост отчёта (только при «невозможно») -->
		{#if outcome === 'impossible'}
			<div class="mt-3 rounded-xl border bg-card p-3">
				<div class="relative z-0 rounded-lg border p-3">
					<div class="mb-1 flex items-center justify-between">
						<span class="text-sm font-semibold">Место ПУ</span>
						{#if puLat != null && puLng != null}
							<button class="text-sm text-primary" onclick={() => (pickerOpen = true)}>Уточнить</button>
						{/if}
					</div>
					{#if puLat != null && puLng != null}
						<PointMap lat={puLat} lng={puLng} color={puAdjusted ? '#FEA201' : '#22c55e'} />
						{#if puAdjusted}
							<div class="mt-1 text-xs text-amber-700">Точка уточнена</div>
						{/if}
					{:else}
						<div class="text-xs text-muted-foreground">Нет координат</div>
					{/if}
				</div>

				{#if missingTags.length > 0}
					<div class="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3">
						<div class="text-sm font-semibold">Требуется фото</div>
						<div class="mt-2 space-y-1">
							{#each missingTags as tag}
								<button class="flex w-full items-center justify-between rounded-lg border border-amber-200 bg-white px-3 py-2 text-left text-sm" disabled={acting} onclick={() => takeTagPhoto(tag)}>
									<span>{tag}</span>
									<span class="text-xs text-primary">Добавить</span>
								</button>
							{/each}
						</div>
					</div>
				{/if}

				<button class="mt-3 flex h-14 w-full items-center justify-center rounded-lg border border-green-700 bg-green-600 px-3 text-base font-semibold text-white disabled:opacity-50" disabled={missingTags.length > 0} onclick={submitReport}>Утвердить отчёт</button>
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

<!-- Диалог причин, если «Осмотр ПУ возможен» выключен -->
{#if offDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Осмотр ПУ невозможен — уточните причину</p>
			<div class="mt-3 space-y-1">
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {noAccess ? 'border-red-300 bg-red-50' : ''}" onclick={() => (noAccess = !noAccess)} aria-pressed={noAccess}>
					<span>Нет доступа</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {noAccess ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-4 rounded-full bg-white shadow {noAccess ? 'translate-x-4' : 'translate-x-0.5'}"></span>
					</span>
				</button>
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {highPu ? 'border-red-300 bg-red-50' : ''}" onclick={() => (highPu = !highPu)} aria-pressed={highPu}>
					<span>ПУ на высоте</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {highPu ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-4 rounded-full bg-white shadow {highPu ? 'translate-x-4' : 'translate-x-0.5'}"></span>
					</span>
				</button>
			</div>
			<div class="mt-3 flex justify-end gap-2">
				<button class="rounded-lg border px-4 py-2 text-sm font-semibold" onclick={closeDialog}>Готово</button>
			</div>
		</div>
	</div>
{/if}

{#if pickerOpen && puLat != null && puLng != null}
	<PointPicker
		lat={puLat}
		lng={puLng}
		onSave={(a, b) => {
			puLat = a;
			puLng = b;
			puAdjusted = true;
			pickerOpen = false;
		}}
		onClose={() => (pickerOpen = false)}
	/>
{/if}

<button
	class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
	onclick={back}
>
	<ChevronLeft class="size-4" /> Назад
</button>
