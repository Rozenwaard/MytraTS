#!/usr/bin/env node
// Быстрый regression-guard мобильного контура перед сборкой APK.
// Ловит возврат двух уже случавшихся блокеров: fetch+FormData для фото в WebView
// и хранение карт в Cache Storage, который не переживает перезапуск WebView.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(process.cwd());
const read = (rel) => readFileSync(resolve(root, rel), 'utf8');
const checks = [];
function check(name, condition, hint) {
	checks.push({ name, ok: Boolean(condition), hint });
}

const photoUpload = read('frontend-svelte/src/lib/mobile/photo-upload.ts');
const photo = read('frontend-svelte/src/lib/mobile/photo.ts');
const queue = read('frontend-svelte/src/lib/mobile/queue.ts');
const mapPack = read('frontend-svelte/src/lib/mobile/map-pack.ts');
const newCard = read('frontend-svelte/src/routes/m/task-new/[task_number]/+page.svelte');
const oldCard = read('frontend-svelte/src/routes/m/task/[task_number]/+page.svelte');
const reportPage = read('frontend-svelte/src/routes/m/report/[task_number]/+page.svelte');
const calendarPage = read('frontend-svelte/src/routes/m/calendar/+page.svelte');
const tasksPage = read('frontend-svelte/src/routes/m/tasks/+page.svelte');
const progressHelper = read('frontend-svelte/src/lib/mobile/progress.ts');
const doneCache = read('frontend-svelte/src/lib/mobile/doneCache.ts');
const mobileApiServer = read('routers/rks_mobile.py');
const seasonalMigration = read('scripts/migrate_seasonal_tariff.py');
const cameraKt = read('frontend-svelte/android/app/src/main/java/ru/mytra/rks/CameraStreamPlugin.kt');
const mainActivity = read('frontend-svelte/android/app/src/main/java/ru/mytra/rks/MainActivity.java');
const mobileLayout = read('frontend-svelte/src/routes/m/+layout.svelte');
const workDate = read('frontend-svelte/src/lib/mobile/workdate.ts');
const photoGallery = read('frontend-svelte/src/lib/photo-gallery.ts');
const rksExecution = read('frontend-svelte/src/routes/(app)/rks/execution/+page.svelte');
const ownExecution = read('frontend-svelte/src/lib/components/owntask/execution.svelte');
const balancesService = read('services/balances.py');
const balancesRouter = read('routers/balances.py');
const balancesNav = read('frontend-svelte/src/lib/nav.ts');
const balancesUpload = read('frontend-svelte/src/routes/(app)/balances/upload/+page.svelte');
const balancesPage = read('frontend-svelte/src/routes/(app)/balances/+page.svelte');
const balancesList = read('frontend-svelte/src/routes/(app)/balances/list/+page.svelte');
const rollbackService = read('services/task_rollback.py');
const rksUploadsService = read('services/rks_uploads.py');
const rksUploadRouter = read('routers/rks_uploads.py');
const rksRegistrationPage = read('frontend-svelte/src/routes/(app)/rks/+page.svelte');
const rksRouter = read('routers/rks.py');
const rksUlReadings = read('services/rks_readings_ul_export.py');
const rksCoeffMigration = read('scripts/migrate_rks_transformation_coefficient.py');
const ownRouter = read('routers/owntask.py');
const reportWorktypeMigration = read('scripts/migrate_report_worktypes.py');
const finReportMytrago = read('services/fin_report_mytrago.py');
const finReportAlkor = read('services/fin_report_alkor.py');
const finReportMytragoRouter = read('routers/fin_report_mytrago.py');
const finReportOldRouter = read('routers/fin_report.py');
const finReportMytragoComponent = read('frontend-svelte/src/lib/components/owntask/fin-report.svelte');
const finReportOldPage = read('frontend-svelte/src/routes/(app)/reports/+page.svelte');
const archiveService = read('services/archive.py');
const reportDuplicatesMigration = read('scripts/migrate_report_duplicates.py');
const balancesPlannedMigration = read('scripts/migrate_balances_planned_date.py');
const mytragoPage = read('frontend-svelte/src/routes/(app)/mytrago/+page.svelte');

