import { api } from './client';

export interface FinCardData {
	total: number;
	by_locale: { locale: string; count: number }[];
	cost: number;
}

export interface FinReportData {
	cards: {
		completed: FinCardData;
		without_reestr: FinCardData;
		with_errors: FinCardData;
		ready: FinCardData;
	};
	work_types: { label: string; count: number }[];
	total_cost: number;
	cost_psk: number;
	cost_rle: number;
	cost_rks: number;
}

export async function fetchFinReport(period: string): Promise<FinReportData> {
	return api<FinReportData>(`/api/fin-report?period=${encodeURIComponent(period)}`);
}

export interface FinReportPeriod {
	value: string;
	has_rows: boolean;
	is_current: boolean;
	is_archived: boolean;
	category: 'current' | 'previous' | 'old';
	can_form: boolean;
}

export interface FinReportPeriods {
	periods: FinReportPeriod[];
	default: string;
}

export async function fetchFinReportPeriods(): Promise<FinReportPeriods> {
	return api<FinReportPeriods>('/api/fin-report/periods');
}

export interface DeptRow {
	org: string;
	total: number;
	successful: number;
	unsuccessful: number;
	done: number;
	nedopusk: number;
	not_closed: number;
	sum: number;
}

export interface FinReportDepts {
	rows: DeptRow[];
	total: DeptRow;
}

export async function fetchFinReportDepts(period: string): Promise<FinReportDepts> {
	return api<FinReportDepts>(`/api/fin-report/depts?period=${encodeURIComponent(period)}`);
}

export async function supplementReport(
	period: string,
	customer: string
): Promise<{ success: boolean; updated: number; task_numbers: string[] }> {
	return api<{ success: boolean; updated: number; task_numbers: string[] }>('/api/fin-report/supplement', {
		method: 'POST',
		body: JSON.stringify({ period, customer })
	});
}

export async function fetchSupplementSum(
	period: string
): Promise<{ psk: number; rle: number; rks: number }> {
	return api<{ psk: number; rle: number; rks: number }>(
		`/api/fin-report/supplement-sum?period=${encodeURIComponent(period)}`
	);
}

export interface ArchiveProgress {
	status: string;
	moved: number;
	consumers: number;
	message?: string;
}

export async function startArchive(period: string): Promise<{ archive_id: string }> {
	return api<{ archive_id: string }>('/api/fin-report/archive', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export async function fetchArchiveProgress(archiveId: string): Promise<ArchiveProgress> {
	return api<ArchiveProgress>(`/api/fin-report/archive/progress/${archiveId}`);
}

export async function addToReport(
	period: string
): Promise<{ success: boolean; updated: number; period: string }> {
	return api('/api/fin-report/add', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export async function rollbackReport(
	period: string
): Promise<{ success: boolean; updated: number }> {
	return api<{ success: boolean; updated: number }>('/api/fin-report/rollback', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export async function uploadDiscrepancies(
	file: File
): Promise<{ success: boolean; updated: number; not_found: number; batch_id: string }> {
	const form = new FormData();
	form.append('data', file);
	const res = await fetch('/api/fin-report/discrepancies', {
		method: 'POST',
		credentials: 'include',
		body: form
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка загрузки разногласий');
	}
	return (await res.json()) as { success: boolean; updated: number; not_found: number; batch_id: string };
}

export async function rollbackDiscrepancies(
	batchId: string
): Promise<{ success: boolean; restored: number }> {
	return api('/api/fin-report/discrepancies/rollback', {
		method: 'POST',
		body: JSON.stringify({ batch_id: batchId })
	});
}

export async function discardDiscrepancies(
	batchId: string
): Promise<{ success: boolean }> {
	return api('/api/fin-report/discrepancies/discard', {
		method: 'POST',
		body: JSON.stringify({ batch_id: batchId })
	});
}

export async function recheckTasks(
	file: File
): Promise<{ blob: Blob; updated: number; not_found: number }> {
	const form = new FormData();
	form.append('data', file);
	const res = await fetch('/api/fin-report/recheck', {
		method: 'POST',
		credentials: 'include',
		body: form
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка повторной проверки');
	}
	const blob = await res.blob();
	const updated = Number(res.headers.get('X-Updated') ?? '0');
	const not_found = Number(res.headers.get('X-Not-Found') ?? '0');
	return { blob, updated, not_found };
}

export interface FinReportDownloadProgress {
	status: string;
	done: number;
	total: number;
	progress: number;
	message?: string;
}

export interface FinReportXlsxDownload {
	blob: Blob;
	filename: string;
	added: number;
	rows: number;
}

export async function downloadFinReportAlkor(period: string): Promise<FinReportXlsxDownload> {
	const res = await fetch('/api/fin-report/alkor/download', {
		method: 'POST',
		credentials: 'include',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ period })
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка формирования отчёта');
	}
	const blob = await res.blob();
	const disposition = res.headers.get('Content-Disposition') ?? '';
	const match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
	return {
		blob,
		filename: match ? decodeURIComponent(match[1]) : `ЛО ${period} без 1С.xlsx`,
		added: Number(res.headers.get('X-Added') ?? '0'),
		rows: Number(res.headers.get('X-Rows') ?? '0')
	};
}

export function startFinReportDownload(period: string): Promise<{ download_id: string }> {
	return api('/api/fin-report/download', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export function fetchFinReportDownloadProgress(
	downloadId: string
): Promise<FinReportDownloadProgress> {
	return api<FinReportDownloadProgress>(`/api/fin-report/download/progress/${downloadId}`);
}

export async function fetchFinReportDownloadResult(downloadId: string): Promise<Blob> {
	const res = await fetch(`/api/fin-report/download/result/${downloadId}`, {
		credentials: 'include'
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка скачивания отчёта');
	}
	return res.blob();
}
