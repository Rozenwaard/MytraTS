<script lang="ts">
	import { Button } from '$lib/components/ui/button';

	let {
		title,
		value = '',
		placeholder = '',
		onSave,
		onCancel
	}: {
		title: string;
		value?: string;
		placeholder?: string;
		onSave: (value: string) => void;
		onCancel: () => void;
	} = $props();

	let local = $state(value);
</script>

<div class="fixed inset-0 z-[80] flex items-end justify-center bg-black/40 p-3 pb-6">
	<div class="w-full max-w-md rounded-2xl border bg-background p-4 shadow-2xl">
		<div class="mb-2 text-base font-semibold">{title}</div>
		<input
			bind:value={local}
			type="tel"
			inputmode="numeric"
			pattern="[0-9]*"
			autofocus
			class="h-12 w-full rounded-md border px-3 text-lg"
			{placeholder}
		/>
		<div class="mt-3 flex gap-2">
			<Button variant="outline" class="flex-1" onclick={onCancel}>Отмена</Button>
			<Button class="flex-1" onclick={() => onSave(local.trim())}>Готово</Button>
		</div>
	</div>
</div>
