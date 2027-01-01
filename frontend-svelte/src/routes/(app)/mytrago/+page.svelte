<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { toStore, fromStore } from 'svelte/store';
	import { onMount } from 'svelte';
	import { queryClient } from '$lib/query';
	import { fetchMytragoWorkers, fetchMytragoDevices, enrollCode, unbindDevice, type MytragoWorker, type MytragoDevice } from '$lib/api/rks';
	import { toast } from '$lib/store/toast.svelte';
	import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '$lib/components/ui/table';
	import { Button } from '$lib/components/ui/button';
	import { Card, CardContent, CardDescription, CardHeader } from '$lib/components/ui/card';
	import X from '@lucide/svelte/icons/x';
	import QRCode from 'qrcode';
	import OwnExecution from '$lib/components/owntask/execution.svelte';
	import RegistryList from '$lib/components/registry-list.svelte';
	import InboundLoad from '$lib/components/owntask/inbound-load.svelte';
	import MytragoFinReport from '$lib/components/owntask/fin-report.svelte';
	import { auth } from '$lib/store/auth.svelte';

	let tab = $state<'tasks' | 'reestrs' | 'loading' | 'app' | 'fin'>('tasks');
	const canLoad = $derived(auth.user?.role === 'администратор' || auth.user?.role === 'специалист');
	const canFin = $derived(auth.user?.role === 'администратор');

	const query = createQuery<{ workers: MytragoWorker[] }>(
		toStore(() => ({
			queryKey: ['mytrago-workers'],
			queryFn: () => fetchMytragoWorkers()
		}))
	);
	const result = fromStore(query);
	const workers = $derived(result.current.data?.workers ?? []);
	const loading = $derived(result.current.isPending);

	const devicesQuery = createQuery<{ devices: MytragoDevice[] }>(
		toStore(() => ({
			queryKey: ['mytrago-devices'],
			queryFn: () => fetchMytragoDevices()
		}))
	);
	const devicesResult = fromStore(devicesQuery);
	const devices = $derived(devicesResult.current.data?.devices ?? []);
	const devicesByUser = $derived.by(() => {
		const map = new Map<number, MytragoDevice>();
		for (const d of devices) {
			if (!map.has(d.user_id)) map.set(d.user_id, d);
		}
		return map;
	});

	function formatTs(ts: string | null): string {
		if (!ts) return '—';
		const d = new Date(ts.replace(' ', 'T'));
		if (Number.isNaN(d.getTime())) return ts;
		return new Intl.DateTimeFormat('ru-RU', {
			timeZone: 'Europe/Moscow',
			day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false
		}).format(d);
	}

	function deviceOf(userId: number): MytragoDevice | undefined {
		return devicesByUser.get(userId);
	}

	type SortKey = 'full_name' | 'staff_id' | 'position' | 'dept' | 'locale' | 'device';

	let sortKey = $state<SortKey>('full_name');
	let sortDesc = $state(false);
	let workerSearch = $state('');

	function toggleSort(key: SortKey) {
		if (sortKey === key) {
			sortDesc = !sortDesc;
		} else {
			sortKey = key;
			sortDesc = false;
		}
	}

	function sortIndicator(key: SortKey) {
		if (sortKey !== key) return '';
		return sortDesc ? ' ↓' : ' ↑';
	}

	const sortedWorkers = $derived.by(() => {
		const key = sortKey;
		const desc = sortDesc;
		const q = workerSearch.trim().toLowerCase();
		const list = q ? workers.filter((w) => w.full_name.toLowerCase().includes(q)) : workers;
		return [...list].sort((a, b) => {
			if (key === 'device') {
				const ad = deviceOf(a.id);
				const bd = deviceOf(b.id);
				const av = ad ? `${ad.active ? '0' : '1'}-${ad.last_seen_at ?? ''}` : '2-';
				const bv = bd ? `${bd.active ? '0' : '1'}-${bd.last_seen_at ?? ''}` : '2-';
				const c = av.localeCompare(bv);
				return desc ? -c : c;
			}
			const av = a[key];
			const bv = b[key];
			if (av == null && bv == null) return 0;
			if (av == null) return 1;
			if (bv == null) return -1;
			const c = String(av).localeCompare(String(bv), 'ru', { numeric: true });
			return desc ? -c : c;
		});
	});

	let enroll = $state<{ code: string; expires_at: string; full_name: string; qr: string; url: string } | null>(null);
	let issuing = $state<number | null>(null);

	async function issueCode(w: MytragoWorker) {
		issuing = w.id;
		try {
			const res = await enrollCode(w.id);
			const url = `${window.location.origin}/m/enroll?code=${res.code}`;
			const qr = await QRCode.toDataURL(url, { width: 240, margin: 1 });
			enroll = { ...res, qr, url };
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка генерации кода');
		} finally {
			issuing = null;
		}
	}

	function closeEnroll() {
		enroll = null;
	}

	let appVersion = $state<{
		versionName: string | null;
		versionCode: number;
		sha256?: string;
		uploaded_at?: string;
	} | null>(null);
	let apkFile = $state<File | null>(null);
	let apkUploading = $state(false);

	async function loadAppVersion() {
		try {
			const res = await fetch('/api/mytrago/version', { credentials: 'include' });
			if (res.ok) appVersion = await res.json();
		} catch {
			/* нет версии — не критично */
		}
	}

	onMount(loadAppVersion);

	async function uploadApk() {
		if (!apkFile) return;
		apkUploading = true;
		try {
			const form = new FormData();
			form.append('file', apkFile);
			const res = await fetch('/api/mytrago/apk', {
				method: 'POST',
				body: form,
				credentials: 'include'
			});
			const body = (await res.json().catch(() => ({}))) as { error?: string };
			if (!res.ok) throw new Error(body.error ?? `HTTP ${res.status}`);
			toast('APK загружен');
			apkFile = null;
			await loadAppVersion();
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки APK');
		} finally {
			apkUploading = false;
		}
	}

	let unbinding = $state<number | null>(null);

	async function unbind(w: MytragoWorker, d: MytragoDevice) {
		if (!confirm(`Отвязать устройство сотрудника ${w.full_name}?`)) return;
		unbinding = d.id;
		try {
			await unbindDevice(d.id);
			toast('Устройство отвязано');
			queryClient.invalidateQueries({ queryKey: ['mytrago-devices'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отвязки');
		} finally {
			unbinding = null;
		}
	}
</script>

<div class="flex h-full flex-col">
	<div class="flex shrink-0 gap-1 border-b px-4 pt-2">
		<button
			type="button"
			class={`border-b-2 px-4 py-2 text-sm font-medium ${tab === 'tasks' ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
			onclick={() => (tab = 'tasks')}
		>
			Задания
		</button>
		<button
			type="button"
			class={`border-b-2 px-4 py-2 text-sm font-medium ${tab === 'reestrs' ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
			onclick={() => (tab = 'reestrs')}
		>
			Реестры
		</button>
		{#if canLoad}
			<button
				type="button"
				class={`border-b-2 px-4 py-2 text-sm font-medium ${tab === 'loading' ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
				onclick={() => (tab = 'loading')}
			>
				Загрузка
			</button>
		{/if}
		<button
			type="button"
			class={`border-b-2 px-4 py-2 text-sm font-medium ${tab === 'app' ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
			onclick={() => (tab = 'app')}
		>
			Приложение
		</button>
		{#if canFin}
			<button
				type="button"
				class={`border-b-2 px-4 py-2 text-sm font-medium ${tab === 'fin' ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
				onclick={() => (tab = 'fin')}
			>
				Финотчёт
			</button>
		{/if}
	</div>

	{#if tab === 'tasks'}
		<div class="min-h-0 flex-1 overflow-hidden">
			<OwnExecution />
		</div>
	{:else if tab === 'reestrs'}
		<div class="min-h-0 flex-1 overflow-hidden">
			<RegistryList source="own" />
		</div>
	{:else if tab === 'loading'}
		<InboundLoad />
	{:else if tab === 'fin'}
		<div class="min-h-0 flex-1 overflow-hidden">
			<MytragoFinReport />
		</div>
	{:else}
<div class="h-full overflow-auto p-4">
	<div class="mx-auto max-w-6xl space-y-4">
		<Card>
			<CardHeader>
				<CardDescription>Обновление приложения (APK)</CardDescription>
			</CardHeader>
			<CardContent class="space-y-2">
				<p class="text-sm">
					Текущая версия: <b>{appVersion?.versionName ?? '—'}</b> ({appVersion?.versionCode ?? 0})
					{#if appVersion?.uploaded_at}· {appVersion.uploaded_at}{/if}
				</p>
				<input
					type="file"
					accept=".apk,application/vnd.android.package-archive"
					class="block w-full text-sm"
					onchange={(e) => (apkFile = e.currentTarget.files?.[0] ?? null)}
				/>
				<p class="text-xs text-muted-foreground">Версия определяется автоматически по времени загрузки.</p>
				<Button onclick={uploadApk} disabled={!apkFile || apkUploading}>
					{apkUploading ? 'Загрузка…' : 'Загрузить APK'}
				</Button>
			</CardContent>
		</Card>

		<Card>
			<CardHeader>
				<CardDescription>Выдайте код привязки устройства сотруднику.</CardDescription>
			</CardHeader>
			<CardContent>
				{#if loading}
					<p class="text-sm text-muted-foreground">Загрузка…</p>
				{:else}
					<div class="mb-3">
						<input
							bind:value={workerSearch}
							placeholder="Поиск по фамилии"
							class="h-9 w-full max-w-xs rounded-md border border-input bg-background px-3 text-sm"
						/>
					</div>
					<Table>
						<TableHeader>
							<TableRow>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('full_name')}>ФИО {sortIndicator('full_name')}</TableHead>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('staff_id')}>Таб. № {sortIndicator('staff_id')}</TableHead>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('position')}>Должность {sortIndicator('position')}</TableHead>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('dept')}>Отделение {sortIndicator('dept')}</TableHead>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('locale')}>Офис {sortIndicator('locale')}</TableHead>
								<TableHead class="cursor-pointer select-none" onclick={() => toggleSort('device')}>Устройство {sortIndicator('device')}</TableHead>
								<TableHead class="text-right"></TableHead>
							</TableRow>
						</TableHeader>
						<TableBody>
							{#each sortedWorkers as w (w.id)}
								<TableRow>
									<TableCell class="max-w-64 truncate font-medium" title={w.full_name}>{w.full_name}</TableCell>
									<TableCell class="whitespace-nowrap">{w.staff_id}</TableCell>
									<TableCell class="max-w-64 truncate" title={w.position}>{w.position}</TableCell>
									<TableCell class="max-w-64 truncate" title={w.dept}>{w.dept}</TableCell>
									<TableCell class="whitespace-nowrap">{w.locale ?? '—'}</TableCell>
									<TableCell class="whitespace-nowrap text-xs">
										{#if deviceOf(w.id)}
											{@const d = deviceOf(w.id)!}
											<div class="flex items-center gap-1.5">
												<span class="inline-block size-2 rounded-full {d.active ? 'bg-green-500' : 'bg-gray-300'}"></span>
												<span>{d.active ? 'привязано' : 'отвязано'}</span>
											</div>
											<div class="text-muted-foreground">
												{d.active ? 'был(а) ' : ''}{formatTs(d.active ? d.last_seen_at : d.created_at)}
											</div>
										{:else}
											<span class="text-muted-foreground">—</span>
										{/if}
									</TableCell>
									<TableCell class="whitespace-nowrap text-right">
										{#if deviceOf(w.id)?.active}
											<Button
												size="sm"
												variant="outline"
												disabled={unbinding === deviceOf(w.id)?.id}
												onclick={() => unbind(w, deviceOf(w.id)!)}
											>
												{unbinding === deviceOf(w.id)?.id ? '…' : 'Отвязать'}
											</Button>
										{:else}
											<Button size="sm" disabled={issuing === w.id} onclick={() => issueCode(w)}>
												{issuing === w.id ? '…' : 'Выдать код'}
											</Button>
										{/if}
									</TableCell>
								</TableRow>
							{/each}
						</TableBody>
					</Table>
				{/if}
			</CardContent>
		</Card>
	</div>
</div>
	{/if}
</div>

{#if enroll}
	<div
		class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
		role="button"
		tabindex="-1"
		aria-label="Закрыть"
		onclick={(e) => {
			if (e.target === e.currentTarget) closeEnroll();
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape') closeEnroll();
		}}
	>
		<div class="w-full max-w-sm rounded-lg border bg-card p-4 shadow-lg" role="dialog" aria-modal="true">
			<div class="mb-3 flex items-center justify-between">
				<h3 class="text-base font-semibold">Код привязки</h3>
				<Button variant="ghost" size="icon-sm" onclick={closeEnroll} aria-label="Закрыть">
					<X class="size-4" />
				</Button>
			</div>
			<p class="text-sm text-muted-foreground">{enroll.full_name}</p>
			<div class="mt-3 flex flex-col items-center gap-3">
				{#if enroll.qr}
					<img src={enroll.qr} alt="QR-код" class="size-60 rounded-md border bg-white p-2" />
				{/if}
				<div class="rounded bg-muted px-4 py-2 text-center font-mono text-2xl tracking-widest">{enroll.code}</div>
				<p class="text-center text-xs text-muted-foreground">
					Действует до {enroll.expires_at?.slice(11, 16) ?? '—'}. Отсканируйте камерой телефона — откроется ссылка, устройство привяжется автоматически.
				</p>
			</div>
			<div class="mt-4 flex justify-end">
				<Button onclick={closeEnroll}>Закрыть</Button>
			</div>
		</div>
	</div>
{/if}
