import { api } from './client';
import type { DeptRow, FinReportPeriods } from './fin-report';

export interface MytragoFinCard {
	total: number;
	by_locale: { locale: string; count: number }[];
	cost: number;
}

export interface MytragoFinReportData {
	cards: {
		completed: MytragoFinCard;
		without_reestr: MytragoFinCard;
		ready: MytragoFinCard;
	};
	work_types: { label: string; count: number }[];
	total_cost: number;
	cost_rle: number;
	cost_rks: number;
}

export async function fetchMytragoFinReport(period: string): Promise<MytragoFinReportData> {
	return api<MytragoFinReportData>(
		`/api/fin-report/mytrago?period=${encodeURIComponent(period)}`
	);
}

export function fetchMytragoFinPeriods(): Promise<FinReportPeriods> {
	return api<FinReportPeriods>('/api/fin-report/mytrago/periods');
}

export interface MytragoFinDepts {
	rows: DeptRow[];
	total: DeptRow;
}

export function fetchMytragoFinDepts(period: string): Promise<MytragoFinDepts> {
	return api<MytragoFinDepts>(
		`/api/fin-report/mytrago/depts?period=${encodeURIComponent(period)}`
	);
}

export function fetchMytragoSupplementSum(
	period: string
): Promise<{ rle: number; rks: number }> {
	return api<{ rle: number; rks: number }>(
		`/api/fin-report/mytrago/supplement-sum?period=${encodeURIComponent(period)}`
	);
}

export function addMytragoToReport(
	period: string
): Promise<{ success: boolean; updated: number; period: string }> {
	return api('/api/fin-report/mytrago/add', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export function supplementMytragoReport(
	period: string,
	customer: string
): Promise<{ success: boolean; updated: number; task_numbers: string[] }> {
	return api<{ success: boolean; updated: number; task_numbers: string[] }>(
		'/api/fin-report/mytrago/supplement',
		{
			method: 'POST',
			body: JSON.stringify({ period, customer })
		}
	);
}

export function rollbackMytragoReport(
	period: string
): Promise<{ success: boolean; updated: number }> {
	return api<{ success: boolean; updated: number }>('/api/fin-report/mytrago/rollback', {
		method: 'POST',
		body: JSON.stringify({ period })
	});
}

export interface MytragoDownloadResult {
	blob: Blob;
	filename: string;
	added: number;
	rows: number;
}

export async function downloadMytragoReport(period: string): Promise<MytragoDownloadResult> {
	const res = await fetch('/api/fin-report/mytrago/download', {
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
		filename: match ? decodeURIComponent(match[1]) : `ВнеАлькор_${period}.xlsx`,
		added: Number(res.headers.get('X-Added') ?? '0'),
		rows: Number(res.headers.get('X-Rows') ?? '0')
	};
}

export async function uploadMytragoDiscrepancies(
	file: File
): Promise<{ success: boolean; updated: number; not_found: number; batch_id: string }> {
	const form = new FormData();
	form.append('data', file);
	const res = await fetch('/api/fin-report/mytrago/discrepancies', {
		method: 'POST',
		credentials: 'include',
		body: form
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка загрузки разногласий');
	}
	return (await res.json()) as {
		success: boolean;
		updated: number;
		not_found: number;
		batch_id: string;
	};
}

export function rollbackMytragoDiscrepancies(
	batchId: string
): Promise<{ success: boolean; restored: number }> {
	return api<{ success: boolean; restored: number }>(
		'/api/fin-report/mytrago/discrepancies/rollback',
		{
			method: 'POST',
			body: JSON.stringify({ batch_id: batchId })
		}
	);
}

export function discardMytragoDiscrepancies(batchId: string): Promise<{ success: boolean }> {
	return api<{ success: boolean }>('/api/fin-report/mytrago/discrepancies/discard', {
		method: 'POST',
		body: JSON.stringify({ batch_id: batchId })
	});
}
