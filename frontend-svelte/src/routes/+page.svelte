<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { Capacitor } from '@capacitor/core';
	import { loadMobileAuth, getToken } from '$lib/mobile/auth.svelte';

	onMount(() => {
		// В нативном Capacitor-приложении (MytraGo) уже привязанное устройство
		// сразу открывает задания; экран привязки показываем только без токена.
		// В браузере — бэкофис (дашборд).
		if (Capacitor.isNativePlatform()) {
			loadMobileAuth();
			goto(getToken() ? '/m/tasks' : '/m/login');
		} else {
			goto('/dashboard');
		}
	});
</script>

