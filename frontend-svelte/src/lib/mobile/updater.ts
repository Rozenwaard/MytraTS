import { registerPlugin } from '@capacitor/core';

export interface AppUpdaterPlugin {
	getVersion(): Promise<{ versionName: string; versionCode: number }>;
	install(options: { url: string; sha256?: string }): Promise<void>;
}

export const AppUpdater = registerPlugin<AppUpdaterPlugin>('AppUpdater');

export interface AppVersionInfo {
	versionName: string | null;
	versionCode: number;
	url?: string;
	sha256?: string;
	notes?: string;
	uploaded_at?: string;
	size?: number;
}