check(
	'Фото в APK: нативный multipart через CapacitorHttp',
	photoUpload.includes('CapacitorHttp.request') &&
		photoUpload.includes("dataType: 'formData'") &&
		photoUpload.includes("type: 'base64File'"),
	'photo-upload.ts должен использовать CapacitorHttp.request + dataType=formData + base64File'
);
check(
	'Фото: нет fetch+FormData на нативном пути в photo.ts',
	!photo.includes("fetch(mobileApiUrl('/api/m/1/photos')"),
	'photo.ts не должен отправлять фото через fetch'
);
check(
	'Очередь фото использует нативный аплоад и сохраняет caption',
	queue.includes('uploadPhotoBlob') && queue.includes('caption'),
	'queue.ts должен импортировать uploadPhotoBlob и хранить caption'
);
check(
	'Очередь отправляет фото раньше отчёта и блокирует отчёт с неотправленными фото',
	queue.indexOf('uploadPhotoBlob') < queue.indexOf("mobileApi('/api/m/1/reports'") &&
		queue.includes('pendingPhotoClients'),
	'flushQueue: сначала фото, затем отчёты; pendingPhotoClients должен блокировать отчёт'
);
check(
	'Карты: IndexedDB, а не Cache Storage',
	mapPack.includes('indexedDB.open') &&
		!mapPack.includes('caches.open') &&
		!mapPack.includes('cache.put') &&
		!mapPack.includes('caches.match'),
	'map-pack.ts не должен снова переехать на Cache Storage'
);
check(
	'Новая карточка: офлайн-отчёт ставится в очередь и прогресс очищается',
	newCard.includes('enqueueReport(payload)') && newCard.includes('function clearProgress('),
	'new card submitReport должен ставить сетевую ошибку/офлайн в enqueueReport и чистить прогресс'
);
check(
	'Офлайн: фото и API не ждут сетевой таймаут',
	photoUpload.includes("navigator.onLine === false") &&
		read('frontend-svelte/src/lib/mobile/client.ts').includes("navigator.onLine === false"),
	'photo-upload.ts и client.ts должны быстро завершать вызов при navigator.onLine === false'
);
check(
	'Офлайн: flushQueue не уходит в сеть',
	queue.includes("navigator.onLine === false"),
	'flushQueue должен возвращаться без сетевых попыток при выключенной сети'
);
check(
	'Офлайн: локальный архив отчёта доступен в календаре',
	reportPage.includes('loadLocalReport') && doneCache.includes('report?: Record<string, unknown>'),
	'doneCache/report page должны хранить и показывать payload отчёта без связи'
);
check(
	'Допуск ПУ: тег фото и резюме',
	newCard.includes("'Допущен новый ПУ'") && newCard.includes('dopuskSealSummary'),
	'фото нового ПУ должно иметь тег «Допущен новый ПУ», а резюме пломб — использовать dopuskSealSummary'
);
check(
	'client_op_id сохраняется в прогрессе обеих карточек',
	/function saveProgress\(\)[\s\S]*clientOpId/.test(newCard) &&
		/function saveProgress\(\)[\s\S]*clientOpId/.test(oldCard),
	'clientOpId должен попадать в localStorage, иначе офлайн-фото и отчёт разойдутся после перезапуска'
);
check(
	'Фото отчёта на нативке грузятся через CapacitorHttp',
	reportPage.includes('fetchPhotoBlobUrl'),
	'report page должен использовать fetchPhotoBlobUrl'
);
check(
	'«ПУ соответствует» — свич, «Восстановить учёт» заблокирован при off',
	newCard.includes('aria-pressed={meterMatches}') &&
		newCard.includes('disabled={!meterMatches}') &&
		!newCard.includes('setMeterMatches(true)}>Да</button>'),
	'в статусе учёта нужен свич вместо Да/Нет; restoreAccount должен быть disabled при !meterMatches'
);
check(
	'«Продолжить» в статусе учёта не вызывает камеру',
	!newCard.includes("await takeTagPhoto('Наличие учёта подтверждено')"),
	'accountContinue не должен требовать фото подтверждения учёта'
);
check(
	'Фото повреждений/обхода — только на выбор и через очередь',
	newCard.includes('photoStillNeeded') &&
		newCard.includes('const selecting = !damageReasons.includes(r)') &&
		newCard.includes('if (selecting)'),
	'при снятии опции камера не должна открываться; быстрые переключения должны ставиться в очередь'
);
check(
	'Камера/гео прогреваются в карточке отчёта',
	reportPage.includes('CameraStream.prewarm') && reportPage.includes('warmPosition'),
	'report page должен прогревать камеру и координаты при открытии'
);
check(
	'Локальные превью фото переживают перезапуск',
	queue.includes("createObjectStore('localPhotos'") &&
		queue.includes('cacheLocalPhoto') &&
		newCard.includes('hydratePhotosFromCache') &&
		newCard.includes('cacheLocalPhoto'),
	'фото должны кэшироваться в IndexedDB и восстанавливаться в галерее без сети'
);
check(
	'Соисполнитель: только 3ф-Допуск/ИП и сценарий нового ПУ',
	newCard.includes('resolvedPhase === \'3ф\' &&') &&
		newCard.includes('/^Допуск ПУ/i') &&
		newCard.includes('newPuSelected || newVpuAdmitted') &&
		!newCard.includes('const needCoExecutor = $derived(resolvedPhase === \'3ф\');'),
	'обычная 3ф-Проверка не должна показывать форму соисполнителя'
);
check(
	'restore_account: NULL при неактивном свиче, ЮЛ без бытового назначения',
	newCard.includes("!isInstrumental && meterMatches && restoreAccount ? { restore_account: 'да' }") &&
		!newCard.includes("restore_account: meterMatches && restoreAccount ? 'да' : 'нет'") &&
		newCard.includes('...(isFl ? { object_purpose:') &&
		newCard.includes('{#if isFl}'),
	'неактивный restore_account не должен уходить как «нет»; object_purpose не нужен для ЮЛ'
);
check(
	'Камера: «Снять» запускает автоспуск после наведения, автозапуска при открытии нет',
	cameraKt.includes('shutter.text = "Снять"') &&
		cameraKt.includes('startAutoShutter()') &&
		!cameraKt.includes('postDelayed({ startAutoShutter() }') &&
		!cameraKt.includes('cancel.text = "Отмена"'),
	'камера не должна автостартовать до нажатия «Снять»; кнопка «Отмена» заменена'
);
check(
	'Дата работ: последнее фото показаний, иначе последнее не-акт фото',
	newCard.includes('workDateFromPhotos(') &&
		oldCard.includes('workDateFromPhotos(') &&
		workDate.includes('Показания тариф') &&
		workDate.includes("photo.type === 'act'") &&
		workDate.includes('Europe/Moscow'),
	'done_day должен считаться по capturedAt фото показаний, а не по текущей дате'
);
check(
	'Галерея/статус объекта: позиция пустой галереи и анимация',
	newCard.includes('fixed top-8 left-1/2 -translate-x-1/2 text-[17px]') &&
		newCard.includes('<!-- Этап: Состояние объекта -->') &&
		newCard.includes('transition:slide={{ duration: 180 }}'),
	'пустая галерея должна быть по центру сверху; статус объекта должен сворачиваться с анимацией'
);
check(
	'Ватермарка: MYTRA во всех углах, шрифт -10%',
	(cameraKt.match(/"MYTRA"/g) || []).length >= 4 && !cameraKt.includes('"GO"') && cameraKt.includes('* 0.9f'),
	'в водяном знаке не должно остаться GO; размер шрифта уменьшен на 10%'
);
check(
	'Пломбы: фото по опциям, сброс при возврате ПУ в соответствие, «Отмена» в ПУ',
	newCard.includes('toggleSealReason') &&
		newCard.includes('if (SEAL_OPTIONS.includes(tag)) return sealReasons.includes(tag) || damageReasons.includes(tag);') &&
		newCard.includes('tag.startsWith(\'Пломба \')') &&
		newCard.includes('sealRows = [{ place: \'\', type: \'\', number: \'\' }]') &&
		newCard.includes('meterOffDialog = false; setMeterMatches(true);'),
	'опции пломб должны вызывать фото; возврат ПУ в он должен сбрасывать пломбы; в диалоге ПУ нужна отмена'
);
check(
	'Норматив: раскрытие с расшифровкой и только ручные переключения',
	newCard.includes('{#snippet normBar()}') &&
		newCard.includes('normBreakdown') &&
		newCard.includes('inOperationTouched') &&
		newCard.includes('domesticTouched'),
	'бар норматива должен раскрываться; дефолтные синие свичи не должны добавлять норматив без переключения'
);
check(
	'Возврат из карточки отчёта в список работ дня',
	reportPage.includes('backToDayReports') &&
		reportPage.includes('/m/calendar?day=') &&
		calendarPage.includes("searchParams.get('day')") &&
		calendarPage.includes('id="day-reports"'),
	'кнопка «Назад» внизу должна открывать календарь с днём и списком отчётов'
);
check(
	'Фото в отчёте: кружки загрузки вместо пустых иконок',
	reportPage.includes('animate-spin') && reportPage.includes('Загрузка фото'),
	'пока photoSrc не загружен, в плитке должен быть анимированный кружок'
);
check(
	'Недопуски не попадают в выполненные; показания сохраняются до камеры',
	newCard.includes('if (outcome === \'ready\') addDoneTask') &&
		newCard.includes('removeDoneTask') &&
		newCard.includes('const idx = readingIdx;') &&
		/async function saveReading\(\)[\s\S]*?saveProgress\(\)/.test(newCard),
	'недопуск не должен добавляться в doneCache; saveReading должен фиксировать индекс и черновик'
);
check(
	'Список: нет секции выполненных',
	!tasksPage.includes('doneFiltered') && !tasksPage.includes('getDoneTasks') && !tasksPage.includes('Выполненные ·'),
	'выполненные остаются в календаре и не должны дублироваться в списке заданий'
);
check(
	'Список: боковая панель фильтров и очистка поиска',
	tasksPage.includes('sideFilterChips') &&
		tasksPage.includes('sideFilterOpen') &&
		tasksPage.includes("onclick={() => (search = '')}") &&
		tasksPage.includes('filtered.length') &&
		tasksPage.includes('isTaskPlanned'),
	'фильтры должны применяться из боковой панели, поиск — очищаться отдельной кнопкой, счётчик — по filtered'
);
check(
	'Список: маркеры «Р»/«С», плашки согласования и код ЭО',
	tasksPage.includes('unfinishedReportTaskNumbers') &&
		tasksPage.includes('unfinishedReports.includes(t.task_number)') &&
		tasksPage.includes('>Р</span>') &&
		tasksPage.includes('isSeasonalTask(t)') &&
		tasksPage.includes('>С</span>') &&
		tasksPage.includes('formatSlotTime') &&
		tasksPage.indexOf('№ ЭО:') < tasksPage.indexOf('{t.subscriber_name'),
	'маркеры отчёта/сезона, плашки согласования и код энергообъекта должны быть в карточке списка'
);
check(
	'МПИ: бар, фото, отчёт и норматив',
	newCard.includes('mpiExpired') &&
		newCard.includes("takeTagPhoto('Вышел срок МПИ')") &&
		newCard.includes('mpi_expired') &&
		mobileApiServer.includes('"mpi_expired"') &&
		mobileApiServer.includes('Вышел срок МПИ'),
	'бар «Вышел срок МПИ» должен сохраняться в отчёт, вызывать фото и получать норматив из work_catalog'
);
check(
	'Прогресс: незавершённый отчёт определяется по started, открытая карточка без действий не маркируется',
	newCard.includes('started: hasReportProgress') &&
		progressHelper.includes('Object.prototype.hasOwnProperty.call(data, \'started\')') &&
		newCard.includes('const hasReportProgress = $derived.by('),
	'маркер Р не должен появляться от простого открытия/закрытия карточки'
);
check(
	'Галерея: «Переснять» принудительно снимает новое фото',
	newCard.includes('takeTagPhoto(tag, true)') &&
		newCard.includes('job.force || (photoStillNeeded(job.tag)') &&
		/async function retakePhoto[\s\S]*?galleryOpen = false;[\s\S]*?galleryIdx = null;/.test(newCard),
	'пересъёмка не должна блокироваться уже существующим фото и камерой под галереей'
);
check(
	'Сезонное использование: бар, фото, норматив из work_catalog, без акта, остаётся в работе',
	newCard.includes('setSeasonal') &&
		newCard.includes('Сезонное использование') &&
		newCard.includes("outcome === 'seasonal'") &&
		newCard.includes('seasonalNorm = $state(5)') &&
		newCard.includes('seasonalNormPlanned = $state(5)') &&
		newCard.includes("task?.task_type === 'Плановый' ? seasonalNormPlanned : seasonalNorm") &&
		mobileApiServer.includes("kind = 'replacement' AND detail = :detail") &&
		mobileApiServer.includes('"seasonal_norm": seasonal_norm') &&
		mobileApiServer.includes('"seasonal_norm_planned": seasonal_norm_planned') &&
		newCard.includes("result: isSeasonal ? 'сезонное использование'") &&
		newCard.includes("status: closesAsDone ? 'выполнено' : 'в работе'") &&
		newCard.includes("if (outcome === 'seasonal') return '';"),
	'сезонный норматив должен приходить из work_catalog через sync, а не быть hardcode в карточке'
);
check(
	'Сезонный тариф: миграция в work_catalog',
	seasonalMigration.includes("DETAIL = 'Сезонное использование'") &&
		seasonalMigration.includes("kind='replacement'") &&
		seasonalMigration.includes('NORM = 5') &&
		seasonalMigration.includes('PLANNED = 5') &&
		seasonalMigration.includes('INSERT INTO work_catalog'),
	'для prod mytra.db нужна идемпотентная вставка замещающего тарифа'
);
check(
	'Отчёт: только уцелевшие плашки, отменённые плашки вычищаются',
	newCard.includes("...(bypass ? { bypass: 'да' } : {})") &&
		!newCard.includes("bypass: bypass ? 'да' : 'нет'") &&
		newCard.includes("...(!noDamage ? { no_damage: 'нет' } : {})") &&
		newCard.includes("...(!sealsOk ? { seals_ok: 'нет' } : {})") &&
		newCard.includes('sealReasons = [];') &&
		newCard.includes('denyReasons = [];') &&
		newCard.includes('inOperationTouched = !v;') &&
		newCard.includes('domesticTouched = !v;'),
	'нельзя отправлять в отчёт отменённые/дефолтные плашки и причины'
);
check(
	'Календарь: день сразу показывает выполненные без недопуска/сезонников',
	calendarPage.includes("selectedDay = c.key;") &&
		!calendarPage.includes('showDayList') &&
		!calendarPage.includes('Посмотреть отчёты') &&
		!calendarPage.includes('Успешных:') &&
		calendarPage.includes("d.result === 'успешно'") &&
		doneCache.includes("result !== 'успешно'"),
	'в календаре не должно быть промежуточной кнопки/статов; список дня показывается сразу'
);

