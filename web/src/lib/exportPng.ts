/** High-resolution PNG export of any DOM node (charts, tables, panels) for slides and the CONOPS. */
import { toPng } from "html-to-image";

export async function nodeToPng(node: HTMLElement, scale = 2, background = "#11151a"): Promise<string> {
  return toPng(node, {
    pixelRatio: scale,
    backgroundColor: background,
    cacheBust: true,
    // skip interactive chrome marked as not-for-export (buttons, menus)
    filter: (n) => !(n instanceof HTMLElement && n.dataset && n.dataset.noExport === "1"),
  });
}

export function slug(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "figure";
}

export async function downloadNodePng(node: HTMLElement, name: string, scale = 2): Promise<void> {
  const url = await nodeToPng(node, scale);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${slug(name)}@${scale}x.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}
