<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { toStore, fromStore } from 'svelte/store';
	import { queryClient } from '$lib/query';
	import { latestPhotosByCaption } from '$lib/photo-gallery';
	import { loadFilterState, saveFilterState } from '$lib/filter-persistence';
	import { fetchOwnExecution as fetchRksExecution, updateOwnExecution as updateRksExecution, bulkAssignOwn as bulkAssign, createOwnReestr as createRksReestr, resetOwnReestr as resetRksReestr, changeOwnTaskReport as changeRksTaskReport, fetchOwnOptions as fetchRksOptions, fetchOwnObjectPoints as fetchObjectPoints, addOwnPoint as addPoint, removeOwnControl as removeControl, fetchOwnTaskReport as fetchRksTaskReport, fetchOwnTaskPhotos as fetchRksTaskPhotos, fetchOwnTags, addOwnTag, tagOwnTasks, recallOwnTasks, rollbackOwnTask, reassignOwnTasks, ownReport25Url, type OwnTask as RksTask, type OwnOptions as RksOptions, type OwnObjectPoint as ObjectPoint, type OwnTaskReport as RksTaskReport, type OwnTaskPhoto as RksTaskPhoto } from '$lib/api/owntask';
	import { assignmentLabel } from '$lib/api/rks';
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
	import Coins from '@lucide/svelte/icons/coins';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import ChevronsLeft from '@lucide/svelte/icons/chevrons-left';
	import ChevronsRight from '@lucide/svelte/icons/chevrons-right';
	import Search from '@lucide/svelte/icons/search';
	import Plus from '@lucide/svelte/icons/plus';
	import Ban from '@lucide/svelte/icons/ban';
	import FileText from '@lucide/svelte/icons/file-text';
	import Images from '@lucide/svelte/icons/images';
	import X from '@lucide/svelte/icons/x';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import RotateCw from '@lucide/svelte/icons/rotate-cw';
	import type { Component } from 'svelte';
	import { gridDisk, latLngToCell } from 'h3-js';

	const HEADER_ICONS: Partial<Record<keyof RksTask, Component>> = {
		reestr_number: ListChecks,
		norm: Coins
	};

	const COLUMNS: { key: keyof RksTask; header: string; width: string }[] = [
		{ key: 'customer', header: 'Заказчик', width: 'w-[50px]' },
		{ key: 'work_type_in_task', header: 'Поручение', width: 'w-[122px]' },
		{ key: 'due_date', header: 'Завершить', width: 'w-[74px]' },
		{ key: 'personal_account', header: 'Номер ЭО', width: 'w-[90px]' },
		{ key: 'address', header: 'Адрес', width: 'w-[270px]' },
		{ key: 'executor', header: 'Исполнитель', width: 'w-40' },
		{ key: 'status', header: 'Статус задания', width: 'w-[90px]' },
		{ key: 'reestr_number', header: 'Реестр', width: 'w-8' },
		{ key: 'norm', header: 'Норматив', width: 'w-10' }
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
				{ key: 'tag', label: 'Тэг' }
			]
		},
		{
			title: 'Потребитель',
			fields: [
				{ key: 'subscriber_name', label: 'Потребитель' },
				{ key: 'subscriber_type', label: 'Тип потребителя' },
				{ key: 'service_object_type', label: 'Объект' },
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

	const FILTER_DEFAULTS = {
		searchQuery: '',
		workTypeFilter: '',
		statusFilter: '',
		executorFilter: '',
		departmentFilter: '',
		districtFilter: [] as string[],
		tagFilter: '',
		flYulFilter: '',
		doneFrom: '',
		doneTo: ''
	};
	const restoredFilters = loadFilterState('mytrago-execution', FILTER_DEFAULTS);
	let searchQuery = $state(restoredFilters.searchQuery);
	let workTypeFilter = $state(restoredFilters.workTypeFilter);
	let statusFilter = $state(restoredFilters.statusFilter);
	let executorFilter = $state(restoredFilters.executorFilter);
	let departmentFilter = $state(restoredFilters.departmentFilter);
	let districtFilter = $state<string[]>(restoredFilters.districtFilter);
	let tagFilter = $state(restoredFilters.tagFilter);
	let flYulFilter = $state(restoredFilters.flYulFilter);
	let doneFrom = $state(restoredFilters.doneFrom);
	let doneTo = $state(restoredFilters.doneTo);

	$effect(() => {
		saveFilterState('mytrago-execution', {
			searchQuery,
			workTypeFilter,
			statusFilter,
			executorFilter,
			departmentFilter,
			districtFilter,
			tagFilter,
			flYulFilter,
			doneFrom,
			doneTo
		});
	});
	let sortKey = $state<keyof RksTask | null>(null);
	let sortDesc = $state(false);
	let page = $state(1);
	const perPage = 50;

	const query = createQuery<{
		rows: RksTask[];
		ids: string[];
		total: number;
		page: number;
		page_size: number;
		my_dept?: string;
		executor_details?: { full_name: string; dept: string }[];
		reassign_departments?: string[];
		filter_options?: {
			work_types: string[];
			statuses: string[];
			executors: string[];
			districts: string[];
			departments: string[];
			tags: string[];
		};
	}>(
		toStore(() => ({
			queryKey: ['owntask-execution', page, searchQuery, workTypeFilter, statusFilter, executorFilter, departmentFilter, districtFilter, tagFilter, flYulFilter, doneFrom, doneTo, sortKey, sortDesc],
			queryFn: () => fetchRksExecution({
				page,
				page_size: perPage,
				search: searchQuery,
				work_type: workTypeFilter,
				status: statusFilter,
				executor: executorFilter,
				department: departmentFilter,
				district: districtFilter.join('|'),
				tag: tagFilter,
				fl_yul: flYulFilter,
				done_from: doneFrom,
				done_to: doneTo,
				sort: (sortKey as string | null) ?? 'id',
				dir: sortDesc ? 'desc' : 'asc'
			})
		}))
	);
	const result = fromStore(query);
	const rows = $derived(result.current.data?.rows ?? []);
	const isAdminOrSpecialist = $derived(auth.user?.role === 'администратор' || auth.user?.role === 'специалист');
	const matchingIds = $derived(result.current.data?.ids ?? rows.map((r) => r.task_number ?? '').filter(Boolean));
	const myDept = $derived(result.current.data?.my_dept ?? '');
	const executorDetails = $derived(result.current.data?.executor_details ?? []);
	const executorDept = $derived(new Map(executorDetails.map((e) => [e.full_name, e.dept])));
	const loading = $derived(result.current.isPending);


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

	let nearbyOpen = $state(false);
	let nearbyZoom = $state(5);
	let nearbyRef = $state<string | null>(null);
	let assignOpen = $state(false);
	let assignSearch = $state('');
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
	let reassignOpen = $state(false);
	let reassignDept = $state('');
	let reassignBusy = $state(false);

	function resetFilters() {
		searchQuery = '';
		workTypeFilter = '';
		statusFilter = '';
		executorFilter = '';
		departmentFilter = '';
		districtFilter = [];
		tagFilter = '';
		flYulFilter = '';
		doneFrom = '';
		doneTo = '';
		selected = new Set();
	}

	const filterOptions = $derived(result.current.data?.filter_options);
	const workTypeOptions = $derived(
		filterOptions?.work_types ?? [...new Set(rows.map((r) => r.work_type_in_task).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const statusOptions = $derived(
		(filterOptions?.statuses ?? [...new Set(rows.map((r) => r.status).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)).concat('Недопуск')
	);
	const executorOptions = $derived(
		filterOptions?.executors ?? [...new Set(rows.flatMap((r) => r.assignees ?? []).filter(Boolean))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const districtOptions = $derived(
		filterOptions?.districts ?? [...new Set(rows.map((r) => r.admin_district).filter((v): v is string => !!v))].sort((a, b) =>
			a.localeCompare(b, 'ru')
		)
	);
	const departmentOptions = $derived(filterOptions?.departments ?? []);
	const reassignOptions = $derived(
		result.current.data?.reassign_departments ??
			departmentOptions.filter((d) => d !== auth.user?.dept)
	);
	const tagFilterOptions = $derived(
		filterOptions?.tags ?? [...new Set(rows.flatMap((r) => r.tags ?? (r.tag ? [r.tag] : [])).filter((v): v is string => !!v))].sort((a, b) =>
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
		const cell = row ? cellOf(row) : null;
		return cell ? new Set(gridDisk(cell, nearbyZoom)) : new Set<string>();
	});

	function cellOf(r: RksTask): string | null {
		if (r.h3_res12) return r.h3_res12;
		return r.lat != null && r.lng != null ? latLngToCell(r.lat, r.lng, 12) : null;
	}

	const nearbyRows = $derived.by(() => {
		if (!nearbyOpen) return [];
		const wf = workTypeFilter;
		return rows.filter((r) => {
			const cell = cellOf(r);
			return (
				cell &&
				nearbyH3.has(cell) &&
				r.task_number !== nearbyRef &&
				r.status !== 'Выполнено' &&
				r.status !== 'Отправлено' &&
				(!wf || r.work_type_in_task === wf)
			);
		});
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
	const filteredExecutorList = $derived.by(() => {
		let list = executorList;
		if (!isAdminOrSpecialist && myDept) {
			list = list.filter((e) => executorDept.get(e) === myDept);
		}
		const q = assignSearch.trim().toLowerCase();
		return q ? list.filter((e) => e.toLowerCase().includes(q)) : list;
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
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка назначения');
		} finally {
			assignBusy = false;
		}
	}

	async function openTagModal() {
		if (selected.size === 0) return;
		tagOpen = true;
		tagLoading = true;
		tagNew = '';
		try {
			tagOptions = await fetchOwnTags();
			tagValue = tagOptions[0] ?? '';
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка загрузки тегов');
			tagOpen = false;
		} finally {
			tagLoading = false;
		}
	}

	async function submitTag() {
		const tag = tagNew.trim() || tagValue;
		if (!tag || tag.length > 7) {
			toast('Тег должен быть от 1 до 7 символов');
			return;
		}
		tagBusy = true;
		try {
			let value = tag;
			if (tagNew.trim()) value = await addOwnTag(tag);
			const res = await tagOwnTasks([...selected], value);
			toast(`Подписано заданий: ${res.updated}`);
			tagOpen = false;
			tagNew = '';
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка подписывания');
		} finally {
			tagBusy = false;
		}
	}

	function printVedomost() {
		if (!executorFilter) return;
		window.open(
			`/api/owntask/execution/vedomost?executor=${encodeURIComponent(executorFilter)}`,
			'_blank'
		);
	}

	async function recallSelected() {
		if (selected.size === 0) return;
		if (!confirm(`Отозвать выбранные задания (${selected.size}) с мобилки?`)) return;
		recallBusy = true;
		try {
			const res = await recallOwnTasks([...selected]);
			toast(`Отозвано: ${res.updated}`);
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отзыва');
		} finally {
			recallBusy = false;
		}
	}

	async function createReestr() {
		if (selected.size === 0) return;
		try {
			const res = await createRksReestr([...selected]);
			const total = res.reestrs.reduce((s, r) => s + r.count, 0);
			toast(`В реестр: ${total}${res.skipped ? `, пропущено ${res.skipped}` : ''}`);
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['own-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка реестра');
		}
	}

	async function submitReassign() {
		if (selected.size === 0 || !reassignDept) return;
		reassignBusy = true;
		try {
			const res = await reassignOwnTasks([...selected], reassignDept);
			toast(`Перепривязано: ${res.updated} → ${reassignDept}`);
			selected = new Set();
			reassignOpen = false;
			reassignDept = '';
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка перепривязки');
		} finally {
			reassignBusy = false;
		}
	}

	// Фильтры и сортировка выполняются на сервере; rows — уже готовая страница.
	const filteredRows = $derived(rows);
	const sortedRows = $derived(rows);
	const total = $derived(result.current.data?.total ?? rows.length);
	const totalPages = $derived(Math.max(1, Math.ceil(total / perPage)));
	const paginatedRows = $derived(rows);

	$effect(() => {
		// Клэмпим страницу только когда данные уже пришли: иначе на время
		// загрузки total=0 → totalPages=1 → страница сбрасывается на первую.
		if (result.current.data && page > totalPages) page = totalPages;
	});

	$effect(() => {
		// при изменении фильтров возвращаемся на первую страницу
		void searchQuery;
		void workTypeFilter;
		void statusFilter;
		void executorFilter;
		void departmentFilter;
		void districtFilter;
		void tagFilter;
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
	let photoRotate = $state(0);

	const PHOTO_LABELS: Record<string, string> = {
		general: 'Фото',
		object: 'Объект',
		meter: 'Прибор учёта',
		readings: 'Показания',
		act: 'Акт',
		nedopusk: 'Недопуск',
		connection: 'Подключение',
		seal: 'Пломба',
		violation: 'Нарушение',
		absence: 'Отсутствие',
		non_operation: 'Неэксплуатация'
	};

	function photoLabel(type: string | null): string {
		return PHOTO_LABELS[type ?? ''] ?? type ?? 'Фото';
	}

	function stepPhoto(delta: number) {
		if (photoIndex == null || photos.length === 0) return;
		photoIndex = (photoIndex + delta + photos.length) % photos.length;
		photoZoom = 1;
		photoOffsetY = 0;
		photoRotate = 0;
	}

	function togglePhotoZoom() {
		photoZoom = photoZoom > 1 ? 1 : 2;
		photoOffsetY = 0;
	}

	function wheelPhoto(event: WheelEvent) {
		event.preventDefault();
		photoOffsetY = Math.min(800, Math.max(-800, photoOffsetY - event.deltaY));
	}

	const allSelected = $derived(matchingIds.length > 0 && matchingIds.every((id) => selected.has(id)));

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
		else selected = new Set(matchingIds);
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

	const isLocked = (row: RksTask) => !!row.reestr_number;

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
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка сохранения');
		}
	}

	async function createReestrs() {
		const tns = rows.filter((r) => selected.has(r.task_number ?? '')).map((r) => r.task_number ?? '');
		if (tns.length === 0) return;
		try {
			const res = await createRksReestr(tns);
			toast(`В реестр добавлено: ${res.reestrs.length} групп${res.skipped ? ` (пропущено ${res.skipped})` : ''}`);
			selected = new Set();
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка создания реестра');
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
		const v = row[key];
		return v == null ? '' : String(v);
	}

	async function rollbackTask(row: RksTask) {
		const taskNumber = row.task_number ?? '';
		if (!taskNumber || rollbackBusy) return;
		if (!confirm(`Отменить задание ${taskNumber} и вернуть в «Создано»?\n\nОтчёт, все фото и назначения будут удалены.`)) return;
		rollbackBusy = taskNumber;
		try {
			const res = await rollbackOwnTask(taskNumber);
			toast(`Задание ${taskNumber} отменено и возвращено в «Создано». Удалено фото: ${res.photos_deleted}`);
			selected = new Set([...selected].filter((id) => id !== taskNumber));
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['own-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка отката задания');
		} finally {
			rollbackBusy = null;
		}
	}

	async function resetReestr(row: RksTask) {
		try {
			await resetRksReestr([row.task_number ?? '']);
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
			await queryClient.invalidateQueries({ queryKey: ['own-reestr-list'] });
			await queryClient.invalidateQueries({ queryKey: ['reestr-rows'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка удаления из реестра');
		}
	}

	async function changeReport(row: RksTask) {
		const value = reportChoice[row.task_number ?? ''] ?? '';
		if (!value) return;
		try {
			await changeRksTaskReport(row.task_number ?? '', value);
			reportChoice[row.task_number ?? ''] = '';
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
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
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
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
			await queryClient.invalidateQueries({ queryKey: ['owntask-execution'] });
		} catch (e) {
			toast(e instanceof Error ? e.message : 'Ошибка снятия с контроля');
		}
	}
</script>

<div class="flex h-full flex-col p-4">
	<div class="mb-3 flex flex-col gap-2">
		<div class="order-last flex flex-wrap items-center gap-2">
			<select bind:value={workTypeFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все поручения</option>
				{#each workTypeOptions as w}
					<option value={w}>{w}</option>
				{/each}
			</select>
			<select bind:value={tagFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все теги</option>
				<option value="__none__">Без тега</option>
				{#each tagFilterOptions as t}
					<option value={t}>{t}</option>
				{/each}
			</select>
			<select bind:value={statusFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все статусы</option>
				{#each statusOptions as s}
					<option value={s}>{s}</option>
				{/each}
			</select>
			<select bind:value={executorFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
				<option value="">Все исполнители</option>
				{#each executorOptions as e}
					<option value={e}>{e}</option>
				{/each}
			</select>
			<Button
				variant="outline"
				size="sm"
				disabled={!executorFilter}
				onclick={printVedomost}
				title={executorFilter ? 'Печать ведомости исполнителя' : 'Сначала выберите исполнителя'}
			>
				Ведомость
			</Button>
			{#if isAdminOrSpecialist}
				<select bind:value={departmentFilter} class="h-8 max-w-[300px] rounded-md border border-input bg-background px-2 text-sm">
					<option value="">Все отделения</option>
					{#each departmentOptions as d}
						<option value={d}>{d}</option>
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
			<div class="relative w-[300px]">
				<Search class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
				<Input bind:value={searchQuery} placeholder="Основание, Потребитель, Адрес, №ЭО" class="bg-background pl-8" />
			</div>
			<Button variant="outline" size="sm" disabled={!searchQuery && !workTypeFilter && !statusFilter && !executorFilter && !departmentFilter && districtFilter.length === 0 && !tagFilter && !flYulFilter && !doneFrom && !doneTo && selected.size === 0} onclick={resetFilters}>
				Сбросить
			</Button>
			<div class="ml-auto flex flex-wrap items-center gap-2">
			{#if isAdmin}
				<a class="inline-flex h-8 items-center rounded-md border px-3 text-sm font-medium" href={ownReport25Url()} download>
					25
				</a>
			{/if}
			<Button variant="outline" size="sm" disabled={selected.size === 0} onclick={openNearby}>
				Задания рядом
			</Button>
			<Button variant="default" size="sm" disabled={assignTarget.length === 0} onclick={() => { assignOpen = true; assignSearch = ''; }}>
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
			<Button variant="outline" size="sm" disabled={selected.size === 0} onclick={() => { reassignDept = ''; reassignOpen = true; }}>
				Принадлежность
			</Button>
			<Button variant="default" size="sm" disabled={selected.size === 0} onclick={createReestr}>
				<ListChecks class="size-4" />
				В реестр
			</Button>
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
				{#if nearbyRows.length === 0}
					<p class="py-2 text-xs text-muted-foreground">
						Рядом нет заданий. Увеличьте зум или проверьте координаты выбранного задания.
					</p>
				{/if}
			</div>
		</div>
	{/if}

	{#if assignOpen}
		<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
			<div class="w-full max-w-sm rounded-lg border bg-card p-4 shadow-lg">
				<div class="mb-3 text-sm font-semibold">Назначить исполнителей ({assignTarget.length})</div>
				<Input bind:value={assignSearch} placeholder="Поиск исполнителя" class="mb-2" />
				<div class="mb-3 max-h-64 space-y-1 overflow-auto">
					{#each filteredExecutorList as e}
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
					{#if filteredExecutorList.length === 0}
						<p class="py-2 text-sm text-muted-foreground">Ничего не найдено</p>
					{/if}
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

	{#if reassignOpen}
		<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
			<div class="w-full max-w-sm rounded-lg border bg-card p-4 shadow-lg">
				<div class="mb-3 text-sm font-semibold">Принадлежность ({selected.size})</div>
				<div class="mb-2 text-xs text-muted-foreground">Кому передать выбранные задания:</div>
				<select class="h-9 w-full rounded-md border border-input bg-transparent px-2 text-sm" bind:value={reassignDept}>
					<option value="">— выберите отделение —</option>
					{#each reassignOptions as d}
						<option value={d}>{d}</option>
					{/each}
				</select>
				<div class="mt-3 flex justify-end gap-2">
					<Button variant="outline" size="sm" onclick={() => (reassignOpen = false)}>Отмена</Button>
					<Button size="sm" disabled={!reassignDept || reassignBusy} onclick={submitReassign}>
						{reassignBusy ? 'Перепривязка…' : 'Перепривязать'}
					</Button>
				</div>
			</div>
		</div>
	{/if}

	<div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border bg-card">
		<Table class="table-fixed" containerClass="min-h-0 flex-1 overflow-auto">
			<TableHeader>
				<TableRow class="hover:bg-transparent">
					<TableHead class="sticky top-0 z-10 w-8 bg-muted text-center">
						<input type="checkbox" class="size-4 cursor-pointer accent-primary" checked={allSelected} onchange={toggleAll} />
					</TableHead>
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
							<TableCell><Skeleton class="h-4 w-4" /></TableCell>
							{#each COLUMNS as _}
								<TableCell><Skeleton class="h-4 w-full" /></TableCell>
							{/each}
						</TableRow>
					{/each}
				{:else if rows.length === 0}
					<TableRow>
						<TableCell colspan={COLUMNS.length + 1} class="h-24 text-center text-muted-foreground">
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
							<TableCell class="w-8 text-center" onclick={(e) => e.stopPropagation()}>
								<input type="checkbox" class="size-4 cursor-pointer accent-primary" checked={selected.has(id)} onchange={() => toggleSelected(id)} />
							</TableCell>
							{#each COLUMNS as col (col.key)}
								<TableCell class={`truncate text-sm ${col.width}${col.key === 'norm' ? ' text-center' : ''}`} title={cellTitle(row, col.key)}>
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
									{:else}
										{row[col.key] ?? ''}
									{/if}
								</TableCell>
							{/each}
						</TableRow>
						{#if expanded.has(id)}
							<TableRow class="bg-muted hover:bg-muted">
								<TableCell colspan={COLUMNS.length + 1}>
								<div class="grid grid-cols-1 gap-x-6 gap-y-4 py-2 sm:grid-cols-2 lg:grid-cols-4">
										{#each GROUPS as group (group.title)}
											<div class="space-y-2">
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
												onclick={() => rollbackTask(row)}
											>
												<RotateCcw class="size-4" />
												{rollbackBusy === row.task_number ? 'Отмена…' : 'Отменить'}
											</Button>
										{/if}
										{#if row.reestr_number && row.reestr_number !== 'Отклонён'}
											<Button size="sm" variant="destructive" onclick={() => resetReestr(row)}>
												<Trash2 class="size-4" />
												Удалить из реестра
											</Button>
										{/if}
									{#if row.work_type_in_task === 'КРО'}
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
						{#each REPORT_BARS as [key, label]}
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
							<button type="button" class="group overflow-hidden rounded-lg border bg-muted/30 text-left" onclick={() => { photoRotate = 0; photoZoom = 1; photoOffsetY = 0; photoIndex = i; }}>
								<img src={photo.url} alt={photo.caption || photoLabel(photo.photo_type)} class="h-40 w-full object-cover transition group-hover:scale-[1.02]" loading="lazy" />
								<div class="flex items-center justify-between gap-2 px-2 py-1.5 text-xs">
									<span class="truncate">{photo.caption || photoLabel(photo.photo_type)}</span>
									{#if photo.width && photo.height}
										<span class="text-muted-foreground">{photo.width}×{photo.height}</span>
									{/if}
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
			<div class="absolute right-[25vw] top-1/2 flex -translate-y-1/2 items-center gap-2">
				<Button variant="secondary" size="icon" onclick={() => (photoRotate = (photoRotate + 270) % 360)} aria-label="Повернуть влево">
					<RotateCcw class="size-5" />
				</Button>
				<Button variant="secondary" size="icon" onclick={() => (photoRotate = (photoRotate + 90) % 360)} aria-label="Повернуть вправо">
					<RotateCw class="size-5" />
				</Button>
				<Button variant="secondary" size="icon" onclick={() => (photoIndex = null)} aria-label="Закрыть">
					<X class="size-5" />
				</Button>
			</div>
		</div>
		<div class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden px-16 py-2" onwheel={wheelPhoto}>
			<img
				src={photos[photoIndex].url}
				alt={photos[photoIndex].caption || photoLabel(photos[photoIndex].photo_type)}
				class="relative z-10 max-h-full max-w-full cursor-zoom-in object-contain transition-transform"
				style="transform: translateY({photoOffsetY}px) scale({photoZoom}) rotate({photoRotate}deg)"
				onclick={togglePhotoZoom}
			/>
			{#if photos.length > 1}
				<Button
					variant="secondary"
					size="icon"
					class="absolute left-[25vw] top-1/2 size-12 -translate-y-1/2"
					onclick={() => stepPhoto(-1)}
					aria-label="Предыдущее фото"
				>
					<ChevronLeft class="size-10" />
				</Button>
				<Button
					variant="secondary"
					size="icon"
					class="absolute right-[25vw] top-1/2 size-12 -translate-y-1/2"
					onclick={() => stepPhoto(1)}
					aria-label="Следующее фото"
				>
					<ChevronRight class="size-10" />
				</Button>
			{/if}
		</div>
	</div>
{/if}
