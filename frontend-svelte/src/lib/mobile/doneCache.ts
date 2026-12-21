import type { MobileTask } from './types';

// Кэш выполненных работ на телефоне: сегодня + вчера.
// Запись добавляется при успешном «Утвердить отчёт»; при загрузке списка
// всё, что старше «позавчера», вычищается (в полночь).

export interface DoneTask {
	task_number: string;
	completed_at: string; // ISO
	task: MobileTask;
	actPhotoMissing?: boolean;
	minutes?: number;
	/** Результат отчёта; старые записи (без поля) считаем успешными. */
	result?: string;
	/** Снимок payload отчёта для офлайн-архива (сегодня/вчера). */
	report?: Record<string, unknown>;
}

const KEY = 'rks.cache.done';
const STATS_KEY = 'rks.cache.done.stats';

export interface DayStats {
	count: number;
	minutes: number;
}

function startOfYesterday(): number {
	const d = new Date();
	d.setHours(0, 0, 0, 0);
	d.setDate(d.getDate() - 1);
	return d.getTime();
}

function dayKey(d: Date): string {
	const m = String(d.getMonth() + 1).padStart(2, '0');
	const day = String(d.getDate()).padStart(2, '0');
	return `${d.getFullYear()}-${m}-${day}`;
}

function loadDoneTasks(): DoneTask[] {
	try {
		const raw = localStorage.getItem(KEY);
		const arr = raw ? (JSON.parse(raw) as DoneTask[]) : [];
		return Array.isArray(arr) ? arr : [];
	} catch {
		return [];
	}
}

function loadStats(): Record<string, DayStats> {
	try {
		const raw = localStorage.getItem(STATS_KEY);
		const obj = raw ? (JSON.parse(raw) as Record<string, DayStats>) : {};
		return obj && typeof obj === 'object' ? obj : {};
	} catch {
		return {};
	}
}

function persist(items: DoneTask[]) {
	try {
		localStorage.setItem(KEY, JSON.stringify(items));
	} catch {
		/* quota — игнорируем */
	}
}

function persistStats(stats: Record<string, DayStats>) {
	try {
		localStorage.setItem(STATS_KEY, JSON.stringify(stats));
	} catch {
		/* quota — игнорируем */
	}
}

export function addDoneTask(
	task: MobileTask,
	minutes = 0,
	actPhotoMissing = false,
	result = 'успешно',
	report?: Record<string, unknown>
) {
	if (!task?.task_number || result !== 'успешно') return;
	const items = loadDoneTasks().filter((e) => e.task_number !== task.task_number);
	items.push({
		task_number: task.task_number,
		completed_at: new Date().toISOString(),
		task,
		actPhotoMissing,
		minutes,
		result,
		report
	});
	persist(items);

	const stats = loadStats();
	const k = dayKey(new Date());
	const prev = stats[k] ?? { count: 0, minutes: 0 };
	stats[k] = { count: prev.count + 1, minutes: Math.round((prev.minutes + (minutes || 0)) * 100) / 100 };
	persistStats(stats);
}

export function removeDoneTask(taskNumber: string) {
	const items = loadDoneTasks();
	const removed = items.filter((e) => e.task_number === taskNumber);
	if (removed.length === 0) return;
	persist(items.filter((e) => e.task_number !== taskNumber));
	const stats = loadStats();
	for (const e of removed) {
		const k = dayKey(new Date(e.completed_at));
		const prev = stats[k];
		if (!prev) continue;
		prev.count = Math.max(0, prev.count - 1);
		prev.minutes = Math.max(0, Math.round((prev.minutes - (e.minutes || 0)) * 100) / 100);
	}
	persistStats(stats);
}

export function markActPhotoUploaded(taskNumber: string) {
	const items = loadDoneTasks().map((e) =>
		e.task_number === taskNumber ? { ...e, actPhotoMissing: false } : e
	);
	persist(items);
}

// Удаление старых записей выполняется отдельной сессией (при следующем запуске
// приложения), а не в момент добавления фото акта. Так отчёт без фото акта и
// отчёт, к которому фото только что добавили, не исчезают в той же сессии.
export function cleanupDoneCache(): void {
	const cutoff = startOfYesterday();
	const all = loadDoneTasks();
	const keep: DoneTask[] = [];
	const removed: DoneTask[] = [];
	for (const e of all) {
		const t = new Date(e.completed_at).getTime();
		const old = Number.isNaN(t) || t < cutoff;
		if (!old || e.actPhotoMissing) keep.push(e);
		else removed.push(e);
	}
	if (removed.length === 0) return;
	persist(keep);
	const stats = loadStats();
	for (const e of removed) {
		const k = dayKey(new Date(e.completed_at));
		const prev = stats[k];
		if (!prev) continue;
		prev.count = Math.max(0, prev.count - 1);
		prev.minutes = Math.max(0, Math.round((prev.minutes - (e.minutes || 0)) * 100) / 100);
	}
	persistStats(stats);
}

export function getDoneTasks(): DoneTask[] {
	return loadDoneTasks()
		.filter((e) => !e.result || e.result === 'успешно')
		.sort((a, b) => new Date(b.completed_at).getTime() - new Date(a.completed_at).getTime());
}

export function getStats(): Record<string, DayStats> {
	return loadStats();
}
