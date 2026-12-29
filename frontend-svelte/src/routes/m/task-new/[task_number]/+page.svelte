<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import { slide } from 'svelte/transition';
	import { getToken, loadMobileAuth } from '$lib/mobile/auth.svelte';
	import { mobileApi, MobileApiError } from '$lib/mobile/client';
	import type { MobileTask, MobileWorker, SyncResponse } from '$lib/mobile/types';
	import PointMap from '$lib/components/mobile/point-map.svelte';
	import PointPicker from '$lib/components/mobile/point-picker.svelte';
	import { takePhoto, type TakenPhoto } from '$lib/mobile/photo';
	import { fetchPhotoBlobUrl } from '$lib/mobile/photo-upload';
	import { CameraStream } from '$lib/mobile/camera';
	import { getPosition, warmPosition } from '$lib/mobile/geo';
	import { addDoneTask, removeDoneTask } from '$lib/mobile/doneCache';
	import {
		cacheLocalPhoto,
		clearLocalPhotosForTask,
		deleteLocalPhoto,
		enqueueReport,
		localPhotosForTask,
		queuedPhotosForTask
	} from '$lib/mobile/queue';
	import { displayWorkType } from '$lib/mobile/worktype';
	import { workDateFromPhotos } from '$lib/mobile/workdate';
	import { resolveShort } from '$lib/mobile/norm';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import BookImage from '@lucide/svelte/icons/book-image';
	import NotebookPen from '@lucide/svelte/icons/notebook-pen';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import Camera from '@lucide/svelte/icons/camera';
	import Clock from '@lucide/svelte/icons/clock';

	// Прототип новой карточки «Проверка»: этап «Состояние объекта».
	const taskNumber = $derived(page.params.task_number ?? '');

	let task = $state<MobileTask | null>(null);
	let error = $state('');
	let clientOpId = $state('');

	function taskPlannedAt(t: MobileTask | null): string | null {
		return t?.planned_at ?? null;
	}
	function shortPlannedDate(t: MobileTask | null): string {
		const planned = taskPlannedAt(t);
		if (!planned) return '';
		const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(planned);
		return m ? `${m[3]}.${m[2]}` : planned;
	}
	function plannedHour(t: MobileTask | null): string {
		const planned = taskPlannedAt(t);
		return planned ? `${planned.slice(11, 13)} часов` : '';
	}
	let puLat = $state<number | null>(null);
	let puLng = $state<number | null>(null);
	let puAdjusted = $state(false);
	let pickerOpen = $state(false);

	// Основные переключатели этапа (по умолчанию «он»).
	let addrFound = $state(true);
	let present = $state(true);
	let connected = $state(true);
	let inspection = $state(true);

	// Доп. опции (не влияют на ход проверки).
	let mkd = $state(false);
	let inOperation = $state(true);
	let domestic = $state(true);
	let inOperationTouched = $state(false);
	let domesticTouched = $state(false);
	let normOpen = $state(false);

	// Диалог для «Осмотр ПУ возможен» офф.
	let offDialog = $state(false);
	let noAccess = $state(false);
	let highPu = $state(false);
	let vpuNoRemote = $state(false);

	let outcome = $state<'none' | 'ready' | 'impossible' | 'seasonal'>('none');
	let seasonal = $state(false);
	let photoBusy = false;
	const photoQueue: { tag: string; resolve: () => void; force?: boolean }[] = [];
	let photosByTag = $state<Record<string, TakenPhoto>>({});
	let dicts = $state<SyncResponse['dicts'] | null>(null);
	let models = $state<{ model: string; phase: string }[]>([]);
	let alcor = $state(0);
	const DEFAULT_BAR_NORMS: Record<string, number> = {
		mkd: 1, in_operation: 1, domestic: 1, perimeter: 1, restore_account: 1, mpi_expired: 2, binding_incorrect: 15
	};
	let barNorms = $state<Record<string, number>>({ ...DEFAULT_BAR_NORMS });
	let seasonalNorm = $state(5);
	let seasonalNormPlanned = $state(5);
	let baseWorks = $state<{ short: string; norm: number }[]>([]);
	let galleryOpen = $state(false);
	let galleryTitle = $state('');
	let galleryIdx = $state<number | null>(null);
	let galleryTouchX = 0;
	let galleryZoom = $state(false);
	function openGallery(title: string) {
		galleryTitle = title;
		galleryOpen = true;
		galleryIdx = null;
		galleryZoom = false;
	}
	const galleryTags = $derived(Object.keys(photosByTag));
	function galleryStep(delta: number) {
		if (galleryIdx == null || galleryTags.length === 0) return;
		galleryIdx = (galleryIdx + delta + galleryTags.length) % galleryTags.length;
	}
	async function retakePhoto(tag: string) {
		const title = galleryTitle;
		// Камеру нельзя открывать под галереей: закрываем её, снимаем заново,
		// затем возвращаемся в галерею уже на обновлённый кадр.
		galleryOpen = false;
		galleryIdx = null;
		galleryZoom = false;
		await takeTagPhoto(tag, true);
		const idx = galleryTags.indexOf(tag);
		if (idx >= 0) {
			galleryTitle = title;
			galleryOpen = true;
			galleryIdx = idx;
		}
	}

	// Этап «Состояние учёта».
	let meterMatches = $state(true);
	let bypass = $state(false);
	let noDamage = $state(true);
	let sealsOk = $state(true);
	let freeAccess = $state(true);
	let meterOffDialog = $state(false);
	let meterOffReason = $state('');
	let damageDialog = $state(false);
	let damageReasons = $state<string[]>([]);
	let sealDialog = $state(false);
	let sealReason = $state('');
	let sealReasons = $state<string[]>([]);
	let accountOutcome = $state<'none' | 'confirmed' | 'violation'>('none');
	let bindingIncorrect = $state(false);
	let restoreAccount = $state(false);
	let mpiExpired = $state(false);
	let sealInstallDialog = $state(false);
	let sealRows = $state<{ place: string; type: string; number: string }[]>([{ place: '', type: '', number: '' }]);
	let sealPick = $state<{ row: number; field: 'place' | 'type' } | null>(null);
	let sealPhase = $state<{ short: string; row: number } | null>(null);
	let newVpuStep = $state<'ask' | 'deny' | 'admit' | null>(null);
	let dopuskAnswer = $state<'none' | 'yes' | 'no'>('none');
	let dopuskPendingStep = $state<'admit' | 'deny' | null>(null);
	let dopuskDenyBusy = $state(false);
	let dopuskSealsOpen = $state(false);
	let vpuType = $state('');
	let newVpuAdmitted = $state(false);
	let denyReasons = $state<string[]>([]);
	let vpuTypeChosen = $state(false);
	let newVpuSerial = $state('');

	// --- Этап «Инструментальная проверка» ---
	let instrViolation = $state(false);
	let instrType = $state('');
	let instrPhase = $state('');
	let instrCoeff = $state('');
	let instrDialog = $state(false);
	let instrPhaseDialog = $state(false);
	let instrCollapsed = $state(false);
	let instrSealDone = $state(false);
	let bankPromptReady = $state(false);
	let coExecutor = $state('');
	let coDialog = $state(false);
	let workers = $state<MobileWorker[]>([]);

	const progressKey = () => `mytra.progress.${taskNumber}`;
	function clearProgress(keepPhotos = false) {
		try {
			localStorage.removeItem(progressKey());
		} catch {
			/* ignore */
		}
		if (!keepPhotos) void clearLocalPhotosForTask(taskNumber).catch(() => {});
	}
	function persistedPhotos() {
		const out: Record<
			string,
			Pick<TakenPhoto, 'sha256' | 'type' | 'id' | 'serverUrl' | 'geo' | 'capturedAt'>
		> = {};
		for (const [tag, p] of Object.entries(photosByTag)) {
			out[tag] = {
				sha256: p.sha256, type: p.type, id: p.id, serverUrl: p.serverUrl,
				geo: p.geo ? { ...p.geo } : null,
				capturedAt: p.capturedAt
			};
		}
		return out;
	}
	function saveProgress() {
		try {
			localStorage.setItem(progressKey(), JSON.stringify({
				started: hasReportProgress,
				clientOpId,
				puLat, puLng, puAdjusted,
				addrFound, present, connected, inspection, mkd, inOperation, domestic, seasonal,
				inOperationTouched, domesticTouched,
				noAccess, highPu, outcome, meterMatches, bypass, noDamage, sealsOk, freeAccess,
				bindingIncorrect, restoreAccount, mpiExpired, sealReasons, denyReasons, newVpuAdmitted, dopuskAnswer,
				dopuskPendingStep, dopuskSealsOpen, vpuType, newVpuSerial, newVpuReading, sealRows,
				meterOffReason, damageReasons, sealReason, accountOutcome,
				instrViolation, instrType, instrPhase, instrCoeff, instrCollapsed, instrSealDone,
				coExecutor,
				bankAcknowledged, readingsCount, readingsValues, readingIdx, readingVal, readingOpen, readingsConfirmed,
				photosByTag: persistedPhotos()
			}));
		} catch {
			/* ignore */
		}
	}
	function restoreProgress() {
		const raw = localStorage.getItem(progressKey());
		if (!raw) return;
		try {
			const p = JSON.parse(raw);
			if (typeof p.clientOpId === 'string' && p.clientOpId) clientOpId = p.clientOpId;
			if (typeof p.puLat === 'number') puLat = p.puLat;
			if (typeof p.puLng === 'number') puLng = p.puLng;
			if (typeof p.puAdjusted === 'boolean') puAdjusted = p.puAdjusted;
			if (typeof p.addrFound === 'boolean') addrFound = p.addrFound;
			if (typeof p.present === 'boolean') present = p.present;
			if (typeof p.connected === 'boolean') connected = p.connected;
			if (typeof p.inspection === 'boolean') inspection = p.inspection;
			if (typeof p.mkd === 'boolean') mkd = p.mkd;
			if (typeof p.inOperation === 'boolean') inOperation = p.inOperation;
			if (typeof p.domestic === 'boolean') domestic = p.domestic;
			if (typeof p.seasonal === 'boolean') seasonal = p.seasonal;
			if (typeof p.inOperationTouched === 'boolean') inOperationTouched = p.inOperationTouched;
			if (typeof p.domesticTouched === 'boolean') domesticTouched = p.domesticTouched;
			if (typeof p.noAccess === 'boolean') noAccess = p.noAccess;
			if (typeof p.highPu === 'boolean') highPu = p.highPu;
			if (p.outcome === 'ready' || p.outcome === 'impossible' || p.outcome === 'seasonal') outcome = p.outcome;
			if (typeof p.meterMatches === 'boolean') meterMatches = p.meterMatches;
			if (typeof p.bypass === 'boolean') bypass = p.bypass;
			if (typeof p.noDamage === 'boolean') noDamage = p.noDamage;
			if (typeof p.sealsOk === 'boolean') sealsOk = p.sealsOk;
			if (typeof p.freeAccess === 'boolean') freeAccess = p.freeAccess;
			if (typeof p.meterOffReason === 'string') meterOffReason = p.meterOffReason;
			if (Array.isArray(p.damageReasons)) damageReasons = p.damageReasons;
			if (typeof p.bindingIncorrect === 'boolean') bindingIncorrect = p.bindingIncorrect;
			if (typeof p.restoreAccount === 'boolean') restoreAccount = p.restoreAccount;
			if (typeof p.mpiExpired === 'boolean') mpiExpired = p.mpiExpired;
			if (!meterMatches) restoreAccount = false;
			if (Array.isArray(p.sealReasons)) sealReasons = p.sealReasons;
			if (Array.isArray(p.denyReasons)) denyReasons = p.denyReasons;
			if (typeof p.newVpuAdmitted === 'boolean') newVpuAdmitted = p.newVpuAdmitted;
			if (p.dopuskAnswer === 'none' || p.dopuskAnswer === 'yes' || p.dopuskAnswer === 'no') dopuskAnswer = p.dopuskAnswer;
			if (p.dopuskPendingStep === 'admit' || p.dopuskPendingStep === 'deny') dopuskPendingStep = p.dopuskPendingStep;
			if (typeof p.dopuskSealsOpen === 'boolean') dopuskSealsOpen = p.dopuskSealsOpen;
			if (typeof p.vpuType === 'string') vpuType = p.vpuType;
			if (typeof p.newVpuSerial === 'string') newVpuSerial = p.newVpuSerial;
			if (typeof p.newVpuReading === 'string') newVpuReading = p.newVpuReading;
			if (Array.isArray(p.sealRows)) {
				sealRows = p.sealRows.map((r: any) => ({
					place: String(r?.place ?? ''),
					type: String(r?.type ?? ''),
					number: String(r?.number ?? '')
				}));
			}
			if (typeof p.sealReason === 'string') sealReason = p.sealReason;
			if (p.accountOutcome === 'confirmed' || p.accountOutcome === 'violation') accountOutcome = p.accountOutcome;
			if (typeof p.instrViolation === 'boolean') instrViolation = p.instrViolation;
			if (typeof p.instrType === 'string') instrType = p.instrType;
			if (typeof p.instrPhase === 'string') instrPhase = p.instrPhase;
			if (typeof p.instrCoeff === 'string') instrCoeff = p.instrCoeff;
			if (typeof p.instrCollapsed === 'boolean') instrCollapsed = p.instrCollapsed;
			if (typeof p.instrSealDone === 'boolean') instrSealDone = p.instrSealDone;
			if (typeof p.coExecutor === 'string') coExecutor = p.coExecutor;
			if (typeof p.bankAcknowledged === 'boolean') bankAcknowledged = p.bankAcknowledged;
			if (typeof p.readingsCount === 'number') readingsCount = p.readingsCount;
			if (Array.isArray(p.readingsValues)) readingsValues = p.readingsValues;
			if (typeof p.readingIdx === 'number') readingIdx = p.readingIdx;
			if (typeof p.readingVal === 'string') readingVal = p.readingVal;
			if (typeof p.readingOpen === 'boolean') readingOpen = p.readingOpen;
			if (typeof p.readingsConfirmed === 'boolean') readingsConfirmed = p.readingsConfirmed;
			if (p.photosByTag && typeof p.photosByTag === 'object') {
				const restored: Record<string, TakenPhoto> = {};
				for (const [tag, value] of Object.entries(p.photosByTag as Record<string, any>)) {
					if (!value || typeof value !== 'object') continue;
					if (tag === 'Наличие учёта подтверждено') continue;
					restored[tag] = {
						sha256: String(value.sha256 ?? ''),
						url: typeof value.url === 'string' ? value.url : '',
						id: typeof value.id === 'number' ? value.id : undefined,
						serverUrl: typeof value.serverUrl === 'string' ? value.serverUrl : undefined,
						type: typeof value.type === 'string' ? value.type : undefined,
						geo:
							value.geo && typeof value.geo.lat === 'number' && typeof value.geo.lng === 'number'
								? { lat: value.geo.lat, lng: value.geo.lng }
								: undefined,
						capturedAt: typeof value.capturedAt === 'number' ? value.capturedAt : undefined
					};
				}
				photosByTag = restored;
			}
			// Возврат свича в исходное «он» не должен оставлять плашку/норматив
			// от нажатия, которое отменили.
			if (inOperation) inOperationTouched = false;
			if (domestic) domesticTouched = false;
		} catch {
			localStorage.removeItem(progressKey());
		}
	}

	const isFl = $derived(!(task?.fl_yul ?? '').includes('ЮЛ'));
	const isInstrumental = $derived(/инструментальн/i.test(task?.work_type ?? ''));
	const isDopuskPu = $derived(/^Допуск ПУ/i.test(task?.work_type ?? ''));

	// Фазность ПУ: из задания, иначе из справочника моделей (meter_model_phase).
	function normalizePhase(value: string | null | undefined): '' | '1ф' | '3ф' {
		if (!value) return '';
		const s = String(value).toLowerCase().replace('ф', '').replace(',', '.').trim();
		const n = Number(s);
		if (n === 3) return '3ф';
		if (n === 1) return '1ф';
		return '';
	}
	const phaseDirect = $derived(normalizePhase(task?.phase));
	const phaseFromModel = $derived.by(() => {
		const model = (task?.meter_model ?? '').trim().toLowerCase();
		if (!model) return '';
		const found = models.find((m) => m.model.trim().toLowerCase() === model);
		return normalizePhase(found?.phase);
	});
	const phaseKnown = $derived(Boolean(phaseDirect || phaseFromModel));
	const resolvedPhase = $derived(phaseDirect || phaseFromModel || '1ф');
	const isRo = $derived(/проверк\s*ро/i.test(task?.work_type ?? ''));
	const newPuSelected = $derived(meterOffReason === 'Установлен новый ПУ');
	const phaseScenario = $derived(
		isInstrumental || /^Допуск ПУ/i.test(task?.work_type ?? '') || newPuSelected || newVpuAdmitted
	);
	const scenarioFailed = $derived(phaseScenario && !phaseKnown);
	const scenarioFailReason = $derived(scenarioFailed ? 'Не определена фаза ПУ' : '');
	const FAULT_DAMAGE = new Set([
		'Не работает табло', 'Не работает импульсный индикатор', 'Счётчик сгорел', 'Нет связи с ВПУ'
	]);
	// Эти неисправности не позволяют снять показания; форма показаний не рисуется.
	const NO_READINGS_DAMAGE = new Set(['Не работает табло', 'Счётчик сгорел', 'Нет связи с ВПУ']);
	const INTERVENTION_DAMAGE = new Set([
		'Нарушена целостность корпуса', 'Отсутствует клеммная крышка',
		'Нарушена пломба госповерки', 'Нарушена пломба ЭСО'
	]);
	const barNorm = (key: string) => barNorms[key] ?? DEFAULT_BAR_NORMS[key] ?? 0;
	// Конкретная работа и норматив — по work_catalog (base_works из /sync), а не по сырому поручению.
	const resolvedShort = $derived(task ? resolveShort(task.work_type, task.task_type, resolvedPhase) : '');
	const baseNorm = $derived(
		baseWorks.find((b) => b.short === resolvedShort)?.norm ?? task?.norm ?? 0
	);
	const needCoExecutor = $derived(
		resolvedPhase === '3ф' &&
			(isInstrumental || /^Допуск ПУ/i.test(task?.work_type ?? '') || newPuSelected || newVpuAdmitted)
	);
	const coExecutorReady = $derived(!needCoExecutor || !!coExecutor);

	// Причины (для БД — все; для резюме — первая).
	const reasons = $derived.by(() => {
		const r: string[] = [];
		if (!addrFound) r.push('Адрес не найден');
		if (!present) r.push('Объект отсутствует');
		if (!connected) r.push('Объект отключен');
		if (!inspection) {
			if (noAccess) r.push('Нет доступа');
			if (highPu) r.push('ПУ на высоте');
			if (vpuNoRemote) r.push('ВПУ без пульта');
			if (!noAccess && !highPu && !vpuNoRemote && !seasonal) r.push('Осмотр ПУ невозможен');
		}
		if (seasonal) r.push('Сезонное использование');
		return r;
	});
	const anyOff = $derived(reasons.length > 0);
	const primaryReason = $derived(reasons[0] ?? '');

	// Фото нужны: И2–И6, «Эксплуатируется»-офф, «Бытовое»-офф для ФЛ.
	const requiredTags = $derived.by(() => {
		const t: string[] = [];
		if (!addrFound) t.push('Адрес не найден');
		if (!present) t.push('Объект отсутствует');
		if (!connected) t.push('Объект отключен');
		if (seasonal) t.push('Сезонное использование');
		if (!inspection) {
			if (noAccess) t.push('Нет доступа');
			if (highPu) t.push('ПУ на высоте');
			if (vpuNoRemote) t.push('ВПУ без пульта');
			if (!noAccess && !highPu && !vpuNoRemote && !seasonal) t.push('Осмотр ПУ невозможен');
		}
		if (!inOperation) t.push('Не эксплуатируется');
		if (!domestic && isFl) t.push('Небытовое назначение');
		return t;
	});
	const missingTags = $derived(requiredTags.filter((t) => !photosByTag[t]));

	const METER_OFF_OPTIONS = ['ПУ отсутствует', 'Установлен новый ПУ'];
	// Справочник нарушений из main_afl (meter_malfunction + unauthorized_interference).
	const DAMAGE_OPTIONS = [
		'Нарушена целостность корпуса',
		'Отсутствует клеммная крышка',
		'Нарушена пломба госповерки',
		'Нарушена пломба ЭСО',
		'Не работает табло',
		'Не работает импульсный индикатор',
		'Счётчик сгорел',
		'Нет связи с ВПУ'
	];
	const SEAL_OPTIONS = ['Нарушена пломба госповерки', 'Нарушена пломба ЭСО'];
	const damageOptions = $derived(
		isDopuskPu ? DAMAGE_OPTIONS.filter((r) => r !== 'Нарушена пломба ЭСО') : DAMAGE_OPTIONS
	);
	const INSTR_OPTIONS = ['Неправильно установлен ТТ', 'Обратное чередование фаз'];

	const accountReasons = $derived.by(() => {
		const r: string[] = [];
		if (!meterMatches && meterOffReason) r.push(meterOffReason);
		if (bypass) r.push('Подключение в обход ПУ');
		if (bindingIncorrect) r.push('Некорректная привязка');
		if (!noDamage) r.push(...damageReasons);
		if (!sealsOk && sealReason) r.push(sealReason);
		return r;
	});
	let actTypeManual = $state('');
	let actTypeDialog = $state(false);
	const accountViolation = $derived(accountReasons.length > 0);
	const readingsImpossibleByDamage = $derived(damageReasons.some((r) => NO_READINGS_DAMAGE.has(r)));
	const dopuskSealNumbers = $derived(
		sealRows.map((r) => (r.number ?? '').trim()).filter(Boolean)
	);
	const dopuskSealSummary = $derived.by(() => {
		if (dopuskSealNumbers.length === 1) return `Наложена пломба ${dopuskSealNumbers[0]}`;
		if (dopuskSealNumbers.length > 1) return `Наложены пломбы ${dopuskSealNumbers[0]}, ...`;
		return 'Наложена пломба —';
	});
	const dopuskRejectReason = $derived(
		[...new Set([...denyReasons, ...damageReasons].filter(Boolean))].join(', ')
	);
	const dopuskRejectSummary = $derived(
		dopuskRejectReason ? `ПУ не допущен: ${dopuskRejectReason}` : 'ПУ не допущен'
	);
	const dopuskAdmitSummary = $derived(vpuType.trim() ? `Допущен ПУ ${vpuType.trim()}` : 'Допущен ПУ');
	const dopuskReady = $derived(
		dopuskAnswer === 'yes'
			? newVpuAdmitted && !newVpuStep && !sealInstallDialog && !dopuskSealsOpen
			: dopuskAnswer === 'no'
				? denyReasons.length > 0 && !newVpuStep && !damageDialog
				: false
	);
	const instrViolationLabel = $derived.by(() => {
		if (!instrViolation) return '';
		if (instrType === 'Неправильно установлен ТТ') {
			return instrPhase ? `Неправильно установлен ТТ, фаза ${instrPhase}` : 'Неправильно установлен ТТ';
		}
		return instrType;
	});
	const instrReady = $derived(
		!instrViolation ||
			(!!instrType && (instrType !== 'Неправильно установлен ТТ' || !!instrPhase))
	);
	const instrSummary = $derived.by(() => {
		const parts = [instrViolation ? instrViolationLabel || 'Нарушение не указано' : 'Нарушений не выявлено'];
		if (instrCoeff) parts.push(`Кт ${instrCoeff}`);
		return parts.join(' · ');
	});
	const actValue = $derived.by(() => {
		if (outcome === 'seasonal') return '';
		if (outcome === 'impossible') {
			if (!inspection) return 'недопуска';
			return isRo ? 'проверки РО' : 'проверки';
		}
		if (isInstrumental) {
			return instrViolation
				? 'инструментальной проверки + неучтённого потребления'
				: 'инструментальной проверки';
		}
		if (newPuSelected || newVpuAdmitted) return 'допуска ПУ';
		if (accountViolation) {
			const actReasons = accountReasons.filter((r) => r !== 'Некорректная привязка');
			if (actReasons.length === 0) return 'проверки';
			if (actReasons.some((r) => FAULT_DAMAGE.has(r) || /(табло|индикатор|сгорел|ВПУ)/i.test(r))) {
				return 'проверки';
			}
			return 'несанкционированного вмешательства/подключения';
		}
		return 'проверки';
	});
	const actShort = $derived(actValue === 'несанкционированного вмешательства/подключения' ? 'НП/НВ' : actValue);
	const workShort = $derived.by(() => {
		if (!inspection) return 'Недопуск без уведомления';
		if (meterOffReason === 'ПУ отсутствует') return 'Штучное КСП';
		if (newVpuAdmitted) return resolvedPhase === '3ф' ? 'Допуск ПУ 3ф' : 'Допуск ПУ 1ф';
		return '';
	});
	const NORM_BY_ID: Record<number, number> = { 1: 20, 2: 30, 10: 40, 11: 110, 12: 25, 32: 60, 33: 120, 34: 40, 36: 15, 37: 20, 45: 5, 47: 20, 48: 5 };
	const isMkdObj = $derived(Boolean(mkd));
	const bezuchet = $derived(isMkdObj && isFl ? 34 : isFl ? 32 : 33);
	const normCalc = $derived.by(() => {
		if (outcome === 'seasonal') {
			const value = task?.task_type === 'Плановый' ? seasonalNormPlanned : seasonalNorm;
			return {
				total: value,
				parts: [{ label: 'Сезонное использование (замещающий тариф)', value }]
			};
		}
		const parts: { label: string; value: number }[] = [];
		const base = baseNorm;
		parts.push({ label: `База: ${resolvedShort || task?.work_type || '—'}`, value: base });
		let repl = 0;
		const addRepl = (label: string, value: number) => {
			if (value > 0) parts.push({ label: `Замена: ${label}`, value });
			repl = Math.max(repl, value);
		};
		if (!addrFound) addRepl('Адрес не найден', NORM_BY_ID[48]);
		if (!present) addRepl('Объект отсутствует', NORM_BY_ID[47]);
		if (!connected) addRepl(isRo ? 'Объект отключен (Проверка РО)' : 'Объект отключен', NORM_BY_ID[isRo ? 12 : 37]);
		if (!inspection) {
			const label = noAccess
				? 'Нет доступа'
				: highPu
					? 'ПУ на высоте'
					: vpuNoRemote
						? 'ВПУ без пульта'
						: 'Осмотр ПУ невозможен';
			addRepl(label, NORM_BY_ID[45]);
		}
		if (meterOffReason === 'ПУ отсутствует') addRepl('ПУ отсутствует', NORM_BY_ID[bezuchet]);
		if (newVpuAdmitted || newPuSelected) {
			addRepl('Установлен новый ПУ', resolvedPhase === '3ф' ? NORM_BY_ID[11] : NORM_BY_ID[10]);
		}
		if (bypass) addRepl('Подключение в обход ПУ', NORM_BY_ID[bezuchet]);
		if (!noDamage) {
			if (damageReasons.some((r) => INTERVENTION_DAMAGE.has(r))) {
				addRepl('Повреждение ПУ', NORM_BY_ID[bezuchet]);
			}
			if (damageReasons.some((r) => FAULT_DAMAGE.has(r))) {
				const faultShort = task?.task_type === 'Плановый' ? 'Массовое КСП' : 'Штучное КСП';
				addRepl(
					'Неисправность ПУ',
					baseWorks.find((b) => b.short === faultShort)?.norm ??
						NORM_BY_ID[faultShort === 'Массовое КСП' ? 1 : 2]
				);
			}
		}
		if (!sealsOk) addRepl('Повреждения пломб', NORM_BY_ID[bezuchet]);

		let extra = 0;
		if (alcor) {
			parts.push({ label: 'Алькор', value: alcor });
			extra += alcor;
		}
		if (mkd) {
			const v = barNorm('mkd');
			if (v) {
				parts.push({ label: 'Сети МКД', value: v });
				extra += v;
			}
		}
		// Дефолтные «он» сами по себе норматив не дают: считаем только ручное
		// переключение, которое не отменили обратно.
		if (inOperation && inOperationTouched) {
			const v = barNorm('in_operation');
			if (v) {
				parts.push({ label: 'Эксплуатируется', value: v });
				extra += v;
			}
		}
		if (isFl && domestic && domesticTouched) {
			const v = barNorm('domestic');
			if (v) {
				parts.push({ label: 'Бытовое назначение', value: v });
				extra += v;
			}
		}
		if (!freeAccess) {
			const v = barNorm('perimeter');
			if (v) {
				parts.push({ label: 'ПУ в периметре потребителя', value: v });
				extra += v;
			}
		}
		if (mpiExpired) {
			const v = barNorm('mpi_expired');
			if (v) {
				parts.push({ label: 'Вышел срок МПИ', value: v });
				extra += v;
			}
		}
		if (!isInstrumental && meterMatches && restoreAccount) {
			const v = barNorm('restore_account');
			if (v) {
				parts.push({ label: 'Восстановить учёт', value: v });
				extra += v;
			}
		}
		if (bindingIncorrect) {
			const v = barNorm('binding_incorrect');
			if (v) {
				parts.push({ label: 'Некорректная привязка', value: v });
				extra += v;
			}
		}
		return { total: Math.max(base, repl) + extra, parts };
	});
	const normTotal = $derived(normCalc.total);
	const normBreakdown = $derived(normCalc.parts);
	const actTitle = $derived.by(() => {
		if (outcome === 'seasonal') return '';
		if (actTypeManual) {
			if (isInstrumental && instrViolation && !/неучтённого потребления/i.test(actTypeManual)) {
				return `${actTypeManual} + неучтённого потребления`;
			}
			return actTypeManual;
		}
		if (actShort === 'НП/НВ') {
			if (!isFl) return 'проверки + безучётка';
			return 'НП/НВ';
		}
		return actShort;
	});
	onMount(async () => {
		if (!getToken()) {
			goto('/m/login');
			return;
		}
		loadMobileAuth();
		clientOpId = crypto.randomUUID();
		// Лайфхак из рабочей мобилки: греем гео и камеру заранее, иначе первый вызов камеры долгий.
		warmCamera();
		// Сначала — кэш (полная автономность), сеть — в фоне.
		const cached = localStorage.getItem('rks.cache.sync');
		if (cached) {
			try {
				const data = JSON.parse(cached) as SyncResponse;
				dicts = data.dicts ?? null;
				models = data.models ?? [];
				alcor = data.alcor ?? 0;
				barNorms = { ...DEFAULT_BAR_NORMS, ...(data.bar_norms ?? {}) };
				seasonalNorm = data.seasonal_norm ?? 5;
				seasonalNormPlanned = data.seasonal_norm_planned ?? seasonalNorm;
				baseWorks = data.base_works ?? [];
				workers = data.workers ?? [];
				task = data.tasks.find((t) => t.task_number === taskNumber) ?? null;
				puLat = task?.lat ?? null;
				puLng = task?.lng ?? null;
				domestic = !(task?.fl_yul ?? '').includes('ЮЛ');
			} catch {
				/* битый кэш */
			}
		}
		restoreProgress();
		seedSeasonalFromTask(task);
		void hydratePhotosFromCache().then(() => rehydratePhotos());
		if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
		try {
			const data = await mobileApi<SyncResponse>('/api/m/1/sync');
			localStorage.setItem('rks.cache.sync', JSON.stringify(data));
			dicts = data.dicts ?? null;
			models = data.models ?? [];
			alcor = data.alcor ?? 0;
			barNorms = { ...DEFAULT_BAR_NORMS, ...(data.bar_norms ?? {}) };
			seasonalNorm = data.seasonal_norm ?? 5;
			seasonalNormPlanned = data.seasonal_norm_planned ?? seasonalNorm;
			baseWorks = data.base_works ?? [];
			workers = data.workers ?? [];
			const t = data.tasks.find((x) => x.task_number === taskNumber) ?? null;
			if (t) {
				task = t;
				if (t.lat != null) puLat = t.lat;
				if (t.lng != null) puLng = t.lng;
			} else if (!task) {
				error = 'Задание не найдено';
			}
			seedSeasonalFromTask(task);
		} catch {
			if (!task) error = 'Ошибка загрузки задания';
		}
	});

	$effect(() => {
		const onVis = () => {
			if (document.visibilityState === 'hidden') saveProgress();
		};
		document.addEventListener('visibilitychange', onVis);
		return () => document.removeEventListener('visibilitychange', onVis);
	});

	function warmCamera() {
		warmPosition();
		void CameraStream.prewarm().catch(() => {});
	}

	function takeTagPhoto(tag: string, force = false): Promise<void> {
		if (!task) return Promise.resolve();
		return new Promise((resolve) => {
			photoQueue.push({ tag, resolve, force });
			void processPhotoQueue();
		});
	}

	function photoStillNeeded(tag: string): boolean {
		// Эти два тега есть и в повреждениях ПУ, и в «Пломбы повреждены» —
		// проверяем оба списка, иначе выбор опции пломбы молча пропускает камеру.
		if (SEAL_OPTIONS.includes(tag)) return sealReasons.includes(tag) || damageReasons.includes(tag);
		if (DAMAGE_OPTIONS.includes(tag)) return damageReasons.includes(tag);
		if (tag === 'Подключение в обход ПУ') return bypass;
		if (tag === 'Наличие учёта подтверждено') return false;
		return true;
	}

	async function processPhotoQueue() {
		if (photoBusy) return;
		photoBusy = true;
		try {
			while (photoQueue.length) {
				const job = photoQueue.shift()!;
				try {
					if (job.force || (photoStillNeeded(job.tag) && !photosByTag[job.tag])) {
						const geo = await Promise.race([
							getPosition(),
							new Promise<null>((r) => setTimeout(() => r(null), 1500))
						]);
						const p = await takePhoto(
							clientOpId,
							taskNumber,
							task!,
							geo,
							'object',
							job.tag,
							async (blob) => {
								await cacheLocalPhoto(taskNumber, job.tag, blob);
							}
						);
						if (p) {
							photosByTag = { ...photosByTag, [job.tag]: p };
							saveProgress();
						}
					}
				} catch {
					/* камера/сеть не сработали — не блокируем остальные кадры */
				} finally {
					job.resolve();
				}
			}
		} finally {
			photoBusy = false;
			warmCamera();
		}
	}

	async function hydratePhotosFromCache() {
		try {
			const local = await localPhotosForTask(taskNumber);
			const queued = await queuedPhotosForTask(taskNumber);
			const next = { ...photosByTag };
			let changed = false;
			// Сначала локальный кэш (он сохраняется и после успешной загрузки на сервер),
			// затем — фото, которые ещё лежат в очереди отправки.
			for (const item of [...local, ...queued]) {
				const tag = (item.caption ?? '').trim();
				if (!tag) continue;
				const existing = next[tag];
				if (existing?.url) continue;
				next[tag] = {
					...(existing ?? { sha256: 'pending', type: 'object' }),
					url: URL.createObjectURL(item.blob),
					capturedAt: existing?.capturedAt ?? item.capturedAt
				};
				changed = true;
			}
			if (changed) photosByTag = next;
		} catch {
			/* локальный кэш недоступен — работаем как раньше */
		}
	}

	async function rehydratePhotos() {
		const token = getToken();
		if (!token) return;
		const next = { ...photosByTag };
		let changed = false;
		for (const [tag, p] of Object.entries(next)) {
			if (!p.serverUrl) continue;
			if (p.url && !p.url.startsWith('blob:')) continue;
			// Если в этом запуске уже показываем локальное превью — не тратим сеть.
			if (p.url?.startsWith('blob:')) continue;
			try {
				next[tag] = { ...p, url: await fetchPhotoBlobUrl(p.serverUrl) };
				changed = true;
			} catch {
				/* фото недоступно — оставляем без превью */
			}
		}
		if (changed) photosByTag = next;
	}

	function clearPhoto(tag: string) {
		if (!photosByTag[tag]) return;
		const next = { ...photosByTag };
		delete next[tag];
		photosByTag = next;
		void deleteLocalPhoto(taskNumber, tag).catch(() => {});
	}
	// Срез нижестоящей ветки: показания и акт больше не относятся к текущему отчёту.
	function clearReadingAndActPhotos() {
		for (const tag of Object.keys(photosByTag)) {
			if (tag.startsWith('Показания тариф ') || tag === 'Акт' || tag === 'Акт неучтённого потребления') {
				clearPhoto(tag);
			}
		}
		readingsCount = 0;
		readingsValues = [];
		readingsConfirmed = false;
		readingsCollapsed = false;
		readingOpen = false;
		readingVal = '';
		readingIdx = 0;
		actSkipped = false;
		actCollapsed = false;
		actTypeManual = '';
		actTypeDialog = false;
	}
	function setAddr(v: boolean) {
		addrFound = v;
		if (!v) { if (!photosByTag['Адрес не найден']) void takeTagPhoto('Адрес не найден'); } else clearPhoto('Адрес не найден');
	}
	function setPresent(v: boolean) {
		present = v;
		if (!v) { if (!photosByTag['Объект отсутствует']) void takeTagPhoto('Объект отсутствует'); } else clearPhoto('Объект отсутствует');
	}
	function setConnected(v: boolean) {
		connected = v;
		if (!v) { if (!photosByTag['Объект отключен']) void takeTagPhoto('Объект отключен'); } else clearPhoto('Объект отключен');
	}
	function setInspection(v: boolean) {
		inspection = v;
		if (!v) {
			offDialog = true;
		} else {
			clearPhoto('Нет доступа');
			clearPhoto('ПУ на высоте');
			clearPhoto('ВПУ без пульта');
			clearPhoto('Сезонное использование');
			noAccess = false;
			highPu = false;
			vpuNoRemote = false;
			seasonal = false;
		}
	}
	// Сезонник — разновидность недопуска. Если он уже отмечен, клик по выключенному
	// «Осмотр ПУ возможен» открывает диалог с включённой сезонной пимпочкой.
	function toggleInspection() {
		if (!inspection && seasonal) {
			offDialog = true;
			return;
		}
		setInspection(!inspection);
	}
	let seasonalSeedChecked = false;
	function seedSeasonalFromTask(t: MobileTask | null) {
		if (seasonalSeedChecked || !t) return;
		if (localStorage.getItem(progressKey())) {
			seasonalSeedChecked = true;
			return;
		}
		if (t.last_result === 'сезонное использование') {
			seasonalSeedChecked = true;
			seasonal = true;
			inspection = false;
		}
	}
	function setInOperation(v: boolean) {
		inOperation = v;
		inOperationTouched = !v;
		if (!v) { if (!photosByTag['Не эксплуатируется']) void takeTagPhoto('Не эксплуатируется'); } else clearPhoto('Не эксплуатируется');
	}
	function setDomestic(v: boolean) {
		domestic = v;
		domesticTouched = !v;
		if (!v) {
			if (isFl && !photosByTag['Коммерческое назначение']) void takeTagPhoto('Коммерческое назначение');
		} else {
			clearPhoto('Коммерческое назначение');
		}
	}
	function chooseOffReason(kind: 'noAccess' | 'highPu' | 'vpu') {
		noAccess = kind === 'noAccess';
		highPu = kind === 'highPu';
		vpuNoRemote = kind === 'vpu';
		seasonal = false;
		clearPhoto('Сезонное использование');
		offDialog = false;
		const all = { noAccess: 'Нет доступа', highPu: 'ПУ на высоте', vpu: 'ВПУ без пульта' } as const;
		const tag = all[kind];
		(Object.entries(all) as [keyof typeof all, string][]).forEach(([k, t]) => { if (k !== kind) clearPhoto(t); });
		if (!photosByTag[tag]) void takeTagPhoto(tag);
	}

	async function saveSealReasons() {
		sealDialog = false;
		sealReason = sealReasons[0] ?? '';
		sealsOk = sealReasons.length === 0;
	}

	function closeDialog() {
		offDialog = false;
		inspection = true;
		noAccess = false;
		highPu = false;
		vpuNoRemote = false;
		seasonal = false;
		clearPhoto('Нет доступа');
		clearPhoto('ПУ на высоте');
		clearPhoto('ВПУ без пульта');
		clearPhoto('Сезонное использование');
		saveProgress();
	}

	async function setSeasonal(v: boolean) {
		if (!v) {
			seasonal = false;
			clearPhoto('Сезонное использование');
			saveProgress();
			return;
		}
		// Сезон — такой же недопуск: он взаимоисключается с остальными причинами.
		inspection = false;
		noAccess = false;
		highPu = false;
		vpuNoRemote = false;
		clearPhoto('Нет доступа');
		clearPhoto('ПУ на высоте');
		clearPhoto('ВПУ без пульта');
		seasonal = true;
		if (!photosByTag['Сезонное использование']) {
			await takeTagPhoto('Сезонное использование');
		}
		if (!photosByTag['Сезонное использование']) seasonal = false;
		// Как и остальные причины диалога, сезон закрывает его после выбора.
		if (seasonal) offDialog = false;
		saveProgress();
	}

	async function startCheck() {
		if (seasonal) {
			resetAccountBranch();
			if (!photosByTag['Сезонное использование']) {
				await takeTagPhoto('Сезонное использование');
				if (!photosByTag['Сезонное использование']) return;
			}
			outcome = 'seasonal';
			return;
		}
		if (anyOff) {
			resetAccountBranch();
		}
		outcome = anyOff ? 'impossible' : 'ready';
	}
	function makeImpossible() {
		outcome = 'impossible';
	}

	// --- Этап «Состояние учёта» ---
	function clearAccountFailurePhotos() {
		for (const r of [...METER_OFF_OPTIONS, ...DENY_REASONS]) clearPhoto(r);
		clearPhoto('Допущен новый ПУ');
	}
	function setMeterMatches(v: boolean) {
		meterMatches = v;
		if (!v) {
			restoreAccount = false;
			clearPhoto('Наличие учёта подтверждено');
			meterOffDialog = true;
		} else {
			clearAccountFailurePhotos();
			for (const r of DENY_REASONS) clearPhoto(r);
			for (const r of METER_OFF_OPTIONS) clearPhoto(r);
			clearPhoto('Допущен новый ПУ');
			clearPhoto('Новый ПУ');
			if (meterOffReason) clearPhoto(meterOffReason);
			meterOffReason = '';
			newVpuAdmitted = false;
			newVpuStep = null;
			newVpuSerial = '';
			newVpuReading = '';
			vpuType = '';
			denyReasons = [];
			dopuskAnswer = 'none';
			dopuskSealsOpen = false;
			// При возврате в «ПУ соответствует» ветка нового ПУ/пломб должна полностью исчезнуть.
			for (const tag of Object.keys(photosByTag)) {
				if (tag === 'Пломба' || tag.startsWith('Пломба ') || SEAL_OPTIONS.includes(tag)) clearPhoto(tag);
			}
			sealRows = [{ place: '', type: '', number: '' }];
			sealReasons = [];
			sealReason = '';
			sealsOk = true;
			sealDialog = false;
			sealInstallDialog = false;
			clearAccountFailurePhotos();
		}
	}
	function setBypass(v: boolean) {
		bypass = v;
		if (v) {
			if (!photosByTag['Подключение в обход ПУ']) void takeTagPhoto('Подключение в обход ПУ');
		} else {
			clearPhoto('Подключение в обход ПУ');
		}
	}
	function setMpiExpired(v: boolean) {
		mpiExpired = v;
		if (v) {
			if (!photosByTag['Вышел срок МПИ']) void takeTagPhoto('Вышел срок МПИ');
		} else {
			clearPhoto('Вышел срок МПИ');
		}
	}
	function setNoDamage(v: boolean) {
		noDamage = v;
		if (!v) damageDialog = true;
		else { damageReasons.forEach((r) => clearPhoto(r)); damageReasons = []; }
	}
	function setSealsOk(v: boolean) {
		sealsOk = v;
		if (!v) sealDialog = true;
		else {
			for (const r of sealReasons) clearPhoto(r);
			if (sealReason) clearPhoto(sealReason);
			sealReasons = [];
			sealReason = '';
		}
	}
	function chooseMeterReason(r: string) {
		// Смена ветки статуса учёта рубит нижестоящие показания/акт.
		clearReadingAndActPhotos();
		bankAcknowledged = false;
		accountOutcome = 'none';
		meterOffReason = r;
		meterOffDialog = false;
		if (r !== 'Установлен новый ПУ') denyReasons = [];
		clearPhoto('Наличие учёта подтверждено');
		for (const o of METER_OFF_OPTIONS) { if (o !== r) clearPhoto(o); }
		clearAccountFailurePhotos();
		if (r === 'Установлен новый ПУ') {
			newVpuStep = 'ask';
			return;
		}
		if (!photosByTag[r]) void takeTagPhoto(r);
	}
	function toggleDamageReason(r: string) {
		const selecting = !damageReasons.includes(r);
		damageReasons = selecting
			? [...damageReasons, r]
			: damageReasons.filter((x) => x !== r);
		if (selecting) {
			void takeTagPhoto(r);
		} else {
			clearPhoto(r);
		}
	}
	function chooseSealReason(r: string) {
		sealReason = r;
		sealDialog = false;
		if (!photosByTag[r]) void takeTagPhoto(r);
	}
	function toggleSealReason(r: string) {
		const selecting = !sealReasons.includes(r);
		sealReasons = selecting ? [...sealReasons, r] : sealReasons.filter((x) => x !== r);
		if (selecting) void takeTagPhoto(r);
		else clearPhoto(r);
	}
	async function accountContinue() {
		if (isDopuskPu && !dopuskReady) return;
		if (accountViolation) {
			accountOutcome = 'violation';
			return;
		}
		accountOutcome = 'confirmed';
	}

	let bankAcknowledged = $state(false);
	let readingsCount = $state(0);
	let readingsValues = $state<string[]>([]);
	let readingOpen = $state(false);
	let readingIdx = $state(0);
	let readingVal = $state('');
	let readingsConfirmed = $state(false);
	let readingsCollapsed = $state(false);
	let actSkipped = $state(false);
	let actCollapsed = $state(false);
	let newVpuReading = $state('');
	const knownTariffs = $derived(Number(task?.tariff_count || 0));
	const readingsPhotosDone = $derived(
		readingsCount > 0 &&
			Array.from({ length: readingsCount }, (_, i) => !!photosByTag[`Показания тариф ${i + 1}`]).every(Boolean)
	);
	const readingsDone = $derived(
		readingsCount > 0 &&
			readingsValues.slice(0, readingsCount).every((v) => !!v) &&
			readingsPhotosDone
	);
	const readingsSummary = $derived(
		Array.from({ length: Math.max(readingsCount, 1) }, (_, i) => `Т${i + 1} · ${readingsValues[i] || '—'}`).join(', ')
	);
	// «Отчёт начат» — для маркера Р в списке. Просто открытая и закрытая карточка
	// не должна оставлять маркер; любое реальное действие (свич, фото, этап) — должна.
	const hasReportProgress = $derived.by(
		() =>
			outcome !== 'none' ||
			accountOutcome !== 'none' ||
			seasonal ||
			!addrFound ||
			!present ||
			!connected ||
			!inspection ||
			mkd ||
			!inOperation ||
			!domestic ||
			inOperationTouched ||
			domesticTouched ||
			noAccess ||
			highPu ||
			vpuNoRemote ||
			!meterMatches ||
			bypass ||
			!noDamage ||
			!sealsOk ||
			!freeAccess ||
			bindingIncorrect ||
			restoreAccount ||
			mpiExpired ||
			dopuskAnswer !== 'none' ||
			!!meterOffReason ||
			newVpuAdmitted ||
			newVpuStep !== null ||
			denyReasons.length > 0 ||
			damageReasons.length > 0 ||
			sealReasons.length > 0 ||
			sealRows.some((r) => r.place || r.type || r.number) ||
			instrViolation ||
			!!instrType ||
			!!instrPhase ||
			!!instrCoeff ||
			instrCollapsed ||
			instrSealDone ||
			!!coExecutor ||
			!!actTypeManual ||
			actSkipped ||
			actCollapsed ||
			!!newVpuSerial ||
			!!vpuType ||
			!!newVpuReading ||
			readingsCount > 0 ||
			readingsValues.some((v) => !!v) ||
			readingsConfirmed ||
			readingsCollapsed ||
			readingOpen ||
			Object.keys(photosByTag).length > 0 ||
			puAdjusted
	);

	// Сначала даём блоку «Статус учёта» свернуться (transition:slide), затем показываем напоминание про бланк.
	$effect(() => {
		const needed = accountOutcome !== 'none' || (isDopuskPu && dopuskAnswer !== 'none');
		if (!needed || bankAcknowledged) {
			bankPromptReady = false;
			return;
		}
		const timer = setTimeout(() => {
			bankPromptReady = true;
		}, 500);
		return () => clearTimeout(timer);
	});

	$effect(() => {
		if (isDopuskPu && bankAcknowledged && dopuskPendingStep) {
			newVpuStep = dopuskPendingStep;
			dopuskPendingStep = null;
		}
	});

	$effect(() => {
		if (!isDopuskPu || accountOutcome !== 'none') return;
		if (newVpuAdmitted && !dopuskSealsOpen) {
			accountOutcome = 'confirmed';
		} else if (
			dopuskAnswer === 'no' &&
			denyReasons.length > 0 &&
			!dopuskDenyBusy &&
			!newVpuStep &&
			!damageDialog
		) {
			accountOutcome = 'violation';
		}
	});

	function chooseReadings(n: number) {
		readingsCount = n;
		readingsValues = Array.from({ length: n }, (_, i) => readingsValues[i] ?? '');
	}
	function addSecondReading() {
		if (readingsCount < 2) chooseReadings(2);
	}
	$effect(() => {
		// Если число тарифов неизвестно, начинаем с одного окна; второе добавляется плюсом.
		if (accountOutcome !== 'none' && bankAcknowledged && readingsCount === 0) {
			chooseReadings(knownTariffs > 0 ? knownTariffs : 1);
		}
	});

	function setRestoreAccount(v: boolean) {
		restoreAccount = v;
		if (v) {
			sealInstallDialog = true;
			return;
		}
		// Отмена «Восстановить учёт» не должна оставлять пломбы/фото в отчёте.
		for (const row of sealRows) {
			const tag = `Пломба ${row.place || ''}`.trim();
			if (tag !== 'Пломба') clearPhoto(tag);
		}
		sealRows = [{ place: '', type: '', number: '' }];
		sealInstallDialog = false;
	}

	function setInstrViolation(v: boolean) {
		instrViolation = v;
		if (v) {
			instrDialog = true;
		} else {
			instrDialog = false;
			instrPhaseDialog = false;
			instrType = '';
			instrPhase = '';
		}
	}
	function chooseInstrType(type: string) {
		instrType = type;
		instrDialog = false;
		instrPhase = '';
		if (type === 'Неправильно установлен ТТ') instrPhaseDialog = true;
	}
	function chooseInstrPhase(phase: string) {
		instrPhase = phase;
		instrPhaseDialog = false;
	}
	function instrContinue() {
		if (!instrReady) return;
		(document.activeElement as HTMLElement | null)?.blur();
		instrCollapsed = true;
		instrSealDone = false;
		sealInstallDialog = true;
	}

	async function takeActPhoto() {
		await takeTagPhoto('Акт');
		if (photosByTag['Акт']) actCollapsed = true;
	}

	const DENY_REASONS = ['ПУ неисправен', 'Не соответствует ПП890', 'Истёк срок эксплуатации', 'Класс точности хуже 2.0', 'Не в реестре СИ'];

	// Срез ветки учёта и всего, что выросло ниже неё (показания, инструменталка, акт).
	function resetAccountBranch() {
		const accountTags = new Set<string>([
			...METER_OFF_OPTIONS, ...DENY_REASONS, ...DAMAGE_OPTIONS, ...SEAL_OPTIONS,
			'Подключение в обход ПУ', 'Новый ПУ', 'Допущен новый ПУ', 'Вышел срок МПИ'
		]);
		for (const tag of Object.keys(photosByTag)) {
			if (accountTags.has(tag) || tag.startsWith('Пломба')) clearPhoto(tag);
		}
		clearReadingAndActPhotos();

		accountOutcome = 'none';
		meterMatches = true;
		bypass = false;
		noDamage = true;
		sealsOk = true;
		freeAccess = true;
		meterOffDialog = false;
		meterOffReason = '';
		damageDialog = false;
		damageReasons = [];
		sealDialog = false;
		sealReason = '';
		sealReasons = [];
		bindingIncorrect = false;
		restoreAccount = false;
		mpiExpired = false;
		sealInstallDialog = false;
		sealRows = [{ place: '', type: '', number: '' }];
		sealPick = null;
		sealPhase = null;
		newVpuStep = null;
		vpuType = '';
		newVpuAdmitted = false;
		denyReasons = [];
		dopuskAnswer = 'none';
		dopuskSealsOpen = false;
		vpuTypeChosen = false;
		newVpuSerial = '';
		newVpuReading = '';
		instrViolation = false;
		instrType = '';
		instrPhase = '';
		instrCoeff = '';
		instrDialog = false;
		instrPhaseDialog = false;
		instrCollapsed = false;
		instrSealDone = false;
		bankAcknowledged = false;
		bankPromptReady = false;
		actTypeManual = '';
		actTypeDialog = false;
	}

	// Куст проверки: координату даёт активная ветка, а не последний кадр вообще.
	// Ручное «Уточнить» важнее; фото акта (часто уже из дома) координату не задаёт.
	type PhotoGeoPoint = { tag: string; lat: number; lng: number; capturedAt: number };
	const branchPhotoGeo = $derived.by(() => {
		const entries: PhotoGeoPoint[] = [];
		for (const [tag, p] of Object.entries(photosByTag)) {
			if (p.geo && Number.isFinite(p.geo.lat) && Number.isFinite(p.geo.lng)) {
				entries.push({
					tag,
					lat: p.geo.lat,
					lng: p.geo.lng,
					capturedAt: p.capturedAt ?? 0
				});
			}
		}
		const latest = (list: PhotoGeoPoint[]) =>
			list.reduce<PhotoGeoPoint | null>((best, item) => {
				if (!best) return item;
				return item.capturedAt >= best.capturedAt ? item : best;
			}, null);
		const isAct = (tag: string) => tag === 'Акт' || tag === 'Акт неучтённого потребления';
		const isBlocking = (tag: string) => {
			if (isAct(tag)) return false;
			return (
				requiredTags.includes(tag) ||
				DENY_REASONS.includes(tag) ||
				METER_OFF_OPTIONS.includes(tag) ||
				DAMAGE_OPTIONS.includes(tag) ||
				SEAL_OPTIONS.includes(tag) ||
				tag === 'Подключение в обход ПУ' ||
				tag === 'Новый ПУ' ||
				tag === 'Допущен новый ПУ' ||
				tag === 'Вышел срок МПИ' ||
				tag.startsWith('Пломба ')
			);
		};

		if (outcome === 'seasonal') {
			const seasonalPhoto = latest(entries.filter((e) => e.tag === 'Сезонное использование'));
			if (seasonalPhoto) return seasonalPhoto;
		}

		// Если показания активны — берём самое свежее фото показаний.
		const readingPhotos =
			outcome === 'ready' && readingsCount > 0
				? entries.filter((e) => {
						const match = /^Показания тариф (\d+)$/.exec(e.tag);
						return !!match && Number(match[1]) <= readingsCount;
					})
				: [];
		if (readingPhotos.length) return latest(readingPhotos);

		// Показаний нет — берём последнюю фотографию ветки, которая им мешает/их отменяет.
		const blockers = entries.filter((e) => {
			if (outcome === 'impossible') {
				return requiredTags.includes(e.tag) && !isAct(e.tag);
			}
			return isBlocking(e.tag);
		});
		if (blockers.length) return latest(blockers);

		// Последний резерв до предвычисленной точки задания, но без фото акта.
		return latest(entries.filter((e) => !isAct(e.tag)));
	});
	const mapPoint = $derived.by(() => {
		if (puAdjusted && puLat != null && puLng != null) {
			return { lat: puLat, lng: puLng, adjusted: true, photoTag: '' };
		}
		if (branchPhotoGeo) {
			return {
				lat: branchPhotoGeo.lat,
				lng: branchPhotoGeo.lng,
				adjusted: false,
				photoTag: branchPhotoGeo.tag
			};
		}
		if (puLat != null && puLng != null) {
			return { lat: puLat, lng: puLng, adjusted: false, photoTag: '' };
		}
		return null;
	});
	async function addSealRow() {
		const row = sealRows[sealRows.length - 1];
		if (row?.place) {
			const tag = `Пломба ${row.place}`.trim();
			if (!photosByTag[tag]) await takeTagPhoto(tag);
		}
		sealRows = [...sealRows, { place: '', type: '', number: '' }];
	}

	function chooseDopusk(v: 'yes' | 'no') {
		dopuskAnswer = v;
		meterMatches = false;
		meterOffReason = 'Установлен новый ПУ';
		clearReadingAndActPhotos();
		bankAcknowledged = false;
		accountOutcome = 'none';
		const branchTags = new Set<string>([
			...METER_OFF_OPTIONS,
			...DENY_REASONS,
			...DAMAGE_OPTIONS,
			...SEAL_OPTIONS,
			'Подключение в обход ПУ',
			'Новый ПУ',
			'Допущен новый ПУ',
			'Вышел срок МПИ'
		]);
		for (const tag of Object.keys(photosByTag)) {
			if (branchTags.has(tag) || tag.startsWith('Пломба')) clearPhoto(tag);
		}
		newVpuAdmitted = false;
		newVpuStep = null;
		dopuskPendingStep = v === 'yes' ? 'admit' : 'deny';
		bankPromptReady = false;
		dopuskSealsOpen = false;
		vpuType = '';
		vpuTypeChosen = false;
		newVpuSerial = '';
		newVpuReading = '';
		denyReasons = [];
		damageReasons = [];
		damageDialog = false;
		sealInstallDialog = false;
		sealRows = [{ place: '', type: '', number: '' }];
		sealPick = null;
		sealPhase = null;
		saveProgress();
	}

	function editDopuskAdmit() {
		newVpuAdmitted = false;
		dopuskSealsOpen = false;
		dopuskPendingStep = null;
		newVpuStep = 'admit';
		accountOutcome = 'none';
		sealRows = [{ place: '', type: '', number: '' }];
		saveProgress();
	}

	function editDopuskSeals() {
		accountOutcome = 'none';
		dopuskSealsOpen = true;
		saveProgress();
	}

	function editDopuskReject() {
		dopuskAnswer = 'none';
		dopuskPendingStep = null;
		newVpuStep = null;
		newVpuAdmitted = false;
		dopuskSealsOpen = false;
		denyReasons = [];
		damageReasons = [];
		damageDialog = false;
		accountOutcome = 'none';
		bankAcknowledged = false;
		bankPromptReady = false;
		saveProgress();
	}

	async function saveNewVpu() {
		await takeTagPhoto('Допущен новый ПУ');
		if (!photosByTag['Допущен новый ПУ']) return;
		newVpuAdmitted = true;
		newVpuStep = null;
		dopuskSealsOpen = isDopuskPu;
		sealInstallDialog = !isDopuskPu;
	}
	async function saveDeny() {
		const reasons = [...denyReasons];
		dopuskDenyBusy = true;
		newVpuStep = null;
		if (reasons.includes('ПУ неисправен')) damageDialog = true;
		try {
			for (const r of reasons) {
				if (r === 'ПУ неисправен') continue;
				if (!photosByTag[r]) await takeTagPhoto(r);
			}
		} finally {
			dopuskDenyBusy = false;
			if (isDopuskPu) saveProgress();
		}
	}
	function denyNewVpu(reason: string) {
		if (reason === 'ПУ неисправен') {
			newVpuStep = null;
			damageDialog = true;
			return;
		}
		void takeTagPhoto(reason);
		newVpuStep = null;
	}

	async function installSeal() {
		const rows = sealRows.filter((r) => r.place);
		for (const r of rows) {
			const tag = `Пломба ${r.place}`.trim();
			if (!photosByTag[tag]) await takeTagPhoto(tag);
		}
		sealInstallDialog = false;
		if (isDopuskPu) dopuskSealsOpen = false;
		if (isInstrumental && instrCollapsed) instrSealDone = true;
		if (!isInstrumental) restoreAccount = meterMatches && rows.length > 0;
	}

	async function saveReading() {
		const idx = readingIdx;
		const val = readingVal.trim();
		if (!val) return;
		const v = [...readingsValues];
		v[idx] = val;
		readingsValues = v;
		saveProgress();
		readingOpen = false;
		readingIdx = 0;
		readingVal = '';
	}
	function takeReadingPhoto(idx: number) {
		if (!readingsValues[idx]) return;
		void takeTagPhoto(`Показания тариф ${idx + 1}`);
	}
	function cancelReading() {
		readingOpen = false;
		readingVal = '';
		saveProgress();
	}
	// Редактирование показаний = сброс ветки показаний и всего, что выросло ниже (акт).
	function editReadings() {
		clearReadingAndActPhotos();
		// После редактирования снова начинаем с одного окна «Тариф 1».
		readingsCount = 1;
		readingsValues = [''];
		saveProgress();
	}

	async function submitReport() {
		if (!task) return;
		if (needCoExecutor && !coExecutor) {
			error = 'Укажите второго члена бригады';
			return;
		}
		const geo = await Promise.race([getPosition(), new Promise<null>((r) => setTimeout(() => r(null), 1500))]);
		const reasons = [
			...(addrFound ? [] : ['Адрес не найден']),
			...(present ? [] : ['Объект отсутствует']),
			...(connected ? [] : ['Объект отключен']),
			...(inspection ? [] : ['Осмотр ПУ невозможен']),
			...accountReasons
		];
		const isSeasonal = outcome === 'seasonal';
		const isImpossible = outcome === 'impossible';
		// «Объект не найден» и «ПУ на высоте» закрывают задание как выполненное,
		// несмотря на то, что осмотр невозможен. Остальные причины недопуска остаются в работе.
		const closesAsDone = outcome === 'ready' || (isImpossible && (!present || highPu));
		const accountDone = outcome === 'ready' && accountOutcome !== 'none';
		const reportReasons = reasons.filter((r) => r !== 'Сезонное использование');
		const payload = {
			task_number: taskNumber,
			client_op_id: clientOpId,
			status: closesAsDone ? 'выполнено' : 'в работе',
			result: isSeasonal ? 'сезонное использование' : isImpossible && !closesAsDone ? 'недопуск' : 'успешно',
			acts: isSeasonal ? '' : actTitle,
			done_day: workDateFromPhotos(
				Object.entries(photosByTag).map(([tag, photo]) => ({ tag, capturedAt: photo.capturedAt }))
			),
			task_report: task.work_type,
			object_detected: addrFound ? 'да' : 'нет',
			object_present: present ? 'да' : 'нет',
			object_in_operation: inOperation ? 'да' : 'нет',
			...(isFl ? { object_purpose: domestic ? 'Бытовое' : 'Небытовое' } : {}),
			is_connected: connected ? 'да' : 'нет',
			...(mkd ? { connected_to_mkd: 'да' } : {}),
			inspection_admitted: inspection ? 'да' : 'нет',
			...(noAccess ? { no_access: 'да' } : {}),
			...(highPu ? { high_pu: 'да' } : {}),
			...(vpuNoRemote ? { vpu_no_remote: 'да' } : {}),
			...(accountDone ? { meter_branch: meterMatches ? 'соответствует' : 'не соответствует' } : {}),
			...(accountDone && !freeAccess ? { meter_installation_zone: 'perimeter' } : {}),
			...(bypass ? { bypass: 'да' } : {}),
			...(!noDamage ? { no_damage: 'нет' } : {}),
			...(!sealsOk ? { seals_ok: 'нет' } : {}),
			...(damageReasons.length ? { damage_reasons: damageReasons.join('; ') } : {}),
			...(sealReasons.length ? { seal_reasons: sealReasons.join('; ') } : {}),
			...(!isInstrumental && meterMatches && restoreAccount ? { restore_account: 'да' } : {}),
			...(bindingIncorrect ? { binding_incorrect: 'да' } : {}),
			...(mpiExpired ? { mpi_expired: 'да' } : {}),
			...(meterOffReason === 'ПУ отсутствует' ? { meter_absent: 'да' } : {}),
			...(newPuSelected || newVpuAdmitted ? { new_vpu_installed: 'да' } : {}),
			...(newPuSelected
				? {
						meter_admission_result: newVpuAdmitted
							? 'допущен'
							: denyReasons.length
								? 'не допущен'
								: undefined
					}
				: {}),
			...(denyReasons.length ? { meter_rejection_reason: denyReasons.join('; ') } : {}),
			...(scenarioFailReason ? { scenario_fail_reason: scenarioFailReason } : {}),
			...(reportReasons.length ? { violations: reportReasons.join('; ') } : {}),
			...(outcome === 'ready' && readingsCount
				? {
						t1: readingsValues[0] ?? '',
						t2: readingsValues[1] ?? '',
						tariff_count: readingsCount
					}
				: {}),
			norm: normTotal,
			...(needCoExecutor && coExecutor ? { co_executor: coExecutor } : {}),
			final_photos: JSON.stringify(Object.keys(photosByTag)),
			...(isInstrumental && instrCollapsed
				? {
						instrumental_conclusion: instrViolation ? 'ПУ не соответствует' : 'ПУ соответствует',
						instrumental_violation: instrViolation ? 'да' : 'нет',
						instrumental_violation_type: instrViolation ? instrType || undefined : undefined,
						instrumental_phase:
							instrType === 'Неправильно установлен ТТ' ? instrPhase || undefined : undefined,
						instrumental_coefficient: instrCoeff || undefined
					}
				: {}),
			...(sealRows.some((r) => r.place || r.number || r.type)
				? { seals_json: JSON.stringify(sealRows.filter((r) => r.place || r.number || r.type)) }
				: {}),
			seal_place: sealRows[0]?.place || undefined,
			seal_type: sealRows[0]?.type || undefined,
			seal_number: sealRows[0]?.number || undefined,
			meter_serial_number: newVpuSerial || undefined,
			new_vpu_reading: newVpuReading || undefined,
			new_vpu_type: vpuType || undefined,
			...(geo ? { lat: geo.lat, lng: geo.lng, h3_res12: geo.h3_res12, satellites: geo.satellites, is_mock: geo.is_mock } : {}),
			...(!addrFound || !present || !connected ? { pu_lat: puLat, pu_lng: puLng, pu_source: 'report' } : {})
		};
		const actPhotoMissing = !isSeasonal && actSkipped && !photosByTag['Акт'];
		if (typeof navigator !== 'undefined' && navigator.onLine === false) {
			// Офлайн: отчёт в очередь; фото уже в своей очереди и уйдут раньше отчёта.
			await enqueueReport(payload);
			if (closesAsDone) addDoneTask(task, normTotal, actPhotoMissing, 'успешно', payload); else removeDoneTask(taskNumber);
			clearProgress(closesAsDone);
			await goto('/m/tasks');
			return;
		}
		try {
			await mobileApi('/api/m/1/reports', { method: 'POST', body: JSON.stringify(payload) });
			if (closesAsDone) addDoneTask(task, normTotal, actPhotoMissing, 'успешно', payload); else removeDoneTask(taskNumber);
			clearProgress(closesAsDone);
			await goto('/m/tasks');
		} catch (e) {
			if (e instanceof MobileApiError) {
				error = e.message;
				if (e.status === 400) clearProgress();
				if (e.closed) setTimeout(() => void goto('/m/tasks'), 1500);
			} else {
				// Сетевая ошибка — не теряем отчёт: кладём в офлайн-очередь.
				await enqueueReport(payload);
				if (outcome === 'ready') addDoneTask(task, normTotal, actPhotoMissing, 'успешно', payload); else removeDoneTask(taskNumber);
				clearProgress(outcome === 'ready');
				await goto('/m/tasks');
			}
		}
	}

	function back() {
		saveProgress();
		goto('/m/tasks');
	}
