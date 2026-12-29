<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { getToken, loadMobileAuth } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import type { MobileDicts, MobileTask, SyncResponse } from '$lib/mobile/types';
	import Tile from '$lib/components/mobile/tile.svelte';
	import Panels from '$lib/components/mobile/panels.svelte';
	import PointMap from '$lib/components/mobile/point-map.svelte';
	import PointPicker from '$lib/components/mobile/point-picker.svelte';
	import NumberDialog from '$lib/components/mobile/number-dialog.svelte';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { takePhoto, type TakenPhoto } from '$lib/mobile/photo';
	import { CameraStream } from '$lib/mobile/camera';
	import { getPosition, warmPosition } from '$lib/mobile/geo';
	import { enqueueReport } from '$lib/mobile/queue';
	import { addDoneTask } from '$lib/mobile/doneCache';
	import { resolveShort } from '$lib/mobile/norm';
	import { validPhones } from '$lib/mobile/phone';
	import { displayWorkType } from '$lib/mobile/worktype';
	import { workDateFromPhotos } from '$lib/mobile/workdate';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import TagIcon from '@lucide/svelte/icons/tag';
	import { tagTone } from '$lib/mobile/tags';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';

	const taskNumber = $derived(page.params.task_number ?? '');

	let task = $state<MobileTask | null>(null);
	let dicts = $state<MobileDicts | null>(null);
	let alcor = $state(0);
	let screen = $state<'object' | 'point' | 'report'>('point');
	let panel = $state<string | null>(null);
	let error = $state('');
	let submitting = $state(false);
	let clientOpId = $state('');
	let photos = $state<TakenPhoto[]>([]);
	let puLat = $state<number | null>(null);
	let puLng = $state<number | null>(null);
	let puAdjusted = $state(false);
	let pickerOpen = $state(false);
	let baseWorks = $state<{ short: string; norm: number }[]>([]);
	let models = $state<{ model: string; phase: string }[]>([]);

	const report = $state<Record<string, any>>({
		object_detected: 'да', object_present: 'да', object_in_operation: 'да',
		object_purpose: 'Бытовое', is_connected: 'да', connected_to_mkd: 'нет',
		inspection_admitted: 'да', network_object_type: '', network_object_name: '',
		final_meter_status: '', meter_model: '', meter_type: '', meter_ownership: '', phase: '',
		meter_installation_place: '', meter_inspection_results: '', last_verification_date: '',
		meter_installation_zone: '',
		seals: '', seal_place: '', seal_type: '', seal_number: '', seal_installed: '',
		new_vpu_installed: 'нет', t1: '', t2: '', t3: '', violations: '', violation_type: '',
		has_current_transformer: '', has_voltage_transformer: '', additional_works: [] as string[],
		acts: '', result: '', contract: '', comment: '', done_day: '', co_executor: '',
		task_report: '', status: '', tariff_count: 0,
		meter_branch: '', meter_serial_number: '', meter_admission_result: '',
		meter_rejection_reason: '', seals_json: '',
		readings_impossible: '', meter_high: '', instrumental_conclusion: '',
		lat: null, lng: null, h3_res12: '', satellites: null, is_mock: 0
	});

	type PointStage = 'status' | 'group' | 'violation' | 'install_zone' | 'meter' | 'meter_options' |
		'admission_model' | 'admission_serial' | 'admission_photo' | 'admission_result' |
		'admission_reason' | 'seals' | 'new_vpu_serial' | 'new_vpu_photo' | 'new_vpu_reading' |
		'tariffs' | 'reading' | 'act' | 'done';
	let pstage = $state<PointStage>('status');
	let readingIdx = $state(1);
	let readingVal = $state('');
	let readingScrollY = 0;
	let readingFocused = false;
	let readingCaptured = false;
	let readingDialogOpen = $state(false);
	let readingsOptionsHidden = $state(false);
	let numberDialog = $state<{ kind: 'admission' | 'new_vpu' | 'seal'; index?: number } | null>(null);
	let numberDialogValue = $state('');

	function openNumberDialog(kind: 'admission' | 'new_vpu' | 'seal', value: string, index?: number) {
		numberDialogValue = value;
		numberDialog = { kind, index };
	}

	function saveNumberDialog(value: string) {
		if (!value) return;
		if (numberDialog?.kind === 'admission') report.meter_serial_number = value;
		else if (numberDialog?.kind === 'new_vpu') report.meter_serial_number = value;
		else if (numberDialog?.kind === 'seal' && numberDialog.index != null) {
			sealRows = sealRows.map((row, i) => (i === numberDialog?.index ? { ...row, number: value } : row));
		}
		numberDialog = null;
	}

	async function toggleMeterHigh() {
		if (report.meter_high === 'да') {
			report.meter_high = '';
			return;
		}
		const p = await addPhoto('meter');
		if (!p) {
			stageError = 'Для высотного ПУ нужно фото-подтверждение';
			return;
		}
		report.meter_high = 'да';
	}

	function toggleReadingsImpossible() {
		report.readings_impossible = report.readings_impossible === 'да' ? '' : 'да';
		if (report.readings_impossible === 'да') {
			report.t1 = '';
			report.t2 = '';
			report.t3 = '';
		}
	}

	async function submitReadingDialog() {
		if (photoBusy) return;
		if (!readingVal.trim()) {
			stageError = 'Введите показание';
			return;
		}
		await saveReading();
	}
	let stageError = $state('');
	let readingPhotoTaken = $state(false);
	let admissionPhotoTaken = $state(false);
	let newVpuPhotoTaken = $state(false);
	let meterSearch = $state('');
	let sealRows = $state<{ type: string; place: string; number: string; photo: string }[]>([
		{ type: '', place: '', number: '', photo: '' }
	]);
	let sealPicker = $state<{ row: number; field: 'type' | 'place' } | null>(null);
	let rejectionPicker = $state(false);
	let conflictOpen = $state(false);
	let commentOpen = $state(false);
	let reportReady = $state(false);
	let impossibleReason = $state('');
	let editing = $state(false);
	let editConfirmOpen = $state(false);

	function confirmEdit() {
		editConfirmOpen = true;
	}

	function startEdit() {
		editing = true;
		editConfirmOpen = false;
	}

	async function markImpossible(
		field: 'object_present' | 'object_in_operation' | 'is_connected',
		reason: string
	) {
		const p = await addPhoto('object');
		if (!p) {
			error = 'Сделайте фото';
			return;
		}
		report[field] = 'нет';
		impossibleReason = reason;
		report.acts = 'визуальной проверки';
		actPhotoTaken = false;
		pstage = 'act';
		screen = 'point';
	}
	let actPhotoTaken = $state(false);
	let actPhotoSkipped = $state(false);
	let actNoticeAcknowledged = $state(false);
	let photoBusy = false;
	let started = $state(false);
	let absenceDialog = $state<'found' | 'present' | 'connected' | null>(null);
	let entryFound = $state(true);
	let entryPresent = $state(true);
	let entryConnected = $state(true);

	function tapFound() {
		entryFound = !entryFound;
		if (!entryFound) {
			report.object_detected = 'нет';
			absenceDialog = 'found';
		} else {
			report.object_detected = 'да';
		}
	}

	function tapPresent() {
		entryPresent = !entryPresent;
		if (!entryPresent) {
			report.object_present = 'нет';
			absenceDialog = 'present';
		} else {
			report.object_present = 'да';
		}
	}

	function tapConnected() {
		entryConnected = !entryConnected;
		if (!entryConnected) {
			report.is_connected = 'нет';
			absenceDialog = 'connected';
		} else {
			report.is_connected = 'да';
		}
	}

	async function confirmAbsence(yes: boolean) {
		const kind = absenceDialog;
		absenceDialog = null;
		if (!kind) return;
		if (!yes) {
			if (kind === 'connected') {
				entryConnected = true;
				report.is_connected = 'да';
			} else if (kind === 'present') {
				entryPresent = true;
				report.object_present = 'да';
			} else {
				entryFound = true;
				report.object_detected = 'да';
			}
			return;
		}
		const type = kind === 'connected' ? 'connection' : 'object';
		const p = await addPhoto(type);
		if (!p) return;
		if (kind === 'connected') {
			report.is_connected = 'нет';
			screen = 'point';
			pstage = 'status';
			return;
		}
		if (kind === 'found') {
			report.object_detected = 'нет';
			report.object_present = 'нет';
		} else {
			report.object_present = 'нет';
		}
		report.acts = kind === 'present' ? 'визуальной проверки' : '';
		impossibleReason = 'объект отсутствует';
		actPhotoTaken = false;
		screen = 'report';
	}

	function startCheck() {
		started = true;
		warmPosition();
		void CameraStream.prewarm().catch(() => {});
		advanceObject();
	}

	async function takeActPhoto() {
		const p = await addPhoto('act');
		if (p) {
			actPhotoTaken = true;
			showReport();
		}
	}

	function showReport() {
		reportReady = true;
		setTimeout(() => {
			document.getElementById('report-tail')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
		}, 80);
	}

	const meterSuggestions = $derived(
		meterSearch.trim().length >= 2
			? models
					.filter((m) => m.model.toLowerCase().includes(meterSearch.trim().toLowerCase()))
					.slice(0, 6)
			: []
	);
	const statusMeterConflict = $derived(
		report.final_meter_status === 'да' &&
			(report.meter_branch === 'absent' || report.meter_branch === 'replacement')
	);
	const conflictText = $derived(
		report.meter_branch === 'replacement'
			? 'Вы отметили «учёт есть», но позже выбрали «Самовольная замена ПУ». Это несанкционированное вмешательство: замена ПУ без согласования.'
			: 'Вы отметили «учёт есть», но позже выбрали «ПУ отсутствует». Если ПУ отсутствует, статус учёта — нарушение: несанкционированное присоединение, расчётный счётчик отсутствует.'
	);
	const meterDone = $derived(
		['install_zone', 'admission_model', 'admission_serial', 'admission_photo', 'admission_result',
		 'admission_reason', 'seals', 'new_vpu_serial', 'new_vpu_photo', 'new_vpu_reading',
		 'tariffs', 'reading', 'act', 'done'].includes(pstage)
	);

	function chooseInstallZone(zone: 'perimeter' | 'free_access') {
		report.meter_installation_zone = zone;
		stageError = '';
		pstage = 'meter';
	}

	function onStatusBarClick() {
		if (!editing) return;
		if (statusMeterConflict) conflictOpen = true;
		else editStage('status');
	}

	function fixConflict() {
		report.final_meter_status = 'нет';
		if (report.meter_branch === 'replacement') {
			report.violation_type = 'Несанкционированное вмешательство';
			report.violations = 'Сам. замена';
			conflictOpen = false;
			pstage = 'meter';
			return;
		}
		report.violation_type = 'Несанкционированное вмешательство';
		report.violations = 'Расчетный счетчик отсутствует';
		report.meter_branch = 'absent';
		report.meter_inspection_results = 'нет';
		conflictOpen = false;
		goAct();
	}

	function chooseAbsent() {
		report.meter_branch = 'absent';
		report.meter_inspection_results = 'нет';
		pstage = 'meter';
		if (report.final_meter_status === 'да') {
			conflictOpen = true;
		} else {
			goAct();
		}
	}

	function chooseMissingSeal() {
		report.violation_type = 'Несанкционированное вмешательство';
		report.violations = 'Отсутствует пломба ЭСО';
		report.meter_branch = 'absent';
		report.meter_inspection_results = 'нет';
		if (report.final_meter_status === 'да') {
			conflictOpen = true;
			pstage = 'meter';
		} else {
			goAct();
		}
	}

	function chooseReplacement() {
		report.meter_branch = 'replacement';
		report.meter_inspection_results = 'нет';
		report.meter_admission_result = '';
		report.meter_rejection_reason = '';
		admissionPhotoTaken = false;
		meterSearch = report.meter_model || '';
		if (report.final_meter_status === 'да') {
			conflictOpen = true;
			pstage = 'meter';
		} else {
			pstage = 'admission_model';
		}
	}

	function chooseNewVpu() {
		report.meter_branch = 'new_vpu';
		report.meter_inspection_results = 'нет';
		report.new_vpu_installed = 'да';
		newVpuPhotoTaken = false;
		pstage = 'new_vpu_serial';
	}

	function pickAdmissionModel(m: { model: string; phase: string }) {
		report.meter_model = m.model;
		report.phase = m.phase;
		meterSearch = m.model;
	}

	function admissionSerialNext() {
		if (!String(report.meter_serial_number || '').trim()) {
			stageError = 'Введите номер ПУ';
			return;
		}
		stageError = '';
		pstage = 'admission_photo';
	}

	async function admissionPhotoNext() {
		const p = await addPhoto('meter');
		if (!p) {
			stageError = 'Сделайте фото ПУ';
			return;
		}
		stageError = '';
		pstage = 'admission_result';
	}

	function chooseAdmission(result: 'допущен' | 'не допущен') {
		report.meter_admission_result = result;
		stageError = '';
		pstage = result === 'допущен' ? 'seals' : 'admission_reason';
	}

	function finishRejection() {
		if (!report.meter_rejection_reason) {
			stageError = 'Выберите причину недопуска';
			return;
		}
		stageError = '';
		pstage = 'tariffs';
	}

	function addSealRow() {
		sealRows = [...sealRows, { type: '', place: '', number: '', photo: '' }];
	}

	function openSealPicker(i: number, field: 'type' | 'place') {
		sealPicker = { row: i, field };
	}

	function pickSealOption(title: string) {
		if (!sealPicker) return;
		const { row, field } = sealPicker;
		sealRows = sealRows.map((r, idx) => (idx === row ? { ...r, [field]: title } : r));
		sealPicker = null;
	}

	function pickRejection(title: string) {
		report.meter_rejection_reason = title;
		rejectionPicker = false;
	}

	function removeSealRow(i: number) {
		sealRows = sealRows.filter((_, idx) => idx !== i);
	}

	async function sealPhoto(i: number) {
		try {
			const geo = await getPosition();
			const p = await takePhoto(clientOpId, taskNumber, task, geo, 'seal');
			if (p) {
				sealRows = sealRows.map((row, idx) =>
					idx === i ? { ...row, photo: p.sha256 || p.url } : row
				);
			}
		} catch (err) {
			stageError = err instanceof Error ? err.message : 'Ошибка фото';
		}
	}

	function sealsComplete(): boolean {
		return (
			sealRows.length > 0 &&
			sealRows.every((row) => row.type && row.place && row.number && row.photo)
		);
	}

	function finishSeals() {
		if (!sealsComplete()) {
			stageError = 'Заполните все ячейки строк';
			return;
		}
		report.seals_json = JSON.stringify(sealRows);
		report.seal_type = sealRows[0].type;
		report.seal_place = sealRows[0].place;
		report.seal_number = sealRows[0].number;
		stageError = '';
		if (screen === 'report' || pstage === 'act' || reportReady) {
			pstage = 'act';
			return;
		}
		pstage = 'tariffs';
	}

	const hasRestoration = $derived(
		!/инструментальн/i.test(task?.work_type ?? '') &&
			Array.isArray(report.additional_works) &&
			(report.additional_works as string[]).includes('Восстановление учёта')
	);
	const hasSurveyRestoration = $derived(
		Array.isArray(report.additional_works) &&
			(report.additional_works as string[]).includes('Восстановление опроса')
	);
	let additionalWorksOpen = $state(false);

	function toggleAdditionalWork(name: string) {
		const current = Array.isArray(report.additional_works)
			? [...(report.additional_works as string[])]
			: [];
		report.additional_works = current.includes(name)
			? current.filter((x) => x !== name)
			: [...current, name];
	}

	function toggleRestoration() {
		toggleAdditionalWork('Восстановление учёта');
	}

	async function newVpuSerialNext() {
		if (!String(report.meter_serial_number || '').trim()) {
			stageError = 'Введите номер ПУ';
			return;
		}
		stageError = '';
		const p = await addPhoto('meter');
		if (!p) {
			stageError = 'Сделайте фото ПУ';
			return;
		}
		report.t1 = '';
		report.t2 = '';
		report.t3 = '';
		pstage = 'tariffs';
	}

	function barTone(tone: 'success' | 'failure' | 'neutral'): string {
		if (tone === 'success') return 'border-green-300 bg-green-50';
		if (tone === 'failure') return 'border-amber-300 bg-amber-50';
		return 'border-blue-300 bg-blue-50';
	}

	function captureReadingPosition() {
		if (readingFocused || readingCaptured) {
			readingScrollY = window.scrollY || document.documentElement.scrollTop || document.body.scrollTop;
			readingCaptured = true;
		}
	}

	function onReadingFocus() {
		readingFocused = true;
		readingCaptured = false;
		// Браузер сам поднимает поле над клавиатурой; запоминаем уже итоговую позицию.
		setTimeout(captureReadingPosition, 450);
	}

	function onReadingBlur() {
		readingFocused = false;
		captureReadingPosition();
		setTimeout(captureReadingPosition, 80);
	}

	function restoreReadingPosition() {
		const y = readingScrollY;
		if (!y) return;
		const apply = () => window.scrollTo({ top: y, behavior: 'instant' as ScrollBehavior });
		apply();
		requestAnimationFrame(apply);
		setTimeout(apply, 40);
		setTimeout(apply, 160);
	}

	onMount(() => {
		const vv = window.visualViewport;
		if (!vv) return;
		let shrunk = false;
		const onResize = () => {
			const keyboardOpen = vv.height < window.innerHeight * 0.8;
			if (keyboardOpen) {
				shrunk = true;
				setTimeout(captureReadingPosition, 350);
			} else if (shrunk) {
				shrunk = false;
				restoreReadingPosition();
			}
		};
		vv.addEventListener('resize', onResize);
		return () => vv.removeEventListener('resize', onResize);
	});

	function chooseStatus(v: 'да' | 'нет') {
		report.final_meter_status = v;
		report.meter_branch = '';
		stageError = '';
		if (v === 'да') {
			report.violation_type = '';
			report.violations = '';
			pstage = 'install_zone';
		} else {
			report.violation_type = '';
			report.violations = '';
			pstage = 'group';
		}
	}

	function chooseGroup(group: string) {
		report.violation_type = group;
		report.violations = '';
		pstage = 'violation';
	}

	function chooseViolation(title: string) {
		report.violations = title;
		if (
			report.violation_type === 'Несанкционированное вмешательство' &&
			title === 'Расчетный счетчик отсутствует'
		) {
			report.meter_branch = 'absent';
			report.meter_inspection_results = 'нет';
		}
		if (
			report.violation_type === 'Несанкционированное вмешательство' &&
			title === 'Сам. замена'
		) {
			report.meter_branch = 'replacement';
			report.meter_inspection_results = 'нет';
		}
		pstage = 'meter';
	}

	function chooseMeter() {
		report.inspection_admitted = 'да';
		report.meter_inspection_results = 'да';
		report.meter_branch = '';
		pstage = 'tariffs';
	}

	function askNoAccess() {
		if (!confirm('Оформить недопуск? Задание останется в работе.')) return;
		void onNoAccess();
	}

	function chooseTariffs(n: number) {
		if (report.readings_impossible === 'да') {
			goAct();
			return;
		}
		report.tariff_count = n;
		if (n < 2) report.t2 = '';
		if (n < 3) report.t3 = '';
		pstage = 'reading';
		readingsOptionsHidden = true;
		readingIdx = 1;
		readingVal = report.t1 ?? '';
		readingPhotoTaken = false;
		stageError = '';
		readingDialogOpen = true;
	}

	function editStage(stage: PointStage) {
		if (!editing) return;
		reportReady = false;
		pstage = stage;
		stageError = '';
	}

	function editAct() {
		if (!editing) return;
		editStage('act');
		actPhotoTaken = false;
	}

	function editReading(i: number) {
		if (!editing) return;
		reportReady = false;
		readingsOptionsHidden = true;
		readingIdx = i;
		readingVal = report[`t${i}`] ?? '';
		readingPhotoTaken = false;
		pstage = 'reading';
		stageError = '';
		readingDialogOpen = true;
	}

	function autoActValue(): string {
		let auto = resolveAct();
		if (report.meter_branch === 'replacement') {
			auto = 'допуска ПУ';
		}
		return (dicts?.act_type ?? []).some((a) => a.title === auto) ? auto : '';
	}

	function goAct() {
		report.acts = autoActValue() || 'визуальной проверки';
		actPhotoTaken = false;
		pstage = 'act';
	}

	async function takeReadingPhoto() {
		const p = await addPhoto('readings', `Тариф ${readingIdx}`);
		if (p) readingPhotoTaken = true;
	}

	async function takeAdmissionPhoto() {
		const p = await addPhoto('meter');
		if (p) admissionPhotoTaken = true;
	}

	async function takeNewVpuPhoto() {
		const p = await addPhoto('meter');
		if (p) newVpuPhotoTaken = true;
	}

	async function saveReading() {
		const value = readingVal.trim();
		if (!value) {
			stageError = 'Введите показание';
			return;
		}
		// Фото не блокирует ввод показания: его можно сделать отдельной кнопкой.
		report[`t${readingIdx}`] = value;
		stageError = '';
		if (readingIdx < (report.tariff_count || 1)) {
			readingIdx++;
			readingVal = report[`t${readingIdx}`] ?? '';
			readingPhotoTaken = false;
			readingDialogOpen = true;
		} else {
			readingDialogOpen = false;
			goAct();
		}
	}
	const workType = $derived(task?.work_type ?? '');
	const isOwn = $derived(task?.task_source === 'own');
	const knownTariffs = $derived(isOwn ? Number(task?.tariff_count || 0) : 0);
	const isRo = $derived(/проверк\s*ро/i.test(workType));
	const isNotify = $derived(/уведомл/i.test(workType));
	const isInstrumental = $derived(/инструментальн/i.test(workType));
	const resolvedShort = $derived(resolveShort(task?.work_type ?? '', task?.task_type, report.phase));
	const workDone = $derived(
		report.meter_branch === 'replacement'
			? `Допуск ПУ ${report.phase === '3ф' ? '3ф' : '1ф'}`
			: report.acts === 'недопуска'
				? 'Недопуск без уведомления'
				: resolvedShort
	);
	const baseNorm = $derived(
		baseWorks.find((b) => b.short === workDone)?.norm ??
			baseWorks.find((b) => b.short === resolvedShort)?.norm ??
			0
	);
	const extraNorm = $derived(
		(dicts?.additional_work ?? [])
			.filter((w) => report.additional_works.includes(w.code) && w.kind !== 'replacement')
			.reduce((s, w) => s + (w.norm ?? 0), 0)
	);
	const normTotal = $derived(baseNorm + extraNorm + alcor);

	onMount(async () => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		loadMobileAuth();
		clientOpId = crypto.randomUUID();
		warmPosition();
		void CameraStream.prewarm().catch(() => {});
		// Сначала — кэш (мгновенный офлайн-старт), сеть — в фоне.
		const cached = localStorage.getItem('rks.cache.sync');
		if (cached) {
			try {
				applySync(JSON.parse(cached) as SyncResponse);
			} catch {
				/* битый кэш */
			}
		}
		if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
		try {
			applySync(await mobileApi<SyncResponse>('/api/m/1/sync'));
		} catch {
			if (!cached) error = 'Ошибка загрузки задания';
		}
	});

	function applySync(data: SyncResponse) {
		dicts = data.dicts;
		alcor = data.alcor;
		baseWorks = data.base_works;
		models = data.models;
		task = data.tasks.find((t) => t.task_number === taskNumber) ?? null;
		if (!task) error = 'Задание не найдено';
		if (task) {
			puLat = task.lat;
			puLng = task.lng;
			actNoticeAcknowledged = false;
			if (!progressLoaded) restoreProgress();
		}
	}

	function toggle(field: string) {
		report[field] = report[field] === 'да' ? 'нет' : 'да';
	}

	function addWork(code: string) {
		if (!report.additional_works.includes(code)) report.additional_works = [...report.additional_works, code];
	}
	function removeWork(code: string) {
		report.additional_works = report.additional_works.filter((c: string) => c !== code);
	}

	async function addPhoto(photoType = 'general', caption = ''): Promise<TakenPhoto | null> {
		if (photoBusy) return null;
		photoBusy = true;
		try {
			const geo = await getPosition();
			const p = await takePhoto(clientOpId, taskNumber, task, geo, photoType, caption);
			if (p) {
				const entry = { ...p, type: photoType };
				photos = [...photos, entry];
				error = '';
				return entry;
			}
			return null;
		} catch (err) {
			error = err instanceof Error ? err.message : 'Ошибка фото';
			return null;
		} finally {
			photoBusy = false;
		}
	}

	function photoLabel(type?: string): string {
		switch (type) {
			case 'object':
				return 'объект';
			case 'meter':
				return 'ПУ';
			case 'readings':
				return 'показания';
			case 'act':
				return 'акт';
			case 'seal':
				return 'пломба';
			case 'nedopusk':
				return 'недопуск';
			case 'connection':
				return 'подключение';
			default:
				return 'фото';
		}
	}

	function resolveResult(): string {
		// «Объект не найден» закрывает задание как выполненное.
		if (report.object_present === 'нет') return 'успешно';
		if (report.inspection_admitted === 'нет') return 'недопуск';
		if (isNotify || isRo) return 'успешно';
		if (report.t1 || report.t2 || report.t3 || report.violations) return 'успешно';
		return 'не выполнено';
	}

	function resolveAct(): string {
		const r = resolveResult();
		if (r === 'недопуск') return 'недопуска';
		if (r === 'не выполнено') return '';
		if (isNotify) return '';
		if (isRo) return 'проверки РО';
		const aw = report.additional_works as string[];
		if (aw.includes('Допуск ПУ')) return 'допуска ПУ';
		if (aw.includes('Осмотр')) return 'осмотра';
		if (aw.includes('Инструментальная проверка')) return 'инструментальной проверки';
		return 'визуальной проверки';
	}

	function advanceObject() {
		impossibleReason = '';
		reportReady = false;
		pstage = 'status';
		if (report.inspection_admitted === 'нет' || isRo || isNotify) screen = 'report';
		else screen = 'point';
	}

	async function submit() {
		submitting = true;
		error = '';
		const result = resolveResult();
		const geo = await getPosition();
		const payload = {
			...report,
			...(geo ? { lat: geo.lat, lng: geo.lng, h3_res12: geo.h3_res12, satellites: geo.satellites, is_mock: geo.is_mock } : {}),
			...(puAdjusted && puLat != null && puLng != null
				? { pu_lat: puLat, pu_lng: puLng, pu_source: 'report' }
				: geo
					? { pu_lat: geo.lat, pu_lng: geo.lng, pu_source: 'report' }
					: {}),
			additional_works: JSON.stringify(report.additional_works),
			result,
			acts: report.acts || resolveAct(),
			status: result === 'успешно' ? 'выполнено' : 'в работе',
			task_report: workType,
			done_day: workDateFromPhotos(
				photos.map((photo) => ({ type: photo.type, capturedAt: photo.capturedAt }))
			),
			client_op_id: clientOpId,
			task_number: taskNumber
		};
		if (typeof navigator !== 'undefined' && navigator.onLine === false) {
			// Офлайн: сразу в очередь, не ждём сеть.
			await enqueueReport(payload);
			if (task && result === 'успешно') addDoneTask(task, normTotal, actPhotoSkipped, 'успешно', payload);
			clearProgress();
			submitting = false;
			await goto('/m/tasks');
			return;
		}
		try {
			await mobileApi('/api/m/1/reports', { method: 'POST', body: JSON.stringify(payload) });
			if (task && result === 'успешно') addDoneTask(task, normTotal, actPhotoSkipped, 'успешно', payload);
			clearProgress();
			await goto('/m/tasks');
		} catch (err) {
			if (err instanceof MobileApiError) {
				error = err.message;
				submitting = false;
				if (err.status === 400) clearProgress();
				if (err.closed) {
					// Задание закрыто/передано другому — возвращаемся к списку.
					setTimeout(() => goto('/m/tasks'), 1500);
				}
			} else {
				// сетевая ошибка — сохраняем в офлайн-очередь
				await enqueueReport(payload);
				if (task && result === 'успешно') addDoneTask(task, normTotal, actPhotoSkipped, 'успешно', payload);
				submitting = false;
				await goto('/m/tasks');
			}
		}
	}
	function shortDue(value: string | null): string {
		if (!value) return '';
		const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
		return m ? `${m[3]}.${m[2]}` : value;
	}

	function taskDisplayDate(task: MobileTask | null): string | null {
		const planned = task?.planned_at ?? null;
		return planned ? planned.slice(0, 10) : (task?.due_date ?? null);
	}

	let progressLoaded = false;

	function progressKey(): string {
		return `mytra.progress.${taskNumber}`;
	}

	function saveProgress() {
		const payload = {
			clientOpId,
			report: { ...report },
			pstage,
			screen,
			impossibleReason,
			actPhotoTaken,
			reportReady,
			readingIdx,
			readingVal,
			puAdjusted
		};
		localStorage.setItem(progressKey(), JSON.stringify(payload));
	}

	function clearProgress() {
		localStorage.removeItem(progressKey());
	}

	function restoreProgress() {
		progressLoaded = true;
		const raw = localStorage.getItem(progressKey());
		if (!raw) return;
		try {
			const p = JSON.parse(raw);
			if (typeof p.clientOpId === 'string' && p.clientOpId) clientOpId = p.clientOpId;
			if (p.report) Object.assign(report, p.report);
			if (p.pstage) pstage = p.pstage;
			if (p.screen) screen = p.screen;
			if (typeof p.impossibleReason === 'string') impossibleReason = p.impossibleReason;
			if (typeof p.actPhotoTaken === 'boolean') actPhotoTaken = p.actPhotoTaken;
			if (typeof p.reportReady === 'boolean') reportReady = p.reportReady;
			if (typeof p.readingIdx === 'number') readingIdx = p.readingIdx;
			if (typeof p.readingVal === 'string') readingVal = p.readingVal;
			if (typeof p.puAdjusted === 'boolean') puAdjusted = p.puAdjusted;
		} catch {
			clearProgress();
		}
	}

	function leaveTask() {
		if (history.length > 1) history.back();
		else goto('/m/tasks');
	}

	function goBack() {
		if (report.final_meter_status) {
			saveProgress();
		} else {
			clearProgress();
		}
		leaveTask();
	}

	// Автосохранение прогресса при сворачивании приложения / уходе со страницы.
	$effect(() => {
		const save = () => saveProgress();
		const onVis = () => {
			if (document.visibilityState === 'hidden') saveProgress();
		};
		document.addEventListener('visibilitychange', onVis);
		window.addEventListener('pagehide', save);
		return () => {
			document.removeEventListener('visibilitychange', onVis);
			window.removeEventListener('pagehide', save);
		};
	});

	function actLabel(value: string): string {
		if (!value) return '—';
		return value.startsWith('Акт') ? value : `Акт ${value}`;
	}

	let autoNoAccessDone = false;
	$effect(() => {
		if (!task || autoNoAccessDone) return;
		if (page.url.searchParams.get('noaccess') === '1') {
			autoNoAccessDone = true;
			onNoAccess();
		}
	});

	async function onNoAccess() {
		report.inspection_admitted = 'нет';
		const p = await addPhoto('nedopusk');
		if (!p) {
			error = 'Без фото нельзя оформить недопуск';
			return;
		}
		report.acts = autoActValue();
		screen = 'report';
	}

	async function onConnected() {
		if (isRo) {
			report.is_connected = 'да';
			const p = await addPhoto('connection');
			if (!p) {
				error = 'Без фото нельзя продолжить';
				return;
			}
			report.acts = autoActValue();
			screen = 'report';
		} else {
			toggle('is_connected');
		}
	}
