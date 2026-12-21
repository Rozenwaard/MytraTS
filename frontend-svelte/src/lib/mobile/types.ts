// Типы мобильного контура РКС (/api/m/1/*).

export interface MobileDictItem {
	code: string;
	title: string;
	norm?: number;
	kind?: string | null;
	parent_code?: string | null;
}

export interface MobileDicts {
	act_type: MobileDictItem[];
	additional_work: MobileDictItem[];
	return_reason: MobileDictItem[];
	violation_group: MobileDictItem[];
	violation: MobileDictItem[];
	meter_ownership: MobileDictItem[];
	seal_type: MobileDictItem[];
	seal_place: MobileDictItem[];
	meter_rejection_reason: MobileDictItem[];
}

export interface MobileTask {
	task_number: string;
	task_source?: 'own' | 'rks' | string | null;
	work_type: string;
	customer: string | null;
	task_type: string | null;
	phase: string | null;
	due_date: string | null;
	status: string;
	subscriber_name: string | null;
	address: string | null;
	admin_district: string | null;
	lat: number | null;
	lng: number | null;
	coord_source: string | null;
	meter_serial: string | null;
	meter_model: string | null;
	tariff_count?: number | null;
	seal_number?: string | null;
	seal_place?: string | null;
	contract_number: string | null;
	energy_object_code: string | null;
	fl_yul: string | null;
	phone: string | null;
	last_result: string | null;
	nedopusk_count: number;
	letter_number: string | null;
	note: string | null;
	task_text?: string | null;
	planned_at?: string | null;
	planned_end?: string | null;
	tags: string[];
	norm: number;
}

export interface MobileWorker {
	id: number;
	full_name: string;
	staff_id: string | null;
	position: string;
	dept: string;
}

export interface SyncResponse {
	tasks: MobileTask[];
	dicts: MobileDicts;
	alcor: number;
	models: { model: string; phase: string }[];
	workers?: MobileWorker[];
	bar_norms?: Record<string, number>;
	seasonal_norm?: number;
	seasonal_norm_planned?: number;
	base_works: { short: string; norm: number }[];
}

export interface EnrollResponse {
	token: string;
	user: { full_name: string; staff_id: string };
}
