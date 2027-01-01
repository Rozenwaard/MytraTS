export type RksStats = {
	consumers: number;
	points: number;
	tasks: number;
	matched: number;
	ulr_ref: number;
};

export type RksUploadResult = {
	success: boolean;
	stats: RksStats & { matched_code: number; matched_address: number; unmatched: number };
	total: number;
};

export type RksConsumer = {
	id: number;
	contract_number: string | null;
	energy_object_code: string | null;
	fl_yul: string | null;
	department: string | null;
	consumer_name: string | null;
	phone: string | null;
	points_count: number;
};

export type WorkReportOption = { id: number | null; short: string | null; needs_co: boolean };

export type RksTask = {
	task_number: string | null;
	task_source: string | null;
	task_type: string | null;
	work_type_in_task: string | null;
	created_at: string | null;
	task_text?: string | null;
	request_number?: string | null;
	upload_id?: number | null;
	upload_created_at?: string | null;
	planned_at?: string | null;
	planned_end?: string | null;
	due_date: string | null;
	customer: string | null;
	visit_reason: string | null;
	tag?: string | null;
	tags?: string[];
	subscriber_type: string | null;
	grid: string | null;
	personal_account: string | null;
	service_object_type: string | null;
	subscriber_name: string | null;
	phone: string | null;
	address: string | null;
	admin_district: string | null;
	h3_res12: string | null;
	lat: number | null;
	lng: number | null;
	meter_model: string | null;
	meter_installation_place: string | null;
	meter_serial_number: string | null;
	violations: string | null;
	meter_type: string | null;
	mpi: string | null;
	has_current_transformer: string | null;
	meter_status: string | null;
	executor: string | null;
	assignees: string[];
	executor_organization: string | null;
	co_executor: string | null;
	task_report: string | null;
	done_day: string | null;
	reestr_number: string | null;
	status: string | null;
	contract_status: string | null;
	norm: number | null;
	nedopusk_count?: number;
	work_type_options: WorkReportOption[];
	executor_options: string[];
	co_executor_required: boolean;
};

export type RksOptions = {
	customers: string[];
	subdivisions: Record<string, string[]>;
	work_types: { short: string; title: string; customer: string | null }[];
	assignment_types: Record<string, string[]>;
};

export type ObjectPoint = { tu_id: string; tu_number: string; active_task: string | null };

export const ASSIGNMENT_LABELS: Record<string, string> = {
	'КСП': 'Снятие контрольных показаний',
	'ИП': 'Инструментальная проверка',
	'Опломбировка': 'Опломбировка',
	'Распломбировка': 'Распломбировка'
};

export function assignmentLabel(value: string | null | undefined): string {
	if (!value) return '';
	return ASSIGNMENT_LABELS[value] ?? value;
}

export type RksUploadNewResult = {
	success: boolean;
	upload_id: number;
	rows_imported: number;
	rows_skipped: number;
	errors: { row?: number; error: string }[];
};

export type RksUploadBatch = {
	id: number;
	created_at: string | null;
	created_by: number | null;
	source_format: string | null;
	source_filename: string | null;
	request_number: string | null;
	letter_number: string | null;
	work_type: string | null;
	customer: string | null;
	grid: string | null;
	rows_total: number | null;
	rows_imported: number | null;
	rows_skipped: number | null;
	errors: { row?: number; error: string }[];
	tasks_total: number;
	tasks_kept: number;
	tasks_deletable: number;
};

export async function uploadRksNew(form: {
	file: File;
	fl_yul: 'ФЛ' | 'ЮЛ';
	request_number: string;
	letter_number: string;
	work_type?: string;
}): Promise<RksUploadNewResult> {
	const body = new FormData();
	body.append('file', form.file);
	body.append('fl_yul', form.fl_yul);
	body.append('request_number', form.request_number);
	body.append('letter_number', form.letter_number);
	if (form.work_type) body.append('work_type', form.work_type);
	const res = await fetch('/api/rks/uploads', { method: 'POST', credentials: 'include', body });
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as {
			error?: string;
			errors?: { row?: number; error: string }[];
		};
		throw new Error(payload.error ?? 'Ошибка загрузки');
	}
	return res.json();
}

