export type CaptionedPhoto = {
	id: number;
	caption?: string | null;
};

/**
 * В серверной истории лежат все загрузки, включая пересъёмки одного слота.
 * Для галереи оставляем по одному — последнему — кадру на подпись.
 * Фото без подписи не сворачиваем: у старых записей caption ещё не было.
 */
export function latestPhotosByCaption<T extends CaptionedPhoto>(photos: T[]): T[] {
	const byCaption = new Map<string, T>();
	for (const photo of photos) {
		const caption = (photo.caption ?? '').trim();
		const key = caption || `__id_${photo.id}`;
		const previous = byCaption.get(key);
		if (!previous || photo.id > previous.id) byCaption.set(key, photo);
	}
	return [...byCaption.values()].sort((a, b) => a.id - b.id);
}
