import { FileSource, PMTiles } from 'pmtiles';

// Один общий экземпляр пакета карты на всё SPA-сеанс: 24 МБ не грузим повторно.
let pack: Promise<PMTiles> | null = null;

export function loadMapPack(): Promise<PMTiles> {
	if (!pack) {
		pack = (async () => {
			const resp = await fetch('/maps/vsevolozhsky.pmtiles');
			if (!resp.ok) throw new Error('Не удалось загрузить карту района');
			const blob = await resp.blob();
			return new PMTiles(new FileSource(new File([blob], 'vsevolozhsky.pmtiles')));
		})().catch((e) => {
			pack = null;
			throw e;
		});
	}
	return pack;
}
