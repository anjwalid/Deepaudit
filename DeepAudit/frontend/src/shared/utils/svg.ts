export const isSvg = (file: File) => file.type === "image/svg+xml" || /\.svg$/i.test(file.name);

/** Largeur et hauteur d'un SVG, lues dans viewBox puis dans width et height. */
export function svgSize(svg: Element): [number, number] {
  const box = (svg.getAttribute("viewBox") ?? "").trim().split(/[\s,]+/).map(Number);
  if (box.length === 4 && box[2] > 0 && box[3] > 0) return [box[2], box[3]];
  const [width, height] = ["width", "height"].map(name => Number.parseFloat(svg.getAttribute(name) ?? ""));
  return width > 0 && height > 0 ? [width, height] : [300, 150];
}

/**
 * Dessine le SVG dans une image PNG. Chargé comme image, un SVG n'exécute aucun script et ne lit rien sur le réseau :
 * le serveur ne reçoit que des pixels.
 */
export async function svgToPng(file: File, maxWidth: number, maxHeight: number): Promise<Blob> {
  const page = new DOMParser().parseFromString(await file.text(), "image/svg+xml");
  const svg = page.documentElement;
  if (svg.localName !== "svg" || page.querySelector("parsererror")) throw new Error("svg");
  const [width, height] = svgSize(svg);
  const scale = Math.min(maxWidth / width, maxHeight / height);
  const size = [width * scale, height * scale].map(value => Math.max(1, Math.round(value)));
  if (!svg.getAttribute("viewBox")) svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", String(size[0]));
  svg.setAttribute("height", String(size[1]));
  const bytes = new TextEncoder().encode(new XMLSerializer().serializeToString(page));
  const image = new Image();
  image.src = `data:image/svg+xml;base64,${btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(""))}`;
  await image.decode();
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = size;
  canvas.getContext("2d")!.drawImage(image, 0, 0, size[0], size[1]);
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("svg")), "image/png"));
}
