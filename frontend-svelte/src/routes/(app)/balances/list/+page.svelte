<script lang="ts">
	import { onMount } from 'svelte';
	import { Card, CardContent } from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { toast } from '$lib/store/toast.svelte';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import ChevronsLeft from '@lucide/svelte/icons/chevrons-left';
	import ChevronsRight from '@lucide/svelte/icons/chevrons-right';
	import {
		balanceReestrUrl,
		fetchBalanceReestrs,
		fetchBalances,
		resetBalanceReestr,
		type BalanceRow,
		type BalanceReestrMeta
	} from '$lib/api/balances';

	type SortKey = 'eo_number' | 'grid' | 'executor' | 'act_date' | 'address' | 'task_report' | 'reestr_number' | 'reestr_date';

	let reestrs = $state<string[]>([]);
	let meta = $state<Record<string, BalanceReestrMeta>>({});
	let activeReestr = $state('');
	let rows = $state<BalanceRow[]>([]);
	let loading = $state(false);
	let selected = $state<Set<number>>(new Set());
	let expanded = $state<Set<number>>(new Set());
	let sortKey = $state<SortKey | null>(null);
	let sortDesc = $state(false);
	let page = $state(1);
	const pageSize = 50;

	const totalPages = $derived(Math.max(1, Math.ceil(rows.length / pageSize)));
	const allSelected = $derived(rows.length > 0 && selected.size === rows.length);

	function formatDate(value: string | null): string {
		if (!value) return '—';
		const parts = value.split('-');
		return parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : value;
	}

	function cellValue(row: BalanceRow, key: SortKey): string {
		const value = row[key];
		return value == null ? '' : String(value);
	}

	const sortedRows = $derived.by(() => {
		const list = [...rows];
		const key = sortKey;
		if (!key) return list;
		list.sort((a, b) => {
			const av = cellValue(a, key);
			const bv = cellValue(b, key);
			if (!av && !bv) return 0;
			if (!av) return 1;
			if (!bv) return -1;
			const cmp = key === 'eo_number' || key === 'reestr_number'
				? av.localeCompare(bv, 'ru', { numeric: true })
				: av.localeCompare(bv, 'ru');
			return sortDesc ? -cmp : cmp;
		});
		return list;
	});

	const paginatedRows = $derived(sortedRows.slice((page - 1) * pageSize, page * pageSize));

	const options = $derived.by(() => {
		const list = [];
		for (let i = 0; i < totalPages; i++) list.push(i + 1);
		if (list.length <= 7) return list;
		const set = new Set<number>([1, totalPages]);
		for (let i = page - 2; i <= page + 2; i++) {
			if (i >= 1 && i <= totalPages) set.add(i);
		}
		const sorted = [...set].sort((a, b) => a - b);
		const result: (number | '…')[] = [];
		let prev = 0;
		for (const n of sorted) {
			if (n - prev > 1) result.push('…');
			result.push(n);
			prev = n;
		}
		return result;
	});

	async function loadList(select?: string) {
		const data = await fetchBalanceReestrs();
		reestrs = data.reestrs;
		meta = data.meta;
		if (select) activeReestr = select;
		if (activeReestr && !reestrs.includes(activeReestr)) activeReestr = '';
		if (!activeReestr && reestrs.length > 0) activeReestr = reestrs[0];
		await loadRows();
	}

	async function loadRows() {
		if (!activeReestr) {
			rows = [];
			selected = new Set();
			return;
		}
		loading = true;
		try {
			const data = await fetchBalances({ reestr: activeReestr, page_size: 2000 });
			rows = data.rows;
			selected = new Set();
			expanded = new Set();
			page = 1;
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки реестра');
		} finally {
			loading = false;
		}
	}

	async function selectReestr(rn: string) {
		activeReestr = rn;
		await loadRows();
	}

	function toggle(id: number) {
		const next = new Set(selected);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selected = next;
	}

	function toggleAll() {
		selected = allSelected ? new Set() : new Set(rows.map((r) => r.id));
	}

	function toggleExpanded(id: number) {
		const next = new Set(expanded);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		expanded = next;
	}

	function setSort(key: SortKey) {
		if (sortKey === key) {
			if (sortDesc) {
				sortKey = null;
				sortDesc = false;
			} else {
				sortDesc = true;
			}
		} else {
			sortKey = key;
			sortDesc = false;
		}
		page = 1;
	}

	function sortIndicator(key: SortKey): string {
		if (sortKey !== key) return '';
		return sortDesc ? ' ↓' : ' ↑';
	}

	function goToPage(value: number) {
		if (value >= 1 && value <= totalPages) page = value;
	}

	async function removeFromReestr(row: BalanceRow) {
		if (!row.reestr_number) return;
		if (!confirm(`Удалить ${row.eo_number || 'строку'} из реестра?`)) return;
		try {
			await resetBalanceReestr([row.id]);
			toast('Удалено из реестра');
			await loadList();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		}
	}

	async function removeSelected() {
		if (selected.size === 0) return;
		if (!confirm(`Удалить из реестра выбранные строки (${selected.size})?`)) return;
		try {
			const res = await resetBalanceReestr([...selected]);
			toast(`Удалено из реестра: ${res.cleared}`);
			await loadList();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		}
	}

	async function resetReestr() {
		if (!activeReestr) return;
		const ids = rows.map((r) => r.id);
		if (ids.length === 0) return;
		if (!confirm(`Удалить весь реестр ${activeReestr} из всех строк?`)) return;
		try {
			const res = await resetBalanceReestr(ids);
			toast(`Очищено строк: ${res.cleared}`);
			activeReestr = '';
			await loadList();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка очистки реестра');
		}
	}

	onMount(() => loadList());
