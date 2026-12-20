/** Must be imported before "cesium": tells Cesium where its static assets are served (vite.cesium.ts). */
(window as unknown as { CESIUM_BASE_URL: string }).CESIUM_BASE_URL = "/cesium/";
export {};
