// Numbers and dates as the recap writes them.
const LOCALE = "en";
const whole = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const tenths = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 });

export const count = (n, one, many = one + "s") => `${whole.format(n)} ${n === 1 ? one : many}`;
export const number = (n) => (n < 10 ? tenths : whole).format(n);
export const percent = (share) => share > 0 && share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`;

// { figure: "214", unit: "hours" }, or minutes below an hour.
export function duration(seconds) {
  const hours = seconds / 3600;
  if (hours < 1) {
    const minutes = Math.round(seconds / 60);
    return { figure: whole.format(minutes), unit: minutes === 1 ? "minute" : "minutes" };
  }
  const figure = number(hours);
  return { figure, unit: figure === "1" ? "hour" : "hours" };
}
export const long = (seconds) => { const d = duration(seconds); return `${d.figure} ${d.unit}`; };
export const short = (seconds) => seconds == null ? "" : seconds < 3600
  ? `${Math.round(seconds / 60)} min` : `${number(seconds / 3600)} h`;

// Dates arrive as YYYY-MM-DD in the recap's own time zone, so they are read as UTC and kept there.
const day = (iso, options) =>
  new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", ...options }).format(new Date(`${iso}T00:00:00Z`));
export const dayMonth = (iso) => day(iso, { day: "numeric", month: "long" });
export const dayMonthYear = (iso) => day(iso, { day: "numeric", month: "long", year: "numeric" });
export const weekdayDayMonth = (iso) => day(iso, { weekday: "long", day: "numeric", month: "long" });
export const month = (n) => day(`2026-${String(n).padStart(2, "0")}-01`, { month: "long" });
export const weekday = (n) => day(`2026-06-0${n}`, { weekday: "long" }); // 1 June 2026 is a Monday

const clock = (hour) => [(hour + 11) % 12 + 1, hour % 24 < 12 ? "AM" : "PM"];
export function hourRange(hour) {
  const [from, a] = clock(hour), [to, b] = clock(hour + 1);
  return a === b ? `${from} to ${to} ${b}` : `${from} ${a} to ${to} ${b}`;
}
export const list = (items) =>
  new Intl.ListFormat(LOCALE, { type: "conjunction" }).format(items);
