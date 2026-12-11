export function localDate(date = new Date()): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
export function monday(date = new Date()): string {
  const value = new Date(date);
  value.setDate(value.getDate() - ((value.getDay() + 6) % 7));
  return localDate(value);
}
export function isMonday(value: string): boolean {
  const date = new Date(`${value}T12:00:00`);
  return (
    Number.isFinite(date.getTime()) &&
    localDate(date) === value &&
    date.getDay() === 1
  );
}
export function weeksAgo(count: number): string {
  const date = new Date();
  date.setDate(date.getDate() - count * 7);
  return monday(date);
}
