<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { toast } from '$lib/store/toast.svelte';
	import { auth } from '$lib/store/auth.svelte';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import ChevronsLeft from '@lucide/svelte/icons/chevrons-left';
	import ChevronsRight from '@lucide/svelte/icons/chevrons-right';
	import {
		createBalanceReestr,
		fetchBalances,
		resetBalanceReestr,
		sendBalancesToReport,
		type BalanceFilters,
		type BalanceRow
	} from '$lib/api/balances';

	type SortKey = 'eo_number' | 'grid' | 'executor' | 'act_date' | 'address' | 'task_report' | 'reestr_number' | 'reestr_date';

	let rows = $state<BalanceRow[]>([]);
	let total = $state(0);
	let loading = $state(false);
	let search = $state('');
	let branchFilter = $state('');
	let executorFilter = $state('');
	let workFilter = $state('');
	let reportFilter = $state('');
	let departmentFilter = $state('');
	let filters = $state<BalanceFilters>({
		branches: [],
		executors: [],
		works: [],
		reports: [],
		departments: []
	});
	let selected = $state<Set<number>>(new Set());
	let expanded = $state<Set<number>>(new Set());
	let creating = $state(false);
	let reporting = $state(false);
	let searchTimer: ReturnType<typeof setTimeout> | undefined;
	let sortKey = $state<SortKey | null>(null);
	let sortDesc = $state(false);
	let page = $state(1);
	let pageSize = $state(50);

	const isAdmin = $derived(auth.user?.role === 'администратор');
	const isAdminOrSpecialist = $derived(
		auth.user?.role === 'администратор' || auth.user?.role === 'специалист'
	);

	const totalPages = $derived(Math.max(1, Math.ceil(rows.length / pageSize)));
	const allSelected = $derived(rows.length > 0 && selected.size === rows.length);

	$effect(() => {
		if (page > totalPages) page = totalPages;
	});
	const selectedRows = $derived(rows.filter((r) => selected.has(r.id)));
	const registryTargets = $derived(selectedRows.filter((r) => !r.reestr_number));
	const reportTargets = $derived(selectedRows.filter((r) => r.reestr_number && !r.report));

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

	async function load(resetPage = true) {
		loading = true;
		try {
			const data = await fetchBalances({
				search: search.trim(),
				branch: branchFilter,
				executor: executorFilter,
				work: workFilter,
				report: reportFilter,
				department: departmentFilter,
				page_size: 2000
			});
			rows = data.rows;
			total = data.total;
			filters = data.filters;
			selected = new Set();
			if (resetPage) page = 1;
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки Балансов');
		} finally {
			loading = false;
		}
	}

	function onSearchInput() {
		if (searchTimer) clearTimeout(searchTimer);
		searchTimer = setTimeout(() => void load(), 250);
	}

	function onFilterChange() {
		selected = new Set();
		void load();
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

	async function createReestrs() {
		if (registryTargets.length === 0) return;
		creating = true;
		try {
			const res = await createBalanceReestr(registryTargets.map((r) => r.id));
			const names = res.reestrs.map((r) => `${r.reestr_number} (${r.count})`).join(', ');
			toast(`${names || 'Реестры созданы'}${res.skipped ? `, пропущено: ${res.skipped}` : ''}`);
			await load(false);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка создания реестра');
		} finally {
			creating = false;
		}
	}

	async function sendToReport() {
		const ids = reportTargets.map((r) => r.id);
		if (ids.length === 0) return;
		reporting = true;
		try {
			const res = await sendBalancesToReport(ids);
			toast(`В отчёт: ${res.updated}${res.skipped ? `, пропущено: ${res.skipped}` : ''} (${res.period})`);
			selected = new Set();
			await load(false);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отправки в отчёт');
		} finally {
			reporting = false;
		}
	}

	async function removeFromReestr(row: BalanceRow) {
		if (!row.reestr_number) return;
		if (!confirm(`Удалить ${row.eo_number || 'задание'} из реестра?`)) return;
		try {
			await resetBalanceReestr([row.id]);
			toast('Удалено из реестра');
			selected = new Set([...selected].filter((id) => id !== row.id));
			await load(false);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		}
	}

	onMount(() => void load());
</script>

<div class="flex h-full flex-col p-4">
	<div class="mb-3 flex flex-wrap items-center gap-2">
		<Input
			class="w-[260px]"
			placeholder="Номер ЭО, исполнитель, адрес…"
			bind:value={search}
			oninput={onSearchInput}
		/>
		<select
			class="h-9 rounded-md border border-input bg-background px-2 text-sm"
			bind:value={branchFilter}
			onchange={onFilterChange}
		>
			<option value="">Все филиалы</option>
			{#each filters.branches as value}
				<option value={value}>{value}</option>
			{/each}
		</select>
		<select
			class="h-9 max-w-64 rounded-md border border-input bg-background px-2 text-sm"
			bind:value={executorFilter}
			onchange={onFilterChange}
		>
			<option value="">Все исполнители</option>
			{#each filters.executors as value}
				<option value={value}>{value}</option>
			{/each}
		</select>
		<select
			class="h-9 max-w-64 rounded-md border border-input bg-background px-2 text-sm"
			bind:value={workFilter}
			onchange={onFilterChange}
		>
			<option value="">Все виды работ</option>
			{#each filters.works as value}
				<option value={value}>{value}</option>
			{/each}
		</select>
		{#if isAdminOrSpecialist}
			<select
				class="h-9 max-w-56 rounded-md border border-input bg-background px-2 text-sm"
				bind:value={reportFilter}
				onchange={onFilterChange}
			>
				<option value="">Все отчёты</option>
				{#each filters.reports as value}
					<option value={value}>{value}</option>
				{/each}
				<option value="__none__">Без отчёта</option>
			</select>
			<select
				class="h-9 max-w-64 rounded-md border border-input bg-background px-2 text-sm"
				bind:value={departmentFilter}
				onchange={onFilterChange}
			>
				<option value="">Все отделения</option>
				{#each filters.departments as value}
					<option value={value}>{value}</option>
				{/each}
			</select>
		{/if}
		<div class="ml-auto flex flex-wrap items-center gap-2">
			<Button size="sm" disabled={registryTargets.length === 0 || creating} onclick={createReestrs}>
				{creating ? 'Формируем…' : 'В реестр'}
			</Button>
			{#if isAdmin}
				<Button
					size="sm"
					variant="outline"
					disabled={reportTargets.length === 0 || reporting}
					onclick={sendToReport}
				>
					{reporting ? 'Отправляем…' : 'В отчёт'}
				</Button>
			{/if}
		</div>
	</div>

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
					<tr><td colspan="9" class="p-6 text-center text-muted-foreground">Нет данных</td></tr>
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
			Всего: {total.toLocaleString('ru-RU')}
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
