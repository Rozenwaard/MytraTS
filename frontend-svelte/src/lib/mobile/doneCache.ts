import type { MobileTask } from './types';

// Кэш выполненных работ на телефоне: сегодня + вчера.
// Запись добавляется при успешном «Утвердить отчёт»; при загрузке списка
// всё, что старше «позавчера», вычищается (в полночь).

export interface DoneTask {
	task_number: string;
	completed_at: string; // ISO
	task: MobileTask;
}

const KEY = 'rks.cache.done';

function startOfYesterday(): number {
	const d = new Date();
	d.setHours(0, 0, 0, 0);
	d.setDate(d.getDate() - 1);
	return d.getTime();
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

function persist(items: DoneTask[]) {
	try {
		localStorage.setItem(KEY, JSON.stringify(items));
	} catch {
		/* quota — игнорируем */
	}
}

export function addDoneTask(task: MobileTask) {
	if (!task?.task_number) return;
	const items = loadDoneTasks().filter((e) => e.task_number !== task.task_number);
	items.push({ task_number: task.task_number, completed_at: new Date().toISOString(), task });
	persist(items);
}

export function getDoneTasks(): DoneTask[] {
	const cutoff = startOfYesterday();
	const items = loadDoneTasks().filter((e) => {
		const t = new Date(e.completed_at).getTime();
		return !Number.isNaN(t) && t >= cutoff;
	});
	persist(items);
	return items.sort((a, b) => new Date(b.completed_at).getTime() - new Date(a.completed_at).getTime());
}