</script>

{#snippet coExecutorForm()}
	{#if needCoExecutor}
		<div class="mt-2 rounded-xl border bg-card p-3">
			<div class="text-sm font-semibold">Укажите второго члена бригады</div>
			<button
				type="button"
				class="mt-2 flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-3 text-left text-base"
				onclick={() => (coDialog = true)}
			>
				<span class={coExecutor ? '' : 'text-muted-foreground'}>{coExecutor || 'Выберите соисполнителя'}</span>
				<span class="text-muted-foreground">▾</span>
			</button>
			{#if workers.length === 0}
				<div class="mt-1 text-xs text-muted-foreground">Нет доступных линейных работников</div>
			{/if}
		</div>
	{/if}
{/snippet}

{#snippet normBar()}
	<button
		type="button"
		class="mt-2 flex h-12 w-full items-center justify-between rounded-lg border bg-muted px-3 text-sm"
		onclick={() => (normOpen = !normOpen)}
		aria-expanded={normOpen}
	>
		<span class="font-semibold">Норматив</span>
		<span class="text-muted-foreground">{normTotal}</span>
	</button>
	{#if normOpen}
		<div class="rounded-b-lg border border-t-0 bg-muted/50 px-3 py-2 text-xs" transition:slide={{ duration: 180 }}>
			<div class="space-y-1">
				{#each normBreakdown as part}
					<div class="flex items-center justify-between gap-3">
						<span>{part.label}</span>
						<span class="font-medium">{part.value}</span>
					</div>
				{/each}
			</div>
		</div>
	{/if}
{/snippet}

{#snippet actForm()}
	{#if actValue}
		{#if actCollapsed}
			<div class="mt-2 flex h-[52px] items-center gap-2 rounded-lg border border-green-300 bg-green-50 text-slate-900 px-3">
				<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => { actCollapsed = false; actSkipped = false; actTypeDialog = true; }}><NotebookPen class="size-5" /></button>
				<span class="flex-1 whitespace-nowrap text-[16px] font-semibold">Акт: {actTitle || '—'}</span>
			</div>
		{:else}
			<section class="mt-2 rounded-xl border bg-card" transition:slide={{ duration: 180 }}>
				<div class="border-b px-4 py-3 text-center text-base font-semibold">Акт {actTitle || '—'}</div>
				<div class="p-3">
					<div class="mt-2 flex gap-2">
						<button class="h-[52px] flex-1 rounded-lg border border-input bg-muted px-3 text-sm font-semibold disabled:opacity-50" disabled={!actValue} onclick={takeActPhoto}>
							{photosByTag['Акт'] ? 'Фото акта ✓' : 'Фото акта'}
						</button>
						<button class="h-[52px] rounded-lg border border-input px-3 text-sm" onclick={() => { actSkipped = true; actCollapsed = true; }}>Пропустить</button>
					</div>
					{#if actSkipped}<div class="mt-1 text-xs text-muted-foreground">Фото акта пропущено</div>{/if}
				</div>
			</section>
		{/if}
	{/if}
{/snippet}

<div class="p-4 pb-28">
	{#if !task}
		<div class="text-sm text-muted-foreground">{error || 'Загрузка…'}</div>
	{:else}
		<!-- Шапка задания -->
		<div class="mb-3">
			<div class="flex flex-wrap items-center gap-1.5">
				{#if taskPlannedAt(task)}
					<span class="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-[15px] font-medium leading-none text-amber-700">
						<CalendarDays class="size-3.5 text-[#ae8d6e]" /> {shortPlannedDate(task)}
					</span>
					<span class="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-1 text-[15px] font-medium leading-none text-sky-700" title="Согласованное время проверки">
						<Clock class="size-3.5" /> {plannedHour(task)}
					</span>
				{/if}
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{taskNumber}</span>
				<span class="rounded-full bg-muted px-2.5 py-1 text-[15px] font-medium text-muted-foreground">{displayWorkType(task.work_type)}</span>
				<span class="rounded-full border border-[#85956e] bg-[#85956e] px-2.5 py-1 text-[15px] font-semibold text-white">{task.customer || 'РЛЭ'}</span>
				{#if task.last_result === 'сезонное использование' || seasonal}
					<span title="Сезонное использование" class="rounded-full bg-violet-600 px-2.5 py-1 text-[15px] font-bold text-white">С</span>
				{/if}
			</div>
			<div class="mt-2 text-base font-semibold">{task.subscriber_name ?? '—'}</div>
			<div class="text-sm text-muted-foreground">{task.address ?? '—'}</div>
			{#if task.task_text}
				<div class="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-sm font-medium text-slate-900">
					{task.task_text}
				</div>
			{/if}
			{#if task.energy_object_code}
				<div class="mt-1 text-base font-medium text-muted-foreground">№ ЭО: {task.energy_object_code}</div>
			{/if}
			<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-base font-medium text-muted-foreground">
				{#if task.meter_model}<span>Тип ПУ: {task.meter_model}</span>{/if}
				{#if task.meter_serial}<span>№ ПУ: {task.meter_serial}</span>{/if}
			</div>
		</div>

		<!-- Этап: Состояние объекта -->
		{#if outcome === 'none'}
			<section class="rounded-xl border bg-card" transition:slide={{ duration: 180 }}>
				<div class="border-b px-4 py-3 text-center text-base font-semibold">Статус объекта</div>
				<div class="p-3">
					<div class="space-y-2">
						<!-- зелёные (основные) -->
						<div class="space-y-1">
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {addrFound ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setAddr(!addrFound)} aria-pressed={addrFound}>
								<span>Адрес найден</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {addrFound ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {addrFound ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {present ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setPresent(!present)} aria-pressed={present}>
								<span>Объект в наличии</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {present ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {present ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {connected ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setConnected(!connected)} aria-pressed={connected}>
								<span>Объект подключен</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {connected ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {connected ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {inspection ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={toggleInspection} aria-pressed={inspection}>
								<span>Осмотр ПУ возможен</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {inspection ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {inspection ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
						</div>

						<!-- синие (доп.) -->
						<div class="space-y-1 rounded-lg border-2 border-blue-300 bg-blue-50 text-slate-900 p-1.5">
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => (mkd = !mkd)} aria-pressed={mkd}>
								<span>Сети МКД</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {mkd ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {mkd ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => setInOperation(!inOperation)} aria-pressed={inOperation}>
								<span>Эксплуатируется</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {inOperation ? 'bg-[#85956e]' : 'bg-slate-300'}">
									<span class="inline-block size-4 rounded-full bg-white shadow {inOperation ? 'translate-x-4' : 'translate-x-0.5'}"></span>
								</span>
							</button>
							{#if isFl}
								<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => setDomestic(!domestic)} aria-pressed={domestic}>
									<span>Бытовое назначение</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {domestic ? 'bg-[#85956e]' : 'bg-slate-300'}">
										<span class="inline-block size-4 rounded-full bg-white shadow {domestic ? 'translate-x-4' : 'translate-x-0.5'}"></span>
									</span>
								</button>
							{/if}
						</div>
					</div>


					<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-base font-semibold text-foreground" onclick={startCheck}>Продолжить</button>
				</div>
			</section>
		{:else if outcome === 'ready'}
			<div class="flex h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 text-slate-900 px-3" transition:slide={{ duration: 180 }}>
				<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (outcome = 'none')}><NotebookPen class="size-5" /></button>
				<span class="flex-1 whitespace-nowrap text-left text-[16px] font-semibold">Объект готов к проверке</span>
				
			</div>
		{:else if outcome === 'impossible'}
			<div class="flex min-h-14 items-center gap-2 rounded-lg border border-red-300 bg-red-50 text-slate-900 px-3 py-1.5" transition:slide={{ duration: 180 }}>
				<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (outcome = 'none')}><NotebookPen class="size-5" /></button>
				<div class="flex min-w-0 flex-1 flex-col">
					<span class="whitespace-nowrap text-left text-[16px] font-semibold">Невозможно провести проверку</span>
					<span class="truncate text-left text-xs text-muted-foreground">{primaryReason}</span>
				</div>
				
			</div>
		{:else}
			<div class="flex h-14 items-center gap-2 rounded-lg border border-violet-300 bg-violet-50 text-slate-900 px-3" transition:slide={{ duration: 180 }}>
				<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (outcome = 'none')}><NotebookPen class="size-5" /></button>
				<span class="flex-1 whitespace-nowrap text-left text-[16px] font-semibold">Сезонное использование</span>
				<span class="shrink-0 text-xs text-muted-foreground">{normTotal} баллов</span>
			</div>
		{/if}

		<!-- Хвост отчёта (невозможно / сезонное использование) -->
		{#if outcome === 'impossible' || outcome === 'seasonal'}
			{@render actForm()}
			<div class="mt-2 rounded-xl border bg-card p-3">
				<div class="relative z-0 rounded-lg border p-3">
					<div class="mb-1 flex items-center justify-between">
						<span class="text-sm font-semibold">Место ПУ</span>
						{#if mapPoint}
							<button class="text-sm text-primary" onclick={() => (pickerOpen = true)}>Уточнить</button>
						{/if}
					</div>
					{#if mapPoint}
						<PointMap lat={mapPoint.lat} lng={mapPoint.lng} color={mapPoint.adjusted || mapPoint.photoTag ? '#FEA201' : '#22c55e'} />
						{#if mapPoint.adjusted}
							<div class="mt-1 text-xs text-amber-700">Точка уточнена</div>
						{:else if mapPoint.photoTag}
							<div class="mt-1 text-xs text-muted-foreground">Точка по фото: {mapPoint.photoTag}</div>
						{/if}
					{:else}
						<div class="text-xs text-muted-foreground">Нет координат</div>
					{/if}
				</div>
			</div>

			{@render normBar()}

			{@render coExecutorForm()}

			<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-primary bg-primary px-3 text-base font-semibold text-primary-foreground disabled:opacity-50" disabled={!coExecutorReady} onclick={submitReport}>Утвердить отчёт</button>
		{/if}

		<!-- Этап: Состояние учёта -->
		{#if outcome === 'ready'}
			{#if isDopuskPu && newVpuAdmitted}
				<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900" transition:slide={{ duration: 180 }}>
					<button class="rounded p-1 text-muted-foreground" aria-label="Изменить допуск ПУ" onclick={editDopuskAdmit}><NotebookPen class="size-5" /></button>
					<span class="flex-1 text-left text-[16px] font-semibold">{dopuskAdmitSummary}</span>
				</div>
				{#if dopuskSealsOpen}
					<section class="mt-2 rounded-xl border bg-white" transition:slide={{ duration: 180 }}>
						<div class="border-b px-4 py-3 text-center text-base font-semibold">Опломбировка</div>
						<div class="p-3">
							<div class="space-y-2">
								{#each sealRows as row, i (i)}
									<div class="rounded-lg border bg-white p-2">
										{#if i < sealRows.length - 1}
											<div class="text-sm"><span class="text-muted-foreground">Пломба:</span> {row.place || '—'} · {row.type || '—'} · {row.number || '—'}</div>
										{:else}
											<div class="space-y-2">
												<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'place' })}>
													<span class={row.place ? '' : 'text-muted-foreground'}>{row.place || 'Место'}</span><span class="text-muted-foreground">▾</span>
												</button>
												<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'type' })}>
													<span class={row.type ? '' : 'text-muted-foreground'}>{row.type || 'Тип'}</span><span class="text-muted-foreground">▾</span>
												</button>
												<input value={row.number} oninput={(e) => (sealRows[i] = { ...sealRows[i], number: e.currentTarget.value })} placeholder="Номер пломбы" class="h-10 w-full rounded-md border px-2 text-sm" />
											</div>
										{/if}
									</div>
								{/each}
							</div>
							<div class="mt-2 flex gap-2">
								<button class="h-10 flex-1 rounded-lg border text-sm" onclick={addSealRow}>Ещё пломба</button>
								<button class="h-10 flex-1 rounded-lg border border-primary bg-primary text-sm font-semibold text-primary-foreground" onclick={installSeal}>Готово</button>
							</div>
						</div>
					</section>
				{:else}
					<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900" transition:slide={{ duration: 180 }}>
						<button class="rounded p-1 text-muted-foreground" aria-label="Изменить пломбы" onclick={editDopuskSeals}><NotebookPen class="size-5" /></button>
						<span class="flex-1 text-left text-[16px] font-semibold">{dopuskSealSummary}</span>
					</div>
				{/if}
			{:else if isDopuskPu && dopuskAnswer === 'no' && denyReasons.length > 0}
				<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 text-slate-900" transition:slide={{ duration: 180 }}>
					<button class="rounded p-1 text-muted-foreground" aria-label="Изменить отказ" onclick={editDopuskReject}><NotebookPen class="size-5" /></button>
					<span class="flex-1 text-left text-[16px] font-semibold">{dopuskRejectSummary}</span>
				</div>
			{:else if accountOutcome === 'none'}
				<section class="mt-2 rounded-xl border bg-card" transition:slide={{ duration: 180 }}>
					<div class="border-b px-4 py-3 text-center text-base font-semibold">Статус учёта</div>
					<div class="p-3">
						<div class="space-y-1">
							{#if isDopuskPu}
								{#if newVpuAdmitted}
									<div class="mt-1 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900">
										<button class="rounded p-1 text-muted-foreground" aria-label="Изменить допуск ПУ" onclick={editDopuskAdmit}><NotebookPen class="size-5" /></button>
										<span class="flex-1 text-left text-[16px] font-semibold">{dopuskAdmitSummary}</span>
									</div>
									{#if dopuskSealsOpen}
										<div class="mt-2 rounded-xl border bg-white p-3 text-slate-900">
											<div class="border-b pb-2 text-center text-lg font-semibold">Опломбировка</div>
											<div class="space-y-2 pt-2">
												{#each sealRows as row, i (i)}
													<div class="rounded-lg border bg-white p-2">
														{#if i < sealRows.length - 1}
															<div class="text-sm"><span class="text-muted-foreground">Пломба:</span> {row.place || '—'} · {row.type || '—'} · {row.number || '—'}</div>
														{:else}
															<div class="space-y-2">
																<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'place' })}>
																	<span class={row.place ? '' : 'text-muted-foreground'}>{row.place || 'Место'}</span><span class="text-muted-foreground">▾</span>
																</button>
																<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'type' })}>
																	<span class={row.type ? '' : 'text-muted-foreground'}>{row.type || 'Тип'}</span><span class="text-muted-foreground">▾</span>
																</button>
																<input value={row.number} oninput={(e) => (sealRows[i] = { ...sealRows[i], number: e.currentTarget.value })} placeholder="Номер пломбы" class="h-10 w-full rounded-md border px-2 text-sm" />
															</div>
														{/if}
													</div>
												{/each}
											</div>
											<div class="mt-2 flex gap-2">
												<button class="h-10 flex-1 rounded-lg border text-sm" onclick={addSealRow}>Ещё пломба</button>
												<button class="h-10 flex-1 rounded-lg border border-primary bg-primary text-sm font-semibold text-primary-foreground" onclick={installSeal}>Готово</button>
											</div>
										</div>
									{:else}
										<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900">
											<button class="rounded p-1 text-muted-foreground" aria-label="Изменить пломбы" onclick={editDopuskSeals}><NotebookPen class="size-5" /></button>
											<span class="flex-1 text-left text-[16px] font-semibold">{dopuskSealSummary}</span>
										</div>
										<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-base font-semibold text-foreground disabled:opacity-50" disabled={!dopuskReady} onclick={accountContinue}>Продолжить</button>
									{/if}
								{:else if dopuskAnswer === 'no' && denyReasons.length > 0}
									<div class="mt-1 flex min-h-14 items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 text-slate-900">
										<button class="rounded p-1 text-muted-foreground" aria-label="Изменить отказ" onclick={editDopuskReject}><NotebookPen class="size-5" /></button>
										<span class="flex-1 text-left text-[16px] font-semibold">{dopuskRejectSummary}</span>
									</div>
									<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-base font-semibold text-foreground disabled:opacity-50" disabled={!dopuskReady} onclick={accountContinue}>Продолжить</button>
								{:else}
									<div class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-stone-300 bg-stone-100 px-2 text-left text-base leading-tight text-slate-900">
										<span class="min-w-0 flex-1 truncate">ПУ может быть допущен?</span>
										<div class="flex shrink-0 gap-1">
											<button
												type="button"
												class={`h-8 rounded-md border px-3 text-sm font-semibold transition ${dopuskAnswer === 'yes' ? 'border-primary bg-primary text-primary-foreground' : 'border-stone-300 bg-white text-slate-900'}`}
												onclick={() => chooseDopusk('yes')}
												aria-pressed={dopuskAnswer === 'yes'}
											>
												Да
											</button>
											<button
												type="button"
												class={`h-8 rounded-md border px-3 text-sm font-semibold transition ${dopuskAnswer === 'no' ? 'border-red-400 bg-red-500 text-white' : 'border-stone-300 bg-white text-slate-900'}`}
												onclick={() => chooseDopusk('no')}
												aria-pressed={dopuskAnswer === 'no'}
											>
												Нет
											</button>
										</div>
									</div>
								{/if}
							{:else}
								<button type="button" class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {meterMatches ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setMeterMatches(!meterMatches)} aria-pressed={meterMatches}>
									<span>ПУ соответствует</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {meterMatches ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {meterMatches ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
								</button>
								<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {bypass ? 'border-red-300 bg-red-50 text-slate-900' : 'border-[#85956e]/40 bg-[#85956e]/10'}" onclick={() => setBypass(!bypass)} aria-pressed={bypass}>
									<span>Подключение в обход ПУ</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {bypass ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {bypass ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
								</button>
								<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {noDamage ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setNoDamage(!noDamage)} aria-pressed={noDamage}>
									<span>ПУ без повреждений</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {noDamage ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {noDamage ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
								</button>
								<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {sealsOk ? 'border-[#85956e]/40 bg-[#85956e]/10' : 'border-red-200 bg-red-50 text-slate-900'}" onclick={() => setSealsOk(!sealsOk)} aria-pressed={sealsOk}>
									<span>Пломбы в сохранности</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {sealsOk ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {sealsOk ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
								</button>
							{/if}
						</div>
						{#if !isDopuskPu || (!newVpuAdmitted && !(dopuskAnswer === 'no' && denyReasons.length > 0))}
						<div class="mt-1 space-y-1 rounded-lg border-2 border-blue-300 bg-blue-50 text-slate-900 p-1.5">
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight" onclick={() => (freeAccess = !freeAccess)} aria-pressed={freeAccess}>
								<span>ПУ в свободном доступе</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {freeAccess ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {freeAccess ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
							</button>
							{#if !isDopuskPu}
							<button
								class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight"
								onclick={() => setMpiExpired(!mpiExpired)}
								aria-pressed={mpiExpired}
							>
								<span>Вышел срок МПИ</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {mpiExpired ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {mpiExpired ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
							</button>
							{#if !isInstrumental}
								<button
									class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight {restoreAccount ? 'border-[#85956e]/40 bg-[#85956e]/10' : ''} {!meterMatches ? 'opacity-50 cursor-not-allowed' : ''}"
									disabled={!meterMatches}
									onclick={() => { if (meterMatches) setRestoreAccount(!restoreAccount); }}
									aria-pressed={restoreAccount}
									aria-disabled={!meterMatches}
								>
									<span>Восстановить учёт</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {restoreAccount ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {restoreAccount ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
								</button>
							{/if}
							{/if}
							<button class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border border-blue-200 bg-white px-2 text-left text-base leading-tight {bindingIncorrect ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => (bindingIncorrect = !bindingIncorrect)} aria-pressed={bindingIncorrect}>
								<span>Некорректная привязка</span>
								<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {bindingIncorrect ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {bindingIncorrect ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
							</button>
						</div>
						{/if}
						{#if !isDopuskPu}
							<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-base font-semibold text-foreground disabled:opacity-50" onclick={accountContinue}>Продолжить</button>
						{/if}
					</div>
				</section>
			{:else if isDopuskPu}
				{#if newVpuAdmitted}
					<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900">
						<button class="rounded p-1 text-muted-foreground" aria-label="Изменить допуск ПУ" onclick={editDopuskAdmit}><NotebookPen class="size-5" /></button>
						<span class="flex-1 text-left text-[16px] font-semibold">{dopuskAdmitSummary}</span>
					</div>
					<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900">
						<button class="rounded p-1 text-muted-foreground" aria-label="Изменить пломбы" onclick={editDopuskSeals}><NotebookPen class="size-5" /></button>
						<span class="flex-1 text-left text-[16px] font-semibold">{dopuskSealSummary}</span>
					</div>
				{:else}
					<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 text-slate-900">
						<button class="rounded p-1 text-muted-foreground" aria-label="Изменить отказ" onclick={editDopuskReject}><NotebookPen class="size-5" /></button>
						<span class="flex-1 text-left text-[16px] font-semibold">{dopuskRejectSummary}</span>
					</div>
				{/if}
			{:else if accountOutcome === 'confirmed'}
				<div class="mt-2 flex h-14 items-center gap-2 rounded-lg border border-green-300 bg-green-50 text-slate-900 px-3">
					<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (accountOutcome = 'none')}><NotebookPen class="size-5" /></button>
					<span class="flex-1 whitespace-nowrap text-left text-[16px] font-semibold">Подтверждено наличие учёта</span>
					
				</div>
			{:else}
				<div class="mt-2 flex h-14 items-center gap-2 rounded-lg border border-red-300 bg-red-50 text-slate-900 px-3">
					<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (accountOutcome = 'none')}><NotebookPen class="size-5" /></button>
					<span class="flex-1 whitespace-nowrap text-left text-[16px] font-semibold">{newVpuAdmitted ? 'Допущен новый ПУ' : 'Выявлено нарушение учёта'}</span>
					
				</div>
			{/if}

			{#if accountOutcome !== 'none' && bankAcknowledged}
				{#if isInstrumental}
					{#if !instrCollapsed}
						<section class="mt-2 rounded-xl border bg-card" transition:slide={{ duration: 180 }}>
							<div class="border-b px-4 py-3 text-center text-base font-semibold">Инструментальная проверка</div>
							<div class="p-3">
								<button
									class="flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {instrViolation ? 'border-red-300 bg-red-50 text-slate-900' : 'border-[#85956e]/40 bg-[#85956e]/10'}"
									onclick={() => setInstrViolation(!instrViolation)}
									aria-pressed={instrViolation}
								>
									<span>Выявлено нарушение</span>
									<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {instrViolation ? 'bg-[#85956e]' : 'bg-slate-300'}">
										<span class="inline-block size-4 rounded-full bg-white shadow {instrViolation ? 'translate-x-4' : 'translate-x-0.5'}"></span>
									</span>
								</button>
								{#if instrViolation}
									<button
										class="mt-1 flex h-[52px] w-full items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {instrReady ? 'border-red-300 bg-red-50 text-slate-900' : 'border-red-200 bg-red-50/60 text-slate-900'}"
										onclick={() => (instrDialog = true)}
									>
										<span class="min-w-0 flex-1 truncate {instrReady ? '' : 'text-muted-foreground'}">{instrReady ? instrViolationLabel : 'Укажите нарушение'}</span>
										<span class="text-muted-foreground">▾</span>
									</button>
								{/if}
								<div class="mt-2 grid grid-cols-2 items-center gap-2">
									<label class="text-sm font-medium leading-tight" for="instr-coeff">Коэффициент<br />трансформации</label>
									<input
										id="instr-coeff"
										value={instrCoeff}
										type="tel"
										inputmode="numeric"
										pattern="[0-9]*"
										enterkeyhint="done"
										placeholder="Введите коэфф."
										class="h-12 w-full rounded-md border px-3 text-base"
										oninput={(e) => (instrCoeff = e.currentTarget.value.replace(/\D/g, ''))}
									/>
								</div>
								<button
									class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-primary bg-primary px-3 text-base font-semibold text-primary-foreground disabled:opacity-50"
									disabled={!instrReady}
									onclick={instrContinue}
								>Продолжить</button>
							</div>
						</section>
					{:else}
						<div class="mt-2 flex min-h-14 items-center gap-2 rounded-lg border px-3 py-1.5 {instrViolation ? 'border-red-300 bg-red-50' : 'border-green-300 bg-green-50'} text-slate-900" transition:slide={{ duration: 180 }}>
							<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={() => (instrCollapsed = false)}><NotebookPen class="size-5" /></button>
							<div class="flex min-w-0 flex-1 flex-col">
								<span class="whitespace-nowrap text-left text-[16px] font-semibold">Инструментальная проверка</span>
								<span class="truncate text-left text-xs text-muted-foreground">{instrSummary}</span>
							</div>
						</div>
					{/if}
				{/if}

				{#if !isInstrumental || (instrCollapsed && instrSealDone)}
				{#if meterOffReason === 'ПУ отсутствует' || readingsImpossibleByDamage}
					<div class="mt-2 flex h-[52px] items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900" transition:slide={{ duration: 180 }}>
						<button class="rounded p-1 text-muted-foreground" disabled aria-label="Изменить"><NotebookPen class="size-5" /></button>
						<span class="flex-1 text-[16px] font-semibold">Невозможно снять показания</span>
					</div>
				{:else if readingsCollapsed}
					<div class="mt-2 flex h-[52px] items-center gap-2 rounded-lg border border-green-300 bg-green-50 px-3 text-slate-900" transition:slide={{ duration: 180 }}>
						<button class="rounded p-1 text-muted-foreground" aria-label="Изменить" onclick={editReadings}><NotebookPen class="size-5" /></button>
						<span class="flex-1 whitespace-nowrap text-[16px] font-semibold">Показания {readingsSummary}</span>
					</div>
				{:else}
					<section class="mt-2 rounded-xl border bg-card" transition:slide={{ duration: 180 }}>
						<div class="border-b px-4 py-3 text-center text-base font-semibold">Показания</div>
						<div class="p-3">
							<div class="space-y-1">
								{#each Array(Math.max(readingsCount, 1)) as _, i}
									{@const tag = `Показания тариф ${i + 1}`}
									<div class="flex gap-1">
										<button class="flex h-[52px] min-w-0 flex-1 items-center justify-between gap-2 rounded-lg border px-2 text-left text-base leading-tight {readingsValues[i] ? 'border-[#85956e]/40 bg-[#85956e]/10' : ''}" onclick={() => { readingIdx = i; readingVal = readingsValues[i] ?? ''; readingOpen = true; }}>
											<span>Тариф {i + 1}</span>
											<span class="text-sm text-muted-foreground">{readingsValues[i] || '—'}</span>
										</button>
										<button
											type="button"
											class={`flex h-[52px] w-[52px] shrink-0 items-center justify-center rounded-lg border transition disabled:opacity-40 ${photosByTag[tag] ? 'border-[#85956e] bg-[#85956e] text-white' : 'border-input bg-muted'}`}
											disabled={!readingsValues[i]}
											onclick={() => takeReadingPhoto(i)}
											aria-label={`Фото показаний тариф ${i + 1}`}
											title={photosByTag[tag] ? 'Фото показаний сделано' : 'Сделать фото показаний'}
										>
											<Camera class="size-5" />
										</button>
									</div>
								{/each}
							</div>
							{#if readingsCount === 1 && knownTariffs !== 1}
								<div class="mt-2 flex gap-2">
									<button class="flex h-[52px] w-1/5 shrink-0 items-center justify-center rounded-lg border border-[#85956e] bg-[#85956e] text-xl font-semibold text-white" aria-label="Добавить тариф 2" onclick={addSecondReading}>+</button>
									<button class="flex h-[52px] flex-1 items-center justify-center rounded-lg border border-input bg-muted px-3 text-sm font-semibold disabled:opacity-50" disabled={!readingsDone} onclick={() => { readingsConfirmed = true; readingsCollapsed = true; }}>Продолжить</button>
								</div>
							{:else}
								<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-sm font-semibold disabled:opacity-50" disabled={!readingsDone} onclick={() => { readingsConfirmed = true; readingsCollapsed = true; }}>Продолжить</button>
							{/if}
						</div>
					</section>
				{/if}
				{/if}

				{#if readingsDone && readingsConfirmed && (!isInstrumental || (instrCollapsed && instrSealDone))}
					{@render actForm()}
					{#if isInstrumental && instrViolation}
						<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-input bg-muted px-3 text-sm font-semibold" onclick={() => takeTagPhoto('Акт неучтённого потребления')}>
							{photosByTag['Акт неучтённого потребления'] ? 'Фото акта неучтённого потребления ✓' : 'Фото акта неучтённого потребления'}
						</button>
					{/if}
					<div class="mt-2 rounded-xl border bg-card p-3">
						<div class="relative z-0 rounded-lg border p-3">
							<div class="mb-1 flex items-center justify-between">
								<span class="text-sm font-semibold">Место ПУ</span>
								{#if mapPoint}
									<button class="text-sm text-primary" onclick={() => (pickerOpen = true)}>Уточнить</button>
								{/if}
							</div>
							{#if mapPoint}
								<PointMap lat={mapPoint.lat} lng={mapPoint.lng} color={mapPoint.adjusted || mapPoint.photoTag ? '#FEA201' : '#22c55e'} />
								{#if mapPoint.adjusted}
									<div class="mt-1 text-xs text-amber-700">Точка уточнена</div>
								{:else if mapPoint.photoTag}
									<div class="mt-1 text-xs text-muted-foreground">Точка по фото: {mapPoint.photoTag}</div>
								{/if}
							{:else}
								<div class="text-xs text-muted-foreground">Нет координат</div>
							{/if}
						</div>
					</div>

					{@render normBar()}

					{@render coExecutorForm()}

					<button class="mt-2 flex h-[52px] w-full items-center justify-center rounded-lg border border-primary bg-primary px-3 text-base font-semibold text-primary-foreground disabled:opacity-50" disabled={!coExecutorReady} onclick={submitReport}>Утвердить отчёт</button>
				{/if}
			{/if}
		{/if}
	{/if}
</div>

<!-- Диалог причин, если «Осмотр ПУ возможен» выключен -->
{#if offDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Осмотр ПУ невозможен</p>
			<div class="mt-3 space-y-1">
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {noAccess ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => chooseOffReason('noAccess')} aria-pressed={noAccess}>
					<span>Нет доступа</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {noAccess ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-4 rounded-full bg-white shadow {noAccess ? 'translate-x-4' : 'translate-x-0.5'}"></span>
					</span>
				</button>
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {highPu ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => chooseOffReason('highPu')} aria-pressed={highPu}>
					<span>ПУ на высоте</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {highPu ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-4 rounded-full bg-white shadow {highPu ? 'translate-x-4' : 'translate-x-0.5'}"></span>
					</span>
				</button>
				<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {vpuNoRemote ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => chooseOffReason('vpu')} aria-pressed={vpuNoRemote}>
					<span>ВПУ без пульта</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {vpuNoRemote ? 'bg-[#85956e]' : 'bg-slate-300'}">
						<span class="inline-block size-4 rounded-full bg-white shadow {vpuNoRemote ? 'translate-x-4' : 'translate-x-0.5'}"></span>
					</span>
				</button>
				{#if isFl}
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {seasonal ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => void setSeasonal(!seasonal)} aria-pressed={seasonal}>
						<span>Сезонное использование</span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {seasonal ? 'bg-[#85956e]' : 'bg-slate-300'}">
							<span class="inline-block size-4 rounded-full bg-white shadow {seasonal ? 'translate-x-4' : 'translate-x-0.5'}"></span>
						</span>
					</button>
				{/if}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-3 text-base" onclick={closeDialog}>Отмена</button>
		</div>
	</div>
{/if}

{#if meterOffDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">ПУ не соответствует</p>
			<div class="mt-3 space-y-1">
				{#each METER_OFF_OPTIONS as r (r)}
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {meterOffReason === r ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => chooseMeterReason(r)} aria-pressed={meterOffReason === r}>
						<span>{r}</span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {meterOffReason === r ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {meterOffReason === r ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
					</button>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-3 text-base" onclick={() => { meterOffDialog = false; setMeterMatches(true); }}>Отмена</button>

		</div>
	</div>
{/if}

{#if damageDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">ПУ с повреждениями — отметьте все</p>
			<div class="mt-3 space-y-1">
				{#each damageOptions as r (r)}
					<button class="w-full rounded-lg border px-3 py-2 text-left text-sm {damageReasons.includes(r) ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => toggleDamageReason(r)}>{r}</button>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-2 text-sm" onclick={() => { damageDialog = false; if (damageReasons.length === 0) noDamage = true; }}>Готово</button>
		</div>
	</div>
{/if}

{#if sealDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Пломбы повреждены</p>
			<div class="mt-3 space-y-1">
				{#each SEAL_OPTIONS as r (r)}
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {sealReasons.includes(r) ? 'border-red-300 bg-red-50' : ''}" onclick={() => toggleSealReason(r)} aria-pressed={sealReasons.includes(r)}>
						<span>{r}</span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {sealReasons.includes(r) ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {sealReasons.includes(r) ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
					</button>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border border-primary bg-primary px-3 py-3 text-base font-semibold text-primary-foreground" onclick={saveSealReasons}>Готово</button>
		</div>
	</div>
{/if}

{#if coDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Второй член бригады</p>
			<div class="mt-3 max-h-72 space-y-1 overflow-y-auto">
				{#each workers as w (w.full_name)}
					<button class="flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-sm {coExecutor === w.full_name ? 'border-[#85956e] bg-[#85956e]/10' : ''}" onclick={() => { coExecutor = w.full_name; coDialog = false; }}>
						<span>
							<span class="block">{w.full_name}</span>
							<span class="block text-xs text-muted-foreground">{w.position} · {w.dept}</span>
						</span>
						{#if coExecutor === w.full_name}<span class="text-[#85956e]">✓</span>{/if}
					</button>
				{:else}
					<div class="text-sm text-muted-foreground">Нет доступных линейных работников</div>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-3 text-base" onclick={() => (coDialog = false)}>Отмена</button>
		</div>
	</div>
{/if}

{#if instrDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Выявлено нарушение</p>
			<div class="mt-3 space-y-1">
				{#each INSTR_OPTIONS as o (o)}
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {instrType === o ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => chooseInstrType(o)} aria-pressed={instrType === o}>
						<span>{o}</span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {instrType === o ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {instrType === o ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
					</button>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-3 text-base" onclick={() => { instrDialog = false; if (!instrType) instrViolation = false; }}>Отмена</button>
		</div>
	</div>
{/if}

{#if instrPhaseDialog}
	<div class="fixed inset-0 z-[95] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">{instrType} — фаза</p>
			<div class="mt-3 space-y-1">
				{#each ['А', 'В', 'С'] as ph (ph)}
					<button class="w-full rounded-lg border px-3 py-2 text-left text-sm" onclick={() => chooseInstrPhase(ph)}>Фаза {ph}</button>
				{/each}
			</div>
		</div>
	</div>
{/if}

{#if galleryOpen}
	<div class="fixed inset-0 z-[3000] flex flex-col bg-black/95">
		{#if galleryIdx == null}
			{#if galleryTags.length === 0}
				<p class="fixed top-8 left-1/2 -translate-x-1/2 text-[17px] text-white/70">Фото пока нет.</p>
			{:else}
				<div class="flex-1 overflow-y-auto px-4 pb-24">
					<div class="grid grid-cols-2 gap-4">
						{#each galleryTags as tag, i (tag)}
							<button class="rounded-lg bg-white/10 p-1" onclick={() => (galleryIdx = i)}>
								<div class="aspect-[3/4] overflow-hidden rounded bg-black/40">
									<img src={photosByTag[tag].url} alt={tag} class="size-full object-contain" />
								</div>
								<div class="mt-1 truncate text-center text-xs text-white">{tag}</div>
							</button>
						{/each}
					</div>
				</div>
			{/if}
			<button class="fixed bottom-8 left-1/2 -translate-x-1/2 rounded-full bg-white/20 p-3 text-white" aria-label="Закрыть" onclick={() => { galleryOpen = false; galleryIdx = null; }}>✕</button>
		{:else}
			<div class="relative flex flex-1 overflow-auto"
				ontouchstart={(e) => (galleryTouchX = e.touches[0].clientX)}
				ontouchend={(e) => { const dx = e.changedTouches[0].clientX - galleryTouchX; if (galleryZoom) return; if (dx > 40) galleryStep(-1); else if (dx < -40) galleryStep(1); }}>
				<img
					src={photosByTag[galleryTags[galleryIdx]].url}
					alt={galleryTags[galleryIdx]}
					class={galleryZoom ? 'm-auto max-w-none' : 'm-auto max-h-full max-w-full object-contain'}
					onclick={() => (galleryZoom = !galleryZoom)}
				/>
			</div>
			<div class="flex items-center justify-center gap-3 px-4 pb-8 pt-2">
				<button class="w-32 rounded-lg bg-white/20 px-3 py-2 text-sm text-white" onclick={() => (galleryIdx = null)}>Назад</button>
				<button class="w-32 rounded-lg bg-white/20 px-3 py-2 text-sm text-white" onclick={() => retakePhoto(galleryTags[galleryIdx!])}>Переснять</button>
			</div>
		{/if}
	</div>
{/if}

{#if pickerOpen && mapPoint}
	<PointPicker
		lat={mapPoint.lat}
		lng={mapPoint.lng}
		onSave={(a, b) => {
			puLat = a;
			puLng = b;
			puAdjusted = true;
			pickerOpen = false;
			saveProgress();
		}}
		onClose={() => (pickerOpen = false)}
	/>
{/if}

	<button class="fixed bottom-4 right-4 z-30 flex h-11 w-11 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-lg" aria-label="Галерея фото" onclick={() => openGallery('')}>
		<BookImage class="size-6" />
	</button>
<button
	class="fixed bottom-4 left-4 z-50 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg"
	onclick={back}
>
	<ChevronLeft class="size-4" /> Назад
</button>
{#if (accountOutcome !== 'none' || (isDopuskPu && dopuskAnswer !== 'none')) && !bankAcknowledged && bankPromptReady}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Используйте бланк {task?.customer || 'РЛЭ'}</p>
			<button class="mt-3 w-full rounded-lg border border-primary bg-primary px-3 py-3 text-base font-semibold text-primary-foreground" onclick={() => { bankAcknowledged = true; saveProgress(); }}>ОК</button>
		</div>
	</div>
{/if}

{#if sealPhase}
	<div class="fixed inset-0 z-[95] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">{sealPhase.short} — фаза</p>
			<div class="mt-3 space-y-1">
				{#each ['А', 'В', 'С'] as ph (ph)}
					<button class="w-full rounded-lg border px-3 py-2 text-left text-sm" onclick={() => { if (sealPhase) sealRows[sealPhase.row] = { ...sealRows[sealPhase.row], place: `${sealPhase.short} фаза ${ph}` }; sealPhase = null; }}>Фаза {ph}</button>
				{/each}
			</div>
		</div>
	</div>
{/if}

{#if newVpuStep === 'ask'}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">ПУ может быть допущен?</p>
			<div class="mt-3 flex gap-2">
				<button class="h-12 flex-1 rounded-lg border border-primary bg-primary text-base font-semibold text-primary-foreground" onclick={() => (newVpuStep = 'admit')}>Да</button>
				<button class="h-12 flex-1 rounded-lg border" onclick={() => (newVpuStep = 'deny')}>Нет</button>
			</div>
		</div>
	</div>
{/if}

{#if newVpuStep === 'deny'}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Причина недопуска</p>
			<div class="mt-3 space-y-1">
				{#each DENY_REASONS as r (r)}
					<button class="flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-3 text-left text-sm {denyReasons.includes(r) ? 'border-red-300 bg-red-50 text-slate-900' : ''}" onclick={() => (denyReasons = denyReasons.includes(r) ? denyReasons.filter((x) => x !== r) : [...denyReasons, r])} aria-pressed={denyReasons.includes(r)}>
						<span>{r}</span>
						<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full {denyReasons.includes(r) ? 'bg-[#85956e]' : 'bg-slate-300'}"><span class="inline-block size-4 rounded-full bg-white shadow {denyReasons.includes(r) ? 'translate-x-4' : 'translate-x-0.5'}"></span></span>
					</button>
				{/each}
			</div>
			<button class="mt-3 flex h-12 w-full items-center justify-center rounded-lg border border-primary bg-primary text-base font-semibold text-primary-foreground" onclick={saveDeny}>Готово</button>
		</div>
	</div>
{/if}

{#if newVpuStep === 'admit'}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Допуск нового ПУ</p>
			<div class="mt-3 space-y-2">
				<input bind:value={vpuType} oninput={() => (vpuTypeChosen = false)} placeholder="Тип ПУ" class="h-11 w-full rounded-md border px-3 text-sm" />
				{#if !vpuTypeChosen && vpuType.trim().length >= 2}
					<div class="max-h-32 overflow-y-auto rounded-md border">
						{#each models.filter((m) => m.model.toLowerCase().includes(vpuType.trim().toLowerCase())).slice(0, 5) as m (m.model)}
							<button class="w-full border-b px-3 py-2 text-left text-sm last:border-b-0" onclick={() => { vpuType = m.model; vpuTypeChosen = true; }}>{m.model}</button>
						{/each}
					</div>
				{/if}
				<input bind:value={newVpuSerial} type="tel" inputmode="numeric" enterkeyhint="done" onkeydown={(e) => { if (e.key === 'Enter') void saveNewVpu(); }} placeholder="Номер ПУ" class="h-11 w-full rounded-md border px-3 text-sm" />
			</div>
			<button class="mt-3 flex h-12 w-full items-center justify-center rounded-lg border border-primary bg-primary text-base font-semibold text-primary-foreground" onclick={() => { (document.activeElement as HTMLElement | null)?.blur(); void saveNewVpu(); }}>Готово</button>

		</div>
	</div>
{/if}



{#if sealPick}
	<div class="fixed inset-0 z-[95] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">{sealPick.field === 'place' ? 'Место пломбы' : 'Тип пломбы'}</p>
			<div class="mt-3 max-h-64 space-y-1 overflow-y-auto">
				{#each (sealPick.field === 'place' ? dicts?.seal_place : dicts?.seal_type) ?? [] as o (o.code)}
					<button class="w-full rounded-lg border px-3 py-2 text-left text-sm" onclick={() => {
						if (sealPick && sealPick.field === 'place') {
							if (o.title.startsWith('Трансформатор')) {
								sealPhase = { short: o.title.includes('тока') ? 'ТТ' : 'ТН', row: sealPick ? sealPick.row : 0 };
								sealPick = null;
								return;
							}
							if (sealPick) sealRows[sealPick.row] = { ...sealRows[sealPick.row], place: o.title };
						} else {
							if (sealPick) sealRows[sealPick.row] = { ...sealRows[sealPick.row], type: o.title };
						}
						sealPick = null;
					}}>{o.title.startsWith('Трансформатор') ? (o.title.includes('тока') ? 'ТТ' : 'ТН') : o.title}</button>
				{/each}
			</div>
		</div>
	</div>
{/if}

{#if sealInstallDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Опломбировка</p>
			<div class="mt-3 space-y-2">
				{#each sealRows as row, i (i)}
					<div class="rounded-lg border p-2">
						{#if i < sealRows.length - 1}
							<div class="text-sm"><span class="text-muted-foreground">Пломба:</span> {row.place || '—'} · {row.type || '—'} · {row.number || '—'}</div>
						{:else}
							<div class="space-y-2">
							<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'place' })}>
								<span class={row.place ? '' : 'text-muted-foreground'}>{row.place || 'Место'}</span><span class="text-muted-foreground">▾</span>
							</button>
							<button type="button" class="flex h-10 w-full items-center justify-between rounded-md border px-2 text-left text-sm" onclick={() => (sealPick = { row: i, field: 'type' })}>
								<span class={row.type ? '' : 'text-muted-foreground'}>{row.type || 'Тип'}</span><span class="text-muted-foreground">▾</span>
							</button>
							<input value={row.number} oninput={(e) => (sealRows[i] = { ...sealRows[i], number: e.currentTarget.value })} placeholder="Номер пломбы" class="h-10 w-full rounded-md border px-2 text-sm" />
							</div>
						{/if}
					</div>
				{/each}
			</div>
			<div class="mt-3 flex gap-2">
				<button class="h-12 flex-1 rounded-lg border text-base" onclick={addSealRow}>Ещё пломба</button>
				<button class="h-12 flex-1 rounded-lg border border-primary bg-primary text-base font-semibold text-primary-foreground" onclick={installSeal}>Готово</button>
			</div>
		</div>
	</div>
{/if}

{#if actTypeDialog}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Тип акта</p>
			<div class="mt-3 max-h-72 space-y-1 overflow-y-auto">
				{#each dicts?.act_type ?? [] as a (a.code)}
					<button class="w-full rounded-lg border px-3 py-2 text-left text-sm" onclick={() => { actTypeManual = a.title; actTypeDialog = false; }}>{a.title}</button>
				{/each}
			</div>
			<button class="mt-3 w-full rounded-lg border px-3 py-3 text-base" onclick={() => (actTypeDialog = false)}>Отмена</button>
		</div>
	</div>
{/if}

{#if readingOpen}
	<div class="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4">
		<div class="w-full max-w-[364px] rounded-2xl border bg-background px-4 py-4 shadow-2xl" role="dialog" aria-modal="true">
			<p class="text-lg font-semibold leading-tight">Показания · тариф {readingIdx + 1}</p>
			<input bind:value={readingVal} type="tel" inputmode="numeric" pattern="[0-9]*" class="mt-3 h-12 w-full rounded-md border px-3 text-lg" placeholder="Введите показание" />
			<div class="mt-3 flex gap-2">
				<button class="h-12 flex-1 rounded-lg border" onclick={cancelReading}>Отмена</button>
				<button class="h-12 flex-1 rounded-lg border border-primary bg-primary text-base font-semibold text-primary-foreground" onclick={saveReading}>Далее</button>
			</div>
		</div>
	</div>
{/if}