export async function fetchRksUploads(limit = 50): Promise<{ items: RksUploadBatch[] }> {
	const res = await fetch(`/api/rks/uploads?limit=${limit}`, { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить историю загрузок');
	return res.json();
}

export async function cancelRksUpload(uploadId: number): Promise<{
	success: boolean;
	upload_id: number;
	deleted_tasks: number;
	kept_tasks: number;
	reports_deleted: number;
	photos_deleted: number;
	upload_deleted: boolean;
}> {
	const res = await fetch(`/api/rks/uploads/${uploadId}/cancel`, {
		method: 'POST',
		credentials: 'include'
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка отмены загрузки');
	}
	return res.json();
}

export function rksExportUrl(uploadId?: number | null): string {
	return uploadId ? `/api/rks/uploads/export?upload_id=${uploadId}` : '/api/rks/uploads/export';
}

export function rksReadingsUrl(): string {
	return '/api/rks/uploads/readings';
}

export function rksReadingsUlUrl(): string {
	return '/api/rks/uploads/readings-ul';
}

export async function uploadRks(file: File, ulrFile: File | null, taskType: string): Promise<RksUploadResult> {
	const form = new FormData();
	form.append('file', file);
	if (ulrFile) form.append('ulr_file', ulrFile);
	if (taskType) form.append('task_type', taskType);
	const res = await fetch('/api/rks/upload', { method: 'POST', credentials: 'include', body: form });
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка загрузки');
	}
	return res.json();
}

export async function fetchRksSummary(): Promise<RksStats> {
	const res = await fetch('/api/rks/summary', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить сводку');
	return res.json();
}

export async function fetchRksConsumers(limit = 100, offset = 0): Promise<{ total: number; items: RksConsumer[] }> {
	const res = await fetch(`/api/rks/consumers?limit=${limit}&offset=${offset}`, { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить потребителей');
	return res.json();
}

export async function fetchRksExecution(query?: { reestr?: string }): Promise<{ rows: RksTask[] }> {
	const params = new URLSearchParams();
	if (query?.reestr) params.set('reestr', query.reestr);
	const suffix = params.toString() ? `?${params.toString()}` : '';
	const res = await fetch(`/api/rks/execution${suffix}`, { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить список');
	return res.json();
}

export type RksTimeSlot = {
	start: string;
	end: string;
	available: boolean;
};

export type RksTimeSlots = {
	task_number: string;
	date: string;
	work_type: string | null;
	duration_hours: number;
	assignees: string[];
	planned_at: string | null;
	planned_end: string | null;
	slots: RksTimeSlot[];
};

export async function fetchRksTimeSlots(
	taskNumber: string,
	date: string,
	executors?: string[]
): Promise<RksTimeSlots> {
	const params = new URLSearchParams({ task_number: taskNumber, date });
	if (executors?.length) params.set('executors', executors.join(','));
	const res = await fetch(`/api/rks/execution/time-slots?${params.toString()}`, {
		credentials: 'include'
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Не удалось получить слоты');
	}
	return res.json();
}

export async function setRksTime(
	taskNumber: string,
	plannedAt: string | null,
	executors?: string[] | null
): Promise<{ success: boolean; planned_at: string | null; planned_end: string | null }> {
	const payload: Record<string, unknown> = { task_number: taskNumber, planned_at: plannedAt };
	if (executors !== undefined) payload.executors = executors;
	const res = await fetch('/api/rks/execution/time', {
		method: 'PATCH',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Не удалось сохранить время');
	}
	return res.json();
}

export async function fetchRksExecutorShortlist(): Promise<{ assignees: string[]; available: string[] }> {
	const res = await fetch('/api/rks/execution/executor-shortlist', { credentials: 'include' });
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Не удалось получить шортлист исполнителей');
	}
	return res.json();
}

export async function saveRksExecutorShortlist(assignees: string[]): Promise<{ success: boolean; assignees: string[] }> {
	const res = await fetch('/api/rks/execution/executor-shortlist', {
		method: 'PUT',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ assignees })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Не удалось сохранить шортлист исполнителей');
	}
	return res.json();
}

export type RksReestrListResponse = {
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
};

export async function fetchRksReestrList(): Promise<RksReestrListResponse> {
	const res = await fetch('/api/rks/reestr-list', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить список реестров');
	return res.json();
}

export type RksTaskReport = Record<string, string | number | null>;

export type RksTaskPhoto = {
	id: number;
	photo_type: string | null;
	caption?: string | null;
	width: number | null;
	height: number | null;
	created_at: string | null;
	url: string;
};

export async function fetchRksTaskReport(taskNumber: string): Promise<RksTaskReport | null> {
	const res = await fetch(`/api/rks/tasks/${encodeURIComponent(taskNumber)}/report`, {
		credentials: 'include'
	});
	if (!res.ok) throw new Error('Не удалось получить отчёт');
	const body = (await res.json()) as { report: RksTaskReport | null };
	return body.report;
}

export async function fetchRksTaskPhotos(taskNumber: string): Promise<RksTaskPhoto[]> {
	const res = await fetch(`/api/rks/tasks/${encodeURIComponent(taskNumber)}/photos`, {
		credentials: 'include'
	});
	if (!res.ok) throw new Error('Не удалось получить фото');
	const body = (await res.json()) as { photos: RksTaskPhoto[] };
	return body.photos;
}

export async function updateRksExecution(fields: {
	task_number: string;
	executor: string | null;
	co_executor: string | null;
	task_report: string | null;
	done_day: string | null;
	violations: string | null;
}): Promise<{ success: boolean; status: string }> {
	const res = await fetch('/api/rks/execution', {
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

export async function bulkAssign(taskNumbers: string[], executors: string[]): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/rks/execution/assign', {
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

export type RksReestrResult = {
	success: boolean;
	reestrs: { name: string; reestr_number: string; count: number }[];
	skipped: number;
	reestr_date: string;
};

export async function createRksReestr(taskNumbers: string[]): Promise<RksReestrResult> {
	const res = await fetch('/api/rks/reestr', {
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

export async function resetRksReestr(taskNumbers: string[]): Promise<{ success: boolean; cleared: number }> {
	const res = await fetch('/api/rks/reestr/reset', {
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

export async function tagRksTasks(taskNumbers: string[], tag: string): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/rks/tag', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers, tag })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка подписи');
	}
	return res.json();
}

export async function deleteRksTask(taskNumber: string): Promise<{
	success: boolean;
	task_number: string;
	status: string | null;
	reports_deleted: number;
	photos_deleted: number;
}> {
	const res = await fetch(`/api/rks/tasks/${encodeURIComponent(taskNumber)}`, {
		method: 'DELETE',
		credentials: 'include'
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка удаления задания');
	}
	return res.json();
}

export async function rollbackRksTask(taskNumber: string): Promise<{
	success: boolean;
	status: string;
	reports_deleted: number;
	photos_deleted: number;
	files_deleted: number;
}> {
	const res = await fetch('/api/rks/execution/rollback', {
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

export async function recallRksTasks(taskNumbers: string[]): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/rks/recall', {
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

export async function fetchRksTags(): Promise<string[]> {
	const res = await fetch('/api/owntask/tags', { credentials: 'include' });
	if (!res.ok) return [];
	const body = (await res.json().catch(() => ({}))) as { tags?: string[] };
	return body.tags ?? [];
}

export async function addRksTag(tag: string): Promise<string> {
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

export async function changeRksTaskReport(taskNumber: string, taskReport: string): Promise<{ success: boolean }> {
	const res = await fetch('/api/rks/task-report', {
		method: 'PATCH',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber, task_report: taskReport })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка замены вида работ');
	}
	return res.json();
}

export async function changeRksDueDate(taskNumbers: string[], dueDate: string): Promise<{ success: boolean; updated: number }> {
	const res = await fetch('/api/rks/due-date', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_numbers: taskNumbers, due_date: dueDate })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка изменения даты');
	}
	return res.json();
}

export async function fetchRksOptions(): Promise<RksOptions> {
	const res = await fetch('/api/rks/options', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить справочники');
	return res.json();
}

export async function fetchObjectPoints(taskNumber: string): Promise<{ points: ObjectPoint[] }> {
	const res = await fetch(`/api/rks/object-points?task_number=${encodeURIComponent(taskNumber)}`, { credentials: 'include' });
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка загрузки точек');
	}
	return res.json();
}

export async function addPoint(taskNumber: string, tuId: string): Promise<{ success: boolean; task_number: string }> {
	const res = await fetch('/api/rks/add-point', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber, tu_id: tuId })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка добавления точки');
	}
	return res.json();
}

export async function removeControl(taskNumber: string): Promise<{ success: boolean; deleted: number }> {
	const res = await fetch('/api/rks/remove-control', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ task_number: taskNumber })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка снятия с контроля');
	}
	return res.json();
}

export type MytragoWorker = {
	id: number;
	full_name: string;
	staff_id: string;
	position: string;
	dept: string;
	locale: string | null;
};

export async function fetchMytragoWorkers(): Promise<{ workers: MytragoWorker[] }> {
	const res = await fetch('/api/mytrago/workers', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить работников');
	return res.json();
}

export type EnrollCodeResult = { code: string; expires_at: string; full_name: string };

export async function enrollCode(userId: number): Promise<EnrollCodeResult> {
	const res = await fetch('/api/rks/enroll-code', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ user_id: userId })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка генерации кода');
	}
	return res.json();
}

export type MytragoDevice = {
	id: number;
	user_id: number;
	full_name: string | null;
	staff_id: string | null;
	dept: string | null;
	device_id: string;
	platform: string | null;
	app_version: string | null;
	created_at: string | null;
	last_seen_at: string | null;
	active: number;
};

export async function fetchMytragoDevices(): Promise<{ devices: MytragoDevice[] }> {
	const res = await fetch('/api/rks/devices', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить устройства');
	return res.json();
}

export async function unbindDevice(deviceId: number): Promise<{ success: boolean }> {
	const res = await fetch(`/api/rks/devices/${deviceId}/unbind`, {
		method: 'POST',
		credentials: 'include'
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка отвязки устройства');
	}
	return res.json();
}