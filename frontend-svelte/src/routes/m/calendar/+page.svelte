<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount, tick } from 'svelte';
	import { getToken } from '$lib/mobile/auth.svelte';
	import { getDoneTasks, getStats } from '$lib/mobile/doneCache';
	import { displayWorkType } from '$lib/mobile/worktype';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';

	const MONTHS = [
		'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
		'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'
	];
	const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

	const now = new Date();
	let viewYear = $state(now.getFullYear());
	let viewMonth = $state(now.getMonth());
	let selectedDay = $state<string | null>(null);
	let showDayList = $state(false);

	function isRecentDay(k: string): boolean {
		const t = dayKey(now.getFullYear(), now.getMonth(), now.getDate());
		const y = new Date(now);
		y.setDate(y.getDate() - 1);
		const yk = dayKey(y.getFullYear(), y.getMonth(), y.getDate());
		return k === t || k === yk;
	}

	function dayKey(y: number, m: number, d: number): string {
		const mm = String(m + 1).padStart(2, '0');
		const dd = String(d).padStart(2, '0');
		return `${y}-${mm}-${dd}`;
	}

	function fmtKey(k: string): string {
		const [y, m, d] = k.split('-');
		return `${d}.${m}.${y}`;
	}

	const stats = $derived(getStats());

	// Дни текущего месяца (включая хвосты соседних месяцев до полной недели).
	const cells = $derived.by(() => {
		const first = new Date(viewYear, viewMonth, 1);
		const monday = first.getDay() === 0 ? 6 : first.getDay() - 1; // 0 = Пн
		const start = new Date(viewYear, viewMonth, 1 - monday);
		const arr: { key: string; day: number; inMonth: boolean }[] = [];
		const d = new Date(start);
		for (let i = 0; i < 42; i++) {
			arr.push({
				key: dayKey(d.getFullYear(), d.getMonth(), d.getDate()),
				day: d.getDate(),
				inMonth: d.getMonth() === viewMonth
			});
			d.setDate(d.getDate() + 1);
		}
		return arr;
	});

	const monthTotals = $derived.by(() => {
		let count = 0;
		let minutes = 0;
		for (const c of cells) {
			const s = stats[c.key];
			if (c.inMonth && s) {
				count += s.count;
				minutes += s.minutes;
			}
		}
		return { count, minutes };
	});

	const doneTasks = $derived(getDoneTasks());
	const dayTasks = $derived(
		selectedDay
			? doneTasks.filter((d) => d.completed_at.slice(0, 10) === selectedDay)
			: []
	);

	function prevMonth() {
		viewMonth -= 1;
		if (viewMonth < 0) { viewMonth = 11; viewYear -= 1; }
		selectedDay = null;
		showDayList = false;
	}

	function nextMonth() {
		viewMonth += 1;
		if (viewMonth > 11) { viewMonth = 0; viewYear += 1; }
		selectedDay = null;
		showDayList = false;
	}

	function isToday(k: string): boolean {
		return k === dayKey(now.getFullYear(), now.getMonth(), now.getDate());
	}

	onMount(async () => {
		const day = page.url.searchParams.get('day');
		const reports = page.url.searchParams.get('reports') === '1';
		if (day) {
			const parts = day.split('-').map(Number);
			if (parts.length === 3 && parts.every((n) => Number.isFinite(n))) {
				viewYear = parts[0];
				viewMonth = parts[1] - 1;
				selectedDay = day;
				showDayList = reports;
			}
		}
		if (reports) {
			await tick();
			setTimeout(() => document.getElementById('day-reports')?.scrollIntoView({ block: 'start' }), 100);
		}
	});
</script>

