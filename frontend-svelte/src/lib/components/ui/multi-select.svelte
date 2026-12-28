<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';

	let {
		options = [],
		value = $bindable<string[]>([]),
		allLabel = 'Все'
	} = $props<{
		options?: string[];
		value?: string[];
		allLabel?: string;
	}>();

	let open = $state(false);

	const label = $derived(
		value.length === 0
			? allLabel
			: value.length === 1
				? value[0]
				: `Поселений: ${value.length}`
	);

	function toggle(option: string) {
		value = value.includes(option)
			? value.filter((v: string) => v !== option)
			: [...value, option];
	}
</script>

<div class="relative">
	<button
		type="button"
		class="flex h-8 max-w-[300px] items-center gap-1 rounded-md border border-input bg-background px-2 text-sm"
		aria-expanded={open}
		onclick={() => (open = !open)}
	>
		<span class="truncate">{label}</span>
		<ChevronDown class="size-4 shrink-0" />
	</button>

	{#if open}
		<button
			type="button"
			class="fixed inset-0 z-40 cursor-default"
			aria-label="Закрыть список"
			onclick={() => (open = false)}
		></button>
		<div class="absolute left-0 z-50 mt-1 max-h-80 w-[320px] overflow-y-auto rounded-md border bg-background p-1 shadow-lg">
			<button
				type="button"
				class="flex w-full items-center rounded px-2 py-1 text-left text-sm hover:bg-muted"
				onclick={() => (value = [])}
			>
				{allLabel}
			</button>
			{#each options as option (option)}
				<label class="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm hover:bg-muted">
					<input
						type="checkbox"
						class="size-4"
						checked={value.includes(option)}
						onchange={() => toggle(option)}
					/>
					<span>{option}</span>
				</label>
			{/each}
		</div>
	{/if}
</div>