</script>

{#snippet sealsEditor()}
	<div class="mt-2 rounded-xl border bg-card p-4">
		<div class="mb-2 text-sm font-semibold">Пломбы</div>
		<div class="space-y-2">
			{#each sealRows as row, i}
				<div class="rounded-lg border p-2">
					<div class="mb-1 text-xs text-muted-foreground">Пломба {i + 1}</div>
					<div class="grid grid-cols-2 gap-1">
						<button class="rounded border px-2 py-2 text-left text-xs" onclick={() => openSealPicker(i, 'type')}>
							{row.type || 'Тип пломбы'}
						</button>
						<button class="rounded border px-2 py-2 text-left text-xs" onclick={() => openSealPicker(i, 'place')}>
							{row.place || 'Место пломбы'}
						</button>
						<button class="h-10 rounded border px-2 text-left text-sm {row.number ? '' : 'text-muted-foreground'}" onclick={() => openNumberDialog('seal', row.number, i)}>
							{row.number || 'Номер'}
						</button>
						<button class="h-10 rounded border text-xs" onclick={() => sealPhoto(i)}>
							{row.photo ? 'Фото ✓' : '📷 Фото'}
						</button>
					</div>
					{#if sealRows.length > 1}
						<button class="mt-1 text-xs text-destructive" onclick={() => removeSealRow(i)}>Удалить пломбу</button>
					{/if}
				</div>
			{/each}
		</div>
		<div class="mt-2 flex gap-2">
			<Button variant="outline" class="flex-1" onclick={addSealRow}>+ Добавить пломбу</Button>
			<Button class="flex-1" onclick={finishSeals}>Завершить</Button>
		</div>
		{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
	</div>
{/snippet}

{#snippet sealsSummary()}
	<div class="mt-1 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('success')}">
		<span class="shrink-0 text-sm font-semibold">Пломбы</span>
		<span class="text-right text-xs text-muted-foreground">
			{sealRows.map((x) => [x.place, x.number].filter(Boolean).join(' ')).filter(Boolean).join(', ') || '—'}
		</span>
	</div>
{/snippet}

{#snippet taskPuMeta()}
	<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-base font-medium text-muted-foreground">
		{#if task?.meter_model}
			<span>Тип ПУ: {task.meter_model}</span>
		{/if}
		{#if task?.meter_serial}
			<span>№ ПУ: {task.meter_serial}</span>
		{/if}
	</div>
{/snippet}

{#snippet instrumentalConclusion()}
	<div class="mt-2 rounded-xl border bg-card p-4">
		<div class="mb-2 text-base font-semibold">Результат ИП</div>
		<div class="space-y-2">
			{#each ['ПУ соответствует', 'ПУ не соответствует'] as option (option)}
				<button
					class="flex h-14 w-full items-center justify-between rounded-lg border px-3 text-left text-sm {report.instrumental_conclusion === option ? 'border-[#85956e] bg-[#85956e]/10 font-semibold' : ''}"
					onclick={() => (report.instrumental_conclusion = option)}
				>
					<span>{option}</span>
				</button>
			{/each}
		</div>
	</div>
{/snippet}

{#if !task}
	<div class="p-4 text-sm text-muted-foreground">{error || 'Загрузка…'}</div>
{:else}
	{#if screen === 'object'}
		{@const phones = validPhones(task.phone)}
		<div class="p-4 pb-24">
			<div class="mb-3 flex flex-wrap items-center gap-1.5">
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{taskNumber}</span>
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">
					{displayWorkType(workType)}
				</span>
				<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2.5 py-1 text-[15px] font-semibold text-white">
					{task.customer || 'РЛЭ'}
				</span>
				{#if taskDisplayDate(task)}
					<span
						class="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-[15px] font-medium text-amber-700"
					>
						<CalendarDays class="size-3.5 text-[#ae8d6e]" /> {shortDue(taskDisplayDate(task))}
					</span>
				{/if}
				{#each task.tags ?? [] as tag (tag)}
					<span class="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[15px] font-medium {tagTone(tag)}">
						<TagIcon class="size-3.5 text-[#8f8740]" /> {tag}
					</span>
				{/each}
			</div>
			<div class="mb-3">
				<div class="text-base font-semibold">{task.subscriber_name ?? '—'}</div>
				<div class="text-sm text-muted-foreground">{task.address ?? '—'}</div>
				{#if task.task_text}
					<div class="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-sm font-medium text-slate-900">
						{task.task_text}
					</div>
				{/if}
				{#if task.energy_object_code}
					<div class="mt-1 text-base font-medium text-muted-foreground">№ ЭО: {task.energy_object_code}</div>
				{/if}
				{@render taskPuMeta()}
				{#if phones.length}
					<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
						{#each phones as ph}
							<a
								href={`tel:${ph.replace(/[^\d+]/g, '')}`}
								class="text-sm text-primary underline underline-offset-2"
							>
								{ph}
							</a>
						{/each}
					</div>
				{/if}
			</div>

			<div class="mb-1 grid grid-cols-2 gap-1">
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryFound ? barTone('success') : barTone('failure')}" onclick={tapFound}>
					{entryFound ? 'Объект найден' : 'Объект отсутствует'}
				</button>
				<button
					class="h-14 rounded-lg border text-base font-semibold {report.inspection_admitted === 'нет' ? 'border-red-300 bg-red-50 text-red-700' : 'border-slate-300 bg-white text-slate-800'}"
					onclick={askNoAccess}
				>
					Нет доступа
				</button>
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryPresent ? barTone('success') : barTone('failure')}" onclick={tapPresent}>
					{entryPresent ? 'Объект в наличии' : 'Объект отсутствует'}
				</button>
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryConnected ? barTone('success') : barTone('failure')}" onclick={tapConnected}>
					{entryConnected ? 'Объект подключен' : 'Объект не подключен'}
				</button>
			</div>

			<button
				class="mb-1 flex h-14 w-full items-center justify-center rounded-lg border px-3 text-sm font-semibold {started ? barTone('success') : 'border-orange-300 bg-orange-500 text-white'}"
				onclick={startCheck}
			>
				{started ? 'Объект готов к проведению проверки' : 'Начать проверку'}
			</button>

			{#if error}<p class="mt-2 text-sm text-destructive">{error}</p>{/if}
			<button
				class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
				onclick={goBack}
			>
				<ChevronLeft class="size-4" /> Назад
			</button>
		</div>
	{:else if screen === 'point'}
		<div class="p-4 pb-28">
			<button
				class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
				onclick={goBack}
			>
				<ChevronLeft class="size-4" /> Назад
			</button>
			<div
				class="sticky top-0 z-10 -mx-4 mb-2 flex flex-wrap items-center gap-1.5 bg-background/95 px-4 py-2 backdrop-blur"
			>
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{taskNumber}</span>
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">
					{displayWorkType(workType)}
				</span>
				<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2.5 py-1 text-[15px] font-semibold text-white">
					{task.customer || 'РЛЭ'}
				</span>
				{#if taskDisplayDate(task)}
					<span
						class="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-[15px] font-medium text-amber-700"
					>
						<CalendarDays class="size-3.5 text-[#ae8d6e]" /> {shortDue(taskDisplayDate(task))}
					</span>
				{/if}
				{#each task.tags ?? [] as tag (tag)}
					<span class="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[15px] font-medium {tagTone(tag)}">
						<TagIcon class="size-3.5 text-[#8f8740]" /> {tag}
					</span>
				{/each}
			</div>
			<div class="mb-3">
				<div class="text-base font-semibold">{task.subscriber_name ?? '—'}</div>
				<div class="text-sm text-muted-foreground">{task.address ?? '—'}</div>
				{#if task.task_text}
					<div class="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-sm font-medium text-slate-900">
						{task.task_text}
					</div>
				{/if}
				{#if task.energy_object_code}
					<div class="mt-1 text-base font-medium text-muted-foreground">№ ЭО: {task.energy_object_code}</div>
				{/if}
				{@render taskPuMeta()}
			</div>
			<div class="mb-1 grid grid-cols-2 gap-1">
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryFound ? barTone('success') : barTone('failure')}" onclick={tapFound}>
					{entryFound ? 'Объект найден' : 'Объект отсутствует'}
				</button>
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {report.inspection_admitted === 'нет' ? barTone('failure') : barTone('neutral')}" onclick={askNoAccess}>
					Нет доступа
				</button>
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryPresent ? barTone('success') : barTone('failure')}" onclick={tapPresent}>
					{entryPresent ? 'Объект в наличии' : 'Объект отсутствует'}
				</button>
				<button class="h-14 rounded-lg border px-3 text-sm font-semibold {entryConnected ? barTone('success') : barTone('failure')}" onclick={tapConnected}>
					{entryConnected ? 'Объект подключен' : 'Объект не подключен'}
				</button>
			</div>
			<button class="mb-1 flex h-14 w-full items-center justify-center rounded-lg border px-3 text-sm font-semibold {started ? barTone('success') : 'border-orange-300 bg-orange-500 text-white'}" onclick={startCheck}>
				{started ? 'Объект готов к проведению проверки' : 'Начать проверку'}
			</button>
			<div class={!started || impossibleReason ? 'hidden' : ''}>
			{#if pstage === 'status'}
				<div class="rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Статус учёта</div>
					<div class="grid grid-cols-2 gap-2">
						<Button class="py-4 text-lg" onclick={() => chooseStatus('да')}>Да</Button>
						<Button variant="outline" class="py-4 text-lg" onclick={() => chooseStatus('нет')}>Нет</Button>
					</div>
				</div>
			{:else}
				<button
					class="flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone(report.final_meter_status === 'да' ? 'success' : 'failure')}"
					onclick={onStatusBarClick}
				>
					<span class="shrink-0 truncate text-sm font-semibold">Статус учёта</span>
					<span class="line-clamp-2 text-right text-xs text-muted-foreground">
						{report.final_meter_status === 'да'
							? 'Визуальная проверка не выявила признаков отсутствия учёта.'
							: 'Визуальная проверка выявила нарушение учёта'}
						{#if statusMeterConflict}
							<span class="ml-1 font-semibold text-red-600">Уточнить</span>
						{/if}
					</span>
				</button>
			{/if}

			{#if report.final_meter_status === 'нет'}
				{#if pstage === 'group'}
					<div class="mt-2 rounded-xl border bg-card p-4">
						<div class="mb-3 text-base font-semibold">Группа нарушения</div>
						<div class="space-y-2">
							{#each dicts?.violation_group ?? [] as g (g.code)}
								<Button
									variant="outline"
									class="h-auto w-full justify-start whitespace-normal break-words py-3 text-left text-base"
									onclick={() => chooseGroup(g.code)}
								>
									{g.title}
								</Button>
							{/each}
						</div>
					</div>
				{:else if report.violation_type}
					<button
						class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('failure')}"
						onclick={() => editStage('group')}
					>
						<span class="shrink-0 truncate text-sm font-semibold">Группа нарушения</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{report.violation_type}</span>
					</button>
				{/if}

				{#if pstage === 'violation'}
					<div class="mt-2 rounded-xl border bg-card p-4">
						<div class="mb-3 text-base font-semibold">Нарушение</div>
						<div class="max-h-[45vh] space-y-1 overflow-y-auto">
							{#each (dicts?.violation ?? []).filter((v) => v.parent_code === report.violation_type) as v (v.code)}
								<button
									class="block w-full rounded-md border px-3 py-2 text-left text-sm"
									onclick={() => chooseViolation(v.title)}
								>
									{v.title}
								</button>
							{/each}
						</div>
					</div>
				{:else if report.violations}
					<button
						class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('failure')}"
						onclick={() => editStage('violation')}
					>
						<span class="shrink-0 truncate text-sm font-semibold">Нарушение</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{report.violations}</span>
					</button>
				{/if}
			{/if}

			{#if report.meter_installation_zone && pstage !== 'install_zone'}
				<button
					class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('neutral')}"
					onclick={() => editStage('install_zone')}
				>
					<span class="shrink-0 truncate text-sm font-semibold">ПУ установлен</span>
					<span class="line-clamp-2 text-right text-xs text-muted-foreground">
						{report.meter_installation_zone === 'perimeter' ? 'В границах потребителя' : 'Вне границ потребителя'}
					</span>
				</button>
			{/if}

			{#if pstage === 'install_zone'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">ПУ установлен</div>
					<div class="space-y-2">
						<Button class="w-full justify-start py-4 text-left text-base" onclick={() => chooseInstallZone('perimeter')}>
							В периметре потребителя
						</Button>
						<Button variant="outline" class="w-full justify-start py-4 text-left text-base" onclick={() => chooseInstallZone('free_access')}>
							В свободном доступе
						</Button>
					</div>
				</div>
			{:else if pstage === 'meter'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Прибор учёта</div>
					<div class="mb-3 space-y-1 rounded-md bg-muted/60 px-3 py-2 text-sm">
						<div>Тип ПУ: <b>{task.task_source === 'own' ? task.meter_model || '—' : '—'}</b></div>
						<div>Номер ПУ: <b>{task.meter_serial || '—'}</b></div>
						<div>№ Пломбы: <b>{task.seal_number || '—'}</b></div>
					</div>
					{#if report.meter_branch === 'absent'}
						<p class="mb-3 text-sm">ПУ отсутствует — заполнено по статусу учёта.</p>
						<div class="flex gap-2">
							<Button variant="outline" class="flex-1" onclick={() => (pstage = 'meter_options')}>
								Изменить
							</Button>
							<Button class="flex-1" onclick={goAct}>Продолжить</Button>
						</div>
					{:else if report.meter_branch === 'replacement'}
						<p class="mb-3 text-sm">Самовольная замена ПУ — заполнено по статусу учёта.</p>
						<div class="flex gap-2">
							<Button variant="outline" class="flex-1" onclick={() => (pstage = 'meter_options')}>
								Изменить
							</Button>
							<Button class="flex-1" onclick={() => (pstage = 'admission_model')}>Продолжить</Button>
						</div>
					{:else}
						<div class="space-y-2">
							<Button class="w-full py-4 text-lg" onclick={chooseMeter}>Соответствует</Button>
							<Button
								variant="outline"
								class="w-full py-4 text-base"
								onclick={() => (pstage = 'meter_options')}
							>
								Не соответствует
							</Button>
						</div>
					{/if}
				</div>
			{:else if pstage === 'meter_options'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Прибор учёта: не соответствует</div>
					<div class="mb-3 space-y-1 rounded-md bg-muted/60 px-3 py-2 text-sm">
						<div>Тип ПУ: <b>{task.task_source === 'own' ? task.meter_model || '—' : '—'}</b></div>
						<div>Номер ПУ: <b>{task.meter_serial || '—'}</b></div>
						<div>№ Пломбы: <b>{task.seal_number || '—'}</b></div>
					</div>
					<div class="space-y-2">
						<Button variant="outline" class="w-full justify-start py-3 text-base" onclick={chooseAbsent}>
							ПУ отсутствует
						</Button>
						<Button variant="outline" class="w-full justify-start py-3 text-base" onclick={chooseMissingSeal}>
							Отсутствует пломба ЭСО
						</Button>
						<Button variant="outline" class="w-full justify-start py-3 text-base" onclick={chooseReplacement}>
							Самовольная замена ПУ
						</Button>
						<Button variant="outline" class="w-full justify-start py-3 text-base" onclick={chooseNewVpu}>
							Установлен новый ВПУ
						</Button>
					</div>
				</div>
			{:else if pstage === 'admission_model'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-1 text-base font-semibold">Модель нового ПУ</div>
					<input
						bind:value={meterSearch}
						lang="ru"
						inputmode="text"
						autocomplete="off"
						autocapitalize="off"
						spellcheck="false"
						class="mt-2 h-11 w-full rounded-md border px-3 text-base"
						placeholder="Введите 2+ символа, подсказки уточняются"
					/>
					{#if meterSuggestions.length}
						<div class="mt-2 overflow-hidden rounded-md border">
							{#each meterSuggestions as m (m.model)}
								<button
									class="block w-full px-3 py-2 text-left text-sm {report.meter_model === m.model ? 'bg-accent' : ''}"
									onclick={() => pickAdmissionModel(m)}
								>
									{m.model} <span class="text-xs text-muted-foreground">{m.phase}</span>
								</button>
							{/each}
						</div>
					{/if}
					{#if report.meter_model}
						<p class="mt-2 text-xs">Выбрано: {report.meter_model}</p>
					{/if}
					<Button
						class="mt-3 w-full"
						disabled={!report.meter_model}
						onclick={() => (pstage = 'admission_serial')}
					>
						Далее
					</Button>
				</div>
			{:else if pstage === 'admission_serial'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Номер нового ПУ</div>
					<button
						type="button"
						class="flex h-11 w-full items-center rounded-md border px-3 text-left text-base {report.meter_serial_number ? '' : 'text-muted-foreground'}"
						onclick={() => openNumberDialog('admission', report.meter_serial_number)}
					>
						{report.meter_serial_number || 'Введите номер нового ПУ'}
					</button>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
					<Button class="mt-3 w-full" onclick={admissionSerialNext}>Далее</Button>
				</div>
			{:else if pstage === 'admission_photo'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-2 text-base font-semibold">Фото ПУ</div>
					<p class="text-sm text-muted-foreground">Снимок откроется по кнопке «Далее».</p>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
					<Button class="mt-3 w-full" onclick={admissionPhotoNext}>Далее</Button>
				</div>
			{:else if pstage === 'admission_result'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Результат ввода ПУ в эксплуатацию</div>
					<div class="grid grid-cols-2 gap-2">
						<Button class="py-4 text-base" onclick={() => chooseAdmission('допущен')}>ПУ допущен</Button>
						<Button variant="outline" class="py-4 text-base" onclick={() => chooseAdmission('не допущен')}>
							ПУ не допущен
						</Button>
					</div>
				</div>
			{:else if pstage === 'admission_reason'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Причина недопуска ПУ</div>
					<button
						class="w-full rounded-md border p-3 text-left text-base"
						onclick={() => (rejectionPicker = true)}
					>
						{report.meter_rejection_reason || 'Выбрать'}
					</button>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
					<Button class="mt-3 w-full" onclick={finishRejection}>Завершить</Button>
				</div>
			{:else if pstage === 'seals'}
				<div class="mt-2 rounded-xl border bg-card p-3">
					<div class="mb-2 text-base font-semibold">Пломбы</div>
					<div class="space-y-2">
						{#each sealRows as row, i}
							<div class="rounded-lg border p-2">
								<div class="flex items-center justify-between">
									<span class="text-xs text-muted-foreground">Пломба {i + 1}</span>
									<button class="px-2 text-lg text-destructive" onclick={() => removeSealRow(i)}>−</button>
								</div>
								<div class="mt-1 grid grid-cols-2 gap-1">
									<button
										class="rounded border px-2 py-2 text-left text-xs"
										onclick={() => openSealPicker(i, 'type')}
									>
										{row.type || 'Тип пломбы'}
									</button>
									<button
										class="rounded border px-2 py-2 text-left text-xs"
										onclick={() => openSealPicker(i, 'place')}
									>
										{row.place || 'Место пломбы'}
									</button>
									<button
										class="h-10 rounded border px-2 text-left text-sm {row.number ? '' : 'text-muted-foreground'}"
										onclick={() => openNumberDialog('seal', row.number, i)}
									>
										{row.number || 'Номер'}
									</button>
									<button class="h-10 rounded border text-xs" onclick={() => sealPhoto(i)}>
										{row.photo ? 'Фото ✓' : '📷 Фото'}
									</button>
								</div>
							</div>
						{/each}
					</div>
					<div class="mt-2 flex gap-2">
						<Button variant="outline" class="flex-1" onclick={addSealRow}>+ Добавить пломбу</Button>
						<Button class="flex-1" disabled={!sealsComplete()} onclick={finishSeals}>Завершить</Button>
					</div>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
				</div>
			{:else if pstage === 'new_vpu_serial'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="mb-3 text-base font-semibold">Номер нового ПУ</div>
					<button
						type="button"
						class="flex h-11 w-full items-center rounded-md border px-3 text-left text-base {report.meter_serial_number ? '' : 'text-muted-foreground'}"
						onclick={() => openNumberDialog('new_vpu', report.meter_serial_number)}
					>
						{report.meter_serial_number || 'Введите номер нового ПУ'}
					</button>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
					<Button class="mt-3 w-full" onclick={newVpuSerialNext}>Далее</Button>
				</div>
			{:else if meterDone}
				<button
					class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone(
						report.meter_branch === 'absent' ||
							(report.meter_branch === 'replacement' && report.meter_admission_result === 'не допущен')
							? 'failure'
							: 'success'
					)}"
					onclick={() => editStage('meter')}
				>
					<span class="truncate text-sm font-semibold">Прибор учёта</span>
					<span class="line-clamp-2 text-right text-xs text-muted-foreground">
						{report.meter_branch === 'absent'
							? 'ПУ отсутствует'
							: report.meter_branch === 'replacement'
								? `Самовольная замена · ${report.meter_admission_result || '—'}`
								: report.meter_branch === 'new_vpu'
									? 'Установлен новый ВПУ'
									: 'Соответствует записи в БД'}
					</span>
				</button>
			{/if}

			{#if report.meter_branch === 'new_vpu' && (pstage === 'act' || reportReady)}
				<div class="mt-1 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
					<span class="shrink-0 text-sm font-semibold">Показания</span>
					<span class="text-right text-xs text-muted-foreground">Невозможно снять показания</span>
				</div>
			{/if}

			{#if pstage === 'tariffs'}
				<div class="mt-2 rounded-xl border bg-card p-4">
					<div class="text-base font-semibold">Показания</div>
					<div class="mt-1 text-xs text-muted-foreground">Число тарифов ПУ: {knownTariffs || '—'}</div>

					<div class="mt-3 space-y-2">
						<button
							class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {report.readings_impossible === 'да' ? 'border-amber-300 bg-amber-50' : ''}"
							onclick={toggleReadingsImpossible}
							aria-pressed={report.readings_impossible === 'да'}
						>
							<span>Невозможно снять показания</span>
							<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {report.readings_impossible === 'да' ? 'bg-[#85956e]' : 'bg-slate-300'}">
								<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {report.readings_impossible === 'да' ? 'translate-x-5' : 'translate-x-0.5'}"></span>
							</span>
						</button>
						<button
							class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {report.meter_high === 'да' ? 'border-[#85956e]/40 bg-[#85956e]/10' : ''}"
							onclick={toggleMeterHigh}
							aria-pressed={report.meter_high === 'да'}
						>
							<span>ПУ установлен на высоте (нужно фото)</span>
							<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {report.meter_high === 'да' ? 'bg-[#85956e]' : 'bg-slate-300'}">
								<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {report.meter_high === 'да' ? 'translate-x-5' : 'translate-x-0.5'}"></span>
							</span>
						</button>
					</div>
					{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}

					{#if report.readings_impossible === 'да'}
						<div class="mt-3 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
							<span class="shrink-0 text-sm font-semibold">Показания</span>
							<span class="text-right text-xs text-muted-foreground">Невозможно снять показания</span>
						</div>
						<Button class="mt-2 w-full" onclick={goAct}>Продолжить</Button>
					{:else if knownTariffs > 0}
						<Button class="mt-3 w-full" onclick={() => chooseTariffs(knownTariffs)}>Продолжить</Button>
					{:else}
						<div class="mt-3 text-xs text-muted-foreground">Выберите число тарифов ПУ:</div>
						<div class="mt-1 grid grid-cols-2 gap-2">
							{#each [1, 2] as n}
								<Button variant="outline" class="py-4 text-lg" onclick={() => chooseTariffs(n)}>
									{n}
								</Button>
							{/each}
						</div>
					{/if}
				</div>
			{/if}

			{#if pstage === 'reading'}
				{#each Array(readingIdx - 1) as _, idx}
					<button
						class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('success')}"
						onclick={() => editReading(idx + 1)}
					>
						<span class="truncate text-sm font-semibold">Показания - тариф {idx + 1}</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{report[`t${idx + 1}`] || '—'}</span>
					</button>
				{/each}
				{#if !readingDialogOpen && !readingsOptionsHidden}
					<div class="mt-2 rounded-xl border bg-card p-4">
						<div class="text-base font-semibold">Показания</div>
						<div class="mt-1 text-xs text-muted-foreground">
							Тариф {readingIdx} из {report.tariff_count || knownTariffs || '—'}
						</div>

					<div class="mt-3 space-y-2">
						<button
							class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {report.readings_impossible === 'да' ? 'border-amber-300 bg-amber-50' : ''}"
							onclick={toggleReadingsImpossible}
							aria-pressed={report.readings_impossible === 'да'}
						>
							<span>Невозможно снять показания</span>
							<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {report.readings_impossible === 'да' ? 'bg-[#85956e]' : 'bg-slate-300'}">
								<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {report.readings_impossible === 'да' ? 'translate-x-5' : 'translate-x-0.5'}"></span>
							</span>
						</button>
						<button
							class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {report.meter_high === 'да' ? 'border-[#85956e]/40 bg-[#85956e]/10' : ''}"
							onclick={toggleMeterHigh}
							aria-pressed={report.meter_high === 'да'}
						>
							<span>ПУ установлен на высоте (нужно фото)</span>
							<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {report.meter_high === 'да' ? 'bg-[#85956e]' : 'bg-slate-300'}">
								<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {report.meter_high === 'да' ? 'translate-x-5' : 'translate-x-0.5'}"></span>
							</span>
						</button>
					</div>

					{#if report.readings_impossible === 'да'}
						<div class="mt-3 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
							<span class="shrink-0 text-sm font-semibold">Показания</span>
							<span class="text-right text-xs text-muted-foreground">Невозможно снять показания</span>
						</div>
						<Button class="mt-2 w-full" onclick={goAct}>Продолжить</Button>
					{:else if report.is_connected === 'нет'}
						<div class="mt-3 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
							<span class="shrink-0 text-sm font-semibold">Показания</span>
							<span class="text-right text-xs text-muted-foreground">Невозможно снять показания, объект отключен</span>
						</div>
						<Button class="mt-2 w-full" onclick={goAct}>Продолжить</Button>
					{:else}
						<Button class="mt-3 w-full" onclick={() => { stageError = ''; readingsOptionsHidden = true; readingDialogOpen = true; }}>Ввести показания</Button>
						{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
					{/if}
				</div>
				{/if}
			{:else if pstage === 'done'}
				{#each Array(report.tariff_count || 0) as _, idx}
					<button
						class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('success')}"
						onclick={() => editReading(idx + 1)}
					>
						<span class="truncate text-sm font-semibold">Показания - тариф {idx + 1}</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{report[`t${idx + 1}`] || '—'}</span>
					</button>
				{/each}
			{/if}

			{#if pstage === 'act' || reportReady}
				{#if report.readings_impossible === 'да'}
					<div class="mt-1 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
						<span class="shrink-0 text-sm font-semibold">Показания</span>
						<span class="text-right text-xs text-muted-foreground">Невозможно снять показания</span>
					</div>
				{:else}
					{#each Array(report.tariff_count || 0) as _, idx}
						<button
							class="mt-1 flex h-14 w-full items-center justify-between gap-3 overflow-hidden rounded-lg border px-3 py-2 text-left {barTone('success')}"
							onclick={() => editReading(idx + 1)}
						>
							<span class="truncate text-sm font-semibold">Показания - тариф {idx + 1}</span>
							<span class="line-clamp-2 text-right text-xs text-muted-foreground">{report[`t${idx + 1}`] || '—'}</span>
						</button>
					{/each}
				{/if}
				{#if report.meter_high === 'да'}
					<div class="mt-1 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('neutral')}">
						<span class="shrink-0 text-sm font-semibold">ПУ установлен на высоте</span>
						<span class="text-right text-xs text-muted-foreground">фото подтверждено</span>
					</div>
				{/if}
			{/if}
			</div>

			{#if impossibleReason}
				<div class="mt-1 flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
					<span class="shrink-0 text-sm font-semibold">Невозможно провести проверку</span>
					<span class="text-right text-xs text-muted-foreground">{impossibleReason}</span>
				</div>
			{/if}

			{#if pstage === 'act' && !reportReady}
				{#if actNoticeAcknowledged}
					{#if isInstrumental}
						{#if !report.instrumental_conclusion}
							{@render instrumentalConclusion()}
						{:else}
							<div class="mt-2 flex h-14 w-full items-center justify-between gap-3 rounded-lg border px-3 {barTone('success')}">
								<span class="text-sm font-semibold">Результат ИП</span>
								<span class="text-right text-xs text-muted-foreground">{report.instrumental_conclusion}</span>
							</div>
							{#if !report.seals_json}
								{@render sealsEditor()}
							{:else}
								{@render sealsSummary()}
							{/if}
						{/if}
					{/if}
					{#if !isInstrumental || (report.instrumental_conclusion && report.seals_json)}
						<div class="mt-1 space-y-1">
							<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone(report.acts === 'недопуска' ? 'failure' : 'success')}">
								<span class="shrink-0 text-sm font-semibold">Составлен акт</span>
								<span class="line-clamp-2 text-right text-xs text-muted-foreground">{actLabel(report.acts)}</span>
							</div>
							<div class="flex gap-2">
								<Button variant="outline" class="flex-1" onclick={takeActPhoto}>
									{actPhotoTaken ? '✓ Фото акта' : 'Добавить фото акта'}
								</Button>
								{#if !actPhotoTaken}
									<Button variant="outline" class="flex-1 border-blue-300 bg-blue-50 text-blue-900" onclick={() => { actPhotoSkipped = true; showReport(); }}>Пропустить</Button>
								{/if}
							</div>
						</div>
					{/if}
				{/if}
			{/if}

			{#if conflictOpen}
				<div
					class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
					onclick={() => (conflictOpen = false)}
				>
					<div class="w-full max-w-md rounded-2xl bg-background p-4" onclick={(e) => e.stopPropagation()}>
						<h2 class="text-base font-semibold">Статус и прибор учёта расходятся</h2>
						<p class="mt-2 text-sm text-muted-foreground">{conflictText}</p>
						<div class="mt-3 flex gap-2">
							<Button variant="outline" class="flex-1" onclick={() => (conflictOpen = false)}>
								Оставить
							</Button>
							<Button class="flex-1" onclick={fixConflict}>Исправить статус</Button>
						</div>
					</div>
				</div>
			{/if}

			{#if sealPicker}
				<div class="fixed inset-0 z-50 flex items-end bg-black/40" onclick={() => (sealPicker = null)}>
					<div
						class="max-h-[70vh] w-full overflow-y-auto rounded-t-2xl bg-background p-4"
						onclick={(e) => e.stopPropagation()}
					>
						<div class="mb-2 text-base font-semibold">
							{sealPicker.field === 'type' ? 'Тип пломбы' : 'Место пломбы'}
						</div>
						<div class="space-y-1">
							{#each (sealPicker.field === 'type' ? dicts?.seal_type : dicts?.seal_place) ?? [] as o (o.code)}
								<button
									class="block w-full rounded-md border px-3 py-2 text-left text-sm"
									onclick={() => pickSealOption(o.title)}
								>
									{o.title}
								</button>
							{/each}
						</div>
					</div>
				</div>
			{/if}
			{#if rejectionPicker}
				<div class="fixed inset-0 z-50 flex items-end bg-black/40" onclick={() => (rejectionPicker = false)}>
					<div
						class="max-h-[70vh] w-full overflow-y-auto rounded-t-2xl bg-background p-4"
						onclick={(e) => e.stopPropagation()}
					>
						<div class="mb-2 text-base font-semibold">Причина недопуска ПУ</div>
						<div class="space-y-1">
							{#each dicts?.meter_rejection_reason ?? [] as r (r.code)}
								<button
									class="block w-full rounded-md border px-3 py-2 text-left text-sm"
									onclick={() => pickRejection(r.title)}
								>
									{r.title}
								</button>
							{/each}
						</div>
					</div>
				</div>
			{/if}
			{#if reportReady}
				{#if actNoticeAcknowledged}
				<div id="report-tail" class="mt-1 space-y-1">
					{#if impossibleReason}
						<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('failure')}">
							<span class="shrink-0 text-sm font-semibold">Невозможно провести проверку</span>
							<span class="text-right text-xs text-muted-foreground">{impossibleReason}</span>
						</div>
					{/if}
					{#if report.acts}
						<button
							class="flex h-14 w-full items-center justify-between gap-3 rounded-lg border px-3 text-left {barTone(report.acts === 'недопуска' ? 'failure' : 'success')}"
							onclick={editAct}
						>
							<span class="shrink-0 truncate text-sm font-semibold">Составлен акт</span>
							<span class="line-clamp-2 text-right text-xs text-muted-foreground">{actLabel(report.acts)}</span>
						</button>
					{/if}
					<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone(report.acts === 'недопуска' ? 'failure' : 'success')}">
						<span class="shrink-0 text-sm font-semibold">Выполнена работа</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{workDone}</span>
					</div>
					<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('neutral')}">
						<span class="shrink-0 text-sm font-semibold">Норматив</span>
						<span class="text-right text-xs text-muted-foreground">{normTotal} мин · база {baseNorm} + отчёт {alcor}</span>
					</div>

					<div class="relative z-0 rounded-lg border p-3">
						<div class="mb-1 flex items-center justify-between">
							<span class="text-sm font-semibold">Место ПУ</span>
							{#if puLat != null && puLng != null}
								<button class="text-sm text-primary" onclick={() => (pickerOpen = true)}>Уточнить</button>
							{/if}
						</div>
						{#if puLat != null && puLng != null}
							<PointMap lat={puLat} lng={puLng} color={puAdjusted ? '#FEA201' : '#22c55e'} />
						{:else}
							<div class="text-xs text-muted-foreground">У точки нет координат — уточните на карте</div>
						{/if}
					</div>

					<div class="flex w-full gap-2">
						<Button variant="outline" class="h-14 min-w-0 flex-1 whitespace-normal text-center text-sm leading-tight border-blue-300 bg-blue-50 text-blue-900" onclick={() => (commentOpen = true)}>
							Добавить комментарий
						</Button>
						<Button variant="outline" class="h-14 min-w-0 flex-1 whitespace-normal text-center text-sm leading-tight border-blue-300 bg-blue-50 text-blue-900" onclick={() => (additionalWorksOpen = !additionalWorksOpen)}>
							Дополнительные работы
						</Button>
					</div>
					{#if additionalWorksOpen}
						{#if !isInstrumental}
							<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm" onclick={toggleRestoration} aria-pressed={hasRestoration}>
								<span>Восстановление учёта</span>
								<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {hasRestoration ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {hasRestoration ? 'translate-x-5' : 'translate-x-0.5'}"></span>
								</span>
							</button>
						{/if}
						<button class="mt-2 flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm" onclick={() => toggleAdditionalWork('Восстановление опроса')} aria-pressed={hasSurveyRestoration}>
							<span>Восстановление опроса</span>
							<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {hasSurveyRestoration ? 'bg-[#85956e]' : 'bg-slate-300'}">
								<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {hasSurveyRestoration ? 'translate-x-5' : 'translate-x-0.5'}"></span>
							</span>
						</button>
					{/if}
					{#if hasRestoration}
						{#if !report.seals_json}
							{@render sealsEditor()}
						{:else}
							{@render sealsSummary()}
						{/if}
					{/if}
					<div class="mt-2 flex gap-2">
						<Button variant="outline" class="h-14 flex-1 whitespace-nowrap text-sm" onclick={confirmEdit} disabled={submitting}>
							Редактировать
						</Button>
						<Button class="h-14 flex-1 whitespace-nowrap text-sm" onclick={submit} disabled={submitting}>
							{submitting ? 'Отправка…' : 'Утвердить отчёт'}
						</Button>
					</div>
					{#if error}<p class="mt-2 text-sm text-destructive">{error}</p>{/if}
				</div>
				{/if}
			{/if}
		</div>
	{:else}
		<div class="p-4 pb-28">
			{#if actNoticeAcknowledged}
			<div class="mb-3 space-y-1">
				{#if report.acts}
					<button
						class="flex h-14 w-full items-center justify-between gap-3 rounded-lg border px-3 text-left {barTone(report.acts === 'недопуска' ? 'failure' : 'success')}"
						onclick={editAct}
					>
						<span class="shrink-0 truncate text-sm font-semibold">Составлен акт</span>
						<span class="line-clamp-2 text-right text-xs text-muted-foreground">{actLabel(report.acts)}</span>
					</button>
				{/if}
				<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone(report.acts === 'недопуска' ? 'failure' : 'success')}">
					<span class="shrink-0 text-sm font-semibold">Выполнена работа</span>
					<span class="line-clamp-2 text-right text-xs text-muted-foreground">{workDone}</span>
				</div>
				<div class="flex h-14 items-center justify-between gap-3 rounded-lg border px-3 {barTone('neutral')}">
					<span class="shrink-0 text-sm font-semibold">Норматив</span>
					<span class="text-right text-xs text-muted-foreground">{normTotal} мин · база {baseNorm} + отчёт {alcor}</span>
				</div>
			</div>

			<div class="relative z-0 mb-3 rounded-lg border p-3">
				<div class="mb-1 flex items-center justify-between">
					<span class="text-sm font-semibold">Место ПУ</span>
					{#if puLat != null && puLng != null}
						<button class="text-sm text-primary" onclick={() => (pickerOpen = true)}>Уточнить</button>
					{/if}
				</div>
				{#if puLat != null && puLng != null}
					<PointMap lat={puLat} lng={puLng} color={puAdjusted ? '#FEA201' : '#22c55e'} />
					{#if puAdjusted}
						<div class="mt-1 text-xs text-amber-700">Точка уточнена — на карте будет оранжевой</div>
					{:else}
						<div class="mt-1 text-xs text-muted-foreground">Проверьте, что маркер стоит на месте ПУ</div>
					{/if}
				{:else}
					<div class="text-xs text-muted-foreground">У точки нет координат — уточните на карте</div>
				{/if}
			</div>

			<div class="flex gap-2">
				<Button variant="outline" class="h-14 flex-1 whitespace-normal text-center text-sm leading-tight border-blue-300 bg-blue-50 text-blue-900" onclick={() => (commentOpen = true)}>
					Добавить комментарий
				</Button>
				<Button variant="outline" class="h-14 flex-1 whitespace-normal text-center text-sm leading-tight border-blue-300 bg-blue-50 text-blue-900" onclick={() => (additionalWorksOpen = !additionalWorksOpen)}>
					Дополнительные работы
				</Button>
			</div>
			{#if additionalWorksOpen}
				{#if !isInstrumental}
					<button class="mt-2 flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm" onclick={toggleRestoration} aria-pressed={hasRestoration}>
						<span>Восстановление учёта</span>
						<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {hasRestoration ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {hasRestoration ? 'translate-x-5' : 'translate-x-0.5'}"></span>
						</span>
					</button>
				{/if}
				<button class="mt-2 flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm" onclick={() => toggleAdditionalWork('Восстановление опроса')} aria-pressed={hasSurveyRestoration}>
					<span>Восстановление опроса</span>
					<span class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors {hasSurveyRestoration ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-6 rounded-full bg-white shadow transition-transform {hasSurveyRestoration ? 'translate-x-5' : 'translate-x-0.5'}"></span>
					</span>
				</button>
			{/if}
			{#if hasRestoration}
				{#if !report.seals_json}
					{@render sealsEditor()}
				{:else}
					{@render sealsSummary()}
				{/if}
			{/if}
			<div class="mt-2 flex gap-2">
				<Button variant="outline" class="h-14 flex-1 whitespace-nowrap text-sm" onclick={confirmEdit} disabled={submitting}>
					Редактировать
				</Button>
				<Button class="h-14 flex-1 whitespace-nowrap text-sm" onclick={submit} disabled={submitting}>
					{submitting ? 'Отправка…' : 'Утвердить отчёт'}
				</Button>
			</div>
			{#if error}<p class="mt-2 text-sm text-destructive">{error}</p>{/if}

			<button
				class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
				onclick={goBack}
			>
				<ChevronLeft class="size-4" /> Назад
			</button>
			{/if}
		</div>
	{/if}
{/if}

<Panels {panel} {report} {dicts} {models} {workType} onPhoto={(type) => addPhoto(type)} onClose={() => (panel = null)} />

{#if numberDialog}
	<NumberDialog
		title={numberDialog.kind === 'seal' ? 'Номер пломбы' : 'Номер нового ПУ'}
		value={numberDialogValue}
		placeholder="Введите номер"
		onSave={saveNumberDialog}
		onCancel={() => (numberDialog = null)}
	/>
{/if}

{#if readingDialogOpen}
	<div class="fixed inset-0 z-[80] flex items-end justify-center bg-black/40 p-3 pb-6">
		<div class="w-full max-w-md rounded-2xl border bg-background p-4 shadow-2xl">
			<div class="mb-2 text-base font-semibold">Показания · тариф {readingIdx}</div>
			<input
				bind:value={readingVal}
				type="tel"
				inputmode="numeric"
				pattern="[0-9]*"
				autofocus
				class="h-12 w-full rounded-md border px-3 text-lg"
				placeholder="Введите показание"
			/>
			{#if stageError}<p class="mt-2 text-xs text-destructive">{stageError}</p>{/if}
			<div class="mt-3 flex gap-2">
				<Button variant="outline" class="flex-1" onclick={() => (readingDialogOpen = false)}>Отмена</Button>
				<Button class="flex-1" onclick={submitReadingDialog}>Далее</Button>
			</div>
		</div>
	</div>
{/if}

{#if absenceDialog}
	<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onclick={() => confirmAbsence(false)}>
		<div class="flex w-full max-w-[420px] items-center gap-3 rounded-2xl border bg-background px-4 py-3 shadow-2xl" onclick={(e) => e.stopPropagation()}>
			<p class="min-w-0 flex-1 text-base font-semibold">
				{absenceDialog === 'connected' ? 'Выявлено отключение объекта' : 'Выявлено отсутствие объекта'}
			</p>
			<Button class="shrink-0" onclick={() => confirmAbsence(true)}>Да</Button>
		</div>
	</div>
{/if}

{#if !actNoticeAcknowledged && report.acts && (pstage === 'act' || reportReady || screen === 'report')}
	<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-5 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between gap-3">
				<p class="text-lg font-semibold leading-tight">Используйте бланк {task?.customer || 'РЛЭ'}</p>
				<Button class="shrink-0" onclick={() => (actNoticeAcknowledged = true)}>ОК</Button>
			</div>
		</div>
	</div>
{/if}

{#if editConfirmOpen}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-5 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<div class="flex items-center justify-between gap-3">
				<p class="text-lg font-semibold leading-tight">Изменить данные?</p>
				<div class="flex shrink-0 items-center gap-2">
					<Button variant="outline" size="sm" onclick={() => (editConfirmOpen = false)}>Нет</Button>
					<Button size="sm" onclick={startEdit}>Да</Button>
				</div>
			</div>
		</div>
	</div>
{/if}

{#if commentOpen}
	<div class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onclick={() => (commentOpen = false)}>
		<div class="w-full max-w-md rounded-2xl bg-background p-4" onclick={(e) => e.stopPropagation()}>
			<h2 class="text-base font-semibold">Комментарий</h2>
			<textarea
				bind:value={report.comment}
				rows="4"
				class="mt-2 w-full rounded-md border p-2 text-sm"
				placeholder="Комментарий к отчёту"
			></textarea>
			<div class="mt-2 flex gap-2">
				<Button variant="outline" class="flex-1" onclick={() => addPhoto('act')}>📷 Фото</Button>
				<Button class="flex-1" onclick={() => (commentOpen = false)}>Готово</Button>
			</div>
		</div>
	</div>
{/if}

{#if pickerOpen && puLat != null && puLng != null}
	<PointPicker
		lat={puLat}
		lng={puLng}
		onSave={(a, b) => {
			puLat = a;
			puLng = b;
			puAdjusted = true;
			pickerOpen = false;
		}}
		onClose={() => (pickerOpen = false)}
	/>
{/if}


