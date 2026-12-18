/** App-wide toaster (rendered once in <App/>; React 18 safe — no ReactDOM.render). */
import type { Intent, OverlayToaster } from "@blueprintjs/core";
import type { IconName } from "@blueprintjs/icons";

let toaster: OverlayToaster | null = null;

export function setToaster(t: OverlayToaster | null) {
  toaster = t;
}

export function toast(message: string, intent: Intent = "primary", icon?: IconName, timeout = 4500) {
  if (!toaster) {
    console.info(`[toast:${intent}] ${message}`);
    return;
  }
  toaster.show({ message, intent, icon, timeout });
}

export const toastError = (message: string) => toast(message, "danger", "error", 7000);
export const toastSuccess = (message: string) => toast(message, "success", "tick");
export const toastWarn = (message: string) => toast(message, "warning", "warning-sign", 6000);
