<script lang="ts">
	import { onMount } from 'svelte';
	import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { toast } from '$lib/store/toast.svelte';
	import {
		cancelRksUpload,
		fetchRksUploads,
		uploadRksNew,
		type RksUploadBatch,
		type RksUploadNewResult
	} from '$lib/api/rks';

	let flYul = $state<'ФЛ' | 'ЮЛ'>('ФЛ');
	let file = $state<File | null>(null);
	let requestNumber = $state('');
	let letterNumber = $state('');
	let workType = $state('Проверка');
	let uploading = $state(false);
	let result = $state<RksUploadNewResult | null>(null);
	let history = $state<RksUploadBatch[]>([]);
	let historyLoading = $state(false);
	let cancelBusy = $state<number | null>(null);

	async function loadHistory() {
		historyLoading = true;
		try {
			history = (await fetchRksUploads()).items;
		} catch {
			/* история не критична для загрузки */
		} finally {
			historyLoading = false;
		}
	}

	onMount(() => {
		void loadHistory();
	});

	function onFileChange(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		file = input.files?.[0] ?? null;
	}

	async function cancelUpload(item: RksUploadBatch) {
		if (cancelBusy !== null) return;
		const label = item.source_filename || `загрузка №${item.id}`;
		if (!confirm(`Отменить загрузку «${label}»?\n\nБудут удалены её задания, кроме «Выполнено» и «Отправлено».`)) return;
		cancelBusy = item.id;
		try {
			const res = await cancelRksUpload(item.id);
			toast(
				`Удалено заданий: ${res.deleted_tasks}` +
					(res.kept_tasks ? `, сохранено: ${res.kept_tasks}` : '')
			);
			await loadHistory();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отмены загрузки');
		} finally {
			cancelBusy = null;
		}
	}

	function setFormat(value: 'ФЛ' | 'ЮЛ') {
		if (flYul === value) return;
		flYul = value;
		file = null;
	}

	async function submit() {
		if (!file || !letterNumber.trim()) return;
		if (!workType) return;
		uploading = true;
		result = null;
		try {
			result = await uploadRksNew({
				file,
				fl_yul: flYul,
				request_number: requestNumber.trim(),
				letter_number: letterNumber.trim(),
				work_type: workType
			});
			toast(`Загружено: ${result.rows_imported}, пропущено: ${result.rows_skipped}`);
			file = null;
			requestNumber = '';
			letterNumber = '';
			await loadHistory();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки');
		} finally {
			uploading = false;
		}
	}
</script>

