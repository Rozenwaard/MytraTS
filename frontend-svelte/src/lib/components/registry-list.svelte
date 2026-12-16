<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { toStore, fromStore } from 'svelte/store';
	import { queryClient } from '$lib/query';
	import {
		fetchRksExecution,
		fetchRksReestrList,
		resetRksReestr,
		assignmentLabel,
		type RksTask
	} from '$lib/api/rks';
	import {
		fetchOwnExecution,
		fetchOwnReestrList,
		resetOwnReestr
	} from '$lib/api/owntask';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { Skeleton } from '$lib/components/ui/skeleton';
	import {
		Table,
		TableBody,
		TableCell,
		TableHead,
		TableHeader,
		TableRow
	} from '$lib/components/ui/table';
	import { toast } from '$lib/store/toast.svelte';

	let { source }: { source: 'rks' | 'own' } = $props();

	type ReestrMeta = {
		task_report?: string | null;
		customer?: string | null;
		assignee?: string | null;
		reestr_date?: string | null;
		count?: number;
	};
	type ReestrList = { reestrs: string[]; meta: Record<string, ReestrMeta> };

	const listQuery = createQuery<ReestrList>(
		toStore(() => ({
			queryKey: [`${source}-reestr-list`],
			queryFn: () => (source === 'rks' ? fetchRksReestrList() : fetchOwnReestrList())
		}))
	);
	const listResult = fromStore(listQuery);
	const reestrs = $derived(listResult.current.data?.reestrs ?? []);
	const meta = $derived(listResult.current.data?.meta ?? {});

	let selectedReestr = $state('');
	let searchQ = $state('');
	let selected = $state<Set<string>>(new Set());
	let resetBusy = $state(false);

	$effect(() => {
		if (reestrs.length > 0 && (!selectedReestr || !reestrs.includes(selectedReestr))) {
			selectedReestr = reestrs[0];
		}
	});

	async function fetchAllOwnRows(reestr: string): Promise<RksTask[]> {
		const pageSize = 200;
		const all: RksTask[] = [];
		let page = 1;
		let total = 0;
		do {
			const res = await fetchOwnExecution({
				reestr,
				page,
				page_size: pageSize,
				sort: 'task_number',
				dir: 'asc'
			});
			all.push(...res.rows);
			total = res.total;
			page += 1;
		} while (all.length < total && page <= 100);
		return all;
	}

	const rowsQuery = createQuery<{ rows: RksTask[] }>(
		toStore(() => ({
			queryKey: ['reestr-rows', source, selectedReestr],
			enabled: Boolean(selectedReestr),
			queryFn: async () => {
				if (!selectedReestr) return { rows: [] };
				if (source === 'rks') return fetchRksExecution({ reestr: selectedReestr });
				return { rows: await fetchAllOwnRows(selectedReestr) };
			}
		}))
	);
	const rowsResult = fromStore(rowsQuery);
	const rows = $derived(rowsResult.current.data?.rows ?? []);
	const rowsLoading = $derived(rowsResult.current.isPending);

	const activeMeta = $derived(meta[selectedReestr]);
	const filteredRows = $derived.by(() => {
		const q = searchQ.trim().toLowerCase();
		if (!q) return rows;
		return rows.filter((row) =>
			[row.task_number, row.personal_account, row.subscriber_name, row.address, row.executor]
				.filter(Boolean)
				.some((v) => String(v).toLowerCase().includes(q))
		);
	});
	const allSelected = $derived(
		filteredRows.length > 0 && filteredRows.every((r) => selected.has(r.task_number ?? ''))
	);

	function selectReestr(rn: string) {
		selectedReestr = rn;
		searchQ = '';
		selected = new Set();
	}

	function toggleSelected(id: string) {
		const next = new Set(selected);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selected = next;
	}

	function toggleAll() {
		if (allSelected) selected = new Set();
		else selected = new Set(filteredRows.map((r) => r.task_number ?? '').filter(Boolean));
	}

	function printReestr() {
		if (!selectedReestr) return;
		const url = source === 'rks'
			? `/api/rks/download-reestr/${encodeURIComponent(selectedReestr)}`
			: `/api/owntask/execution/download-reestr/${encodeURIComponent(selectedReestr)}`;
		window.open(url, '_blank');
	}

	async function resetSelected() {
		if (selected.size === 0) return;
		resetBusy = true;
		try {
			const tns = [...selected];
			const res = source === 'rks' ? await resetRksReestr(tns) : await resetOwnReestr(tns);
			toast(`Удалено из реестра: ${res.cleared}`);
			selected = new Set();
			await Promise.all([
				queryClient.invalidateQueries({ queryKey: [`${source}-reestr-list`] }),
				queryClient.invalidateQueries({ queryKey: ['reestr-rows', source, selectedReestr] })
			]);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		} finally {
			resetBusy = false;
		}
	}

	const COLUMNS: { key: keyof RksTask; header: string }[] = [
		{ key: 'task_number', header: 'Задание' },
		{ key: 'customer', header: 'Заказчик' },
		{ key: 'work_type_in_task', header: 'Поручение' },
		{ key: 'personal_account', header: 'Номер ТУ' },
		{ key: 'address', header: 'Адрес' },
		{ key: 'executor', header: 'Исполнитель' },
		{ key: 'done_day', header: 'Дата' },
		{ key: 'status', header: 'Статус' },
		{ key: 'reestr_number', header: 'Реестр' },
		{ key: 'norm', header: 'Норматив' }
	];
