<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { toStore, fromStore } from 'svelte/store';
	import { queryClient } from '$lib/query';
	import { latestPhotosByCaption } from '$lib/photo-gallery';
	import { loadFilterState, saveFilterState } from '$lib/filter-persistence';
	import { fetchRksExecution, updateRksExecution, bulkAssign, createRksReestr, resetRksReestr, rollbackRksTask, deleteRksTask, tagRksTasks, recallRksTasks, fetchRksTags, addRksTag, changeRksTaskReport, fetchRksOptions, fetchObjectPoints, addPoint, removeControl, assignmentLabel, fetchRksTaskReport, fetchRksTaskPhotos, rksExportUrl, rksReadingsUrl, rksReadingsUlUrl, fetchRksTimeSlots, setRksTime, fetchRksExecutorShortlist, saveRksExecutorShortlist, type RksTask, type RksOptions, type ObjectPoint, type RksTaskReport, type RksTaskPhoto, type RksTimeSlot } from '$lib/api/rks';
	import {
		Table,
		TableBody,
		TableCell,
		TableHead,
		TableHeader,
		TableRow
	} from '$lib/components/ui/table';
	import { Skeleton } from '$lib/components/ui/skeleton';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import MultiSelect from '$lib/components/ui/multi-select.svelte';
	import { toast } from '$lib/store/toast.svelte';
	import { auth } from '$lib/store/auth.svelte';
	import { copyText } from '$lib/clipboard';
	import CalendarCheck from '@lucide/svelte/icons/calendar-check';
	import CalendarClock from '@lucide/svelte/icons/calendar-clock';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import ChevronsLeft from '@lucide/svelte/icons/chevrons-left';
	import ChevronsRight from '@lucide/svelte/icons/chevrons-right';
	import Search from '@lucide/svelte/icons/search';
	import Plus from '@lucide/svelte/icons/plus';
	import Ban from '@lucide/svelte/icons/ban';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import FileText from '@lucide/svelte/icons/file-text';
	import Images from '@lucide/svelte/icons/images';
	import X from '@lucide/svelte/icons/x';
	import type { Component } from 'svelte';
	import { gridDisk } from 'h3-js';

	const HEADER_ICONS: Partial<Record<keyof RksTask, Component>> = {
		reestr_number: ListChecks,
		planned_at: CalendarCheck
	};

	const COLUMNS: { key: keyof RksTask; header: string; width: string }[] = [
		{ key: 'customer', header: 'Заказчик', width: 'w-14' },
		{ key: 'work_type_in_task', header: 'Поручение', width: 'w-32' },
		{ key: 'due_date', header: 'Завершить', width: 'w-20' },
		{ key: 'personal_account', header: 'Номер ЭО', width: 'w-24' },
		{ key: 'address', header: 'Адрес', width: 'w-60' },
		{ key: 'executor', header: 'Исполнитель', width: 'w-40' },
		{ key: 'status', header: 'Статус задания', width: 'w-24' },
		{ key: 'reestr_number', header: 'Реестр', width: 'w-8' },
		{ key: 'planned_at', header: 'Есть согласованная дата работ', width: 'w-10' }
	];

	type FieldDef = {
		key: keyof RksTask;
		label: string;
		edit?: 'executor' | 'work' | 'date' | 'co' | 'checkbox';
		value?: (row: RksTask) => string | null;
	};

	const GROUPS: { title: string; fields: FieldDef[] }[] = [
		{
			title: 'Задание',
			fields: [
				{ key: 'task_number', label: 'Номер задания' },
				{ key: 'created_at', label: 'Создано' },
				{ key: 'visit_reason', label: 'Основание' },
				{ key: 'grid', label: 'Сеть' },
				{ key: 'task_type', label: 'Вид задания' },
				{ key: 'task_text', label: 'Комментарий' },
				{ key: 'tag', label: 'Тэг' }
			]
		},
		{
			title: 'Потребитель',
			fields: [
				{ key: 'subscriber_name', label: 'Потребитель' },
				{ key: 'phone', label: 'Телефон' },
				{ key: 'subscriber_type', label: 'Тип потребителя' },
				{ key: 'service_object_type', label: 'Объект' },
				{ key: 'meter_status', label: 'Номер ТУ' },
				{
					key: 'nedopusk_count',
					label: 'Недопуск',
					value: (row) => ((row.nedopusk_count ?? 0) > 0 ? 'да' : '-')
				}
			]
		},
		{
			title: 'ПУ',
			fields: [
				{ key: 'meter_installation_place', label: 'Место ПУ' },
				{ key: 'meter_model', label: 'Модель ПУ' },
				{ key: 'meter_serial_number', label: 'Номер ПУ' },
				{ key: 'meter_type', label: 'Тип ПУ' },
				{ key: 'mpi', label: 'МПИ' },
				{ key: 'has_current_transformer', label: 'Подключение ПУ' }
			]
		},
		{
			title: 'Исполнение',
			fields: [
				{ key: 'done_day', label: 'Дата работ' },
				{ key: 'task_report', label: 'Вид работ в отчёте' },
				{ key: 'violations', label: 'Составлен акт БУ' },
				{ key: 'co_executor', label: 'Соисполнитель' }
			]
		}
	];

	const query = createQuery<{ rows: RksTask[] }>(
		toStore(() => ({
			queryKey: ['rks-execution'],
			queryFn: () => fetchRksExecution()
		}))
	);
	const result = fromStore(query);
	const rows = $derived(result.current.data?.rows ?? []);
	const loading = $derived(result.current.isPending);

	let sortKey = $state<keyof RksTask | null>(null);
	let sortDesc = $state(false);

	function setSort(key: keyof RksTask) {
		if (sortKey === key) {
			if (sortDesc) {
				sortKey = null;
				sortDesc = false;
			} else {
				sortDesc = true;
			}
		} else {
			sortKey = key;
			sortDesc = false;
		}
	}

	function sortIndicator(key: keyof RksTask) {
		if (sortKey !== key) return '';
		return sortDesc ? ' ↓' : ' ↑';
	}

	function taskNumberValue(v: unknown): number {
		if (v == null) return 0;
		const n = parseInt(String(v).split('-')[0], 10);
		return Number.isNaN(n) ? 0 : n;
	}

	const FILTER_DEFAULTS = {
		searchQuery: '',
		customerFilter: '',
		workTypeFilter: '',
		flYulFilter: '',
		statusFilter: '',
		tagFilter: '',
		executorFilter: '',
		districtFilter: [] as string[],
		doneFrom: '',
		doneTo: ''
	};
	const restoredFilters = loadFilterState('rks-execution', FILTER_DEFAULTS);
	let searchQuery = $state(restoredFilters.searchQuery);
	let customerFilter = $state(restoredFilters.customerFilter);
	let workTypeFilter = $state(restoredFilters.workTypeFilter);
	let flYulFilter = $state(restoredFilters.flYulFilter);
	let statusFilter = $state(restoredFilters.statusFilter);
	let tagFilter = $state(restoredFilters.tagFilter);
	let executorFilter = $state(restoredFilters.executorFilter);
	let districtFilter = $state<string[]>(restoredFilters.districtFilter);
	let doneFrom = $state(restoredFilters.doneFrom);
	let doneTo = $state(restoredFilters.doneTo);

	$effect(() => {
		saveFilterState('rks-execution', {
			searchQuery,
			customerFilter,
			workTypeFilter,
			flYulFilter,
			statusFilter,
			tagFilter,
			executorFilter,
			districtFilter,
			doneFrom,
			doneTo
		});
	});
	let nearbyOpen = $state(false);
	let nearbyZoom = $state(5);
	let nearbyRef = $state<string | null>(null);
	let assignOpen = $state(false);
	let assignExecutors = $state<string[]>([]);
	let assignBusy = $state(false);
	let tagOpen = $state(false);
	let tagValue = $state('');
	let tagNew = $state('');
	let tagOptions = $state<string[]>([]);
	let tagBusy = $state(false);
	let tagLoading = $state(false);
	let recallBusy = $state(false);
	let rollbackBusy = $state<string | null>(null);
	let deleteBusy = $state<string | null>(null);
	let timeOpen = $state(false);
	let timeTask = $state<RksTask | null>(null);
	let timeDate = $state('');
	let timeSlots = $state<RksTimeSlot[]>([]);
	let timeDuration = $state(1);
	let timeAssignees = $state<string[]>([]);
	let timeExecutors = $state<string[]>([]);
	let timeSelected = $state('');
	let timeLoading = $state(false);
	let timeBusy = $state(false);
	let timeError = $state('');
	let executorShortlist = $state<string[]>([]);
	let executorShortlistAvailable = $state<string[]>([]);
	let executorShortlistLoaded = $state(false);
	let shortlistOpen = $state(false);
	let shortlistDraft = $state<string[]>([]);
	let shortlistBusy = $state(false);
	let shortlistError = $state('');

	function resetFilters() {
		searchQuery = '';
		customerFilter = '';
		workTypeFilter = '';
		statusFilter = '';
		tagFilter = '';
		executorFilter = '';
		districtFilter = [];
		flYulFilter = '';
		doneFrom = '';
		doneTo = '';
		selected = new Set();
	}

	const workTypeOptions = $derived(
		[...new Set(rows.map((r) => r.work_type_in_task).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const statusOptions = $derived([
		...new Set(rows.map((r) => r.status).filter((v): v is string => !!v))
	].sort((a, b) => a.localeCompare(b, 'ru')).concat('Недопуск'));
	const executorOptions = $derived(
		[...new Set(rows.flatMap((r) => r.assignees ?? []).filter(Boolean))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const tagFilterOptions = $derived(
		[...new Set(rows.flatMap((r) => r.tags ?? []).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const districtOptions = $derived(
		[...new Set(rows.map((r) => r.admin_district).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const customerOptions = $derived(
		[...new Set(rows.map((r) => r.customer).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);

	function openNearby() {
		nearbyRef = [...selected][0] ?? null;
		nearbyOpen = nearbyRef != null;
	}

	const nearbyH3 = $derived.by(() => {
		if (!nearbyRef) return new Set<string>();
		const row = rows.find((r) => r.task_number === nearbyRef);
		return row?.h3_res12 ? new Set(gridDisk(row.h3_res12, nearbyZoom)) : new Set<string>();
	});

	const nearbyRows = $derived.by(() => {
		if (!nearbyOpen) return [];
		const cf = customerFilter;
		const wf = workTypeFilter;
		return rows.filter(
			(r) =>
				r.h3_res12 &&
				nearbyH3.has(r.h3_res12) &&
				r.task_number !== nearbyRef &&
				r.status !== 'Выполнено' &&
				r.status !== 'Отправлено' &&
				(!cf || r.customer === cf) &&
				(!wf || r.work_type_in_task === wf)
		);
	});

	// Цель массового назначения: при открытой панели «рядом» — весь зум + опорная строка.
	const assignTarget = $derived.by(() => {
		if (nearbyOpen) {
			const set = new Set(nearbyRows.map((r) => r.task_number).filter((v): v is string => !!v));
			if (nearbyRef) set.add(nearbyRef);
			return [...set];
		}
		return [...selected];
	});

	const executorList = $derived(rows[0]?.executor_options ?? []);
	const shortlistChoices = $derived(
		executorShortlistAvailable.length > 0 ? executorShortlistAvailable : executorList
	);
	const timeExecutorChoices = $derived.by(() => {
		const source = executorShortlist.length > 0
			? shortlistChoices.filter((name) => executorShortlist.includes(name))
			: shortlistChoices;
		return [...new Set([...source, ...timeExecutors])];
	});

	function toggleAssignExecutor(name: string) {
		assignExecutors = assignExecutors.includes(name)
			? assignExecutors.filter((e) => e !== name)
			: [...assignExecutors, name];
	}

	async function submitAssign() {
		if (assignExecutors.length === 0 || assignTarget.length === 0) return;
		assignBusy = true;
		try {
			await bulkAssign(assignTarget, assignExecutors);
			toast('Назначено');
			selected = new Set();
			assignOpen = false;
			assignExecutors = [];
			nearbyOpen = false;
			nearbyRef = null;
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка назначения');
		} finally {
			assignBusy = false;
		}
	}

	const filteredRows = $derived.by(() => {
		const q = searchQuery.trim().toLowerCase();
		const cf = customerFilter;
		const wf = workTypeFilter;
		const sf = statusFilter;
		const tf = tagFilter;
		const ef = executorFilter;
		const df = districtFilter;
		const fy = flYulFilter;
		const dFrom = doneFrom;
		const dTo = doneTo;
		return rows.filter((r) => {
			if (cf && r.customer !== cf) return false;
			if (wf && r.work_type_in_task !== wf) return false;
			if (sf === 'Недопуск') {
				if ((r.nedopusk_count ?? 0) === 0) return false;
			} else if (sf && r.status !== sf) return false;
			if (tf === '__none__') {
				if ((r.tags ?? []).length > 0) return false;
			} else if (tf && !(r.tags ?? []).includes(tf)) return false;
			if (ef && !(r.assignees ?? []).includes(ef)) return false;
			if (df.length > 0 && !df.includes(r.admin_district ?? '')) return false;
			if (fy && r.subscriber_type !== fy) return false;
			if (dFrom && (!r.done_day || r.done_day < dFrom)) return false;
			if (dTo && (!r.done_day || r.done_day > dTo)) return false;
			if (!q) return true;
			const reason = (r.visit_reason ?? '').toLowerCase();
			const name = (r.subscriber_name ?? '').toLowerCase();
			const address = (r.address ?? '').toLowerCase();
			const eo = (r.personal_account ?? '').toLowerCase();
			return reason.includes(q) || name.includes(q) || address.includes(q) || eo.includes(q);
		});
	});

	const sortedRows = $derived.by(() => {
		if (!sortKey) return filteredRows;
		const key = sortKey;
		const desc = sortDesc;
		return [...filteredRows].sort((a, b) => {
			const av = a[key];
			const bv = b[key];
			if (av == null && bv == null) return 0;
			if (av == null) return 1;
			if (bv == null) return -1;
			const c = key === 'task_number'
				? taskNumberValue(av) - taskNumberValue(bv)
				: (typeof av === 'number' && typeof bv === 'number' ? av - bv : String(av).localeCompare(String(bv), 'ru'));
			return desc ? -c : c;
		});
	});

	const perPage = 50;
	let page = $state(1);

	const total = $derived(filteredRows.length);
	const totalPages = $derived(Math.max(1, Math.ceil(total / perPage)));
	const paginatedRows = $derived.by(() => {
		const start = (page - 1) * perPage;
		return sortedRows.slice(start, start + perPage);
	});

	$effect(() => {
		if (page > totalPages) page = totalPages;
	});

	$effect(() => {
		// при изменении фильтров возвращаемся на первую страницу
		void searchQuery;
		void customerFilter;
		void workTypeFilter;
		void statusFilter;
		void tagFilter;
		void executorFilter;
		void districtFilter;
		void flYulFilter;
		void doneFrom;
		void doneTo;
		selected = new Set();
		page = 1;
	});

	function goToPage(p: number) {
		if (p >= 1 && p <= totalPages) page = p;
	}

	function pageItems(current: number, total: number): (number | '…')[] {
		if (total <= 1) return [1];
		const neighbors = new Set<number>([1, total]);
		for (let i = current - 2; i <= current + 2; i++) {
			if (i >= 1 && i <= total) neighbors.add(i);
		}
		const sorted = [...neighbors].sort((a, b) => a - b);
		const result: (number | '…')[] = [];
		let prev = 0;
		for (const n of sorted) {
			if (n - prev > 1) result.push('…');
			result.push(n);
			prev = n;
		}
		return result;
	}

	const optionsQuery = createQuery<RksOptions>(
		toStore(() => ({
			queryKey: ['rks-options'],
			queryFn: () => fetchRksOptions()
		}))
	);
	const optionsResult = fromStore(optionsQuery);
	const workTypes = $derived(optionsResult.current.data?.work_types ?? []);

	const today = (() => {
		const d = new Date();
		return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
	})();

	let expanded = $state<Set<string>>(new Set());
	let selected = $state<Set<string>>(new Set());

	let reportOpen = $state(false);
	let reportLoading = $state(false);
	let reportTask = $state('');
	let reportData = $state<RksTaskReport | null>(null);
	let photosOpen = $state(false);
	let photosLoading = $state(false);
	let photosTask = $state('');
	let photos = $state<RksTaskPhoto[]>([]);
	let photoIndex = $state<number | null>(null);
	let photoZoom = $state(1);
	let photoOffsetY = $state(0);

	const PHOTO_LABELS: Record<string, string> = {
		general: 'Фото', object: 'Объект', meter: 'Прибор учёта', readings: 'Показания',
		act: 'Акт', nedopusk: 'Недопуск', connection: 'Подключение', seal: 'Пломба',
		violation: 'Нарушение', absence: 'Отсутствие', non_operation: 'Неэксплуатация'
	};

	function photoLabel(type: string | null): string {
		return PHOTO_LABELS[type ?? ''] ?? type ?? 'Фото';
	}

	function stepPhoto(delta: number) {
		if (photoIndex == null || photos.length === 0) return;
		photoIndex = (photoIndex + delta + photos.length) % photos.length;
		photoZoom = 1;
		photoOffsetY = 0;
	}

	function togglePhotoZoom() {
		photoZoom = photoZoom > 1 ? 1 : 2;
		photoOffsetY = 0;
	}

	function wheelPhoto(event: WheelEvent) {
		event.preventDefault();
		photoOffsetY = Math.min(800, Math.max(-800, photoOffsetY - event.deltaY));
	}

	const allSelected = $derived(filteredRows.length > 0 && filteredRows.every((r) => selected.has(r.task_number ?? '')));

	function toggleExpanded(id: string) {
		const next = new Set(expanded);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		expanded = next;
	}

	function toggleSelected(id: string) {
		const next = new Set(selected);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selected = next;
	}

	function toggleAll() {
		if (allSelected) selected = new Set();
		else selected = new Set(filteredRows.map((r) => r.task_number ?? '').filter(Boolean));
	}

	const REPORT_BARS: [string, string][] = [
		['result', 'Результат'],
		['status', 'Статус'],
		['done_day', 'Дата работ'],
		['object_detected', 'Объект найден'],
		['object_present', 'Объект в наличии'],
		['object_in_operation', 'Объект эксплуатируется'],
		['object_purpose', 'Назначение использования'],
		['is_connected', 'Подключение'],
		['inspection_admitted', 'Осмотр ПУ возможен'],
		['connected_to_mkd', 'Сети МКД'],
		['no_access', 'Нет доступа'],
		['high_pu', 'ПУ на высоте'],
		['vpu_no_remote', 'ВПУ без пульта'],
		['network_object_type', 'Тип сетевого объекта'],
		['network_object_name', 'Сетевой объект'],
		['meter_installation_place', 'Способ установки ПУ'],
		['meter_installation_zone', 'Место установки ПУ'],
		['mpi_expired', 'Вышел срок МПИ'],
		['restore_account', 'Восстановить учёт'],
		['bypass', 'Подключение в обход ПУ'],
		['no_damage', 'ПУ без повреждений'],
		['damage_reasons', 'Повреждения ПУ'],
		['seals_ok', 'Пломбы в сохранности'],
		['seal_reasons', 'Повреждения пломб'],
		['binding_incorrect', 'Некорректная привязка'],
		['meter_absent', 'ПУ отсутствует'],
		['new_vpu_installed', 'Установлен новый ПУ'],
		['meter_admission_result', 'Допуск нового ПУ'],
		['meter_high', 'ПУ установлен на высоте'],
		['instrumental_conclusion', 'Результат ИП'],
		['instrumental_violation', 'Выявлено нарушение ИП'],
		['instrumental_violation_type', 'Нарушение ИП'],
		['instrumental_phase', 'Фаза ТТ'],
		['instrumental_coefficient', 'Коэффициент трансформации'],
		['co_executor', 'Соисполнитель'],
		['meter_branch', 'Соответствие ПУ'],
		['final_meter_status', 'Наличие приборного учёта'],
		['meter_serial_number', 'Номер ПУ'],
		['meter_rejection_reason', 'Причина недопуска'],
		['meter_model', 'Модель ПУ'],
		['meter_type', 'Тип ПУ'],
		['meter_ownership', 'Принадлежность ПУ'],
		['tariff_count', 'Число тарифов'],
		['t1', 'T1'],
		['t2', 'T2'],
		['t3', 'T3'],
		['seal_place', 'Место пломбы'],
		['seal_type', 'Тип пломбы'],
		['seal_number', 'Номер пломбы'],
		['seal_installed', 'Пломба установлена'],
		['seals_json', 'Пломбы'],
		['violations', 'Нарушения'],
		['violation_type', 'Тип нарушения'],
		['acts', 'Акты'],
		['mpi', 'МПИ'],
		['norm', 'Норматив'],
		['scenario_fail_reason', 'Сценарий не выполнен'],
		['additional_works', 'Доп. работы'],
		['contract', 'Договор'],
		['comment', 'Комментарий']
	];

	function reportText(value: unknown): string {
		if (value === null || value === undefined || value === '') return '';
		if (typeof value === 'object') {
			try {
				return JSON.stringify(value);
			} catch {
				return String(value);
			}
		}
		return String(value);
	}

	function reportDisplay(key: string, value: unknown): string {
		const raw = reportText(value);
		if (!raw) return key === 'meter_branch' ? 'Соответствует' : '';
		const low = raw.toLowerCase();
		const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
		if (key === 'object_detected') return low === 'да' ? 'Найден' : low === 'нет' ? 'Не найден' : cap(raw);
		if (key === 'object_present') return low === 'да' ? 'В наличии' : low === 'нет' ? 'Отсутствует' : cap(raw);
		if (key === 'object_in_operation') return low === 'да' ? 'Эксплуатируется' : low === 'нет' ? 'Не эксплуатируется' : cap(raw);
		if (key === 'is_connected') return low === 'да' ? 'Подключён' : low === 'нет' ? 'Не подключён' : cap(raw);
		if (key === 'meter_installation_zone') {
			if (low === 'perimeter') return 'В периметре потребителя';
			if (low === 'free_access') return 'В свободном доступе';
			return cap(raw);
		}
		if (key === 'meter_branch') {
			if (low === 'absent') return 'ПУ отсутствует';
			if (low === 'replacement') return 'Самовольная замена';
			if (low === 'new_vpu') return 'Установлен новый ВПУ';
			if (low === 'не соответствует' || low === 'нет') return 'Не соответствует';
			return 'Соответствует';
		}
		if (key === 'final_meter_status') return low === 'да' ? 'Да' : low === 'нет' ? 'Нет' : cap(raw);
		if (key === 'meter_high') return low === 'да' ? 'Да' : low === 'нет' ? 'Нет' : cap(raw);
		return cap(raw);
	}

	function reportTone(key: string, value: unknown): string {
		const s = reportText(value).toLowerCase().trim();
		if (!s) return 'border-l-slate-300';
		if (key === 'binding_incorrect' || key === 'bypass' || key === 'meter_absent' || key === 'mpi_expired') {
			if (s.startsWith('да')) return 'border-l-rose-500 bg-rose-50/60';
			if (s.startsWith('нет')) return 'border-l-emerald-500 bg-emerald-50/60';
		}
		if (key === 'scenario_fail_reason') return 'border-l-rose-500 bg-rose-50/60';
		if (key === 'instrumental_violation') {
			if (s.startsWith('да')) return 'border-l-rose-500 bg-rose-50/60';
			if (s.startsWith('нет')) return 'border-l-emerald-500 bg-emerald-50/60';
		}
		if ((key === 'instrumental_conclusion' || key === 'meter_branch') && s.includes('не соответств')) {
			return 'border-l-rose-500 bg-rose-50/60';
		}
		if (s.includes('не допущ') || s.includes('недопуск') || s.startsWith('нет') || s.includes('отсутств')) {
			return 'border-l-rose-500 bg-rose-50/60';
		}
		if (s.startsWith('да') || s.includes('допущ') || s.includes('соответств') || s.includes('установлен')) {
			return 'border-l-emerald-500 bg-emerald-50/60';
		}
		return 'border-l-brand-brown bg-muted/40';
	}

	async function openReport(row: RksTask) {
		if (!row.task_number) return;
		reportTask = row.task_number;
		reportOpen = true;
		reportLoading = true;
		reportData = null;
		try {
			reportData = await fetchRksTaskReport(row.task_number);
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отчёта');
			reportOpen = false;
		} finally {
			reportLoading = false;
		}
	}

	async function openPhotos(row: RksTask) {
		if (!row.task_number) return;
		photosTask = row.task_number;
		photosOpen = true;
		photosLoading = true;
		photos = [];
		try {
			photos = latestPhotosByCaption(await fetchRksTaskPhotos(row.task_number));
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка фото');
			photosOpen = false;
		} finally {
			photosLoading = false;
		}
	}

	const isRksExternal = $derived(auth.user?.role === 'заказчик');
	const isTimeEditor = $derived(
		auth.user?.role === 'специалист' || auth.user?.role === 'администратор'
	);
	const visibleReportBars = $derived(isRksExternal
		? REPORT_BARS.filter(([key]) => key !== 'norm')
		: REPORT_BARS);
	const isLocked = (row: RksTask) => isRksExternal || !!row.reestr_number;

	function todayMoscow(): string {
		return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow' }).format(new Date());
	}

	function agreedTimeLabel(row: RksTask): string {
		if (!row.planned_at) return 'Согласованное время: нет';
		const [, month, day] = row.planned_at.slice(0, 10).split('-');
		const start = row.planned_at.slice(11, 13);
		const end = (row.planned_end ?? '').slice(11, 13);
		return `Согласованное время: ${day}.${month} слот ${start}${end ? `-${end}` : ''}`;
	}

	async function loadExecutorShortlist(force = false) {
		if (!isTimeEditor || (executorShortlistLoaded && !force)) return;
		try {
			const data = await fetchRksExecutorShortlist();
			executorShortlist = data.assignees;
			executorShortlistAvailable = data.available;
			executorShortlistLoaded = true;
		} catch (e) {
			timeError = e instanceof Error ? e.message : 'Не удалось получить шортлист исполнителей';
		}
	}

	async function loadTimeSlots() {
		const tn = timeTask?.task_number ?? '';
		if (!tn || !timeDate) return;
		const isCreated = timeTask?.status === 'Создано';
		if (isCreated && timeExecutors.length === 0) {
			timeSlots = [];
			timeAssignees = [];
			timeError = '';
			return;
		}
		timeLoading = true;
		timeError = '';
		try {
			const data = await fetchRksTimeSlots(tn, timeDate, isCreated ? timeExecutors : undefined);
			timeSlots = data.slots;
			timeDuration = data.duration_hours;
			timeAssignees = data.assignees;
			if (timeSelected && !data.slots.some((s) => s.start === timeSelected)) {
				timeSelected = '';
			}
		} catch (e) {
			timeSlots = [];
			timeError = e instanceof Error ? e.message : 'Не удалось получить слоты';
		} finally {
			timeLoading = false;
		}
	}

	function openTimeDialog(row: RksTask) {
		if (!isTimeEditor) return;
		if (row.planned_at && !confirm('Изменить время проверки?')) return;
		timeTask = row;
		timeDate = row.planned_at ? row.planned_at.slice(0, 10) : todayMoscow();
		timeSelected = row.planned_at ? row.planned_at.slice(11, 16) : '';
		timeExecutors = row.status === 'Создано'
			? (row.assignees?.length ? [row.assignees[0]] : (row.executor ? [row.executor] : []))
			: [];
		timeSlots = [];
		timeAssignees = [];
		timeDuration = 1;
		timeError = '';
		timeOpen = true;
		void (async () => {
			await loadExecutorShortlist();
			await loadTimeSlots();
		})();
	}

	function changeTimeDate(value: string) {
		timeDate = value;
		timeSelected = '';
		void loadTimeSlots();
	}

	function selectTimeExecutor(name: string) {
		timeExecutors = name ? [name] : [];
		void loadTimeSlots();
	}

	async function openShortlistDialog() {
		await loadExecutorShortlist(true);
		const all = executorShortlistAvailable.length > 0 ? executorShortlistAvailable : executorList;
		shortlistDraft = executorShortlist.length > 0 ? [...executorShortlist] : [...all];
		shortlistError = '';
		shortlistOpen = true;
	}

	function toggleShortlistExecutor(name: string) {
		shortlistDraft = shortlistDraft.includes(name)
			? shortlistDraft.filter((e) => e !== name)
			: [...shortlistDraft, name];
	}

	async function saveShortlist() {
		if (shortlistDraft.length === 0) {
			shortlistError = 'Выберите хотя бы одного исполнителя';
			return;
		}
		shortlistBusy = true;
		shortlistError = '';
		try {
			const data = await saveRksExecutorShortlist(shortlistDraft);
			executorShortlist = data.assignees;
			executorShortlistLoaded = true;
			timeExecutors = timeExecutors.filter((name) => data.assignees.includes(name));
			shortlistOpen = false;
			if (timeOpen) void loadTimeSlots();
		} catch (e) {
			shortlistError = e instanceof Error ? e.message : 'Не удалось сохранить шортлист';
		} finally {
			shortlistBusy = false;
		}
	}

	async function saveTime() {
		if (!timeTask?.task_number || timeBusy) return;
		const isCreated = timeTask.status === 'Создано';
		if (isCreated && timeExecutors.length === 0) {
			timeError = 'Выберите исполнителя';
			return;
		}
		if (!isCreated && !timeSelected) return;
		timeBusy = true;
		timeError = '';
		try {
			await setRksTime(
				timeTask.task_number,
				timeSelected ? `${timeDate} ${timeSelected}` : null,
				isCreated ? timeExecutors : undefined
			);
			timeOpen = false;
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			timeError = e instanceof Error ? e.message : 'Не удалось сохранить время';
		} finally {
			timeBusy = false;
		}
	}

	async function clearTime() {
		if (!timeTask?.task_number || timeBusy) return;
		timeBusy = true;
		timeError = '';
		try {
			await setRksTime(timeTask.task_number, null);
			timeOpen = false;
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			timeError = e instanceof Error ? e.message : 'Не удалось снять время';
		} finally {
			timeBusy = false;
		}
	}

	async function save(
		row: RksTask,
		patch: Partial<Pick<RksTask, 'executor' | 'co_executor' | 'task_report' | 'done_day' | 'violations'>>
	) {
		try {
			await updateRksExecution({
				task_number: row.task_number ?? '',
				executor: patch.executor !== undefined ? patch.executor : row.executor,
				co_executor: patch.co_executor !== undefined ? patch.co_executor : row.co_executor,
				task_report: patch.task_report !== undefined ? patch.task_report : row.task_report,
				done_day: patch.done_day !== undefined ? patch.done_day : row.done_day,
				violations: patch.violations !== undefined ? patch.violations : row.violations
			});
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка сохранения');
		}
	}

	async function createReestrs() {
		const tns = [...selected];
		if (tns.length === 0) return;
		try {
			const res = await createRksReestr(tns);
			toast(`В реестр добавлено: ${res.reestrs.length} групп${res.skipped ? ` (пропущено ${res.skipped})` : ''}`);
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['rks-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка создания реестра');
		}
	}

	async function openTagModal() {
		if (selected.size === 0) return;
		tagOpen = true;
		tagValue = '';
		tagNew = '';
		tagLoading = true;
		try {
			const catalog = await fetchRksTags();
			tagOptions = [...new Set([...catalog, ...tagFilterOptions])].sort((a, b) =>
				a.localeCompare(b, 'ru')
			);
		} catch {
			tagOptions = [...tagFilterOptions];
		} finally {
			tagLoading = false;
		}
	}

	async function submitTag() {
		const tag = (tagValue || tagNew.trim()).trim();
		if (!tag || selected.size === 0) return;
		tagBusy = true;
		try {
			if (tagNew.trim()) await addRksTag(tag);
			const res = await tagRksTasks([...selected], tag);
			toast(`Подписано: ${res.updated}`);
			selected = new Set();
			tagOpen = false;
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка подписи');
		} finally {
			tagBusy = false;
		}
	}

	async function recallSelected() {
		if (selected.size === 0) return;
		if (!confirm(`Отозвать выбранные задания (${selected.size}) с мобилки?`)) return;
		recallBusy = true;
		try {
			const res = await recallRksTasks([...selected]);
			toast(`Отозвано: ${res.updated}`);
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отзыва');
		} finally {
			recallBusy = false;
		}
	}

	let reportChoice = $state<Record<string, string>>({});
	const isAdmin = $derived(auth.user?.role === 'администратор');
	const canReplaceWork = $derived(
		['администратор', 'специалист', 'менеджер'].includes(auth.user?.role ?? '')
	);

	function workTypesForCustomer(customer: string | null) {
		return workTypes.filter((w) => w.customer === customer).map((w) => w.short);
	}

	function cellTitle(row: RksTask, key: keyof RksTask): string {
		if (key === 'work_type_in_task') return assignmentLabel(row.work_type_in_task);
		if (key === 'executor') return (row.assignees ?? []).join(', ') || row.executor || '';
		if (key === 'planned_at') return agreedTimeLabel(row);
		const v = row[key];
		return v == null ? '' : String(v);
	}

	async function resetReestr(row: RksTask) {
		try {
			await resetRksReestr([row.task_number ?? '']);
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['rks-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		}
	}

	async function rollbackTask(row: RksTask) {
		const taskNumber = row.task_number ?? '';
		if (!taskNumber || rollbackBusy) return;
		if (!confirm(`Отменить задание ${taskNumber} и вернуть в «Создано»?\n\nОтчёт, все фото и назначения будут удалены.`)) return;
		rollbackBusy = taskNumber;
		try {
			const res = await rollbackRksTask(taskNumber);
			toast(`Задание ${taskNumber} отменено и возвращено в «Создано». Удалено фото: ${res.photos_deleted}`);
			selected = new Set([...selected].filter((id) => id !== taskNumber));
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['rks-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отката задания');
		} finally {
			rollbackBusy = null;
		}
	}

	async function deleteTask(row: RksTask) {
		const taskNumber = row.task_number ?? '';
		if (!taskNumber || deleteBusy || !isAdmin) return;
		if (!confirm(`Удалить задание ${taskNumber}?\n\nОтчёт, все фото и назначения будут удалены безвозвратно.`)) return;
		deleteBusy = taskNumber;
		try {
			const res = await deleteRksTask(taskNumber);
			toast(`Задание ${taskNumber} удалено. Удалено фото: ${res.photos_deleted}`);
			selected = new Set([...selected].filter((id) => id !== taskNumber));
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['rks-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления задания');
		} finally {
			deleteBusy = null;
		}
	}

	async function changeReport(row: RksTask) {
		const value = reportChoice[row.task_number ?? ''] ?? '';
		if (!value) return;
		try {
			await changeRksTaskReport(row.task_number ?? '', value);
			reportChoice[row.task_number ?? ''] = '';
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка замены вида работ');
		}
	}

	let addPointOpen = $state(false);
	let addPointTask = $state('');
	let addPointOptions = $state<ObjectPoint[]>([]);
	let addPointSelected = $state('');
	let addPointLoading = $state(false);
	let addPointBusy = $state(false);

	const addPointHasSelectable = $derived(addPointOptions.some((p) => !p.active_task));

	async function openAddPoint(row: RksTask) {
		addPointTask = row.task_number ?? '';
		addPointOptions = [];
		addPointSelected = '';
		addPointOpen = true;
		addPointLoading = true;
		try {
			const res = await fetchObjectPoints(addPointTask);
			addPointOptions = res.points;
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки точек');
			addPointOpen = false;
		} finally {
			addPointLoading = false;
		}
	}

	function closeAddPoint() {
		addPointOpen = false;
		addPointTask = '';
		addPointOptions = [];
		addPointSelected = '';
	}

	async function submitAddPoint() {
		if (!addPointSelected) return;
		addPointBusy = true;
		try {
			await addPoint(addPointTask, addPointSelected);
			toast('Точка добавлена');
			addPointOpen = false;
			addPointTask = '';
			addPointOptions = [];
			addPointSelected = '';
			sortKey = 'task_number';
			sortDesc = true;
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка добавления точки');
		} finally {
			addPointBusy = false;
		}
	}

	async function handleRemoveControl(row: RksTask) {
		try {
			await removeControl(row.task_number ?? '');
			toast('Снято с контроля');
			await queryClient.invalidateQueries({ queryKey: ['rks-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка снятия с контроля');
		}
	}
</script>

<div class="flex h-full flex-col p-4">
	{#if isRksExternal}
		<div class="mb-2 text-xs text-muted-foreground">Показаны задания, загруженные вашей учётной записью</div>
	{/if}
	<div class="mb-3 flex flex-col gap-2">
		<div class="order-last flex flex-wrap items-center gap-2">
			<select bind:value={customerFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все заказчики</option>
				{#each customerOptions as c}
					<option value={c}>{c}</option>
				{/each}
			</select>
			<select bind:value={workTypeFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все поручения</option>
				{#each workTypeOptions as w}
					<option value={w}>{w}</option>
				{/each}
			</select>
			<select bind:value={statusFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все статусы</option>
				{#each statusOptions as s}
					<option value={s}>{s}</option>
				{/each}
			</select>
			<select bind:value={tagFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все теги</option>
				<option value="__none__">Без тега</option>
				{#each tagFilterOptions as t}
					<option value={t}>{t}</option>
				{/each}
			</select>
			{#if !isRksExternal}
				<select bind:value={executorFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
					<option value="">Все исполнители</option>
					{#each executorOptions as e}
						<option value={e}>{e}</option>
					{/each}
				</select>
			{/if}
			<MultiSelect options={districtOptions} bind:value={districtFilter} allLabel="Все поселения" />
			<select bind:value={flYulFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">ЮЛ и ФЛ</option>
				<option value="ЮЛ">ЮЛ</option>
				<option value="ФЛ">ФЛ</option>
			</select>
			<span class="text-xs text-muted-foreground">Дата работ с</span>
			<Input type="date" bind:value={doneFrom} aria-label="Дата работ с" class="h-8 w-[145px] bg-background" />
			<span class="text-xs text-muted-foreground">по</span>
			<Input type="date" bind:value={doneTo} aria-label="Дата работ по" class="h-8 w-[145px] bg-background" />
		</div>
		<div class="order-first flex flex-wrap items-center gap-2">
			<div class="relative w-[340px]">
				<Search class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
				<Input bind:value={searchQuery} placeholder="Основание, Потребитель, Адрес, №ЭО" class="bg-background pl-8" />
			</div>
			<Button variant="outline" size="sm" disabled={!searchQuery && !customerFilter && !workTypeFilter && !statusFilter && !tagFilter && !executorFilter && districtFilter.length === 0 && !flYulFilter && !doneFrom && !doneTo && selected.size === 0} onclick={resetFilters}>
				Сбросить
			</Button>
			<div class="ml-auto flex flex-wrap items-center gap-2">
			{#if !isRksExternal}
				<Button variant="outline" size="sm" disabled={selected.size === 0} onclick={openNearby}>
					Задания рядом
				</Button>
				<Button variant="default" size="sm" disabled={assignTarget.length === 0} onclick={() => (assignOpen = true)}>
					Назначить
				</Button>
				<Button variant="outline" size="sm" disabled={selected.size === 0} onclick={openTagModal}>
					Подписать
				</Button>
				<Button
					variant="outline"
					size="sm"
					class="text-destructive"
					disabled={selected.size === 0 || recallBusy}
					onclick={recallSelected}
				>
					{recallBusy ? 'Отзыв…' : 'Отозвать'}
				</Button>
				<Button variant="default" size="sm" disabled={selected.size === 0} onclick={createReestrs}>
					<ListChecks class="size-4" />
					В реестр
				</Button>
			{/if}
			{#if isRksExternal}
				<a class="inline-flex h-8 items-center rounded-md border px-3 text-sm font-medium" href={rksExportUrl()}>
					Скачать выполненные
				</a>
				<a class="inline-flex h-8 items-center rounded-md border px-3 text-sm font-medium" href={rksReadingsUrl()}>
					Скачать показания ФЛ
				</a>
				<a class="inline-flex h-8 items-center rounded-md border px-3 text-sm font-medium" href={rksReadingsUlUrl()}>
					Скачать показания ЮЛ
				</a>
			{/if}
			</div>
		</div>
	</div>
	{#if nearbyOpen}
		<div class="mb-3 rounded-md border bg-card p-3">
			<div class="flex items-center justify-between gap-2">
				<span class="text-sm font-semibold">Задания рядом ({nearbyRows.length})</span>
				<div class="flex items-center gap-2">
					<span class="text-xs text-muted-foreground">Зум</span>
					<Button variant="outline" size="sm" disabled={nearbyZoom <= 1} onclick={() => (nearbyZoom--)}>−</Button>
					<span class="w-6 text-center text-sm">{nearbyZoom}</span>
					<Button variant="outline" size="sm" disabled={nearbyZoom >= 9} onclick={() => (nearbyZoom++)}>+</Button>
					<Button variant="ghost" size="sm" onclick={() => (nearbyOpen = false)}>Закрыть</Button>
				</div>
			</div>
			<div class="mt-2 max-h-64 space-y-1 overflow-auto">
				{#each nearbyRows as r (r.task_number)}
					<div class="flex items-center gap-2 py-1 text-sm">
						<span class="text-xs text-muted-foreground">{r.task_number}</span>
						<span class="truncate">{r.subscriber_name ?? ''}</span>
						<span class="truncate text-xs text-muted-foreground">{r.address ?? ''}</span>
					</div>
				{/each}
			</div>
		</div>
	{/if}

	{#if assignOpen}
		<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
			<div class="w-full max-w-sm rounded-lg border bg-card p-4 shadow-lg">
				<div class="mb-3 text-sm font-semibold">Назначить исполнителей ({assignTarget.length})</div>
				<div class="mb-3 max-h-64 space-y-1 overflow-auto">
					{#each executorList as e}
						<label class="flex items-center gap-2 py-1 text-sm">
							<input
								type="checkbox"
								class="size-4 cursor-pointer accent-primary"
								checked={assignExecutors.includes(e)}
								onchange={() => toggleAssignExecutor(e)}
							/>
							<span>{e}</span>
						</label>
					{/each}
				</div>
				<div class="flex justify-end gap-2">
					<Button variant="outline" size="sm" onclick={() => (assignOpen = false)}>Отмена</Button>
					<Button size="sm" disabled={assignExecutors.length === 0 || assignBusy} onclick={submitAssign}>
						{assignBusy ? 'Назначение…' : 'Назначить'}
					</Button>
				</div>
			</div>
		</div>
	{/if}

	{#if tagOpen}
		<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
			<div class="w-full max-w-sm rounded-lg border bg-card p-4 shadow-lg">
				<div class="mb-3 text-sm font-semibold">Подписать тегом ({selected.size})</div>
				{#if tagLoading}
					<p class="text-sm text-muted-foreground">Загрузка тегов…</p>
				{:else}
					<div class="mb-3 max-h-52 space-y-1 overflow-auto">
						{#each tagOptions as t (t)}
							<label class="flex items-center gap-2 py-1 text-sm">
								<input type="radio" class="size-4 cursor-pointer accent-primary" bind:group={tagValue} value={t} />
								<span>{t}</span>
							</label>
						{/each}
						{#if tagOptions.length === 0}
							<p class="text-sm text-muted-foreground">В справочнике пока нет тегов.</p>
						{/if}
					</div>
					<Input bind:value={tagNew} maxlength={7} placeholder="Новый тег, до 7 символов" />
					<p class="mt-1 text-xs text-muted-foreground">Новый тег добавится в справочник вашего подразделения.</p>
				{/if}
				<div class="mt-3 flex justify-end gap-2">
					<Button variant="outline" size="sm" onclick={() => (tagOpen = false)}>Отмена</Button>
					<Button size="sm" disabled={tagBusy || tagLoading || (!tagValue && !tagNew.trim())} onclick={submitTag}>
						{tagBusy ? 'Подписываем…' : 'Подписать'}
					</Button>
				</div>
			</div>
		</div>
	{/if}

	<div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border bg-card">
		<Table class="table-fixed" containerClass="min-h-0 flex-1 overflow-auto">
			<TableHeader>
				<TableRow class="hover:bg-transparent">
					{#if !isRksExternal}
						<TableHead class="sticky top-0 z-10 w-8 bg-muted text-center">
							<input type="checkbox" class="size-4 cursor-pointer accent-primary" checked={allSelected} onchange={toggleAll} />
						</TableHead>
					{/if}
					{#each COLUMNS as col (col.key)}
						{@const Icon = HEADER_ICONS[col.key]}
						<TableHead class="sticky top-0 z-10 cursor-pointer select-none truncate bg-muted text-center {col.width}" onclick={() => setSort(col.key)}>
							{#if Icon}
								<span class="inline-flex items-center justify-center" title={col.header}><Icon class="size-4" /></span>
							{:else}
								{col.header}
							{/if}
							{sortIndicator(col.key)}
						</TableHead>
					{/each}
				</TableRow>
			</TableHeader>
			<TableBody>
				{#if loading}
					{#each Array(6) as _}
						<TableRow>
							{#if !isRksExternal}<TableCell><Skeleton class="h-4 w-4" /></TableCell>{/if}
							{#each COLUMNS as _}
								<TableCell><Skeleton class="h-4 w-full" /></TableCell>
							{/each}
						</TableRow>
					{/each}
				{:else if rows.length === 0}
					<TableRow>
						<TableCell colspan={COLUMNS.length + (isRksExternal ? 0 : 1)} class="h-24 text-center text-muted-foreground">
							Нет данных
						</TableCell>
					</TableRow>
				{:else}
					{#each paginatedRows as row (row.task_number)}
						{@const id = row.task_number ?? ''}
						<TableRow
							class="cursor-pointer"
							title="ПКМ — скопировать номер задания"
							onclick={() => toggleExpanded(id)}
							oncontextmenu={(e) => {
								e.preventDefault();
								copyText(id);
							}}
						>
							{#if !isRksExternal}
								<TableCell class="w-8 text-center" onclick={(e) => e.stopPropagation()}>
									<input type="checkbox" class="size-4 cursor-pointer accent-primary" checked={selected.has(id)} onchange={() => toggleSelected(id)} />
								</TableCell>
							{/if}
							{#each COLUMNS as col (col.key)}
								<TableCell class={`truncate text-sm ${col.width}${col.key === 'planned_at' ? ' text-center' : ''}`} title={cellTitle(row, col.key)}>
									{#if col.key === 'reestr_number'}
										{#if row.reestr_number === 'Отклонён'}
											<span class="font-bold text-brand-reestr-rejected">Р</span>
										{:else if row.reestr_number}
											<span class="font-bold text-brand-brown">Р</span>
										{:else}
											-
										{/if}
									{:else if col.key === 'work_type_in_task'}
										{assignmentLabel(row.work_type_in_task)}
									{:else if col.key === 'executor'}
										{(row.assignees ?? []).join(', ') || row.executor || '—'}
									{:else if col.key === 'planned_at'}
										{row.planned_at ? 'С' : '-'}
									{:else}
										{row[col.key] ?? ''}
									{/if}
								</TableCell>
							{/each}
						</TableRow>
						{#if expanded.has(id)}
							<TableRow class="bg-muted hover:bg-muted">
								<TableCell colspan={COLUMNS.length + (isRksExternal ? 0 : 1)}>
								<div class="grid grid-cols-1 gap-x-6 gap-y-4 py-2 sm:grid-cols-2 lg:grid-cols-4">
										{#each GROUPS as group (group.title)}
											<div class="space-y-2">
												{#if group.title === 'Исполнение'}
													<div class="mb-2">
														{#if isTimeEditor}
															<Button
																size="sm"
																variant="outline"
																class="h-auto w-[calc(100%_-_40px)] justify-start whitespace-normal px-2 py-1.5 text-left text-sm"
																onclick={(e) => {
																	e.stopPropagation();
																	openTimeDialog(row);
																}}
															>
																<CalendarClock class="size-4 shrink-0" />
																<span>{agreedTimeLabel(row)}</span>
															</Button>
														{:else}
															<div class="text-sm text-muted-foreground">{agreedTimeLabel(row)}</div>
														{/if}
													</div>
												{/if}
												{#each group.fields as f (f.label)}													<div class="text-sm">
														{#if f.edit === 'checkbox'}
															<label class="flex items-center gap-1.5">
																<input type="checkbox" class="size-4 cursor-pointer accent-primary" checked={row.violations === 'Да'} disabled={isLocked(row)} onchange={(e) => save(row, { violations: (e.currentTarget as HTMLInputElement).checked ? 'Да' : 'Нет' })} />
																<span class="text-muted-foreground">{f.label}</span>
															</label>
														{:else if f.edit === 'work'}
															<span class="text-muted-foreground">{f.label}:</span>{' '}
															<select class="h-8 min-w-44 rounded-md border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring" disabled={isLocked(row)} value={row.task_report ?? ''} onchange={(e) => save(row, { task_report: (e.currentTarget as HTMLSelectElement).value || null })}>
																<option value="">—</option>
																{#each row.work_type_options ?? [] as o (o.short)}
																	<option value={o.short ?? ''}>{o.short}</option>
																{/each}
															</select>
														{:else if f.edit === 'date'}
															<span class="text-muted-foreground">{f.label}:</span>{' '}
															<input type="date" max={today} class="h-8 rounded-md border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring" value={row.done_day ?? ''} disabled={isLocked(row) || row.task_report === 'Без исполнения'} onchange={(e) => save(row, { done_day: (e.currentTarget as HTMLInputElement).value || null })} />
														{:else if f.edit === 'co'}
															{#if row.co_executor_required}
																<span class="text-muted-foreground">{f.label}:</span>{' '}
																<select class="h-8 min-w-44 rounded-md border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring" disabled={isLocked(row)} value={row.co_executor ?? ''} onchange={(e) => save(row, { co_executor: (e.currentTarget as HTMLSelectElement).value || null })}>
																	<option value="">—</option>
																	{#each (row.executor_options ?? []).filter((n) => n !== row.executor) as n (n)}
																		<option value={n}>{n}</option>
																	{/each}
																</select>
															{/if}
														{:else}
															<span class="text-muted-foreground">{f.label}:</span>{' '}
															<span>{f.value ? f.value(row) : (row[f.key] || '-')}</span>
														{/if}
													</div>
												{/each}
												{#if group.title === 'Исполнение'}
													<div class="mt-2 flex flex-wrap gap-2">
														<Button size="sm" variant="outline" onclick={(e) => { e.stopPropagation(); openReport(row); }}>
															<FileText class="size-4" />
															Отчёт
														</Button>
														<Button size="sm" variant="outline" onclick={(e) => { e.stopPropagation(); openPhotos(row); }}>
															<Images class="size-4" />
															Фото
														</Button>
													</div>
												{/if}
											</div>
										{/each}
									</div>
									<div class="mt-3 flex flex-wrap items-center gap-2 border-t pt-3">
										{#if canReplaceWork && row.task_report}
											<select
												class="h-8 rounded-md border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring"
												value={reportChoice[id] ?? ''}
												onchange={(e) => (reportChoice[id] = (e.currentTarget as HTMLSelectElement).value)}
											>
												<option value="" disabled>Заменить вид работ</option>
												{#each (row.work_type_options ?? []).filter((o) => o.short && o.short !== row.task_report) as o (o.short)}
													<option value={o.short ?? ''}>{o.short}</option>
												{/each}
											</select>
											<Button
												size="sm"
												variant="default"
												disabled={!reportChoice[id]}
												onclick={(e) => {
													e.stopPropagation();
													changeReport(row);
												}}
											>
												Заменить
											</Button>
										{/if}
										{#if ['Выполнено', 'Отправлено'].includes(row.status ?? '')}
											<Button
												size="sm"
												variant="destructive"
												disabled={rollbackBusy === row.task_number}
												onclick={(e) => { e.stopPropagation(); rollbackTask(row); }}
											>
												<RotateCcw class="size-4" />
												{rollbackBusy === row.task_number ? 'Отмена…' : 'Отменить'}
											</Button>
										{/if}
										{#if isAdmin}
											<Button
												size="sm"
												variant="destructive"
												disabled={deleteBusy === row.task_number}
												onclick={(e) => { e.stopPropagation(); deleteTask(row); }}
											>
												<Trash2 class="size-4" />
												{deleteBusy === row.task_number ? 'Удаление…' : 'Удалить'}
											</Button>
										{/if}
										{#if !isRksExternal && row.reestr_number && row.reestr_number !== 'Отклонён'}
											<Button size="sm" variant="destructive" onclick={() => resetReestr(row)}>
												<Trash2 class="size-4" />
												Удалить из реестра
											</Button>
										{/if}
									{#if !isRksExternal && row.work_type_in_task === 'КРО'}
										<Button size="sm" class="bg-brand-brown text-white hover:bg-brand-brown/80" onclick={() => handleRemoveControl(row)}>
											<Ban class="size-4" />
											Снять с контроля
										</Button>
									{/if}
									</div>
								</TableCell>
							</TableRow>
						{/if}
					{/each}
				{/if}
			</TableBody>
		</Table>
	</div>

	<div class="flex items-center justify-between gap-3 pt-3">
		<span class="text-sm text-muted-foreground">
			Всего: {total.toLocaleString('ru-RU')}
			{#if selected.size > 0}
				· Выбрано: {selected.size}
			{/if}
		</span>
		<div class="flex flex-wrap items-center gap-1">
			<Button variant="outline" size="sm" disabled={page <= 1} onclick={() => goToPage(1)} aria-label="Первая страница">
				<ChevronsLeft class="size-4" />
			</Button>
			<Button variant="outline" size="sm" disabled={page <= 1} onclick={() => goToPage(page - 1)} aria-label="Назад">
				<ChevronLeft class="size-4" />
			</Button>
			{#each pageItems(page, totalPages) as item, i (i)}
				{#if item === '…'}
					<span class="px-1 text-sm text-muted-foreground">…</span>
				{:else}
					<Button variant={item === page ? 'default' : 'outline'} size="sm" onclick={() => goToPage(item)}>
						{item}
					</Button>
				{/if}
			{/each}
			<Button variant="outline" size="sm" disabled={page >= totalPages} onclick={() => goToPage(page + 1)} aria-label="Вперёд">
				<ChevronRight class="size-4" />
			</Button>
			<Button variant="outline" size="sm" disabled={page >= totalPages} onclick={() => goToPage(totalPages)} aria-label="Последняя страница">
				<ChevronsRight class="size-4" />
			</Button>
		</div>
	</div>
</div>

{#if addPointOpen}
	<button type="button" class="fixed inset-0 z-40 bg-black/50" aria-label="Закрыть" onclick={closeAddPoint}></button>
	<div class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4">
		<div class="pointer-events-auto w-full max-w-md rounded-lg border bg-card p-6 shadow-lg" role="dialog" aria-modal="true" tabindex="-1">
			<h2 class="text-lg font-semibold">Добавить точку</h2>
			{#if addPointLoading}
				<p class="mt-2 text-sm text-muted-foreground">Загрузка…</p>
			{:else}
				{#if addPointOptions.length > 0}
					<select class="mt-3 h-9 w-full rounded-md border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring" bind:value={addPointSelected}>
						<option value="" disabled>— выберите точку —</option>
						{#each addPointOptions as p (p.tu_id)}
							<option value={p.tu_id} disabled={!!p.active_task}>
								{p.tu_number}{p.active_task ? ` (задание ${p.active_task})` : ''}
							</option>
						{/each}
					</select>
				{/if}
				{#if !addPointHasSelectable}
					<p class="mt-3 text-sm text-muted-foreground">Нет доступных точек</p>
				{/if}
			{/if}
			<div class="mt-6 flex justify-end gap-4">
				<Button variant="outline" size="sm" onclick={closeAddPoint} disabled={addPointBusy}>Отмена</Button>
				<Button size="sm" onclick={submitAddPoint} disabled={addPointBusy || !addPointSelected}>
					{addPointBusy ? 'Добавляем…' : 'Добавить'}
				</Button>
			</div>
		</div>
	</div>
{/if}

{#if reportOpen}
	<button type="button" class="fixed inset-0 z-40 bg-black/50" aria-label="Закрыть отчёт" onclick={() => (reportOpen = false)}></button>
	<div class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4">
		<div class="pointer-events-auto flex max-h-[90vh] w-full max-w-3xl flex-col rounded-lg border bg-card shadow-lg" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between border-b px-5 py-3">
				<div>
					<h2 class="text-lg font-semibold">Отчёт по заданию {reportTask}</h2>
					{#if reportData?.submitted_at}<p class="text-xs text-muted-foreground">Отправлен: {reportData.submitted_at}</p>{/if}
				</div>
				<Button variant="ghost" size="sm" onclick={() => (reportOpen = false)} aria-label="Закрыть">
					<X class="size-4" />
				</Button>
			</div>
			<div class="overflow-y-auto p-5">
				{#if reportLoading}
					<p class="text-sm text-muted-foreground">Загрузка отчёта…</p>
				{:else if !reportData}
					<p class="text-sm text-muted-foreground">По этому заданию отчёта ещё нет.</p>
				{:else}
					<div class="space-y-1.5">
						{#each visibleReportBars as [key, label]}
							{@const value = reportDisplay(key, reportData[key])}
							{#if value}
								<div class={`flex items-center justify-between gap-4 rounded-md border border-l-4 px-3 py-2 text-sm ${reportTone(key, reportData[key])}`}>
									<span class="text-muted-foreground">{label}</span>
									<span class="text-right font-medium">{value}</span>
								</div>
							{/if}
						{/each}
					</div>
				{/if}
			</div>
		</div>
	</div>
{/if}

{#if timeOpen && timeTask}
	<button type="button" class="fixed inset-0 z-40 bg-black/50" aria-label="Закрыть согласование времени" onclick={() => (timeOpen = false)}></button>
	<div class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4">
		<div class="pointer-events-auto w-full max-w-lg rounded-lg border bg-card shadow-lg" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between gap-2 border-b px-5 py-3">
				<h2 class="text-lg font-semibold">Согласование времени проверки</h2>
				<Button variant="ghost" size="sm" onclick={() => (timeOpen = false)} aria-label="Закрыть">
					<X class="size-4" />
				</Button>
			</div>
			<div class="space-y-3 p-5">
				<div class="flex justify-end">
					<Button variant="outline" size="sm" disabled={timeBusy} onclick={openShortlistDialog}>
						Настроить список исполнителей
					</Button>
				</div>
				<div class="text-sm text-muted-foreground">
					Задание {timeTask.task_number} · {assignmentLabel(timeTask.work_type_in_task)} · {timeDuration} ч
				</div>
				{#if timeTask.status === 'Создано'}
					<div class="space-y-1.5">
						<div class="text-sm text-muted-foreground">Исполнители:</div>
						{#if timeExecutorChoices.length === 0}
							<p class="text-sm text-muted-foreground">Список исполнителей пуст — настройте его.</p>
						{:else}
							<select
								class="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
								value={timeExecutors[0] ?? ''}
								onchange={(e) => selectTimeExecutor((e.currentTarget as HTMLSelectElement).value)}
							>
								<option value="">— выберите исполнителя —</option>
								{#each timeExecutorChoices as name (name)}
									<option value={name}>{name}</option>
								{/each}
							</select>
						{/if}
						<p class="text-xs text-muted-foreground">При сохранении выбранный исполнитель будет назначен на задание.</p>
					</div>
				{:else}
					<div class="text-sm">
						<span class="text-muted-foreground">Исполнители:</span>{' '}
						{timeAssignees.join(', ') || 'не назначены'}
					</div>
				{/if}
				<label class="block text-sm">
					<span class="text-muted-foreground">Дата:</span>
					<input
						type="date"
						class="mt-1 h-9 w-full cursor-pointer rounded-md border border-input bg-background px-2 text-sm"
						value={timeDate}
						onclick={(e) => {
							const input = e.currentTarget as HTMLInputElement;
							if (typeof input.showPicker === 'function') {
								try {
									input.showPicker();
								} catch {
									/* браузер сам откроет календарь по клику */
								}
							}
						}}
						onchange={(e) => changeTimeDate((e.currentTarget as HTMLInputElement).value)}
					/>
				</label>
				{#if timeTask.status === 'Создано' && timeExecutors.length === 0}
					<p class="text-sm text-muted-foreground">Выберите исполнителя — после этого рассчитаем свободные слоты.</p>
				{:else if timeLoading}
					<p class="text-sm text-muted-foreground">Загрузка слотов…</p>
				{:else if timeSlots.length === 0}
					<p class="text-sm text-muted-foreground">На эту дату нет слотов.</p>
				{:else}
					<div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
						{#each timeSlots as slot (slot.start)}
							<button
								type="button"
								disabled={!slot.available}
								class={`rounded-md border px-2 py-2 text-sm transition ${timeSelected === slot.start ? 'border-primary bg-primary text-primary-foreground' : 'bg-background hover:bg-muted'} disabled:cursor-not-allowed disabled:opacity-40`}
								onclick={() => (timeSelected = slot.start)}
							>
								{slot.start}–{slot.end}
							</button>
						{/each}
					</div>
					<p class="text-xs text-muted-foreground">На исполнителя — не более 2 активных назначений в час; двухчасовые задания занимают два часа.</p>
				{/if}
				{#if timeError}
					<p class="text-sm text-destructive">{timeError}</p>
				{/if}
			</div>
			<div class="flex flex-wrap items-center justify-between gap-2 border-t px-5 py-3">
				<div>
					{#if timeTask.planned_at}
						<Button variant="outline" size="sm" disabled={timeBusy} onclick={clearTime}>Снять время</Button>
					{/if}
				</div>
				<div class="flex gap-2">
					<Button variant="outline" size="sm" disabled={timeBusy} onclick={() => (timeOpen = false)}>Отмена</Button>
					<Button
						size="sm"
						disabled={timeBusy || timeLoading || (timeTask.status === 'Создано'
							? timeExecutors.length === 0
							: !timeSelected || timeAssignees.length === 0)}
						onclick={saveTime}
					>
						{timeBusy ? 'Сохранение…' : 'Сохранить'}
					</Button>
				</div>
			</div>
		</div>
	</div>
{/if}

{#if shortlistOpen}
	<button type="button" class="fixed inset-0 z-[60] bg-black/50" aria-label="Закрыть настройку исполнителей" onclick={() => (shortlistOpen = false)}></button>
	<div class="pointer-events-none fixed inset-0 z-[70] flex items-center justify-center p-4">
		<div class="pointer-events-auto w-full max-w-md rounded-lg border bg-card shadow-lg" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between border-b px-5 py-3">
				<h2 class="text-lg font-semibold">Список исполнителей</h2>
				<Button variant="ghost" size="sm" onclick={() => (shortlistOpen = false)} aria-label="Закрыть">
					<X class="size-4" />
				</Button>
			</div>
			<div class="space-y-3 p-5">
				<p class="text-sm text-muted-foreground">
					Отметьте линейщиков, которых показывать в шортлисте дежурных для работ с согласованным временем.
				</p>
				{#if shortlistChoices.length === 0}
					<p class="text-sm text-muted-foreground">Список линейных исполнителей не загружен.</p>
				{:else}
					<div class="grid max-h-72 grid-cols-1 gap-1 overflow-y-auto rounded-md border p-2 sm:grid-cols-2">
						{#each shortlistChoices as name (name)}
							<label class="flex items-center gap-2 py-0.5 text-sm">
								<input
									type="checkbox"
									class="size-4 cursor-pointer accent-primary"
									checked={shortlistDraft.includes(name)}
									onchange={() => toggleShortlistExecutor(name)}
								/>
								<span>{name}</span>
							</label>
						{/each}
					</div>
				{/if}
				{#if shortlistError}
					<p class="text-sm text-destructive">{shortlistError}</p>
				{/if}
			</div>
			<div class="flex justify-end gap-2 border-t px-5 py-3">
				<Button variant="outline" size="sm" disabled={shortlistBusy} onclick={() => (shortlistOpen = false)}>Отмена</Button>
				<Button size="sm" disabled={shortlistBusy || shortlistDraft.length === 0} onclick={saveShortlist}>
					{shortlistBusy ? 'Сохранение…' : 'Сохранить'}
				</Button>
			</div>
		</div>
	</div>
{/if}

{#if photosOpen}
	<button type="button" class="fixed inset-0 z-40 bg-black/50" aria-label="Закрыть фото" onclick={() => { photosOpen = false; photoIndex = null; }}></button>
	<div class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4">
		<div class="pointer-events-auto flex max-h-[90vh] w-full max-w-4xl flex-col rounded-lg border bg-card shadow-lg" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between border-b px-5 py-3">
				<h2 class="text-lg font-semibold">Фото по заданию {photosTask}</h2>
				<Button variant="ghost" size="sm" onclick={() => { photosOpen = false; photoIndex = null; }} aria-label="Закрыть">
					<X class="size-4" />
				</Button>
			</div>
			<div class="overflow-y-auto p-5">
				{#if photosLoading}
					<p class="text-sm text-muted-foreground">Загрузка фото…</p>
				{:else if photos.length === 0}
					<p class="text-sm text-muted-foreground">По этому заданию фото ещё нет.</p>
				{:else}
					<div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
						{#each photos as photo, i (photo.id)}
							<button type="button" class="group overflow-hidden rounded-lg border bg-muted/30 text-left" onclick={() => (photoIndex = i)}>
								<img src={photo.url} alt={photo.caption || photoLabel(photo.photo_type)} class="h-40 w-full object-cover transition group-hover:scale-[1.02]" loading="lazy" />
								<div class="px-2 py-1.5 text-xs">
									<span class="block truncate">{photo.caption || photoLabel(photo.photo_type)}</span>
								</div>
							</button>
						{/each}
					</div>
				{/if}
			</div>
		</div>
	</div>
{/if}

{#if photoIndex != null && photos[photoIndex]}
	<button type="button" class="fixed inset-0 z-[60] bg-black/80" aria-label="Закрыть фото" onclick={() => (photoIndex = null)}></button>
	<div class="fixed inset-0 z-[70] flex flex-col bg-black/95">
		<div class="relative h-12 shrink-0 text-white">
			<span class="absolute left-[25vw] top-1/2 -translate-y-1/2 text-base font-semibold">{photoIndex + 1}/{photos.length}</span>
			<Button variant="secondary" size="icon" class="absolute right-[25vw] top-1/2 -translate-y-1/2" onclick={() => (photoIndex = null)} aria-label="Закрыть">
				<X class="size-5" />
			</Button>
		</div>
		<div class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden px-16 py-2" onwheel={wheelPhoto}>
			<img
				src={photos[photoIndex].url}
				alt={photos[photoIndex].caption || photoLabel(photos[photoIndex].photo_type)}
				class="relative z-10 max-h-full max-w-full cursor-zoom-in object-contain transition-transform"
				style="transform: translateY({photoOffsetY}px) scale({photoZoom})"
				onclick={togglePhotoZoom}
			/>
			{#if photos.length > 1}
				<Button variant="secondary" size="icon" class="absolute left-[25vw] top-1/2 size-12 -translate-y-1/2" onclick={() => stepPhoto(-1)} aria-label="Предыдущее фото">
					<ChevronLeft class="size-10" />
				</Button>
				<Button variant="secondary" size="icon" class="absolute right-[25vw] top-1/2 size-12 -translate-y-1/2" onclick={() => stepPhoto(1)} aria-label="Следующее фото">
					<ChevronRight class="size-10" />
				</Button>
			{/if}
		</div>
	</div>
{/if}
