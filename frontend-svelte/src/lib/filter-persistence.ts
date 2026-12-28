import { browser } from '$app/environment';

const STORAGE_PREFIX = 'mytra:filters:';

type FilterRecord = Record<string, unknown>;

/**
 * Загружает фильтры раздела из localStorage. Значения сохраняются между
 * переходами по разделам и перезагрузкой страницы; сбросить их должна только
 * кнопка сброса соответствующего фильтра.
 */
export function loadFilterState<T extends Record<string, unknown>>(
	section: string,
	defaults: T
): T {
	if (!browser) return { ...defaults };

	try {
		const raw = localStorage.getItem(STORAGE_PREFIX + section);
		if (!raw) return { ...defaults };
		const parsed: unknown = JSON.parse(raw);
		if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
			return { ...defaults };
		}

		const result: FilterRecord = { ...defaults };
		const stored = parsed as FilterRecord;
		for (const key of Object.keys(defaults)) {
			if (!(key in stored)) continue;
			const value = stored[key];
			const fallback = defaults[key];
			if (Array.isArray(fallback)) {
				if (Array.isArray(value) && value.every((item) => typeof item === 'string')) {
					result[key] = value;
				}
			} else if (typeof fallback === 'undefined') {
				if (typeof value === 'string') result[key] = value;
			} else if (typeof value === typeof fallback) {
				result[key] = value;
			}
		}
		return result as T;
	} catch {
		return { ...defaults };
	}
}

export function saveFilterState(section: string, state: FilterRecord): void {
	if (!browser) return;
	try {
		localStorage.setItem(STORAGE_PREFIX + section, JSON.stringify(state));
	} catch {
		// localStorage может быть недоступен (приватный режим/переполнение).
	}
}
