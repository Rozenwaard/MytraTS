import type { RksTask, RksOptions, RksTaskReport, RksTaskPhoto, ObjectPoint } from './rks';

export type OwnTask = RksTask;
export type OwnOptions = RksOptions;
export type OwnTaskReport = RksTaskReport;
export type OwnTaskPhoto = RksTaskPhoto;
export type OwnObjectPoint = ObjectPoint;

export type OwnExecutionQuery = {
	page?: number;
	page_size?: number;
	search?: string;
	work_type?: string;
	status?: string;
	executor?: string;
	department?: string;
	district?: string;
	tag?: string;
	fl_yul?: string;
	done_from?: string;
	done_to?: string;
	reestr?: string;
	sort?: string;
	dir?: 'asc' | 'desc';
};

export type OwnExecutionFilterOptions = {
	work_types: string[];
	statuses: string[];
	executors: string[];
	districts: string[];
	departments: string[];
	tags: string[];
};

export function ownReport25Url(): string {
	return '/api/owntask/execution/report-25';
}

export async function fetchOwnExecution(query?: OwnExecutionQuery): Promise<{
	rows: OwnTask[];
	ids: string[];
	total: number;
	page: number;
	page_size: number;
	my_dept?: string;
	executor_details?: { full_name: string; dept: string }[];
	reassign_departments?: string[];
	filter_options?: OwnExecutionFilterOptions;
}> {
	const params = new URLSearchParams();
	for (const [key, value] of Object.entries(query ?? {})) {
		if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
	}
	const suffix = params.toString() ? `?${params.toString()}` : '';
	const res = await fetch(`/api/owntask/execution${suffix}`, { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить задания');
	return res.json();
}

export async function fetchOwnReestrList(): Promise<{
	reestrs: string[];
	meta: Record<
		string,
		{
			task_report?: string | null;
			customer?: string | null;
			assignee?: string | null;
			reestr_date?: string | null;
			count?: number;
		}
	>;
}> {
	const res = await fetch('/api/owntask/execution/reestr-list', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить список реестров');
	return res.json();
}

export async function updateOwnExecution(fields: {
	task_number: string;
	executor: string | null;
	co_executor: string | null;
	task_report: string | null;
	done_day: string | null;
	violations: string | null;
	due_date?: string | null;
}): Promise<{ success: boolean; status: string }> {
	const res = await fetch('/api/owntask/execution', {
		method: 'PATCH',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(fields)
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка сохранения');
	}
	return res.json();
}

export async function bulkAssignOwn(taskNumbers: string[], executors: string[]): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/owntask/execution/assign', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers, executors })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка назначения');
	}
	return res.json();
}

export async function changeOwnTaskReport(taskNumber: string, taskReport: string): Promise<{ success: boolean }> {
	const res = await fetch('/api/owntask/task-report', {
		method: 'PATCH',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber, task_report: taskReport })
	});
	if (!res.ok) throw new Error('Ошибка замены вида работ');
	return res.json();
}

export async function fetchOwnTags(): Promise<string[]> {
	const res = await fetch('/api/owntask/tags', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить теги');
	const body = (await res.json()) as { tags: string[] };
	return body.tags;
}

export async function addOwnTag(tag: string): Promise<string> {
	const res = await fetch('/api/owntask/tags', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ tag })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка добавления тега');
	}
	const body = (await res.json()) as { tag: string };
	return body.tag;
}

export async function tagOwnTasks(taskNumbers: string[], tag: string): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/owntask/execution/tag', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers, tag })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка подписывания');
	}
	return res.json();
}

export async function rollbackOwnTask(taskNumber: string): Promise<{
	success: boolean;
	status: string;
	reports_deleted: number;
	photos_deleted: number;
	files_deleted: number;
}> {
	const res = await fetch('/api/owntask/execution/rollback', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка отката задания');
	}
	return res.json();
}

export async function recallOwnTasks(taskNumbers: string[]): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/owntask/execution/recall', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка отзыва');
	}
	return res.json();
}

export async function reassignOwnTasks(taskNumbers: string[], department: string): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/owntask/execution/department', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers, department })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка перепривязки');
	}
	return res.json();
}

export type InboundStatus = {
	available: boolean;
	selected?: number;
	existing?: number;
	new_rows?: number;
	imported?: number;
	new_pending?: number;
	geocoded?: number;
	error?: string;
};

