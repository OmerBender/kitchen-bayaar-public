const TZ = "Asia/Jerusalem";

function parts(iso: string) {
  const p = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
    .formatToParts(new Date(iso))
    .reduce<Record<string, string>>((acc, x) => ((acc[x.type] = x.value), acc), {});
  return p;
}

/** Israeli style: 01/11/2026 09:45 */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(iso);
  return `${p.day}/${p.month}/${p.year} ${p.hour}:${p.minute}`;
}
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(iso);
  return `${p.hour}:${p.minute}`;
}
export function fmtDay(iso: string | null | undefined): string {
  return iso ? new Intl.DateTimeFormat("he-IL", { timeZone: TZ, weekday: "long", day: "numeric", month: "long" }).format(new Date(iso)) : "—";
}
export function isToday(iso: string | null | undefined): boolean {
  if (!iso) return false;
  const f = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });
  return f.format(new Date(iso)) === f.format(new Date());
}
export function signed(n: number): string {
  return n > 0 ? `+${n}` : `${n}`;
}
