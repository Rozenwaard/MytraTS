# Mytra PhotoTest — отдельный APK-полигон для фото

Не часть MytraGo. Отдельный пакет `ru.mytra.phototest`, не требует привязки и не отправляет данные на сервер.

## Что делает

Для каждого объекта/сценария доступны микро-варианты `auto_exp25_fast` 2.0:

- `auto_exp25_fast` — базовый: порог 80, min-wait 400 мс, таймаут 1.8 с, peak-fallback 400 мс;
- `auto_exp25_fast_t60` — порог 60, min-wait 300 мс, таймаут 1.5 с, peak-fallback 300 мс;
- `auto_exp25_fast_t100` — порог 100, min-wait 500 мс, таймаут 2.0 с, peak-fallback 400 мс;
- `auto_exp25_fast_center` — базовый + центральный AF;
- `auto_exp25_fast_iso70` — базовый + целевой meanY 70–190 (ISO поднимается раньше).

Все варианты используют выдержку 25 мс + авто-ISO, авто-профиль dark/normal/bright, clipping guard 0.15 и post-check 200.

Авто-профиль: dark при meanY < 55, bright при meanY > 175 или `clipHigh > 0.10`, иначе normal. В bright эффективная выдержка сокращается до 12.5 мс. Профиль и фактическая выдержка пишутся в meta (`lightingProfile`, `lightingProfileChanges`, `effectiveExposureNs`).

Peak-fallback: если после soft-таймаута порог не достигнут, снимок делается не сразу, а когда score снова достигает `0.85 * maxSeen`; если за 600 мс этого не произошло — жёсткий timeout. В meta пишутся `peakMaxScore`, `peakMaxAtMs`, `torchEnabledAtMs`, `exposureCapNs`, `isoMin`, `isoMax`, `isoFinal`, `isoAdjustments`, `isoSamples`. Авто-ISO: при 25 мс ISO меняется шагом ×1.5 при meanY < 55 и ×0.7 при meanY > 170, с шагом 250 мс. Финальный post-check остаётся независимым: минимум 200, `meanY` 15–240 и новый clipping guard `clippedHigh < 0.15`; дополнительно пишутся `std`, `scorePerStd`, `scorePerStd2`.

В auto-режиме анализируется только `Y`-плоскость `ImageAnalysis`, центральная ROI 300×300.
«2–3 кадра» в подписи — это **подтверждающие кадры анализа**, а не отдельные снимки. Финальный `ImageCapture` всегда один.
Чекбокс **«Стоп по движению (акселерометр/гироскоп)»** включает дополнительный motion-gate; без него пишутся только метрики движения. В meta: `motionGateEnabled`, `motionAvailable`, `motionActiveAtTrigger`, `motionAccelAtTrigger`, `motionGyroAtTrigger` и `moving` у каждого сэмпла.
Как только score выше порога нужное число кадров подряд — снимается **один** финальный кадр. После него считается post-check (тот же ROI-лапласиан и яркость) и пишется `retakeSuggested`.
Финальный post-check отвязан от preview-порога: с версии 1.6 минимальный score — **200** (`postcheck.minScore`).

Сохраняются **raw JPEG в полном разрешении сенсора** (без watermark и оранжевой юбки) и `meta.json`:
устройство, Android, объект, сценарий, режим, параметры автоспуска, тайминги, score/яркость/движение каждого сэмпла, финальный кадр и post-check.

## Как снять

1. Заполни «Объект» и «Сценарий».
2. Нажимай нужные режимы по очереди; в превью — «Снять».
3. Для 2–3 объектов повтори; режимы можно снимать в любом порядке.
4. После тестов нажми **«Экспортировать ZIP»**.

ZIP сохраняется в:

```
/sdcard/Download/MytraPhotoTest/mytra-photo-test-<дата-время>.zip
```

Передать на ноутбук:

- по USB (MTP) — скопировать ZIP из Download;
- либо через ADB:

```powershell
adb pull /sdcard/Download/MytraPhotoTest
```

## Разрешение

Raw сохраняется в максимальном разрешении `ImageCapture`; сравнение 2560 / 3200 / 3840 / full можно сделать
офлайн из одного raw-файла, без повторной съёмки.
