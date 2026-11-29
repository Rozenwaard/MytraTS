// Отображаемое название вида работ на мобилке.
export function displayWorkType(value: string | null | undefined): string {
	if (!value) return '—';
	return /проверк\s*ро/i.test(value) ? 'Проверка ограничения' : value;
}
