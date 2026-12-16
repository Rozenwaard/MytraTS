<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { toast } from '$lib/store/toast.svelte';
	import {
		fetchInboundStatus,
		fetchInboundOptions,
		importInbound,
		syncInbound,
		uploadInboundFile,
		type InboundStatus,
		type InboundUploadOptions
	} from '$lib/api/owntask';

	let status = $state<InboundStatus | null>(null);
	let loading = $state(false);
	let importing = $state(false);
	let syncing = $state(false);
	let lastResult = $state('');

	let options = $state<InboundUploadOptions | null>(null);
	let optionsLoading = $state(false);
	let taskType = $state('Плановый');
	let flYul = $state('ФЛ');
	let workType = $state('');
	let grid = $state('');
	let basis = $state('');
	let dueDate = $state('');
	let file = $state<File | null>(null);
	let fileInput = $state<HTMLInputElement | null>(null);
	let uploading = $state(false);
	let uploadResult = $state('');

	function isoDate(d: Date): string {
		const y = d.getFullYear();
		const m = String(d.getMonth() + 1).padStart(2, '0');
		const day = String(d.getDate()).padStart(2, '0');
		return `${y}-${m}-${day}`;
	}

	function defaultDueDate(type: string, fl: string): string {
		const today = new Date();
		if (type === 'Плановый') {
			if (fl === 'ЮЛ') {
				return isoDate(new Date(today.getFullYear(), today.getMonth() + 1, 0));
			}
			const due = new Date(today.getFullYear(), today.getMonth(), 24);
			if (today > due) {
				return isoDate(new Date(today.getFullYear(), today.getMonth() + 1, 24));
			}
			return isoDate(due);
		}
		const due = new Date(today);
		due.setDate(due.getDate() + 15);
		return isoDate(due);
	}

	function setTaskType(value: string) {
		taskType = value;
		dueDate = defaultDueDate(taskType, flYul);
	}

	function setFlYul(value: string) {
		flYul = value;
		dueDate = defaultDueDate(taskType, flYul);
	}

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

	async function loadOptions() {
		optionsLoading = true;
		try {
			options = await fetchInboundOptions();
			if (!options.work_types.includes(workType)) workType = options.work_types[0] ?? '';
			if (!options.grids.some((g) => g.grid === grid)) grid = options.grids[0]?.grid ?? '';
			if (!dueDate) dueDate = defaultDueDate(taskType, flYul);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка справочников загрузки');
		} finally {
			optionsLoading = false;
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

	async function doUpload() {
		if (!file || !basis.trim() || !workType || !grid || !dueDate || uploading) return;
		uploading = true;
		uploadResult = '';
		try {
			const form = new FormData();
			form.append('file', file);
			form.append('task_type', taskType);
			form.append('fl_yul', flYul);
			form.append('work_type', workType);
			form.append('grid', grid);
			form.append('basis', basis.trim());
			form.append('due_date', dueDate);
			const r = await uploadInboundFile(form);
			uploadResult = `Добавлено: ${r.inserted}${r.skipped ? `, пропущено ${r.skipped}` : ''} · ${r.batch_id}`;
			toast(`В inbound добавлено: ${r.inserted}`);
			basis = '';
			file = null;
			if (fileInput) fileInput.value = '';
			await load();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки в inbound');
		} finally {
			uploading = false;
		}
	}

	onMount(() => {
		load();
		loadOptions();
	});
</script>

<div class="space-y-4 p-4">
	<div class="flex flex-wrap items-center justify-between gap-2">
		<div>
			<h2 class="text-lg font-semibold">Загрузка из inbound</h2>
			<p class="text-sm text-muted-foreground">Добавление новых заданий и импорт в owntask.</p>
		</div>
		<Button variant="outline" size="sm" onclick={load} disabled={loading}>Обновить статус</Button>
	</div>

	<div class="space-y-4 rounded-lg border bg-card p-4">
		<div>
			<h3 class="font-semibold">Добавить новые задания в inbound</h3>
			<p class="text-xs text-muted-foreground">
				Один файл — одно основание (кусок обогащённой выгрузки ИЖС). Отделение берётся из колонки
				«Договорное подразделение» файла, геометка будет запрошена позже. Заказчик: РЛЭ.
			</p>
		</div>

		{#if optionsLoading && !options}
			<p class="text-sm text-muted-foreground">Загрузка справочников…</p>
		{:else if options}
			<div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
				<div class="space-y-1.5">
					<div class="text-sm font-medium">Тип задания</div>
					<div class="inline-flex overflow-hidden rounded-md border">
						{#each options.task_types as t (t)}
							<button
								type="button"
								aria-pressed={taskType === t}
								class={`px-3 py-1.5 text-sm transition-colors ${taskType === t ? 'bg-primary text-primary-foreground' : 'bg-background text-muted-foreground hover:bg-muted'}`}
								onclick={() => setTaskType(t)}
							>
								{t}
							</button>
						{/each}
					</div>
				</div>

				<div class="space-y-1.5">
					<div class="text-sm font-medium">Потребитель</div>
					<div class="inline-flex overflow-hidden rounded-md border">
						{#each options.fl_yul as f (f)}
							<button
								type="button"
								aria-pressed={flYul === f}
								class={`px-3 py-1.5 text-sm transition-colors ${flYul === f ? 'bg-primary text-primary-foreground' : 'bg-background text-muted-foreground hover:bg-muted'}`}
								onclick={() => setFlYul(f)}
							>
								{f}
							</button>
						{/each}
					</div>
				</div>

				<label class="space-y-1.5">
					<span class="text-sm font-medium">Поручение</span>
					<select bind:value={workType} class="h-9 w-full rounded-md border border-input bg-background px-2 text-sm">
						{#each options.work_types as w (w)}
							<option value={w}>{w}</option>
						{/each}
					</select>
				</label>

				<label class="space-y-1.5">
					<span class="text-sm font-medium">Сеть</span>
					<select bind:value={grid} class="h-9 w-full rounded-md border border-input bg-background px-2 text-sm">
						{#each options.grids as g (g.grid)}
							<option value={g.grid}>{g.grid}</option>
						{/each}
					</select>
				</label>

				<label class="space-y-1.5 sm:col-span-2">
					<span class="text-sm font-medium">Основание</span>
					<Input bind:value={basis} placeholder="Например: ЮЭС/047/17620 от 04.12.2026" />
				</label>

				<label class="space-y-1.5">
					<span class="text-sm font-medium">Срок</span>
					<input
						type="date"
						class="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
						bind:value={dueDate}
					/>
				</label>

				<label class="space-y-1.5">
					<span class="text-sm font-medium">Файл</span>
					<input
						bind:this={fileInput}
						type="file"
						accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
						class="block w-full text-sm"
						onchange={(e) => (file = e.currentTarget.files?.[0] ?? null)}
					/>
				</label>
			</div>
			<p class="text-xs text-muted-foreground">
				Срок по умолчанию: плановый ФЛ — 24-е число, плановый ЮЛ — последний день месяца,
				внеплановый — +15 дней. Его можно изменить.
			</p>

			<div class="flex flex-wrap items-center gap-2">
				<Button
					onclick={doUpload}
					disabled={uploading || !file || !basis.trim() || !workType || !grid || !dueDate}
				>
					{uploading ? 'Загрузка…' : 'Загрузить в inbound'}
				</Button>
				{#if uploadResult}
					<span class="text-sm text-muted-foreground">{uploadResult}</span>
				{/if}
			</div>
		{:else}
			<p class="text-sm text-destructive">Не удалось загрузить справочники формы.</p>
		{/if}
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
