<script lang="ts">
	import { onMount } from 'svelte';
	import { Card, CardContent } from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { toast } from '$lib/store/toast.svelte';
	import {
		balanceReestrUrl,
		fetchBalanceReestrs,
		fetchBalances,
		resetBalanceReestr,
		type BalanceRow,
		type BalanceReestrMeta
	} from '$lib/api/balances';

	let reestrs = $state<string[]>([]);
	let meta = $state<Record<string, BalanceReestrMeta>>({});
	let activeReestr = $state('');
	let rows = $state<BalanceRow[]>([]);
	let loading = $state(false);
	let selected = $state<Set<number>>(new Set());

	function formatDate(value: string | null): string {
		if (!value) return '—';
		const parts = value.split('-');
		return parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : value;
	}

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

	async function removeFromReestr() {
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
				<Button
					variant="outline"
					size="sm"
					disabled={rows.length === 0}
					onclick={resetReestr}
				>
					Удалить весь реестр
				</Button>
				<Button
					variant="outline"
					size="sm"
					disabled={selected.size === 0}
					onclick={removeFromReestr}
				>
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

	<div class="min-h-0 flex-1 overflow-auto rounded-md border">
		<table class="min-w-max text-sm">
			<thead class="sticky top-0 z-10 bg-muted">
				<tr class="border-b text-left text-muted-foreground">
					<th class="w-8 p-2"></th>
					<th class="p-2">Номер ЭО</th>
					<th class="p-2">№ маршрута</th>
					<th class="p-2">Исполнитель</th>
					<th class="p-2">Дата акта</th>
					<th class="p-2">Адрес ТУ</th>
					<th class="p-2">Участок</th>
					<th class="p-2">Тип акта</th>
					<th class="p-2">Вид работ в отчёте</th>
					<th class="p-2">Отделение (по работнику)</th>
					<th class="p-2">Филиал</th>
					<th class="p-2">Локале</th>
					<th class="p-2">Реестр</th>
					<th class="p-2">Дата реестра</th>
				</tr>
			</thead>
			<tbody>
				{#if loading}
					<tr><td colspan="14" class="p-6 text-center text-muted-foreground">Загрузка…</td></tr>
				{:else if rows.length === 0}
					<tr><td colspan="14" class="p-6 text-center text-muted-foreground">Нет строк</td></tr>
				{:else}
					{#each rows as row (row.id)}
						<tr class="border-b align-top hover:bg-muted/40">
							<td class="p-2 text-center">
								<input type="checkbox" class="size-4" checked={selected.has(row.id)} onchange={() => toggle(row.id)} />
							</td>
							<td class="p-2 whitespace-nowrap">{row.eo_number || '—'}</td>
							<td class="p-2">{row.route_number || '—'}</td>
							<td class="p-2">{row.executor || '—'}</td>
							<td class="p-2 whitespace-nowrap">{formatDate(row.act_date)}</td>
							<td class="max-w-72 truncate p-2" title={row.address || ''}>{row.address || '—'}</td>
							<td class="p-2">{row.district || '—'}</td>
							<td class="p-2">{row.act_type || '—'}</td>
							<td class="p-2">{row.task_report || '—'}</td>
							<td class="p-2">{row.department || '—'}</td>
							<td class="p-2">{row.grid || '—'}</td>
							<td class="p-2">{row.locale || '—'}</td>
							<td class="p-2 whitespace-nowrap">{row.reestr_number || '—'}</td>
							<td class="p-2 whitespace-nowrap">{formatDate(row.reestr_date)}</td>
						</tr>
					{/each}
				{/if}
			</tbody>
		</table>
	</div>
</div>