<div class="p-4 pb-24">
	<div class="mb-4 flex items-center gap-2">
		<h1 class="text-lg font-semibold">Календарь</h1>
	</div>

	<div class="mb-3 flex items-center justify-between">
		<button class="rounded-md border px-2 py-1" onclick={prevMonth} aria-label="Предыдущий месяц">
			<ChevronLeft class="size-5" />
		</button>
		<div class="text-base font-semibold">{MONTHS[viewMonth]} {viewYear}</div>
		<button class="rounded-md border px-2 py-1" onclick={nextMonth} aria-label="Следующий месяц">
			<ChevronRight class="size-5" />
		</button>
	</div>

	<div class="mb-3 flex items-center justify-between rounded-lg border px-3 py-2 text-sm">
		<span class="text-muted-foreground">Успешных проверок</span>
		<span class="font-semibold">{monthTotals.count}</span>
		<span class="text-muted-foreground">Норматив</span>
		<span class="font-semibold">{Math.round(monthTotals.minutes)} мин</span>
	</div>

	<div class="mb-1 grid grid-cols-7 gap-1 text-center text-xs font-semibold text-muted-foreground">
		{#each WEEKDAYS as w}
			<span>{w}</span>
		{/each}
	</div>
	<div class="grid grid-cols-7 gap-1">
		{#each cells as c (c.key)}
			{@const s = stats[c.key]}
			<button
				class="relative flex h-14 flex-col items-center justify-center rounded-md border text-sm {c.inMonth ? 'bg-card' : 'bg-muted/40 text-muted-foreground'} {isToday(c.key) ? 'border-[#85956e]' : ''} {selectedDay === c.key ? 'ring-2 ring-[#85956e]' : ''}"
				onclick={() => {
					selectedDay = c.key;
					showDayList = false;
				}}
			>
				<span>{c.day}</span>
				{#if s?.count}
					<span class="absolute bottom-1 right-1 flex size-4 items-center justify-center rounded-full text-[10px] font-semibold text-white" style="background-color:#ae8d6e">
						{s.count}
					</span>
				{/if}
			</button>
		{/each}
	</div>

	{#if selectedDay}
		{@const s = stats[selectedDay]}
		<div class="mt-4 flex h-14 items-center justify-between gap-3 rounded-lg border border-blue-300 bg-blue-50 px-3">
			<span class="text-sm font-semibold">Успешных: {s?.count ?? 0}</span>
			<span class="text-xs text-muted-foreground">Норматив: {Math.round(s?.minutes ?? 0)} мин</span>
		</div>
		{#if isRecentDay(selectedDay)}
			<button
				class="mt-2 h-14 w-full rounded-md bg-orange-500 px-4 text-sm font-medium text-white"
				onclick={() => (showDayList = !showDayList)}
			>
				Посмотреть отчёты по заданиям дня
			</button>
		{/if}
		{#if showDayList}
			<div id="day-reports">
				{#if dayTasks.length === 0}
					<p class="mt-2 text-xs text-muted-foreground">Нет выполненных за этот день.</p>
				{:else}
					<div class="mt-2 space-y-2">
						{#each dayTasks as d (d.task_number)}
							<button
								class="w-full cursor-pointer rounded-lg border bg-card p-3 text-left"
								onclick={() => goto(`/m/report/${encodeURIComponent(d.task_number)}`)}
							>
								<div class="flex items-center gap-1.5">
									<span class="rounded-full bg-muted px-2 py-0.5 text-[12px] text-muted-foreground">{d.task_number}</span>
									<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2 py-0.5 text-[12px] font-semibold text-white">{d.task.customer || 'РЛЭ'}</span>
									{#if d.actPhotoMissing}
										<span class="rounded-full bg-orange-500 px-2 py-0.5 text-[12px] font-bold text-white">А</span>
									{/if}
								</div>
								<div class="mt-1 text-sm font-semibold">{displayWorkType(d.task.work_type)}</div>
								<div class="text-xs text-muted-foreground">{d.task.subscriber_name || '—'}</div>
								<div class="text-xs text-muted-foreground">{d.task.address || '—'}</div>
							</button>
						{/each}
					</div>
				{/if}
			</div>
		{/if}
	{/if}
</div>

<button
	class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
	onclick={() => goto('/m/tasks')}
>
	<ChevronLeft class="size-4" /> Назад
</button>
