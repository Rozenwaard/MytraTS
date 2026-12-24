// Capacitor — нативный shell для мобильного контура РКС (/m/*).
// Установка (на машине с Android Studio):
//   bun add @capacitor/core @capacitor/cli
//   bun add -D @capacitor/android
//   bun add @capacitor/geolocation @capacitor/camera @capacitor/preferences
//   npx cap add android && npx cap sync
// В dev Capacitor грузит веб с dev-сервера (раскомментируй server.url под свой IP).
const config = {
	appId: 'ru.mytra.rks',
	appName: 'MytraGo',
	webDir: 'build',
	android: {
		allowMixedContent: true
	},
	// server: { url: 'http://192.168.1.10:5174', cleartext: true },
	plugins: {
		CapacitorGeolocation: {},
		CapacitorCamera: {},
		CapacitorPreferences: {},
		// Safe-area отдаём в WebView только через CSS-переменную Capacitor.
		// Fallback env(safe-area-inset-bottom) на части Android-устройств дублирует
		// системный отступ и поднимает нижний таббар слишком высоко.
		SystemBars: { insetsHandling: 'css' }
	}
};

export default config;
