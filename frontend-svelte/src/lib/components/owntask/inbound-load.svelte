<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '$lib/components/ui/button';
	import { toast } from '$lib/store/toast.svelte';
	import { fetchInboundStatus, importInbound, syncInbound, type InboundStatus } from '$lib/api/owntask';

	let status = $state<InboundStatus | null>(null);
	let loading = $state(false);
	let importing = $state(false);
	let syncing = $state(false);
	let lastResult = $state('');

	async function load() {
		loading = true;
		try {
			status = await fetchInboundStatus();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка inbound');
		} finally {
			loading = false;
		}
	}

	async function doImport() {
		if (!status) return;
		if (!confirm(`Импортировать ${status.new_pending ?? 0} новых заданий в owntask?`)) return;
		importing = true;
		try {
			const r = await importInbound();
			lastResult = `Импорт: вставлено ${r.inserted}, связано ${r.linked}, пропущено ${r.skipped}, ошибок ${r.errors}`;
			toast('Импорт завершён');
			await load();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка импорта');
		} finally {
			importing = false;
		}
	}

	async function doSync() {
		if ((status?.imported ?? 0) === 0) {
			toast('Сначала выполните импорт новых заданий');
			return;
		}
		syncing = true;
		try {
			const r = await syncInbound();
			lastResult = `Синхронизация: гео ${r.geo}, поля ${r.fields}, отделения ${r.departments}, пропущено ${r.skipped}`;
			toast('Синхронизация завершена');
			await load();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка синхронизации');
		} finally {
			syncing = false;
		}
	}

	onMount(load);
</script>

<div class="space-y-4 p-4">
	<div class="flex flex-wrap items-center justify-between gap-2">
		<div>
			<h2 class="text-lg font-semibold">Загрузка из inbound</h2>
			<p class="text-sm text-muted-foreground">Импорт новых заданий и повторная синхронизация полей.</p>
		</div>
		<Button variant="outline" size="sm" onclick={load} disabled={loading}>Обновить статус</Button>
	</div>

	{#if status}
		<div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
			<div class="rounded-lg border p-3">
				<div class="text-xs text-muted-foreground">Выбрано в заказе</div>
				<div class="text-xl font-semibold">{status.selected ?? 0}</div>
			</div>
			<div class="rounded-lg border p-3">
				<div class="text-xs text-muted-foreground">Уже в sand</div>
				<div class="text-xl font-semibold">{status.existing ?? 0}</div>
			</div>
			<div class="rounded-lg border p-3">
				<div class="text-xs text-muted-foreground">Новых к импорту</div>
				<div class="text-xl font-semibold">{status.new_pending ?? 0}</div>
			</div>
			<div class="rounded-lg border p-3">
				<div class="text-xs text-muted-foreground">Импортировано</div>
				<div class="text-xl font-semibold">{status.imported ?? 0}</div>
			</div>
			<div class="rounded-lg border p-3">
				<div class="text-xs text-muted-foreground">С гео</div>
				<div class="text-xl font-semibold">{status.geocoded ?? 0}</div>
			</div>
		</div>

		<div class="flex flex-wrap gap-2">
			<Button onclick={doImport} disabled={importing || syncing || (status.new_pending ?? 0) === 0}>
				{importing ? 'Импорт…' : 'Импорт новых заданий'}
			</Button>
			<Button variant="outline" onclick={doSync} disabled={syncing || importing}>
				{syncing ? 'Синхронизация…' : 'Обновить из inbound'}
			</Button>
		</div>
		{#if lastResult}
			<p class="rounded-md border bg-muted/40 p-2 text-sm">{lastResult}</p>
		{/if}
		{#if status.available === false}
			<p class="text-sm text-destructive">{status.error}</p>
		{/if}
	{:else}
		<p class="text-sm text-muted-foreground">Загрузка статуса…</p>
	{/if}
</div>
