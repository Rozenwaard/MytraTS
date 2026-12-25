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
	eo_code: string | null;
	phase: string | null;
	work_type: string | null;
	region: string | null;
	grid: string | null;
	task_report: string | null;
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
	report: string;
	loaded_at: string;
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
	page?: number;
	page_size?: number;
} = {}): Promise<{ rows: BalanceRow[]; total: number; page: number; page_size: number }> {
	const q = new URLSearchParams();
	if (params.search) q.set('search', params.search);
	if (params.reestr) q.set('reestr', params.reestr);
	if (params.only_without_reestr) q.set('only_without_reestr', 'true');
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
