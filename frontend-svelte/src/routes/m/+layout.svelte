<script lang="ts">
	import { goto } from '$app/navigation';
	import { browser } from '$app/environment';
	import { page } from '$app/state';
	import { loadMobileAuth, mobileAuth, getToken } from '$lib/mobile/auth.svelte';
	import { flushQueue, queueCount, setupAutoFlush } from '$lib/mobile/queue';
	import { cleanupDoneCache } from '$lib/mobile/doneCache';
	import { mobileApi } from '$lib/mobile/client';
	import { AppUpdater, type AppVersionInfo } from '$lib/mobile/updater';
	import { Capacitor } from '@capacitor/core';
	import { onMount } from 'svelte';
	import Settings from '@lucide/svelte/icons/settings';

	let { children } = $props();
	let menuOpen = $state(false);
	let updating = $state(false);
	let appVersion = $state('');
	let updateAvailable = $state<AppVersionInfo | null>(null);
	let updateDismissed = $state(false);
	let queueReports = $state(0);
	let queuePhotos = $state(0);
	let queueSending = $state(false);
	let queueMessage = $state('');

	async function refreshVersion() {
		if (!Capacitor.isNativePlatform()) return;
		try {
			appVersion = (await AppUpdater.getVersion()).versionName;
		} catch {
			/* версия недоступна */
		}
	}

	async function checkAvailableUpdate() {
		if (!Capacitor.isNativePlatform() || !getToken()) return;
		try {
			const info = await mobileApi<AppVersionInfo>('/api/mytrago/version');
			const current = await AppUpdater.getVersion();
			if ((info.versionCode ?? 0) > current.versionCode && info.url) {
				updateAvailable = info;
				updateDismissed = false;
			}
		} catch {
			/* нет сети — не мешаем работе */
		}
	}

	async function refreshQueue() {
		try {
			const counts = await queueCount();
			queueReports = counts.reports;
			queuePhotos = counts.photos;
		} catch {
			/* очередь недоступна — просто не показываем счётчик */
		}
	}

	async function sendQueuedReports() {
		if (queueSending) return;
		queueSending = true;
		queueMessage = '';
		try {
			const sent = await flushQueue();
			await refreshQueue();
			queueMessage = `Отправлено: ${sent.reports} отчётов, ${sent.photos} фото. Осталось: ${queueReports} отчётов, ${queuePhotos} фото`;
		} catch (e) {
			queueMessage = 'Ошибка отправки: ' + (e instanceof Error ? e.message : String(e));
			await refreshQueue();
		} finally {
			queueSending = false;
		}
	}

	async function installAvailable() {
		if (!updateAvailable?.url) return;
		updating = true;
		try {
			await AppUpdater.install({ url: updateAvailable.url, sha256: updateAvailable.sha256 });
			updateAvailable = null;
		} catch (e) {
			alert('Не удалось обновить: ' + (e instanceof Error ? e.message : String(e)));
		} finally {
			updating = false;
		}
	}

	onMount(() => {
		cleanupDoneCache();
		refreshVersion();
		void checkAvailableUpdate();
	});
	const isLogin = $derived(page.url.pathname === '/m/login');
	const isEnroll = $derived(page.url.pathname === '/m/enroll');
	const isRebind = $derived(isLogin && page.url.searchParams.get('rebind') === '1');

	$effect(() => {
		if (!browser) return;
		setupAutoFlush();
		loadMobileAuth();
		if (!mobileAuth.token && !isLogin && !isEnroll) goto('/m/login');
		else if (mobileAuth.token && (isLogin || isEnroll) && !isRebind) goto('/m/tasks');
	});
	async function checkUpdate() {
		menuOpen = false;
		if (!Capacitor.isNativePlatform()) {
			alert('Обновление доступно только в приложении');
			return;
		}
		updating = true;
		try {
			const info = await mobileApi<AppVersionInfo>('/api/mytrago/version');
			const current = await AppUpdater.getVersion();
			if ((info.versionCode ?? 0) > current.versionCode && info.url) {
				await AppUpdater.install({ url: info.url, sha256: info.sha256 });
			} else {
				alert(`Установлена последняя версия: ${current.versionName}`);
			}
		} catch (e) {
			alert('Не удалось проверить обновление: ' + (e instanceof Error ? e.message : String(e)));
		} finally {
			updating = false;
		}
	}