</script>

<div class="flex h-full flex-col gap-3 p-3">
	<div class="shrink-0 space-y-2">
		{#if reestrs.length > 0}
			<div class="flex flex-wrap gap-2">
				{#each reestrs as rn (rn)}
					<button
						class={selectedReestr === rn
							? 'rounded bg-primary px-2 py-0.5 text-sm text-primary-foreground'
							: 'rounded bg-muted px-2 py-0.5 text-sm hover:bg-muted/70'}
						onclick={() => selectReestr(rn)}
					>
						{rn}
					</button>
				{/each}
			</div>
		{/if}
		<div class="flex flex-wrap items-center gap-2">
			<Input
				placeholder="№ задания / л/с / адрес"
				class="w-64"
				bind:value={searchQ}
			/>
			<Button variant="outline" size="sm" onclick={() => (searchQ = '')}>Сброс</Button>
			<Button variant="outline" size="sm" disabled={!selectedReestr} onclick={printReestr}>
				Печать
			</Button>
			<Button variant="outline" size="sm" disabled={selected.size === 0 || resetBusy} onclick={resetSelected}>
				{resetBusy ? 'Удаление…' : 'Удалить из реестра'}
			</Button>
			{#if activeMeta}
				<span class="text-xs text-muted-foreground">
					Вид работ: <span class="text-foreground">{activeMeta.task_report ?? '—'}</span>
				</span>
				<span class="text-xs text-muted-foreground">
					Заказчик: <span class="text-foreground">{activeMeta.customer ?? '—'}</span>
				</span>
				{#if activeMeta.assignee}
					<span class="text-xs text-muted-foreground">
						Исполнитель: <span class="text-foreground">{activeMeta.assignee}</span>
					</span>
				{/if}
				{#if activeMeta.count != null}
					<span class="text-xs text-muted-foreground">
						Заданий: <span class="text-foreground">{activeMeta.count}</span>
					</span>
				{/if}
			{/if}
		</div>
	</div>

	{#if reestrs.length === 0 && !listResult.current.isPending}
		<p class="text-sm text-muted-foreground">Реестров пока нет.</p>
	{:else}
		<div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border bg-card">
			<Table containerClass="min-h-0 flex-1 overflow-auto">
				<TableHeader>
					<TableRow class="hover:bg-transparent">
						<TableHead class="sticky top-0 z-10 w-8 bg-muted text-center">
							<input
								type="checkbox"
								class="size-4 cursor-pointer accent-primary"
								checked={allSelected}
								onchange={toggleAll}
							/>
						</TableHead>
						{#each COLUMNS as c (c.key)}
							<TableHead class="sticky top-0 z-10 whitespace-nowrap bg-muted">{c.header}</TableHead>
						{/each}
					</TableRow>
				</TableHeader>
				<TableBody>
					{#if rowsLoading || listResult.current.isPending}
						{#each Array(5) as _}
							<TableRow>
								<TableCell colspan={COLUMNS.length + 1}><Skeleton class="h-5 w-full" /></TableCell>
							</TableRow>
						{/each}
					{:else if filteredRows.length === 0}
						<TableRow>
							<TableCell colspan={COLUMNS.length + 1} class="text-center text-sm text-muted-foreground">
								{selectedReestr ? 'В реестре нет заданий' : 'Выберите реестр'}
							</TableCell>
						</TableRow>
					{:else}
						{#each filteredRows as row (row.task_number)}
							{@const id = row.task_number ?? ''}
							<TableRow>
								<TableCell class="w-8 text-center">
									<input
										type="checkbox"
										class="size-4 cursor-pointer accent-primary"
										checked={selected.has(id)}
										onchange={() => toggleSelected(id)}
									/>
								</TableCell>
								{#each COLUMNS as c (c.key)}
									<TableCell class="max-w-[260px] truncate text-sm">
										{#if c.key === 'work_type_in_task'}
											{assignmentLabel(row.work_type_in_task)}
										{:else if c.key === 'executor'}
											{(row.assignees ?? []).join(', ') || row.executor || '—'}
										{:else}
											{row[c.key] ?? ''}
										{/if}
									</TableCell>
								{/each}
							</TableRow>
						{/each}
					{/if}
				</TableBody>
			</Table>
		</div>
	{/if}
</div>
