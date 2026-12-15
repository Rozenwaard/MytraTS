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
	newCard.includes('enqueueReport(payload)') && newCard.includes('function clearProgress()'),
	'new card submitReport должен ставить сетевую ошибку/офлайн в enqueueReport и чистить прогресс'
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
