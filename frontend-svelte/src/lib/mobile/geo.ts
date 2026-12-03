import { latLngToCell } from 'h3-js';

export interface GeoResult {
	lat: number;
	lng: number;
	h3_res12: string;
	satellites: number | null;
	is_mock: number;
}

let cached: { geo: GeoResult | null; ts: number } | null = null;
let pending: Promise<GeoResult | null> | null = null;

export function warmPosition(): void {
	void getPosition();
}

// Геопозиция + h3 (res12). В браузере число спутников недоступно → null (в Capacitor заполним нативно).
export function getPosition(): Promise<GeoResult | null> {
	if (cached && Date.now() - cached.ts < 180000) return Promise.resolve(cached.geo);
	if (pending) return pending;
	pending = new Promise((resolve) => {
		if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
			cached = { geo: null, ts: Date.now() };
			pending = null;
			resolve(null);
			return;
		}
		navigator.geolocation.getCurrentPosition(
			(pos) => {
				const lat = +pos.coords.latitude.toFixed(7);
				const lng = +pos.coords.longitude.toFixed(7);
				let h3_res12 = '';
				try {
					h3_res12 = latLngToCell(lat, lng, 12);
				} catch {
					/* невалидные координаты */
				}
				const geo = { lat, lng, h3_res12, satellites: null, is_mock: 0 };
				cached = { geo, ts: Date.now() };
				pending = null;
				resolve(geo);
			},
			() => {
				cached = { geo: null, ts: Date.now() };
				pending = null;
				resolve(null);
			},
			{ enableHighAccuracy: true, timeout: 4000, maximumAge: 120000 }
		);
	});
	return pending;
}

