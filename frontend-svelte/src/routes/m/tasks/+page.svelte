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
	import UserCheck from '@lucide/svelte/icons/user-check';
	import ClipboardList from '@lucide/svelte/icons/clipboard-list';
	import MapPin from '@lucide/svelte/icons/map-pin';
	import Clock from '@lucide/svelte/icons/clock';
	import X from '@lucide/svelte/icons/x';

	let tasks = $state<MobileTask[]>([]);
	let unfinishedReports = $state<string[]>([]);
	let loading = $state(true);
	let error = $state('');
	let offline = $state(false);

	// Прототип новой карточки (только если сборка с VITE_NEW_TASK_CARD=1).
	const newTaskCard = import.meta.env.VITE_NEW_TASK_CARD === '1';
	let refreshing = $state(false);
	let search = $state('');

	// Боковая панель фильтров.
	const SIDE_WORK_OPTIONS = ['Проверка', 'Инструментальная проверка', 'Допуск'];
	const SIDE_WORK_LABELS: Record<string, string> = {
		'Проверка': 'Проверка',
		'Инструментальная проверка': 'Инструменталка',
		'Допуск': 'Допуск'
	};
	type SideNedopusk = 'all' | 'without' | 'only';
	let sideFilterOpen = $state(false);
	let sideAssigned = $state<'all' | 'assigned'>('all');
	let sideWork = $state('');
	let sideTag = $state('');
	let sideDistrict = $state('');
	let sideNedopusk = $state<SideNedopusk>('all');
	let sideHandleStartX = 0;
	let sideHandleTracking = $state(false);

	function refreshUnfinishedReports() {
		unfinishedReports = unfinishedReportTaskNumbers();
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
	const DEMO_PLANNED_AT = '2026-12-23 12:00';
	const DEMO_PLANNED_END = '2026-12-23 13:00';

	function taskPlannedAt(t: MobileTask): string | null {
		return t.planned_at ?? (!!demoPlannedTask && t.task_number === demoPlannedTask ? DEMO_PLANNED_AT : null);
	}

	function taskPlannedEnd(t: MobileTask): string | null {
		return t.planned_end ?? (!!demoPlannedTask && t.task_number === demoPlannedTask ? DEMO_PLANNED_END : null);
	}

	function isTaskPlanned(t: MobileTask): boolean {
		return !!taskPlannedAt(t);
	}

	function formatSlotTime(start: string | null, _end: string | null): string {
		if (!start) return '';
		return `${start.slice(11, 13)} часов`;
	}

	function sideWorkMatches(workType: string | null | undefined, filter: string): boolean {
		const wt = (workType ?? '').toLowerCase();
		if (filter === 'Проверка') return wt === 'проверка';
		if (filter === 'Инструментальная проверка') return wt.includes('инструменталь');
		if (filter === 'Допуск') return wt.includes('допуск');
		return true;
	}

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
	const sideFilterChips = $derived.by(() => {
		const chips: { key: string; label: string }[] = [];
		if (sideAssigned === 'assigned') chips.push({ key: 'assigned', label: 'Назначено' });
		if (sideWork) {
			chips.push({ key: 'work', label: `Поручение: ${SIDE_WORK_LABELS[sideWork] ?? sideWork}` });
		}
		if (sideTag) chips.push({ key: 'tag', label: `Тэги: ${sideTag}` });
		if (sideDistrict) chips.push({ key: 'district', label: `Поселение: ${sideDistrict}` });
		if (sideNedopusk === 'without') chips.push({ key: 'nedopusk', label: 'Недопуск: Без недопуска' });
		if (sideNedopusk === 'only') chips.push({ key: 'nedopusk', label: 'Недопуск: Одни недопуски' });
		return chips;
	});

	function clearSideChip(key: string) {
		if (key === 'all') {
			clearSideFilters();
			return;
		}
		if (key === 'assigned') sideAssigned = 'all';
		if (key === 'work') sideWork = '';
		if (key === 'tag') sideTag = '';
		if (key === 'district') sideDistrict = '';
		if (key === 'nedopusk') sideNedopusk = 'all';
	}

	function nextSideOption(current: string, options: string[]): string {
		return options[(options.indexOf(current) + 1) % options.length];
	}

	function cycleSideWork() {
		sideWork = nextSideOption(sideWork, ['', ...SIDE_WORK_OPTIONS]);
	}

	function cycleSideTag() {
		sideTag = nextSideOption(sideTag, ['', ...tagOptions]);
	}

	function cycleSideDistrict() {
		sideDistrict = nextSideOption(sideDistrict, ['', ...districtOptions]);
	}

	function cycleSideNedopusk() {
		sideNedopusk = sideNedopusk === 'all' ? 'without' : sideNedopusk === 'without' ? 'only' : 'all';
	}

	function clearSideFilters() {
		sideAssigned = 'all';
		sideWork = '';
		sideTag = '';
		sideDistrict = '';
		sideNedopusk = 'all';
	}

	function startSideHandleDrag(e: PointerEvent) {
		sideHandleTracking = true;
		sideHandleStartX = e.clientX;
		try {
			(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
		} catch {
			/* без capture drag всё равно обработается */
		}
	}

	function moveSideHandleDrag(e: PointerEvent) {
		if (!sideHandleTracking) return;
		if (sideHandleStartX - e.clientX >= 20) {
			sideFilterOpen = true;
			sideHandleTracking = false;
		}
	}

	function endSideHandleDrag() {
		sideHandleTracking = false;
	}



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

	// Для показа на эмуляторе: если в данных ещё нет согласованного времени,
	// временно подсвечиваем первую карточку в отсортированном списке.
	const demoPlannedTask = $derived.by(() => {
		if (visibleTasks.some((t) => !!t.planned_at)) return null;
		return [...visibleTasks].sort(cmpAddress)[0]?.task_number ?? null;
	});

	const filtered = $derived.by(() => {
		const q = search.trim().toLowerCase();
		const arr = visibleTasks.filter((t) => {
			if (sideAssigned === 'assigned' && !isTaskPlanned(t)) return false;
			if (sideWork && !sideWorkMatches(t.work_type, sideWork)) return false;
			if (sideTag && !(t.tags ?? []).includes(sideTag)) return false;
			if (sideDistrict && t.admin_district !== sideDistrict) return false;
			if (sideNedopusk === 'without' && (t.nedopusk_count ?? 0) > 0) return false;
			if (sideNedopusk === 'only' && (t.nedopusk_count ?? 0) === 0) return false;
			if (!q) return true;
			return [t.address, t.task_number, t.energy_object_code, t.meter_serial]
				.filter(Boolean)
				.join(' ')
				.toLowerCase()
				.includes(q);
		});
		if (sideAssigned === 'assigned') {
			// «Назначено»: сначала ближайшие согласованные проверки.
			return arr.sort((a, b) => {
				const pa = taskPlannedAt(a) ?? '';
				const pb = taskPlannedAt(b) ?? '';
				const byPlanned = pa.localeCompare(pb);
				return byPlanned !== 0 ? byPlanned : cmpAddress(a, b);
			});
		}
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
			<span class="ml-1 rounded-full bg-primary/10 px-2 py-0.5 text-sm text-primary">{filtered.length}</span>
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

	{#if sideFilterChips.length > 0}
		<div class="mb-3 flex flex-wrap items-center gap-2">
			{#each sideFilterChips as chip (chip.key)}
				<div class="inline-flex items-center gap-2 rounded-full border bg-card py-1.5 pl-4 pr-3 text-sm shadow-sm">
					<span>{chip.label}</span>
					<button
						type="button"
						class="shrink-0 rounded-full p-0.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
						aria-label={`Очистить фильтр ${chip.label}`}
						onclick={() => clearSideChip(chip.key)}
					>
						<X class="size-3.5" />
					</button>
				</div>
			{/each}
		</div>
	{/if}

	<div class="sticky top-0 z-20 -mx-4 mb-3 border-b bg-background/95 px-4 pb-2 pt-2 backdrop-blur">
		<div class="flex gap-2">
			<input
				class="min-w-0 flex-1 rounded-md border bg-background p-2 text-sm"
				placeholder="Адрес, № задания, № ЭО, № ПУ"
				bind:value={search}
			/>
			<button
				onclick={() => (search = '')}
				class="rounded-md border px-3 text-sm font-medium disabled:opacity-50"
				disabled={!search.trim()}
			>
				Очистить
			</button>
		</div>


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
				{@const plannedAt = taskPlannedAt(t)}
				{@const plannedEnd = taskPlannedEnd(t)}
				{@const displayDate = plannedAt ? plannedAt.slice(0, 10) : t.due_date}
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
					class={`cursor-pointer rounded-lg border p-3 transition-colors hover:bg-accent ${isTaskPlanned(t) ? 'bg-[#fee4c3]' : 'bg-card'}`}
				>
					<div class="flex flex-wrap items-center gap-1.5">
						{#if displayDate}
							<span
								class="inline-flex h-6 items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[12px] font-medium leading-none text-amber-700"
							>
								<CalendarDays class="size-3 text-[#ae8d6e]" /> {formatShortDue(displayDate)}
							</span>
						{/if}
						{#if plannedAt}
							<span
								class="inline-flex h-6 items-center gap-1 rounded-full bg-sky-50 px-2 py-0.5 text-[12px] font-medium leading-none text-sky-700"
								title="Согласованное время проверки"
							>
								<Clock class="size-3" /> {formatSlotTime(plannedAt, plannedEnd)}
							</span>
						{/if}
						<span class="inline-flex h-6 items-center rounded-full border border-[#85956e] bg-[#85956e] px-2 py-0.5 text-[12px] font-semibold leading-none text-white">
							{t.customer || 'РЛЭ'}
						</span>
						{#each t.tags ?? [] as tag (tag)}
							<span class="inline-flex h-6 items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] leading-none {tagTone(tag)}">
								<TagIcon class="size-3 text-[#8f8740]" /> {tag}
							</span>
						{/each}
						{#if unfinishedReports.includes(t.task_number)}
							<span
								title="Начатый отчёт не завершён"
								class="inline-flex h-6 items-center justify-center rounded-full bg-blue-500 px-2 py-0.5 text-[12px] font-bold leading-none text-white"
							>Р</span>
						{/if}
						{#if isSeasonalTask(t)}
							<span
								title="Сезонное использование"
								class="inline-flex h-6 items-center justify-center rounded-full bg-violet-600 px-2 py-0.5 text-[12px] font-bold leading-none text-white"
							>С</span>
						{/if}
					</div>
					<div class="mt-2 flex min-w-0 flex-wrap items-center gap-1.5 border-t pt-2">
						<span class="inline-flex h-6 shrink-0 items-center rounded-full bg-muted px-2 py-0.5 text-[12px] leading-none text-muted-foreground">
							{t.task_number}
						</span>
						<span class="min-w-0 text-[15px] font-semibold">{displayWorkType(t.work_type)}</span>
						{#if t.nedopusk_count > 0}
							<span class="ml-auto inline-flex h-6 shrink-0 items-center justify-center rounded-full border border-[#ae8d6e] bg-[#ae8d6e]/15 px-2 py-0.5 text-[12px] font-bold leading-none text-[#8a5f3a]">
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

	<button
		type="button"
		class="fixed right-8 top-1/2 z-30 flex h-[150px] w-3 -translate-y-1/2 touch-none items-center justify-center rounded-full border border-primary/40 bg-primary/80 text-primary-foreground shadow-md"
		aria-label="Открыть панель фильтров"
		aria-expanded={sideFilterOpen}
		onpointerdown={startSideHandleDrag}
		onpointermove={moveSideHandleDrag}
		onpointerup={endSideHandleDrag}
		onpointercancel={endSideHandleDrag}
		onclick={() => (sideFilterOpen = true)}
	>
		<span class="h-8 w-1 rounded-full bg-white/80"></span>
	</button>

	{#if sideFilterOpen}
		<button
			type="button"
			class="fixed inset-0 z-[2050] bg-black/30"
			aria-label="Закрыть панель фильтров"
			onclick={() => (sideFilterOpen = false)}
		></button>
	{/if}

	<aside
		class={`fixed right-0 top-0 z-[2100] flex h-full w-[120px] flex-col border-l bg-background shadow-2xl transition-transform duration-200 ${sideFilterOpen ? 'translate-x-0' : 'translate-x-full'}`}
		aria-hidden={!sideFilterOpen}
		aria-label="Фильтры"
	>
		<div class="flex items-center justify-center border-b px-[15px] pt-[22px] pb-3">
			<span class="text-base font-semibold leading-5">Фильтры</span>
		</div>
		<div class="flex-1 overflow-y-auto p-[15px]">
			<div class="flex flex-col items-center gap-[15px]">
				<button
					type="button"
					class={`flex size-[90px] flex-col items-center justify-center gap-1.5 rounded-xl border px-2 text-center text-[11px] font-medium leading-none transition ${sideAssigned === 'assigned' ? 'border-primary bg-primary/10 text-primary' : 'bg-card'}`}
					onclick={() => (sideAssigned = sideAssigned === 'all' ? 'assigned' : 'all')}
				>
					<UserCheck class="size-6" />
					<span>Назначено</span>
				</button>
				<button
					type="button"
					class={`flex size-[90px] flex-col items-center justify-center gap-1.5 rounded-xl border px-2 text-center text-[11px] font-medium leading-none transition ${sideWork ? 'border-primary bg-primary/10 text-primary' : 'bg-card'}`}
					onclick={cycleSideWork}
				>
					<ClipboardList class="size-6" />
					<span>Поручение</span>
				</button>
				<button
					type="button"
					class={`flex size-[90px] flex-col items-center justify-center gap-1.5 rounded-xl border px-2 text-center text-[11px] font-medium leading-none transition ${sideTag ? 'border-primary bg-primary/10 text-primary' : 'bg-card'}`}
					onclick={cycleSideTag}
				>
					<TagIcon class="size-6" />
					<span>Тэги</span>
				</button>
				<button
					type="button"
					class={`flex size-[90px] flex-col items-center justify-center gap-1.5 rounded-xl border px-2 text-center text-[11px] font-medium leading-none transition ${sideDistrict ? 'border-primary bg-primary/10 text-primary' : 'bg-card'}`}
					onclick={cycleSideDistrict}
				>
					<MapPin class="size-6" />
					<span>Поселение</span>
				</button>
				<button
					type="button"
					class={`flex size-[90px] flex-col items-center justify-center gap-1.5 rounded-xl border px-2 text-center text-[11px] font-medium leading-none transition ${sideNedopusk !== 'all' ? 'border-primary bg-primary/10 text-primary' : 'bg-card'}`}
					onclick={cycleSideNedopusk}
				>
					<Ban class="size-6" />
					<span>Недопуск</span>
				</button>
			</div>
		</div>
	</aside>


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
