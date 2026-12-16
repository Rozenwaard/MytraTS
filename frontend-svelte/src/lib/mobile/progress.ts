import type { MobileTask } from './types';

const PROGRESS_PREFIX = 'mytra.progress.';

/**
 * Возвращает номера заданий, по которым на устройстве начат, но не отправлен отчёт.
 *
 * В новой карточке в прогрессе есть флаг `started`: он нужен, чтобы просто
 * открытая и закрытая карточка не превращалась в «Р». В старой карточке прогресс
 * писался только при реально начатом отчёте, поэтому отсутствие флага считаем
 * признаком начатого отчёта.
 */
export function unfinishedReportTaskNumbers(): string[] {
	if (typeof localStorage === 'undefined') return [];
	const out: string[] = [];
	for (let i = 0; i < localStorage.length; i++) {
		const key = localStorage.key(i);
		if (!key?.startsWith(PROGRESS_PREFIX)) continue;
		const taskNumber = key.slice(PROGRESS_PREFIX.length);
		if (!taskNumber) continue;
		const raw = localStorage.getItem(key);
		if (!raw) continue;
		try {
			const data = JSON.parse(raw) as Record<string, unknown> | null;
			if (!data || typeof data !== 'object') continue;
			// Новый формат: started явно. Старый: прогресс сам по себе означает начатый отчёт.
			const started = Object.prototype.hasOwnProperty.call(data, 'started')
				? Boolean(data.started)
				: true;
			if (started) out.push(taskNumber);
		} catch {
			// Битый черновик тоже не даёт потерять задание из вида.
			out.push(taskNumber);
		}
	}
	return out;
}

export function isUnfinishedReport(taskNumber: string, taskNumbers: string[]): boolean {
	return taskNumbers.includes(taskNumber);
}

export function isSeasonalTask(task: MobileTask | null | undefined): boolean {
	return task?.last_result === 'сезонное использование';
}