<div class="h-full overflow-auto p-4">
	<div class="mx-auto max-w-4xl space-y-4">
		<Card>
			<CardHeader>
				<CardTitle>Регистрация заявок РКС</CardTitle>
				<CardDescription>
					<p>Один файл — одна заявка.</p>
					<p><b>ФЛ:</b> Наименование потребителя → Лицевой счет → Прибор учета → Адрес энергоснабжаемого объекта → Телефон → Задание.</p>
					<p><b>ЮЛ:</b> № п/п → Вид услуги → № Договора → Адрес объекта → Наименование организации/ → Номер телефона/ Email → Точка присоединения → Тип прибора учета/ТТ/Трансформаторов напряжения/АВ → № ПУ → Примечания.</p>
					<p>Формат определяется по заголовкам; выбранный переключатель должен совпадать с файлом. После загрузки задания попадают в общий список РКС со статусом «Создано».</p>
				</CardDescription>
			</CardHeader>
			<CardContent class="space-y-4">
				<div class="flex flex-wrap items-center gap-4">
					<div class="inline-flex rounded-lg border p-1">
						{#each ['ФЛ', 'ЮЛ'] as fmt (fmt)}
							<button
								type="button"
								class="rounded-md px-5 py-2 text-sm font-semibold transition-colors {flYul === fmt
									? 'bg-primary text-primary-foreground'
									: 'text-muted-foreground hover:text-foreground'}"
								onclick={() => setFormat(fmt as 'ФЛ' | 'ЮЛ')}
							>
								{fmt}
							</button>
						{/each}
					</div>
					<div class="flex flex-wrap items-center gap-2">
						<span class="text-sm font-medium">Вид работ:</span>
						{#each ['Проверка', 'Инструментальная проверка'] as wt (wt)}
							<button
								type="button"
								class="rounded-lg border px-3 py-2 text-sm font-medium {workType === wt
									? 'border-primary bg-primary text-primary-foreground'
									: 'bg-background'}"
								onclick={() => (workType = wt)}
							>
								{wt}
							</button>
						{/each}
					</div>
				</div>

				<div class="grid gap-3 sm:grid-cols-2">
					<div class="space-y-1.5">
						<label class="text-sm font-medium" for="rks-request-number">№ заявки РКС (необязательно)</label>
						<Input id="rks-request-number" bind:value={requestNumber} placeholder="Номер заявки" disabled={uploading} />
					</div>
					<div class="space-y-1.5">
						<label class="text-sm font-medium" for="rks-letter-number">Исх. № письма РКС → РЛЭ</label>
						<Input id="rks-letter-number" bind:value={letterNumber} placeholder="Исходящий номер" disabled={uploading} />
					</div>
				</div>

				<div class="flex items-end gap-2">
					<div class="min-w-0 flex-1 space-y-1.5">
						<label class="text-sm font-medium" for="rks-new-file">Файл заявок {flYul} (.xlsx, .xls)</label>
						<Input id="rks-new-file" type="file" accept=".xlsx,.xls" disabled={uploading} onchange={onFileChange} />
					</div>
					<Button class="h-9" onclick={submit} disabled={uploading || !file || !letterNumber.trim()}>
						{uploading ? 'Загружаем…' : 'Загрузить'}
					</Button>
				</div>
			</CardContent>
		</Card>

		{#if result}
			<Card>
				<CardHeader>
					<CardTitle>Результат загрузки</CardTitle>
					<CardDescription>Пакет № {result.upload_id}</CardDescription>
				</CardHeader>
				<CardContent class="space-y-2 text-sm">
					<div>Загружено: {result.rows_imported}</div>
					<div>Пропущено: {result.rows_skipped}</div>
					{#if result.errors.length}
						<div class="rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
							<div class="mb-1 font-medium">Замечания по строкам</div>
							{#each result.errors as err, i (i)}
								<div>Строка {err.row ?? '—'}: {err.error}</div>
							{/each}
						</div>
					{/if}
				</CardContent>
			</Card>
		{/if}

		<Card>
			<CardHeader>
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div>
						<CardTitle>История загрузок</CardTitle>
						<CardDescription>Здесь видно, что и когда было загружено; экспорт — только выполненные работы.</CardDescription>
					</div>
				</div>
			</CardHeader>
			<CardContent>
				{#if historyLoading}
					<div class="text-sm text-muted-foreground">Загрузка…</div>
				{:else if history.length === 0}
					<div class="text-sm text-muted-foreground">Загрузок пока нет</div>
				{:else}
					<div class="overflow-x-auto">
						<table class="w-full text-sm">
							<thead>
								<tr class="border-b text-left text-muted-foreground">
									<th class="py-2 pr-3">Дата</th>
									<th class="py-2 pr-3">Формат</th>
									<th class="py-2 pr-3">Заявка</th>
									<th class="py-2 pr-3">Письмо</th>
									<th class="py-2 pr-3">Файл</th>
									<th class="py-2 pr-3">Строки</th>
									<th class="py-2"></th>
								</tr>
							</thead>
							<tbody>
								{#each history as item (item.id)}
									<tr class="border-b align-top">
										<td class="py-2 pr-3 whitespace-nowrap">{item.created_at ?? '—'}</td>
										<td class="py-2 pr-3">{item.source_format ?? '—'}</td>
										<td class="py-2 pr-3">{item.request_number ?? '—'}</td>
										<td class="py-2 pr-3">{item.letter_number ?? '—'}</td>
										<td class="max-w-64 truncate py-2 pr-3" title={item.source_filename ?? ''}>{item.source_filename ?? '—'}</td>
										<td class="py-2 pr-3 whitespace-nowrap">{item.rows_imported ?? 0} / {item.rows_total ?? 0}</td>
										<td class="py-2 whitespace-nowrap">
											<Button
												size="sm"
												variant="outline"
												class="text-destructive"
												disabled={cancelBusy === item.id || item.tasks_deletable === 0}
												title={item.tasks_deletable === 0
													? 'Нет заданий для отмены: все выполнены или отправлены'
													: undefined}
												onclick={() => cancelUpload(item)}
											>
												{cancelBusy === item.id ? 'Отмена…' : 'Отменить'}
											</Button>
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{/if}
			</CardContent>
		</Card>
	</div>
</div>
