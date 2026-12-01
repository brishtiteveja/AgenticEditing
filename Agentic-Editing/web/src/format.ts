/** Timecode to a tenth of a second: 01:02.3, or 1:01:02.3 past the hour. */
export function tc(t: number): string {
  const r = Math.max(0, Math.round(t * 10) / 10);
  const h = Math.floor(r / 3600);
  const m = Math.floor((r - h * 3600) / 60);
  const s = r - h * 3600 - m * 60;
  const ss = s.toFixed(1).padStart(4, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${String(m).padStart(2, "0")}:${ss}`;
}

/** Whole seconds for ruler labels: 0:05, 1:30, 1:02:00. */
export function clock(t: number): string {
  const r = Math.max(0, Math.round(t));
  const h = Math.floor(r / 3600);
  const m = Math.floor((r - h * 3600) / 60);
  const s = String(r % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

export const secs = (t: number) => `${t.toFixed(1)} s`;

export function size(bytes: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let n = bytes;
  let i = 0;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i += 1;
  }
  return `${n.toFixed(n >= 10 || i === 0 ? 0 : 1)} ${units[i]}`;
}