check(
	'Объект не найден закрывает задание как выполненное',
	newCard.includes("const closesAsDone = outcome === 'ready' || (isImpossible && (!present || highPu))") &&
		newCard.includes("if (closesAsDone) addDoneTask") &&
		oldCard.includes("if (report.object_present === 'нет') return 'успешно'"),
	'«Объект отсутствует» и «ПУ на высоте» должны иметь status=выполнено/result=успешно, остальные недопуски — в работе'
);
check(
	'Сезонное использование в диалоге — без фиолетовой заливки и кнопки Готово',
	newCard.includes("seasonal ? 'border-red-300 bg-red-50 text-slate-900'") &&
		!newCard.includes('{#if isFl && seasonal}'),
	'сезонный бар должен выглядеть и закрываться как остальные причины диалога'
);
check(
	'Нижний таббар: без дублирующего env(safe-area)',
	tasksPage.includes('padding-bottom: calc(0.5rem + var(--safe-area-inset-bottom, 0px))') &&
		!tasksPage.includes('env(safe-area-inset-bottom'),
	'таббар должен использовать только CSS-переменную Capacitor, иначе на Android 10 отступ удваивается'
);
check(
	'Android: edge-to-edge включён, верхние панели учитывают safe-area',
	mainActivity.includes('EdgeToEdge.enable(this)') &&
		mobileLayout.includes('padding-top: calc(22px + var(--safe-area-inset-top, 0px))') &&
		tasksPage.includes('padding-top: calc(22px + var(--safe-area-inset-top, 0px))'),
	'без EdgeToEdge SystemBars на WebView >=140 дублирует нижний safe-area; верхние панели должны учитывать inset'
);
check(
	'Галереи: по одному последнему фото на caption, без всех пересъёмок',
	photoGallery.includes('latestPhotosByCaption') &&
		rksExecution.includes('latestPhotosByCaption(await fetchRksTaskPhotos') &&
		ownExecution.includes('latestPhotosByCaption(await fetchRksTaskPhotos') &&
		reportPage.includes('latestPhotosByCaption(') &&
		reportPage.includes('visiblePhotos.length') &&
		reportPage.includes('photoSrc[visiblePhotos[photoIndex].id]'),
	'галереи должны показывать только последний кадр каждого слота и использовать его в просмотрщике'
);
check(
	'Балансы: mobnuis, фильтр акт/users, дедуп по ЭО+дате, загрузка только админ, А/М/Б',
	balancesService.includes('CREATE TABLE IF NOT EXISTS mobnuis') &&
		balancesService.includes('WORK_REPORT_MAP') &&
		balancesService.includes('COEXECUTOR_REQUIRED_WORKS') &&
		balancesService.includes('ALCOR_TITLE') &&
		balancesService.includes('REGION_BY_DEPARTMENT') &&
		balancesService.includes('_apply_region_fallbacks') &&
		balancesService.includes('Акт недопуска') &&
		balancesService.includes('read_work_norms') &&
		balancesService.includes('read_workers') &&
		balancesService.includes('_match_user') &&
		balancesService.includes('_merge_duplicates') &&
		balancesService.includes('meter_number') &&
		balancesService.includes('tu_code') &&
		balancesService.includes('merge_balances') &&
		balancesService.includes('reported_duplicates') &&
		balancesService.includes('region_from(None, address)') &&
		balancesService.includes('ALTER TABLE mobnuis DROP COLUMN eo_code') &&
		balancesRouter.includes('/balances/upload') &&
		balancesRouter.includes('/balances/report') &&
		balancesRouter.includes('/balances/co-executor') &&
		balancesRouter.includes('user.effective_role != "администратор"') &&
		balancesRouter.includes('reestr_number = :rn') &&
		balancesRouter.includes('merge_balances') &&
		balancesNav.includes("label: 'Балансы'") &&
		balancesNav.includes("label: 'Алькор'") &&
		balancesUpload.includes('uploadBalances') &&
		balancesUpload.includes('rows_inserted') &&
		balancesPage.includes('createBalanceReestr') &&
		balancesPage.includes('sendBalancesToReport') &&
		balancesPage.includes('fetchFinReportPeriods') &&
		balancesPage.includes('setBalanceCoexecutor') &&
		balancesPage.includes('resetFilters') &&
		balancesList.includes('balanceReestrUrl'),
	'новый раздел Балансы должен сохранять фильтр по users, мердж дублей и отдельную загрузку админом'
);
check(
	'Балансы: статус по реестру и разногласия по id строки',
	balancesService.includes('ALTER TABLE mobnuis ADD COLUMN status TEXT') &&
		balancesService.includes('status = CASE') &&
		balancesService.includes("'Отправлено'") &&
		balancesRouter.includes("status = 'Отправлено'") &&
		balancesRouter.includes("status = 'Выполнено'") &&
		finReportMytrago.includes("status = 'Выполнено'") &&
		finReportMytrago.includes('FROM mobnuis WHERE id = :id') &&
		!finReportMytrago.includes('FROM mobnuis WHERE eo_number'),
	'статус Балансов должен синхронизироваться с реестром, а разногласия — искать строку по id, не по ЭО'
);
check(
	'Балансы: загружаются «Плановая дата выполнения задания» и субъект ФЛ/ЮЛ',
	balancesService.includes('"planned_date": "Плановая дата выполнения задания"') &&
		balancesService.includes('"fl_yul": "Субъект (физическое /юридическое лицо)"') &&
		balancesService.includes('"planned_date": _date_iso(value("planned_date"))') &&
		balancesService.includes('"fl_yul": subject') &&
		balancesService.includes('ALTER TABLE mobnuis ADD COLUMN planned_date TEXT') &&
		balancesService.includes('ALTER TABLE mobnuis ADD COLUMN fl_yul TEXT') &&
		balancesPlannedMigration.includes('Плановая дата выполнения задания') &&
		balancesPlannedMigration.includes('Субъект (физическое /юридическое лицо)') &&
		balancesPlannedMigration.includes('source_row') &&
		balancesPlannedMigration.includes('--apply'),
	'плановая дата и субъект ФЛ/ЮЛ должны читаться из Excel, попадать в mobnuis и бэкфилиться миграцией'
);
check(
	'Балансы: списки исполнителей/отделений полные из линейных работников без role-фильтра',
	!balancesService.includes('AND role IS NOT NULL') &&
		balancesService.includes("SELECT full_name, dept, position FROM users") &&
		balancesRouter.includes('workers = await read_workers(session)') &&
		balancesRouter.includes('w["full_name"] for w in workers') &&
		balancesRouter.includes('w["dept"] for w in workers'),
	'списки Балансов должны включать всех линейных работников (включая role=NULL), сохраняя фильтры видимости'
);
check(
	'РКС/MytraGo: «Вид работ в отчёте» — work_catalog.short',
	mobileApiServer.includes('normalize_report_work_type') &&
		rksRouter.includes('normalize_report_work_type') &&
		ownRouter.includes('normalize_report_work_type') &&
		reportWorktypeMigration.includes('normalize_report_work_type'),
	'все отчёты и старые данные должны нормализоваться в work_catalog.short'
);
check(
	'Отчёты: единый Финотчёт (Алькор + MytraGo + РКС + Балансы)',
	finReportOldPage.includes('downloadFinReportAlkor') &&
		finReportOldPage.includes('Дополнить РКС') &&
		finReportOldPage.includes('data.cost_rks') &&
		finReportOldPage.includes('{#each cards as c') &&
		finReportOldPage.includes('aria-busy={forming}') &&
		finReportOldPage.includes('animate-spin') &&
		!finReportOldPage.includes('disabled={downloading || !canForm}') &&
		finReportOldRouter.includes('build_mytrago_fin') &&
		finReportOldRouter.includes('fetch_mytrago_rows') &&
		finReportOldRouter.includes('archive_new_sources_to_story') &&
		finReportMytrago.includes("status IN ('Выполнено', 'Отправлено')") &&
		finReportMytrago.includes('FROM rks_task t') &&
		finReportMytrago.includes('FROM mobnuis') &&
		finReportMytrago.includes('build_alkor_format_xlsx') &&
		finReportMytrago.includes('"Источник", "Номер ЭО", "Тип ПУ", "Номер ПУ"') &&
		finReportMytrago.includes('row.get("meter_type")') &&
		finReportMytrago.includes('row.get("meter_number")') &&
		finReportMytrago.includes('o.meter_model AS meter_type') &&
		finReportMytrago.includes('p.phase AS meter_type') &&
		finReportMytrago.includes('o.meter_serial AS meter_number') &&
		finReportMytrago.includes('p.meter_serial AS meter_number') &&
		finReportMytrago.includes('A1:K') &&
		finReportAlkor.includes('meter_serial_number_1') &&
		finReportAlkor.includes('meter_type_1') &&
		finReportMytrago.includes('без 1С') &&
		finReportAlkor.includes('unified_report_filename') &&
		finReportAlkor.includes('download_alkor_period') &&
		finReportOldRouter.includes('/fin-report/alkor/download') &&
		!mytragoPage.includes('MytragoFinReport') &&
		archiveService.includes('archive_new_sources_to_story'),
	'финотчёт должен быть один, включать все четыре источника и уметь архивировать их'
);
check(
	'Дубли отчёта: маркер, очистка реестра/отчёта и запрет повторного включения',
	reportDuplicatesMigration.includes('Дубль отчёта, оригинал') &&
		reportDuplicatesMigration.includes("task_report = 'Дубль отчёта'") &&
		reportDuplicatesMigration.includes("report = NULL") &&
		reportDuplicatesMigration.includes('_build_groups') &&
		reportDuplicatesMigration.includes('_equal_norm_inside_source') &&
		reportDuplicatesMigration.includes('_same_norm_date_tie') &&
		reportDuplicatesMigration.includes('all_fl') &&
		reportDuplicatesMigration.includes('более свежей плановой датой') &&
		reportDuplicatesMigration.includes('Алькор — только по совпадению') &&
		finReportMytrago.includes('duplicate_of') &&
		balancesService.includes('duplicate_of') &&
		rksUploadsService.includes('duplicate_of'),
	'дубли должны помечаться и исключаться из новых реестров/отчётов'
);
check(
	'РКС: тэги, фильтр и автотэги МПИ/Неопрос',
	rksUploadsService.includes('def _auto_tags') &&
		rksUploadsService.includes('МПИ') &&
		rksUploadsService.includes('Неопрос') &&
		rksRouter.includes('"tag": ", ".join(row_tags)') &&
		rksExecution.includes('tagFilter') &&
		rksExecution.includes('Все теги') &&
		rksExecution.includes("{ key: 'tag', label: 'Тэг' }"),
	'тэги должны быть в раскрытии/тулбаре, а МПИ/Неопрос — ставиться автоматически при загрузке'
);
check(
	'РКС ФЛ: повтор по ЭО обновляет активное задание и ПУ, 30-дневный повтор — в отчёт',
	rksUploadsService.includes('FL_REPEAT_WINDOW_DAYS') &&
		rksUploadsService.includes('Для ФЛ надёжный маркер') &&
		rksUploadsService.includes('fl_yul == FL_FORMAT and active_rows') &&
		rksUploadsService.includes('Смотрите выполнение за'),
	'для ФЛ активный дубль ищется по ЭО, ПУ обновляется, а выполненное менее 30 дней не пересоздаётся'
);
check(
	'РКС: кнопки показаний ФЛ/ЮЛ и выгрузка ЮЛ',
	rksExecution.includes('Скачать показания ФЛ') &&
		rksExecution.includes('Скачать показания ЮЛ') &&
		rksUploadRouter.includes('/rks/uploads/readings-ul') &&
		rksUploadRouter.includes("c.fl_yul = 'ФЛ'") &&
		rksUploadRouter.includes('COALESCE(r.done_day, t.work_date) BETWEEN :date_from AND :date_to') &&
		rksUlReadings.includes('fetch_rks_ul_readings') &&
		rksUlReadings.includes('transformation_coefficient'),
	'в РКС должны быть отдельные кнопки ФЛ/ЮЛ, а ЮЛ — строить форму по шаблону'
);
check(
	'РКС: коэффициент трансформации хранится у точки учёта',
	mobileApiServer.includes('transformation_coefficient') &&
		rksCoeffMigration.includes('ADD COLUMN transformation_coefficient') &&
		rksCoeffMigration.includes('instrumental_coefficient'),
	'Ктт нужно сохранять в rks_consumer_point.transformation_coefficient и переносить из отчётов'
);
check(
	'Назначение не сбрасывает статус задания с отчётом или реестром',
	ownRouter.includes('_own_status_after_report_sql') &&
		!ownRouter.includes("UPDATE owntask SET assignee = NULL, status = 'Назначено'") &&
		mobileApiServer.includes('reestr_number, work_type, task_type, phase') &&
		mobileApiServer.includes('own_task["reestr_number"]'),
	'статус owntask должен вычисляться по реестру и последнему отчёту, а поздний отчёт — блокироваться реестром'
);
check(
	'РКС: полное удаление задания — только администратор, через предупреждение',
	rksRouter.includes('@delete("/rks/tasks/{task_number:str}"') &&
		rksRouter.includes('user.effective_role != "администратор"') &&
		rksExecution.includes('deleteRksTask') &&
		rksExecution.includes('Удалить задание') &&
		rksExecution.includes('isAdmin') &&
		rollbackService.includes('async def delete_rks_task'),
	'кнопка «Удалить» должна быть в раскрытии строки, только у администратора, с подтверждением'
);
check(
	'История РКС: отмена загрузки удаляет задания кроме Выполнено/Отправлено, вместо Excel',
	rksUploadsService.includes('async def cancel_rks_upload') &&
		rksUploadsService.includes('not in COMPLETED_STATUSES') &&
		rksUploadRouter.includes('/rks/uploads/{upload_id:int}/cancel') &&
		rksRegistrationPage.includes('cancelRksUpload') &&
		rksRegistrationPage.includes('rksExportUrl(item.id)') === false,
	'в истории регистрации не должно быть Excel; отмена должна удалять только незавершённые задания'
);
check(
	'РКС ЮЛ: несколько ПУ по одному договору/адресу не схлопываются в одну строку',
	rksUploadsService.includes('def _pu_key') &&
		rksUploadsService.includes('p.meter_serial, p.meter_model') &&
		rksUploadsService.includes('_pu_key(row["meter_serial"], row["meter_model"])') &&
		rksUploadsService.includes('_pu_key(row["meter_serial"], row["meter_model"]) == raw_pu_key'),
	'поиск активного дубля должен учитывать серийник/модель ПУ, а не только адрес и вид работ'
);
check(
	'Откат выполненного/отправленного задания в Создано с очисткой отчёта и фото',
	rollbackService.includes("DELETE FROM rks_mobile_reports") &&
		rollbackService.includes("DELETE FROM rks_mobile_photos") &&
		rollbackService.includes("status = 'Создано'") &&
		rksRouter.includes('/rks/execution/rollback') &&
		ownRouter.includes('/owntask/execution/rollback') &&
		rksExecution.includes('rollbackRksTask') &&
		ownExecution.includes('rollbackOwnTask'),
	'сервер и обе админки должны поддерживать откат задания в Создано'
);
check(
	'Замена вида работ в РКС/Mytrago: work_catalog РЛЭ, норматив и соисполнитель',
	rksRouter.includes('report_work_options') &&
		ownRouter.includes('report_work_options') &&
		rksRouter.includes('report_norm_for_work') &&
		ownRouter.includes('report_norm_for_work') &&
		rksRouter.includes('report_norm_for_no_execution') &&
		ownRouter.includes('report_norm_for_no_execution') &&
		rksRouter.includes('NO_EXECUTION') && ownRouter.includes('NO_EXECUTION') &&
		ownRouter.includes('api_own_task_report') &&
		rksExecution.includes('canReplaceWork') &&
		ownExecution.includes('canReplaceWork') &&
		rksExecution.includes('Заменить вид работ') &&
		ownExecution.includes('Заменить вид работ'),
	'в обеих админках должен быть список замены вида работ из work_catalog РЛЭ; отчёт, норматив и соисполнитель обновляются на сервере'
);
check(
	'Камера: auto_exp25_fast — 25 мс, авто-ISO, ROI-триггер и post-check',
	cameraKt.includes('autoExposureNs = 25_000_000L') &&
		cameraKt.includes('autoThreshold = 80.0') &&
		cameraKt.includes('autoPostcheckMin = 200.0') &&
		cameraKt.includes('autoClipGuard = 0.15') &&
		cameraKt.includes('applyManualExposure') &&
		cameraKt.includes('handleAutoFrame') &&
		cameraKt.includes('imageStats(file)'),
	'CameraStreamPlugin должен использовать быстрый auto-режим: 25 мс + авто-ISO, один финальный кадр и post-check'
);

let failed = 0;
for (const item of checks) {
	console.log(`${item.ok ? 'OK ' : 'FAIL'}  ${item.name}`);
	if (!item.ok) {
		failed++;
		console.log(`      ${item.hint}`);
	}
}
if (failed) {
	console.error(`\n${failed} regression guard(s) failed.`);
	process.exit(1);
}
console.log(`\nAll ${checks.length} mobile release guards passed.`);
