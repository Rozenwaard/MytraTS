import { Capacitor, CapacitorHttp } from '@capacitor/core';
import { getToken } from './auth.svelte';
import { mobileApiUrl } from './client';

export interface UploadedPhoto {
	sha256: string;
	id?: number;
	url?: string;
}

function parseResponseData(data: unknown): Record<string, unknown> {
	if (data && typeof data === 'object') return data as Record<string, unknown>;
	if (typeof data === 'string') {
		try {
			return JSON.parse(data) as Record<string, unknown>;
		} catch {
			return {};
		}
	}
	return {};
}

function blobToBase64(blob: Blob): Promise<string> {
	return new Promise((resolve, reject) => {
		const reader = new FileReader();
		reader.onerror = () => reject(reader.error ?? new Error('Не удалось прочитать фото'));
		reader.onload = () => {
			const result = String(reader.result ?? '');
			const comma = result.indexOf(',');
			resolve(comma >= 0 ? result.slice(comma + 1) : result);
		};
		reader.readAsDataURL(blob);
	});
}

// Нативный multipart через CapacitorHttp. Обычный fetch+FormData в WebView
// не работает/зависает до таймаута — из-за этого каждая фото-точка ждала 2 минуты.
export async function uploadPhotoBlob(
	clientOpId: string,
	taskNumber: string,
	blob: Blob,
	photoType: string,
	caption = ''
): Promise<UploadedPhoto> {
	if (typeof navigator !== 'undefined' && navigator.onLine === false) {
		throw new Error('Нет сети');
	}
	const token = getToken();
	const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
	const ext = blob.type === 'image/webp' ? 'webp' : 'jpg';

	if (Capacitor.isNativePlatform()) {
		const base64 = await blobToBase64(blob);
		const data: Array<Record<string, unknown>> = [
			{ key: 'client_op_id', value: clientOpId, type: 'string' },
			{ key: 'task_number', value: taskNumber, type: 'string' },
			{ key: 'photo_type', value: photoType, type: 'string' }
		];
		if (caption) data.push({ key: 'caption', value: caption, type: 'string' });
		data.push({
			key: 'file',
			value: base64,
			type: 'base64File',
			contentType: blob.type || 'image/jpeg',
			fileName: `photo.${ext}`
		});

		const res = await CapacitorHttp.request({
			method: 'POST',
			url: mobileApiUrl('/api/m/1/photos'),
			headers: { ...authHeaders, 'Content-Type': 'multipart/form-data' },
			data,
			dataType: 'formData',
			connectTimeout: 15000,
			readTimeout: 60000,
			responseType: 'json'
		});
		const body = parseResponseData(res.data);
		if (res.status >= 400) {
			throw new Error(String(body.error ?? `HTTP ${res.status}`));
		}
		return {
			sha256: String(body.sha256 ?? ''),
			id: typeof body.id === 'number' ? body.id : undefined,
			url: typeof body.url === 'string' ? body.url : undefined
		};
	}

	const form = new FormData();
	form.append('client_op_id', clientOpId);
	form.append('task_number', taskNumber);
	form.append('photo_type', photoType);
	if (caption) form.append('caption', caption);
	form.append('file', blob, `photo.${ext}`);
	const res = await fetch(mobileApiUrl('/api/m/1/photos'), {
		method: 'POST',
		headers: authHeaders,
		body: form
	});
	if (!res.ok) {
		const body = (await res.json().catch(() => ({}))) as { error?: string };
		throw new Error(body.error ?? 'Ошибка загрузки фото');
	}
	return (await res.json()) as UploadedPhoto;
}

// Получить фото с сервера в виде blob-URL. На нативке — через CapacitorHttp,
// потому что fetch к http-API из WebView может не работать.
export async function fetchPhotoBlobUrl(photoPath: string): Promise<string> {
	const token = getToken();
	if (Capacitor.isNativePlatform()) {
		const res = await CapacitorHttp.request({
			method: 'GET',
			url: mobileApiUrl(photoPath),
			headers: token ? { Authorization: `Bearer ${token}` } : {},
			responseType: 'blob',
			connectTimeout: 15000,
			readTimeout: 60000
		});
		if (res.status >= 400) throw new Error(`HTTP ${res.status}`);
		const base64 = String(res.data ?? '').replace(/\s+/g, '');
		const binary = atob(base64);
		const bytes = new Uint8Array(binary.length);
		for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
		const headers = (res.headers ?? {}) as Record<string, string>;
		const type = headers['Content-Type'] ?? headers['content-type'] ?? 'image/jpeg';
		return URL.createObjectURL(new Blob([bytes], { type }));
	}
	const res = await fetch(`${mobileApiUrl(photoPath)}?token=${encodeURIComponent(token ?? '')}`);
	if (!res.ok) throw new Error(`HTTP ${res.status}`);
	return URL.createObjectURL(await res.blob());
}
