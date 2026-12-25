<script lang="ts">
	import { onMount } from 'svelte';
	import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { toast } from '$lib/store/toast.svelte';
	import {
		createBalanceReestr,
		fetchBalances,
		type BalanceRow
	} from '$lib/api/balances';

	let rows = $state<BalanceRow[]>([]);
	let total = $state(0);
	let loading = $state(false);
	let search = $state('');
	let onlyWithoutReestr = $state(false);
	let creating = $state(false);
	let selected = $state<Set<number>>(new Set());
	let searchTimer: ReturnType<typeof setTimeout> | undefined;

	const allSelected = $derived(rows.length > 0 && rows.every((r) => selected.has(r.id)));

	function formatDate(value: string | null): string {
		if (!value) return '—';
		const parts = value.split('-');
		return parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : value;
	}

	async function load() {
		loading = true;
		try {
			const data = await fetchBalances({
				search: search.trim(),
				only_without_reestr: onlyWithoutReestr,
				page_size: 2000
			});
			rows = data.rows;
			total = data.total;
			selected = new Set();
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

	function toggle(id: number) {
		const next = new Set(selected);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selected = next;
	}

	function toggleAll() {
		selected = allSelected ? new Set() : new Set(rows.map((r) => r.id));
	}

	async function createReestrs() {
		if (selected.size === 0) return;
		creating = true;
		try {
			const res = await createBalanceReestr([...selected]);
			const names = res.reestrs.map((r) => `${r.reestr_number} (${r.count})`).join(', ');
			toast(`${names || 'Реестры созданы'}${res.skipped ? `, пропущено: ${res.skipped}` : ''}`);
			await load();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка создания реестра');
		} finally {
			creating = false;
		}
	}

	onMount(load);
</script>

<div class="flex h-full flex-col p-4">
	<Card class="mb-3">
		<CardHeader class="pb-3">
			<CardTitle>Реестры Балансов</CardTitle>
			<CardDescription>
				Выберите строки и сформируйте реестры. Номера новых реестров — с префиксом «Б».
			</CardDescription>
		</CardHeader>
		<CardContent class="flex flex-wrap items-center gap-2">
			<Input
				class="w-[360px]"
				placeholder="Номер ЭО, исполнитель, адрес, маршрут…"
				bind:value={search}
				oninput={onSearchInput}
			/>
			<label class="flex items-center gap-2 text-sm">
				<input
					type="checkbox"
					class="size-4"
					checked={onlyWithoutReestr}
					onchange={() => { onlyWithoutReestr = !onlyWithoutReestr; void load(); }}
				/>
				Только без реестра
			</label>
			<Button variant="outline" size="sm" onclick={() => void load()} disabled={loading}>
				Обновить
			</Button>
			<div class="ml-auto flex items-center gap-2">
				<span class="text-sm text-muted-foreground">Всего: {total}</span>
				<Button size="sm" disabled={selected.size === 0 || creating} onclick={createReestrs}>
					{creating ? 'Формируем…' : `В реестр${selected.size ? ` (${selected.size})` : ''}`}
				</Button>
			</div>
		</CardContent>
	</Card>

	<div class="min-h-0 flex-1 overflow-auto rounded-md border">
		<table class="min-w-max text-sm">
			<thead class="sticky top-0 z-10 bg-muted">
				<tr class="border-b text-left text-muted-foreground">
					<th class="w-8 p-2 text-center">
						<input type="checkbox" class="size-4" checked={allSelected} onchange={toggleAll} />
					</th>
					<th class="p-2">Отделение (файл)</th>
					<th class="p-2">Отделение (по работнику)</th>
					<th class="p-2">Локале</th>
					<th class="p-2">Филиал</th>
					<th class="p-2">Участок</th>
					<th class="p-2">№ маршрута</th>
					<th class="p-2">Исполнитель</th>
					<th class="p-2">Соисполнители</th>
					<th class="p-2">Тип акта</th>
					<th class="p-2">Дата акта</th>
					<th class="p-2">Адрес ТУ</th>
					<th class="p-2">Номер ЭО</th>
					<th class="p-2">Код ЭО</th>
					<th class="p-2">ПУ</th>
					<th class="p-2">Вид работ</th>
					<th class="p-2">Вид работ в отчёте</th>
					<th class="p-2">Регион</th>
					<th class="p-2">Отчёт</th>
					<th class="p-2">Реестр</th>
					<th class="p-2">Дата реестра</th>
				</tr>
			</thead>
			<tbody>
				{#if loading}
					<tr><td colspan="21" class="p-6 text-center text-muted-foreground">Загрузка…</td></tr>
				{:else if rows.length === 0}
					<tr><td colspan="21" class="p-6 text-center text-muted-foreground">Нет данных</td></tr>
				{:else}
					{#each rows as row (row.id)}
						<tr class="border-b align-top hover:bg-muted/40">
							<td class="p-2 text-center">
								<input type="checkbox" class="size-4" checked={selected.has(row.id)} onchange={() => toggle(row.id)} />
							</td>
							<td class="p-2">{row.source_department || '—'}</td>
							<td class="p-2">{row.department || '—'}</td>
							<td class="p-2">{row.locale || '—'}</td>
							<td class="p-2">{row.grid || '—'}</td>
							<td class="p-2">{row.district || '—'}</td>
							<td class="p-2">{row.route_number || '—'}</td>
							<td class="p-2">{row.executor || '—'}</td>
							<td class="p-2">{row.co_executors || '—'}</td>
							<td class="p-2">{row.act_type || '—'}</td>
							<td class="p-2 whitespace-nowrap">{formatDate(row.act_date)}</td>
							<td class="max-w-72 truncate p-2" title={row.address || ''}>{row.address || '—'}</td>
							<td class="p-2 whitespace-nowrap">{row.eo_number || '—'}</td>
							<td class="p-2 whitespace-nowrap">{row.eo_code || '—'}</td>
							<td class="p-2">{row.phase || '—'}</td>
							<td class="p-2">{row.work_type || '—'}</td>
							<td class="p-2">{row.task_report || '—'}</td>
							<td class="p-2">{row.region || '—'}</td>
							<td class="p-2 whitespace-nowrap">{row.report || '—'}</td>
							<td class="p-2 whitespace-nowrap">{row.reestr_number || '—'}</td>
							<td class="p-2 whitespace-nowrap">{formatDate(row.reestr_date)}</td>
						</tr>
					{/each}
				{/if}
			</tbody>
		</table>
	</div>
</div>