export async function fetchInboundStatus(): Promise<InboundStatus> {
	const res = await fetch('/api/owntask/inbound/status', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить статус inbound');
	return res.json();
}

export type InboundUploadOptions = {
	task_types: string[];
	fl_yul: string[];
	work_types: string[];
	grids: { grid: string; source: string }[];
	customer: string;
};

export async function fetchInboundOptions(): Promise<InboundUploadOptions> {
	const res = await fetch('/api/owntask/inbound/options', { credentials: 'include' });
	const body = (await res.json().catch(() => ({}))) as { error?: string };
	if (!res.ok) throw new Error(body.error ?? 'Не удалось получить справочники загрузки');
	return body as never;
}

export type InboundUploadResult = {
	success: boolean;
	inserted: number;
	skipped: number;
	batch_id: string;
	source: string;
	grid: string;
	work_type: string;
	task_type: string;
	fl_yul: string;
	basis: string;
	due_date: string;
	geocode_pending: number;
};

export async function uploadInboundFile(form: FormData): Promise<InboundUploadResult> {
	const res = await fetch('/api/owntask/inbound/upload', {
		method: 'POST',
		credentials: 'include',
		body: form
	});
	const body = (await res.json().catch(() => ({}))) as InboundUploadResult & { error?: string };
	if (!res.ok) throw new Error(body.error ?? 'Ошибка загрузки в inbound');
	return body;
}

export async function importInbound(): Promise<{
	success: boolean;
	inserted: number;
	linked: number;
	skipped: number;
	errors: number;
}> {
	const res = await fetch('/api/owntask/inbound/import', {
		method: 'POST',
		credentials: 'include'
	});
	const body = (await res.json().catch(() => ({}))) as { error?: string };
	if (!res.ok) throw new Error(body.error ?? 'Ошибка импорта');
	return body as never;
}

export async function syncInbound(): Promise<{
	success: boolean;
	geo: number;
	fields: number;
	departments: number;
	cleaned: number;
	skipped: number;
}> {
	const res = await fetch('/api/owntask/inbound/sync', {
		method: 'POST',
		credentials: 'include'
	});
	const body = (await res.json().catch(() => ({}))) as { error?: string };
	if (!res.ok) throw new Error(body.error ?? 'Ошибка синхронизации');
	return body as never;
}

export async function fetchOwnOptions(): Promise<OwnOptions> {
	const res = await fetch('/api/owntask/options', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить справочники');
	return res.json();
}

export async function fetchOwnObjectPoints(_taskNumber: string): Promise<{ points: OwnObjectPoint[] }> {
	return { points: [] };
}

export async function addOwnPoint(_taskNumber: string, _tuId: string): Promise<{ success: boolean; task_number: string }> {
	throw new Error('Добавление точек для owntask пока не поддерживается');
}

export async function removeOwnControl(taskNumber: string): Promise<{ success: boolean; deleted: number }> {
	const res = await fetch('/api/rks/remove-control', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber })
	});
	if (!res.ok) throw new Error('Не удалось снять с контроля');
	return res.json();
}

export async function createOwnReestr(taskNumbers: string[]): Promise<{ success: boolean; reestrs: { name: string; reestr_number: string; count: number }[]; skipped: number; reestr_date: string }> {
	const res = await fetch('/api/owntask/execution/reestr', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка создания реестра');
	}
	return res.json();
}

export async function resetOwnReestr(taskNumbers: string[]): Promise<{ success: boolean; cleared: number }> {
	const res = await fetch('/api/owntask/execution/reestr/reset', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка удаления из реестра');
	}
	return res.json();
}

export async function fetchOwnTaskReport(taskNumber: string): Promise<OwnTaskReport | null> {
	const res = await fetch(`/api/rks/tasks/${encodeURIComponent(taskNumber)}/report`, {
		credentials: 'include'
	});
	if (!res.ok) throw new Error('Не удалось получить отчёт');
	const body = (await res.json()) as { report: OwnTaskReport | null };
	return body.report;
}

export async function fetchOwnTaskPhotos(taskNumber: string): Promise<OwnTaskPhoto[]> {
	const res = await fetch(`/api/rks/tasks/${encodeURIComponent(taskNumber)}/photos`, {
		credentials: 'include'
	});
	if (!res.ok) throw new Error('Не удалось получить фото');
	const body = (await res.json()) as { photos: OwnTaskPhoto[] };
	return body.photos;
}
