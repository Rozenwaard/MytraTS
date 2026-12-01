// Спокойные цвета для тегов: не кричащие, но различимые.
const TONES = [
	'border-sky-200 bg-sky-50 text-sky-700',
	'border-amber-200 bg-amber-50 text-amber-700',
	'border-emerald-200 bg-emerald-50 text-emerald-700',
	'border-violet-200 bg-violet-50 text-violet-700',
	'border-slate-200 bg-slate-50 text-slate-600',
	'border-rose-200 bg-rose-50 text-rose-700'
];

export function tagTone(tag: string): string {
	if (tag === 'Срочно') return TONES[1];
	if (tag === 'Неопрос') return TONES[0];
	let hash = 0;
	for (let i = 0; i < tag.length; i++) hash = (hash * 31 + tag.charCodeAt(i)) | 0;
	return TONES[Math.abs(hash) % TONES.length];
}