</script>

<div class="flex min-h-screen justify-center bg-muted/40">
	<div class="relative w-full max-w-md bg-background shadow-sm">
		{#if mobileAuth.token && !isLogin}
			<header
				class="relative z-[2000] flex items-center justify-between border-b px-4 pb-3"
				style="padding-top: calc(22px + var(--safe-area-inset-top, 0px));"
			>
				<span class="max-w-64 truncate text-sm font-semibold">MytraGo · {mobileAuth.fullName ?? ''}</span>
				<button
					onclick={() => {
						menuOpen = !menuOpen;
						if (menuOpen) {
							refreshVersion();
							void refreshQueue();
							queueMessage = '';
						}
					}}
					class="rounded p-1 text-muted-foreground hover:text-foreground"
					aria-label="Настройки"
				>
					<Settings class="size-5" />
				</button>
				{#if menuOpen}
					<button
						class="fixed inset-0 z-[1900] cursor-default"
						aria-label="Закрыть меню"
						onclick={() => (menuOpen = false)}
					></button>
					<div class="absolute right-3 top-12 z-[2100] w-56 rounded-md border bg-background p-1 shadow-lg">
						<button
							class="w-full rounded px-3 py-2 text-left text-sm hover:bg-accent"
							onclick={() => {
								menuOpen = false;
								goto('/m/login?rebind=1');
							}}
						>
							Перепривязать
						</button>
						<button
							class="w-full rounded px-3 py-2 text-left text-sm hover:bg-accent"
							onclick={() => {
								menuOpen = false;
								goto('/m/maps');
							}}
						>
							Карты
						</button>
						<button
							class="w-full rounded px-3 py-2 text-left text-sm hover:bg-accent disabled:opacity-50"
							disabled={updating}
							onclick={checkUpdate}
						>
							{updating ? 'Обновление…' : 'Обновить приложение'}
						</button>
						<div class="border-t px-3 py-2 text-xs text-muted-foreground">
							Версия {appVersion || '—'}
						</div>
						<button
							class="w-full rounded px-3 py-2 text-left text-sm hover:bg-accent disabled:opacity-50"
							disabled={queueSending || (queueReports === 0 && queuePhotos === 0)}
							onclick={sendQueuedReports}
						>
							{queueSending ? 'Отправка…' : 'Отправить отчёты'}
						</button>
						<div class="px-3 pb-2 text-xs text-muted-foreground">
							В очереди: {queueReports} отчётов, {queuePhotos} фото
						</div>
						{#if queueMessage}
							<div class="px-3 pb-2 text-xs text-muted-foreground">{queueMessage}</div>
						{/if}
					</div>
				{/if}
			</header>
		{/if}
		{#if updateAvailable && !updateDismissed}
			<div class="mx-3 mt-2 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
				<span class="min-w-0 flex-1">Доступна версия {updateAvailable.versionName ?? ''}</span>
				<button class="shrink-0 rounded-md bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground" onclick={installAvailable}>
					Обновить
				</button>
				<button class="shrink-0 px-1 text-lg leading-none text-amber-700" aria-label="Позже" onclick={() => (updateDismissed = true)}>×</button>
			</div>
		{/if}
		{@render children()}
		{#if updating}
			<div class="fixed inset-0 z-[200] flex flex-col items-center justify-center bg-black/40">
				<div class="size-12 animate-spin rounded-full border-4 border-white/40 border-t-white"></div>
				<p class="mt-3 text-sm font-medium text-white">Загрузка обновления…</p>
			</div>
		{/if}
	</div>
</div>
