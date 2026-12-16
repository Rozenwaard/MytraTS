<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { getToken } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import { flushQueue } from '$lib/mobile/queue';
	import { isSeasonalTask, unfinishedReportTaskNumbers } from '$lib/mobile/progress';
	import type { MobileTask, SyncResponse } from '$lib/mobile/types';
	import { validPhones } from '$lib/mobile/phone';
	import { displayWorkType } from '$lib/mobile/worktype';
	import { tagTone } from '$lib/mobile/tags';
	import MapIcon from '@lucide/svelte/icons/map';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import TagIcon from '@lucide/svelte/icons/tag';
	import Ban from '@lucide/svelte/icons/ban';
	import { Button } from '$lib/components/ui/button';

	let tasks = $state<MobileTask[]>([]);
	let unfinishedReports = $state<string[]>([]);
	let loading = $state(true);
	let error = $state('');
	let offline = $state(false);

	// Прототип новой карточки (только если сборка с VITE_NEW_TASK_CARD=1).
	const newTaskCard = import.meta.env.VITE_NEW_TASK_CARD === '1';
	let refreshing = $state(false);
	const FILTER_KEY = 'rks.cache.task-filters';
	type SavedFilters = {
		search: string;
		workFilter: string;
		districtFilter: string;
		tagFilter: string;
		noNedopusk: boolean;
		onlyInProgress: boolean;
		onlySeasonal: boolean;
	};
	function readSavedFilters(): Partial<SavedFilters> {
		try {
			if (typeof localStorage === 'undefined') return {};
			const raw = localStorage.getItem(FILTER_KEY);
			if (!raw) return {};
			const parsed = JSON.parse(raw) as Partial<SavedFilters> | null;
			return parsed && typeof parsed === 'object' ? parsed : {};
		} catch {
			return {};
		}
	}
	const savedFilters = readSavedFilters();
	let search = $state(typeof savedFilters.search === 'string' ? savedFilters.search : '');
	let workFilter = $state(typeof savedFilters.workFilter === 'string' ? savedFilters.workFilter : '');
	let districtFilter = $state(typeof savedFilters.districtFilter === 'string' ? savedFilters.districtFilter : '');
	let tagFilter = $state(typeof savedFilters.tagFilter === 'string' ? savedFilters.tagFilter : '');
	let noNedopusk = $state(savedFilters.noNedopusk === true);
	let onlyInProgress = $state(savedFilters.onlyInProgress === true);
	let onlySeasonal = $state(savedFilters.onlySeasonal === true);
	let filtersOpen = $state(false);
	let draftWork = $state('');
	let draftDistrict = $state('');
	let draftTag = $state('');
	let draftNoNedopusk = $state(false);
	let draftOnlyInProgress = $state(false);
	let draftOnlySeasonal = $state(false);

	const activeFilterCount = $derived(
		(workFilter ? 1 : 0) +
			(districtFilter ? 1 : 0) +
			(tagFilter ? 1 : 0) +
			(noNedopusk ? 1 : 0) +
			(onlyInProgress ? 1 : 0) +
			(onlySeasonal ? 1 : 0)
	);

	$effect(() => {
		try {
			if (typeof localStorage === 'undefined') return;
			localStorage.setItem(
				FILTER_KEY,
				JSON.stringify({
					search,
					workFilter,
					districtFilter,
					tagFilter,
					noNedopusk,
					onlyInProgress,
					onlySeasonal
				})
			);
		} catch {
			/* квота/приватный режим — фильтры всё равно работают в памяти */
		}
	});

	function refreshUnfinishedReports() {
		unfinishedReports = unfinishedReportTaskNumbers();
	}

	function openFilters() {
		draftWork = workFilter;
		draftDistrict = districtFilter;
		draftTag = tagFilter;
		draftNoNedopusk = noNedopusk;
		draftOnlyInProgress = onlyInProgress;
		draftOnlySeasonal = onlySeasonal;
		filtersOpen = true;
	}

	function applyFilters() {
		workFilter = draftWork;
		districtFilter = draftDistrict;
		tagFilter = draftTag;
		noNedopusk = draftNoNedopusk;
		onlyInProgress = draftOnlyInProgress;
		onlySeasonal = draftOnlySeasonal;
		filtersOpen = false;
	}

	function clearAll() {
		search = '';
		workFilter = '';
		districtFilter = '';
		tagFilter = '';
		noNedopusk = false;
		onlyInProgress = false;
		onlySeasonal = false;
	}

	let lastSilentSync = 0;

	async function load(showSpinner = true, silent = false) {
		if (silent && document.visibilityState !== 'visible') return;
		if (showSpinner) loading = true;
		if (!silent) error = '';
		if (typeof navigator !== 'undefined' && navigator.onLine === false) {
			const cached = localStorage.getItem('rks.cache.sync');
			if (cached) {
				try {
					tasks = (JSON.parse(cached) as SyncResponse).tasks;
					offline = true;
				} catch {
					/* битый кэш */
				}
			} else if (!silent) {
				error = 'Нет сети';
			}
			loading = false;
			refreshing = false;
			return;
		}
		try {
			const data = await mobileApi<SyncResponse>('/api/m/1/sync');
			tasks = data.tasks;
			offline = false;
			localStorage.setItem('rks.cache.sync', JSON.stringify(data));
		} catch (err) {
			if (silent) return;
			const cached = localStorage.getItem('rks.cache.sync');
			if (cached) {
				tasks = (JSON.parse(cached) as SyncResponse).tasks;
				offline = true;
			} else {
				error = err instanceof MobileApiError ? err.message : 'Ошибка загрузки заданий';
			}
		} finally {
			loading = false;
			refreshing = false;
		}
	}

	function silentRefresh() {
		if (document.visibilityState !== 'visible') return;
		const now = Date.now();
		if (now - lastSilentSync < 5000) return;
		lastSilentSync = now;
		void load(false, true);
	}

	const visibleTasks = $derived(
		tasks.filter(
			(t) => t.last_result !== 'успешно' && t.status !== 'Выполнено' && t.status !== 'Отправлено'
		)
	);
	const workOptions = $derived(
		[...new Set(visibleTasks.map((t) => t.work_type).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const districtOptions = $derived(
		[...new Set(visibleTasks.map((t) => t.admin_district).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const tagOptions = $derived(
		[...new Set(visibleTasks.flatMap((t) => t.tags ?? []).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const hasFilters = $derived(
		!!search.trim() ||
			!!workFilter ||
			!!districtFilter ||
			!!tagFilter ||
			noNedopusk ||
			onlyInProgress ||
			onlySeasonal
	);
	const unfinishedCount = $derived(visibleTasks.length);

	function formatShortDue(value: string | null): string {
		if (!value) return '';
		const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
		return m ? `${m[3]}.${m[2]}` : value;
	}

	function parseAddress(addr: string): { street: string; house: number; apt: number } {
		const s = addr ?? '';
		let street = '';
		const mStreet = /ул\.\s*([^,]+?)(?=\s*(?:,|$))/i.exec(s);
		if (mStreet) street = mStreet[1].trim();
		// «ул. Лесная д. 17» без запятой после улицы
		if (!street) {
			const m2 = /ул\.\s*([^,]+)/i.exec(s);
			if (m2) street = m2[1].trim();
		}
		const mHouse = /(?:дом|д\.)\s*(\d+)/i.exec(s);
		const house = mHouse ? parseInt(mHouse[1], 10) : 0;
		const mApt = /кв\.\s*(\d+)/i.exec(s);
		const apt = mApt ? parseInt(mApt[1], 10) : 0;
		return { street, house, apt };
	}

	function cmpAddress(a: MobileTask, b: MobileTask): number {
		const sa = a.admin_district ?? '';
		const sb = b.admin_district ?? '';
		if (sa !== sb) return sa.localeCompare(sb, 'ru');
		const pa = parseAddress(a.address ?? '');
		const pb = parseAddress(b.address ?? '');
		if (pa.street !== pb.street) return pa.street.localeCompare(pb.street, 'ru');
		if (pa.house !== pb.house) return pa.house - pb.house;
		if (pa.apt !== pb.apt) return pa.apt - pb.apt;
		return (a.task_number ?? '').localeCompare(b.task_number ?? '');
	}

	const filtered = $derived.by(() => {
		const q = search.trim().toLowerCase();
		const arr = visibleTasks.filter((t) => {
			if (workFilter && t.work_type !== workFilter) return false;
			if (districtFilter && t.admin_district !== districtFilter) return false;
			if (tagFilter && !(t.tags ?? []).includes(tagFilter)) return false;
			if (noNedopusk && (t.nedopusk_count ?? 0) > 0) return false;
			if (onlyInProgress && !unfinishedReports.includes(t.task_number)) return false;
			if (onlySeasonal && !isSeasonalTask(t)) return false;
			if (!q) return true;
			return [t.address, t.task_number, t.energy_object_code, t.meter_serial]
				.filter(Boolean)
				.join(' ')
				.toLowerCase()
				.includes(q);
		});
		return arr.sort(cmpAddress);
	});

	onMount(() => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		// Сначала — кэш (мгновенный офлайн-старт), сеть — в фоне.
		const cached = localStorage.getItem('rks.cache.sync');
		refreshUnfinishedReports();
		if (cached) {
			try {
				tasks = (JSON.parse(cached) as SyncResponse).tasks;
				loading = false;
			} catch {
				/* битый кэш */
			}
		}
		load(cached ? false : true);
		void flushQueue().then(() => {
			refreshUnfinishedReports();
			return load(false);
		});

		const onVisibility = () => {
			if (document.visibilityState === 'visible') {
				refreshUnfinishedReports();
				silentRefresh();
			}
		};
		const onFocus = () => {
			refreshUnfinishedReports();
			silentRefresh();
		};
		const onPageShow = () => {
			refreshUnfinishedReports();
			silentRefresh();
		};
		const onOnline = () => {
			refreshUnfinishedReports();
			silentRefresh();
		};
		document.addEventListener('visibilitychange', onVisibility);
		window.addEventListener('focus', onFocus);
		window.addEventListener('pageshow', onPageShow);
		window.addEventListener('online', onOnline);
		return () => {
			document.removeEventListener('visibilitychange', onVisibility);
			window.removeEventListener('focus', onFocus);
			window.removeEventListener('pageshow', onPageShow);
			window.removeEventListener('online', onOnline);
		};
	});

	async function returnObjectNotFound(tn: string) {
		if (!confirm('Вернуть задание: «Объект не найден»?')) return;
		try {
			await mobileApi('/api/m/1/return', {
				method: 'POST',
				body: JSON.stringify({ task_number: tn, reason: 'Объект не найден' })
			});
			await load(false);
		} catch (err) {
			error = err instanceof MobileApiError ? err.message : 'Ошибка возврата';
		}
	}
</script>

<div class="list-screen p-4 pb-24">
	<div class="mb-4 flex items-center justify-between">
		<h1 class="text-lg font-semibold">
			Мои задания
			<span class="ml-1 rounded-full bg-primary/10 px-2 py-0.5 text-sm text-primary">{unfinishedCount}</span>
			{#if offline}
				<span class="ml-2 rounded-full bg-muted px-2 py-0.5 text-xs font-normal text-muted-foreground">офлайн</span>
			{/if}
		</h1>
		<div class="flex items-center gap-3">
			<button
				onclick={() => {
					refreshing = true;
					load(false);
				}}
				class="text-sm text-primary disabled:opacity-50"
				disabled={refreshing}
			>
				{refreshing ? 'Обновление…' : 'Обновить'}
			</button>
		</div>
	</div>

	{#if error}
		<p class="mb-3 rounded-md bg-amber-50 p-2 text-sm text-amber-700">{error}</p>
	{/if}

	<div class="sticky top-0 z-20 -mx-4 mb-3 border-b bg-background/95 px-4 pb-2 pt-2 backdrop-blur">
		<div class="flex gap-2">
			<input
				class="min-w-0 flex-1 rounded-md border bg-background p-2 text-sm"
				placeholder="Адрес, № задания, № ЭО, № ПУ"
				bind:value={search}
			/>
			<button
				onclick={openFilters}
				class="relative rounded-md border px-3 text-sm font-medium"
				aria-label="Фильтры"
			>
				Фильтры
				{#if activeFilterCount}
					<span
						class="absolute -right-1.5 -top-1.5 flex size-5 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground"
					>
						{activeFilterCount}
					</span>
				{/if}
			</button>
		</div>

		{#if workFilter || districtFilter || tagFilter || noNedopusk || onlyInProgress || onlySeasonal || search.trim()}
			<div class="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
				{#if search.trim()}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						Поиск: {search}
						<button onclick={() => (search = '')} aria-label="Убрать поиск">×</button>
					</span>
				{/if}
				{#if workFilter}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						{workFilter}
						<button onclick={() => (workFilter = '')} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				{#if districtFilter}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						{districtFilter}
						<button onclick={() => (districtFilter = '')} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				{#if tagFilter}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						{tagFilter}
						<button onclick={() => (tagFilter = '')} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				{#if noNedopusk}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						Без недопуска
						<button onclick={() => (noNedopusk = false)} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				{#if onlyInProgress}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						В работе
						<button onclick={() => (onlyInProgress = false)} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				{#if onlySeasonal}
					<span class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-1">
						Сезонное использование
						<button onclick={() => (onlySeasonal = false)} aria-label="Убрать фильтр">×</button>
					</span>
				{/if}
				<button class="text-primary" onclick={clearAll}>Сбросить</button>
			</div>
		{/if}

		{#if hasFilters}
			<div class="mt-1 text-xs text-muted-foreground">
				Найдено: {filtered.length} из {visibleTasks.length}
			</div>
		{/if}
	</div>

	{#if loading}
		<p class="text-sm text-muted-foreground">Загрузка…</p>
	{:else if visibleTasks.length === 0}
		<p class="text-sm text-muted-foreground">Заданий нет</p>
	{:else if filtered.length === 0}
		<p class="text-sm text-muted-foreground">Ничего не найдено</p>
	{:else}
		<div class="space-y-2">
			{#each filtered as t (t.task_number)}
				{@const phones = validPhones(t.phone)}
				<div
					onclick={() => goto(`${newTaskCard ? '/m/task-new' : '/m/task'}/${encodeURIComponent(t.task_number)}`)}
					onkeydown={(e) => {
						if (e.key === 'Enter' || e.key === ' ') {
							e.preventDefault();
							goto(`${newTaskCard ? '/m/task-new' : '/m/task'}/${encodeURIComponent(t.task_number)}`);
						}
					}}
					role="button"
					tabindex="0"
					class="cursor-pointer rounded-lg border bg-card p-3 transition-colors hover:bg-accent"
				>
					<div class="flex flex-wrap items-center gap-1.5">
						{#if t.due_date}
							<span
								class="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[12px] font-medium text-amber-700"
							>
								<CalendarDays class="size-3 text-[#ae8d6e]" /> {formatShortDue(t.due_date)}
							</span>
						{/if}
						<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2 py-0.5 text-[12px] font-semibold text-white">
							{t.customer || 'РЛЭ'}
						</span>
						{#each t.tags ?? [] as tag (tag)}
							<span class="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] {tagTone(tag)}">
								<TagIcon class="size-3 text-[#8f8740]" /> {tag}
							</span>
						{/each}
						{#if unfinishedReports.includes(t.task_number)}
							<span
								title="Начатый отчёт не завершён"
								class="rounded-full bg-blue-500 px-2 py-0.5 text-[12px] font-bold text-white"
							>Р</span>
						{/if}
						{#if isSeasonalTask(t)}
							<span
								title="Сезонное использование"
								class="rounded-full bg-violet-600 px-2 py-0.5 text-[12px] font-bold text-white"
							>С</span>
						{/if}
					</div>
					<div class="mt-2 flex min-w-0 flex-wrap items-center gap-1.5 border-t pt-2">
						<span class="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[12px] text-muted-foreground">
							{t.task_number}
						</span>
						<span class="min-w-0 text-[15px] font-semibold">{displayWorkType(t.work_type)}</span>
						{#if t.nedopusk_count > 0}
							<span class="ml-auto shrink-0 rounded-full border border-[#ae8d6e] bg-[#ae8d6e]/15 px-2 py-0.5 text-[12px] font-bold text-[#8a5f3a]">
								Н
							</span>
						{/if}
					</div>
					<div class="mt-2">
						{#if t.energy_object_code}
							<div class="text-xs text-muted-foreground">№ ЭО: {t.energy_object_code}</div>
						{/if}
						<div class="text-sm">{t.subscriber_name || '—'}</div>
						<div class="text-xs text-muted-foreground">{t.address || '—'}</div>
						<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
							{#each phones as ph}
								<a
									href={`tel:${ph.replace(/[^\d+]/g, '')}`}
									onclick={(e) => e.stopPropagation()}
									class="text-sm text-primary underline underline-offset-2"
								>
									{ph}
								</a>
							{/each}
						</div>
					</div>
				</div>
			{/each}
		</div>
	{/if}

	{#if filtersOpen}
		<div
			class="fixed inset-0 z-50 flex items-end bg-black/40"
			role="button"
			tabindex="-1"
			onclick={(e) => {
				if (e.target === e.currentTarget) filtersOpen = false;
			}}
			onkeydown={(e) => {
				if (e.key === 'Escape') filtersOpen = false;
			}}
		>
			<div class="max-h-[80vh] w-full overflow-y-auto rounded-t-2xl bg-background p-4 pb-6">
				<div class="mb-3 flex items-center justify-between">
					<span class="text-base font-semibold">Фильтры</span>
					<button class="text-sm text-muted-foreground" onclick={() => (filtersOpen = false)}>
						Закрыть
					</button>
				</div>

				<div class="mb-4">
					<div class="mb-1 text-xs font-semibold text-muted-foreground">ПОРУЧЕНИЕ</div>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftWork = '')}
					>
						<span>Все поручения</span>
						{#if !draftWork}<span class="text-primary">✓</span>{/if}
					</button>
					{#each workOptions as w}
						<button
							class="flex w-full items-center justify-between py-2 text-left text-sm"
							onclick={() => (draftWork = w)}
						>
							<span>{displayWorkType(w)}</span>
							{#if draftWork === w}<span class="text-primary">✓</span>{/if}
						</button>
					{/each}
				</div>

				<div class="mb-4">
					<div class="mb-1 text-xs font-semibold text-muted-foreground">ТЭГ</div>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftTag = '')}
					>
						<span>Все теги</span>
						{#if !draftTag}<span class="text-primary">✓</span>{/if}
					</button>
					{#each tagOptions as tag}
						<button
							class="flex w-full items-center justify-between py-2 text-left text-sm"
							onclick={() => (draftTag = tag)}
						>
							<span>{tag}</span>
							{#if draftTag === tag}<span class="text-primary">✓</span>{/if}
						</button>
					{/each}
				</div>

				<div class="mb-4">
					<div class="mb-1 text-xs font-semibold text-muted-foreground">ПОСЕЛЕНИЕ</div>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftDistrict = '')}
					>
						<span>Все поселения</span>
						{#if !draftDistrict}<span class="text-primary">✓</span>{/if}
					</button>
					{#each districtOptions as d}
						<button
							class="flex w-full items-center justify-between py-2 text-left text-sm"
							onclick={() => (draftDistrict = d)}
						>
							<span>{d}</span>
							{#if draftDistrict === d}<span class="text-primary">✓</span>{/if}
						</button>
					{/each}
				</div>

				<div class="mb-4">
					<div class="mb-1 text-xs font-semibold text-muted-foreground">ПРОЧЕЕ</div>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftNoNedopusk = !draftNoNedopusk)}
						aria-pressed={draftNoNedopusk}
					>
						<span>Без недопуска</span>
						<span
							class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {draftNoNedopusk ? 'bg-[#85956e]' : 'bg-slate-300'}"
						>
							<span
								class="inline-block size-6 rounded-full bg-white shadow transition-transform {draftNoNedopusk ? 'translate-x-5' : 'translate-x-0.5'}"
							></span>
						</span>
					</button>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftOnlyInProgress = !draftOnlyInProgress)}
						aria-pressed={draftOnlyInProgress}
					>
						<span>Показать задания в работе</span>
						<span
							class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {draftOnlyInProgress ? 'bg-[#85956e]' : 'bg-slate-300'}"
						>
							<span
								class="inline-block size-6 rounded-full bg-white shadow transition-transform {draftOnlyInProgress ? 'translate-x-5' : 'translate-x-0.5'}"
							></span>
						</span>
					</button>
					<button
						class="flex w-full items-center justify-between py-2 text-left text-sm"
						onclick={() => (draftOnlySeasonal = !draftOnlySeasonal)}
						aria-pressed={draftOnlySeasonal}
					>
						<span>Сезонное использование</span>
						<span
							class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {draftOnlySeasonal ? 'bg-[#85956e]' : 'bg-slate-300'}"
						>
							<span
								class="inline-block size-6 rounded-full bg-white shadow transition-transform {draftOnlySeasonal ? 'translate-x-5' : 'translate-x-0.5'}"
							></span>
						</span>
					</button>
				</div>

				<div class="flex gap-2">
					<Button
						variant="outline"
						class="flex-1"
						onclick={() => {
							draftWork = '';
							draftDistrict = '';
							draftTag = '';
							draftNoNedopusk = false;
							draftOnlyInProgress = false;
							draftOnlySeasonal = false;
						}}
					>
						Сбросить
					</Button>
					<Button class="flex-1" onclick={applyFilters}>Применить</Button>
				</div>
			</div>
		</div>
	{/if}

	<button
		onclick={() => goto('/m/calendar')}
		aria-label="Календарь"
		class="fixed bottom-6 left-5 z-30 flex size-12 items-center justify-center rounded-lg text-white shadow-lg"
		style="background-color:#ae8d6e"
	>
		<CalendarDays class="size-6" />
	</button>
	<button
		onclick={() => goto('/m/map')}
		class="fixed bottom-6 right-5 z-30 flex items-center gap-2 rounded-full bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground shadow-lg"
	>
		<MapIcon class="size-5" /> Карта
	</button>
</div>

<style>
	.list-screen :global(.text-xs) {
		font-size: 0.8125rem;
	}
	.list-screen :global(.text-sm) {
		font-size: 0.9375rem;
	}
	.list-screen :global(.text-lg) {
		font-size: 1.1875rem;
	}
</style>
