<script lang="ts">
	import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { toast } from '$lib/store/toast.svelte';
	import { auth } from '$lib/store/auth.svelte';
	import { uploadBalances, type BalanceUploadResult } from '$lib/api/balances';

	let file = $state<File | null>(null);
	let uploading = $state(false);
	let result = $state<BalanceUploadResult | null>(null);
	const isAdmin = $derived(auth.user?.role === 'администратор');

	function onFileChange(e: Event) {
		file = (e.currentTarget as HTMLInputElement).files?.[0] ?? null;
		result = null;
	}

	async function submit() {
		if (!file || !isAdmin) return;
		uploading = true;
		result = null;
		try {
			result = await uploadBalances(file);
			toast(`Добавлено: ${result.rows_inserted}, обновлено: ${result.rows_updated}`);
			file = null;
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки Балансов');
		} finally {
			uploading = false;
		}
	}
</script>

<div class="h-full overflow-auto p-4">
	<div class="mx-auto max-w-4xl space-y-4">
		<Card>
			<CardHeader>
				<CardTitle>Загрузка Балансов</CardTitle>
				<CardDescription>
					<p>Один файл — мердж: существующие строки не удаляются.</p>
					<p>Строки без отчёта обновляются, новые добавляются рядом, старые строки с заполненным отчётом сохраняются. Берутся только строки с актом, исполнитель из пользователей и поддерживаемый вид работ; дубли считаются по номеру ЭО + дате акта + номеру ПУ.</p>
				</CardDescription>
			</CardHeader>
			<CardContent class="space-y-4">
				{#if !isAdmin}
					<p class="text-sm text-muted-foreground">Загружать Балансы может только администратор.</p>
				{:else}
					<div class="flex flex-wrap items-end gap-2">
						<div class="min-w-0 flex-1">
							<label class="text-sm font-medium" for="balances-file">Файл Балансов (.xlsx)</label>
							<Input id="balances-file" type="file" accept=".xlsx" onchange={onFileChange} />
						</div>
						<Button class="h-9" disabled={!file || uploading} onclick={submit}>
							{uploading ? 'Загружаем…' : 'Загрузить'}
						</Button>
					</div>
					<div class="text-sm">
						<a class="text-primary underline" href="/balances">Перейти в реестры</a>
					</div>
				{/if}
			</CardContent>
		</Card>

		{#if result}
			<Card>
				<CardHeader>
					<CardTitle>Результат загрузки</CardTitle>
					<CardDescription>Отчётный период назначается кнопкой «В отчёт» в реестрах.</CardDescription>
				</CardHeader>
				<CardContent class="space-y-1.5 text-sm">
					<div>Всего строк в файле: <b>{result.rows_total}</b></div>
					<div>С актом: <b>{result.rows_with_act}</b></div>
					<div>Прошло фильтр по ФИО: <b>{result.rows_matched ?? '—'}</b></div>
					<div>После фильтра и дедупликации: <b>{result.rows_imported}</b></div>
					<div>Добавлено: <b>{result.rows_inserted}</b></div>
					<div>Обновлено без отчёта: <b>{result.rows_updated}</b></div>
					<div>Сохранено строк с отчётом: <b>{result.reported_kept}</b></div>
					<div>Добавлено дублей к отчётным строкам: <b>{result.reported_duplicates}</b></div>
					<div>Объединено дублей в файле: <b>{result.duplicates_merged}</b></div>
					<div class="pt-2 text-muted-foreground">
						Пропущено: без акта — {result.skipped_no_act}, нет в users — {result.skipped_unmatched_executor},
						неподдерживаемый вид работ — {result.skipped_unsupported_work}.
					</div>
					{#if result.empty_eo_rows.length > 0}
						<div class="rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
							Номер ЭО пустой в строках: {result.empty_eo_rows.join(', ')}
						</div>
					{/if}
					{#if result.empty_region_rows.length > 0}
						<div class="rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
							Регион не распознан в строках: {result.empty_region_rows.join(', ')}
						</div>
					{/if}
					{#if result.unmatched_executors.length > 0}
						<details class="pt-2">
							<summary class="cursor-pointer text-muted-foreground">
								ФИО, не найденные в users ({result.unmatched_executors.length})
							</summary>
							<div class="mt-2 max-h-64 overflow-auto rounded-md border p-2 text-xs">
								{#each result.unmatched_executors as name}
									<div>{name}</div>
								{/each}
							</div>
						</details>
					{/if}
				</CardContent>
			</Card>
		{/if}
	</div>
</div>