</script>

<div class="flex h-full flex-col p-4">
	<Card class="mb-3">
		<CardContent class="flex flex-wrap items-center gap-2 pt-4">
			<div class="flex max-w-full flex-wrap items-center gap-1">
				{#each reestrs as rn (rn)}
					<button
						type="button"
						class={activeReestr === rn
							? 'rounded bg-primary px-2 py-0.5 text-sm text-primary-foreground'
							: 'rounded bg-muted px-2 py-0.5 text-sm hover:bg-muted/70'}
						onclick={() => selectReestr(rn)}
					>
						{rn}
					</button>
				{/each}
				{#if reestrs.length === 0}
					<span class="text-sm text-muted-foreground">Реестров пока нет</span>
				{/if}
			</div>
			<div class="ml-auto flex flex-wrap items-center gap-2">
				<Button
					variant="outline"
					size="sm"
					disabled={!activeReestr}
					onclick={() => activeReestr && window.open(balanceReestrUrl(activeReestr), '_blank')}
				>
					Печать
				</Button>
				<Button variant="outline" size="sm" disabled={rows.length === 0} onclick={resetReestr}>
					Удалить весь реестр
				</Button>
				<Button variant="outline" size="sm" disabled={selected.size === 0} onclick={removeSelected}>
					Удалить из реестра
				</Button>
			</div>
		</CardContent>
		{#if activeReestr}
			<div class="px-4 pb-3 text-xs text-muted-foreground">
				{meta[activeReestr]?.department || '—'} / {meta[activeReestr]?.locale || '—'} /
				{meta[activeReestr]?.grid || '—'} / {meta[activeReestr]?.task_report || '—'} ·
				дата реестра {formatDate(meta[activeReestr]?.reestr_date ?? null)} · строк {rows.length}
			</div>
		{/if}
	</Card>

	<div class="min-h-0 flex-1 overflow-y-auto rounded-md border">
		<table class="w-full table-fixed text-sm">
			<colgroup>
				<col style="width: 4%" />
				<col style="width: 14%" />
				<col style="width: 6%" />
				<col style="width: 16%" />
				<col style="width: 8%" />
				<col style="width: 24%" />
				<col style="width: 12%" />
				<col style="width: 8%" />
				<col style="width: 8%" />
			</colgroup>
			<thead class="sticky top-0 z-10 bg-muted">
				<tr class="border-b text-left text-muted-foreground">
					<th class="p-2 text-center">
						<input type="checkbox" class="size-4" checked={allSelected} onchange={toggleAll} />
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('eo_number')}>
							Номер ЭО{sortIndicator('eo_number')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('grid')}>
							Филиал{sortIndicator('grid')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('executor')}>
							Исполнитель{sortIndicator('executor')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('act_date')}>
							Дата работ{sortIndicator('act_date')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('address')}>
							Адрес{sortIndicator('address')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('task_report')}>
							Вид работ{sortIndicator('task_report')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('reestr_number')}>
							Реестр{sortIndicator('reestr_number')}
						</button>
					</th>
					<th class="p-2">
						<button type="button" class="text-left hover:text-foreground" onclick={() => setSort('reestr_date')}>
							Дата реестра{sortIndicator('reestr_date')}
						</button>
					</th>
				</tr>
			</thead>
			<tbody>
				{#if loading}
					<tr><td colspan="9" class="p-6 text-center text-muted-foreground">Загрузка…</td></tr>
				{:else if paginatedRows.length === 0}
					<tr><td colspan="9" class="p-6 text-center text-muted-foreground">Нет строк</td></tr>
				{:else}
					{#each paginatedRows as row (row.id)}
						<tr
							class="cursor-pointer border-b align-top hover:bg-muted/40"
							onclick={() => toggleExpanded(row.id)}
						>
							<td class="p-2 text-center" onclick={(e) => e.stopPropagation()}>
								<input type="checkbox" class="size-4" checked={selected.has(row.id)} onchange={() => toggle(row.id)} />
							</td>
							<td class="truncate p-2" title={row.eo_number || ''}>{row.eo_number || '—'}</td>
							<td class="truncate p-2" title={row.grid || ''}>{row.grid || '—'}</td>
							<td class="truncate p-2" title={row.executor || ''}>{row.executor || '—'}</td>
							<td class="whitespace-nowrap p-2">{formatDate(row.act_date)}</td>
							<td class="truncate p-2" title={row.address || ''}>{row.address || '—'}</td>
							<td class="truncate p-2" title={row.task_report || ''}>{row.task_report || '—'}</td>
							<td class="truncate p-2" title={row.reestr_number || ''}>{row.reestr_number || '—'}</td>
							<td class="whitespace-nowrap p-2">{formatDate(row.reestr_date)}</td>
						</tr>
						{#if expanded.has(row.id)}
							<tr class="border-b bg-muted/30">
								<td colspan="9" class="px-4 py-2">
									<div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
										<span>№ маршрута: <b>{row.route_number || '—'}</b></span>
										<span>Соисполнитель: <b>{row.co_executors || '—'}</b></span>
										<span>Тип акта: <b>{row.act_type || '—'}</b></span>
										<span>Регион: <b>{row.region || '—'}</b></span>
										<span>Отчёт: <b>{row.report || '—'}</b></span>
										{#if row.reestr_number}
											<Button
												size="sm"
												variant="destructive"
												onclick={(e) => { e.stopPropagation(); removeFromReestr(row); }}
											>
												Удалить из реестра
											</Button>
										{/if}
									</div>
								</td>
							</tr>
						{/if}
					{/each}
				{/if}
			</tbody>
		</table>
	</div>

	<div class="flex flex-wrap items-center justify-between gap-3 pt-3">
		<span class="text-sm text-muted-foreground">
			Всего: {rows.length.toLocaleString('ru-RU')}
			{#if selected.size > 0}
				· Выбрано: {selected.size}
			{/if}
		</span>
		<div class="flex flex-wrap items-center gap-1">
			<Button variant="outline" size="sm" disabled={page <= 1} onclick={() => goToPage(1)} aria-label="Первая страница">
				<ChevronsLeft class="size-4" />
			</Button>
			<Button variant="outline" size="sm" disabled={page <= 1} onclick={() => goToPage(page - 1)} aria-label="Назад">
				<ChevronLeft class="size-4" />
			</Button>
			{#each options as item, i (i)}
				{#if item === '…'}
					<span class="px-1 text-sm text-muted-foreground">…</span>
				{:else}
					<Button variant={item === page ? 'default' : 'outline'} size="sm" onclick={() => goToPage(item)}>
						{item}
					</Button>
				{/if}
			{/each}
			<Button variant="outline" size="sm" disabled={page >= totalPages} onclick={() => goToPage(page + 1)} aria-label="Вперёд">
				<ChevronRight class="size-4" />
			</Button>
			<Button variant="outline" size="sm" disabled={page >= totalPages} onclick={() => goToPage(totalPages)} aria-label="Последняя страница">
				<ChevronsRight class="size-4" />
			</Button>
		</div>
	</div>
</div>
