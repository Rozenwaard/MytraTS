export type BalanceRow = {
	id: number;
	source_row: number | null;
	source_department: string | null;
	district: string | null;
	route_number: string | null;
	executor: string | null;
	co_executors: string | null;
	act_type: string | null;
	act_date: string | null;
	address: string | null;
	eo_number: string | null;
	tu_code: string | null;
	meter_number: string | null;
	phase: string | null;
	work_type: string | null;
	region: string | null;
	grid: string | null;
	task_report: string | null;
	norm: number | null;
	department: string | null;
	locale: string | null;
	report: string | null;
	reestr_number: string | null;
	reestr_date: string | null;
	loaded_at: string | null;
};

export type BalanceUploadResult = {
	success: boolean;
	rows_total: number;
	rows_with_act: number;
	rows_matched: number;
	rows_imported: number;
	duplicates_merged: number;
	skipped_no_act: number;
	skipped_unmatched_executor: number;
	unmatched_executors: string[];
	skipped_unsupported_work: number;
	unsupported_works: Record<string, number>;
	empty_eo_rows: number[];
	empty_region_rows: number[];
	rows_inserted: number;
	rows_updated: number;
	reported_duplicates: number;
	reported_kept: number;
	unmatched_existing: number;
	loaded_at: string;
};

export type BalanceFilters = {
	branches: string[];
	executors: string[];
	works: string[];
	reports: string[];
	departments: string[];
};

export type BalanceWorker = {
	full_name: string;
	dept: string;
	position: string;
};

export type BalanceReestrMeta = {
	reestr_date: string | null;
	report: string | null;
	department: string | null;
	locale: string | null;
	grid: string | null;
	task_report: string | null;
	count: number;
};

export async function uploadBalances(file: File): Promise<BalanceUploadResult> {
	const body = new FormData();
	body.append('file', file);
	const res = await fetch('/api/balances/upload', {
		method: 'POST',
		credentials: 'include',
		body
	});
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(payload.error ?? 'Ошибка загрузки Балансов');
	}
	return res.json();
}

export async function fetchBalances(params: {
	search?: string;
	reestr?: string;
	only_without_reestr?: boolean;
	branch?: string;
	executor?: string;
	work?: string;
	report?: string;
	department?: string;
	page?: number;
	page_size?: number;
} = {}): Promise<{
	rows: BalanceRow[];
	total: number;
	page: number;
	page_size: number;
	filters: BalanceFilters;
	workers: BalanceWorker[];
}> {
	const q = new URLSearchParams();
	if (params.search) q.set('search', params.search);
	if (params.reestr) q.set('reestr', params.reestr);
	if (params.only_without_reestr) q.set('only_without_reestr', 'true');
	if (params.branch) q.set('branch', params.branch);
	if (params.executor) q.set('executor', params.executor);
	if (params.work) q.set('work', params.work);
	if (params.report) q.set('report', params.report);
	if (params.department) q.set('department', params.department);
	if (params.page) q.set('page', String(params.page));
	if (params.page_size) q.set('page_size', String(params.page_size));
	const res = await fetch(`/api/balances?${q.toString()}`, { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить Балансы');
	return res.json();
}

export async function fetchBalanceReestrs(): Promise<{
	reestrs: string[];
	meta: Record<string, BalanceReestrMeta>;
}> {
	const res = await fetch('/api/balances/reestr-list', { credentials: 'include' });
	if (!res.ok) throw new Error('Не удалось получить список реестров Балансов');
	return res.json();
}

export async function createBalanceReestr(ids: number[]): Promise<{
	success: boolean;
	reestrs: { name: string; reestr_number: string; count: number }[];
	skipped: number;
	reestr_date: string;
}> {
	const res = await fetch('/api/balances/reestr', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ ids })
	});
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(payload.error ?? 'Ошибка создания реестра');
	}
	return res.json();
}

export async function setBalanceCoexecutor(id: number, coExecutor: string): Promise<{
	success: boolean;
	co_executor: string;
}> {
	const res = await fetch('/api/balances/co-executor', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ id, co_executor: coExecutor })
	});
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(payload.error ?? 'Ошибка выбора соисполнителя');
	}
	return res.json();
}

export async function sendBalancesToReport(ids: number[], period: string): Promise<{
	success: boolean;
	updated: number;
	skipped: number;
	period: string;
}> {
	const res = await fetch('/api/balances/report', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ ids, period })
	});
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as { error?: string; skipped?: number };
		throw new Error(payload.error ?? 'Ошибка отправки в отчёт');
	}
	return res.json();
}

export async function resetBalanceReestr(ids: number[]): Promise<{ success: boolean; cleared: number }> {
	const res = await fetch('/api/balances/reestr/reset', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ ids })
	});
	if (!res.ok) {
		const payload = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(payload.error ?? 'Ошибка удаления из реестра');
	}
	return res.json();
}

export function balanceReestrUrl(reestrNumber: string): string {
	return `/api/balances/download-reestr/${encodeURIComponent(reestrNumber)}`;
}
