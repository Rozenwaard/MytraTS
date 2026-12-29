export interface WorkDatePhoto {
	tag?: string;
	type?: string;
	capturedAt?: number;
}

const MOSCOW_TIME_ZONE = 'Europe/Moscow';

/**
 * Дата работ для мобильного отчёта:
 * 1) по последнему фото показаний;
 * 2) если фото показаний нет — по последнему любому фото, кроме фото акта;
 * 3) если фото нет — текущая дата по Москве.
 */
export function workDateFromPhotos(photos: WorkDatePhoto[], fallbackAt = Date.now()): string {
	const dated = photos.filter(
		(photo): photo is WorkDatePhoto & { capturedAt: number } =>
			typeof photo.capturedAt === 'number' &&
			Number.isFinite(photo.capturedAt) &&
			photo.capturedAt > 0
	);
	const readings = dated.filter(isReadingPhoto);
	const candidates = readings.length ? readings : dated.filter((photo) => !isActPhoto(photo));
	if (candidates.length === 0) return moscowDate(fallbackAt);
	return moscowDate(Math.max(...candidates.map((photo) => photo.capturedAt)));
}

function isReadingPhoto(photo: WorkDatePhoto): boolean {
	const tag = (photo.tag ?? '').trim();
	return photo.type === 'readings' || /^Показания тариф \d+/.test(tag);
}

function isActPhoto(photo: WorkDatePhoto): boolean {
	const tag = (photo.tag ?? '').trim();
	return photo.type === 'act' || tag === 'Акт' || tag === 'Акт неучтённого потребления';
}

function moscowDate(timestamp: number): string {
	const date = Number.isFinite(timestamp) ? new Date(timestamp) : new Date();
	const parts = new Intl.DateTimeFormat('ru-RU', {
		timeZone: MOSCOW_TIME_ZONE,
		year: 'numeric',
		month: '2-digit',
		day: '2-digit'
	}).formatToParts(date);
	const part = (type: Intl.DateTimeFormatPartTypes) =>
		parts.find((item) => item.type === type)?.value ?? '';
	return `${part('year')}-${part('month')}-${part('day')}`;
}
