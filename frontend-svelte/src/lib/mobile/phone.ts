// До трёх телефонов, подходящих под формат X-XXX-XXX-XX-XX.
export function validPhones(raw: string | null, max = 3): string[] {
	if (!raw) return [];
	const re = /^(?:\+7|8)[-\s]?\d{3}[-\s]?\d{3}[-\s]?\d{2}[-\s]?\d{2}$/;
	return raw
		.split(/[;,\s]+/)
		.filter((part) => re.test(part))
		.slice(0, max);
}
