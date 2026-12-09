// 숫자와 시각을 화면에 보여줄 글자로 바꿈. 데이터 시각은 모두 UTC입니다.

export function ms(time: string): number {
  return Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(time) ? time : time.replace(" ", "T") + "Z");
}

const two = (n: number) => String(n).padStart(2, "0");

/** 시각을 UTC 기준으로. pattern 예: "YYYY-MM-DD HH:mm", "MM-DD HH:mm", "HH:mm:ss" */
export function fmt(time: string | number | null | undefined, pattern = "YYYY-MM-DD HH:mm"): string {
  if (time === null || time === undefined || time === "") return "–";
  const d = new Date(typeof time === "number" ? time : ms(time));
  if (Number.isNaN(d.getTime())) return "–";
  return pattern
    .replace("YYYY", String(d.getUTCFullYear()))
    .replace("MM", two(d.getUTCMonth() + 1))
    .replace("DD", two(d.getUTCDate()))
    .replace("HH", two(d.getUTCHours()))
    .replace("mm", two(d.getUTCMinutes()))
    .replace("ss", two(d.getUTCSeconds()));
}

export function pct(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined || Number.isNaN(value) ? "–" : `${(value * 100).toFixed(digits)}%`;
}

export function num(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : value.toLocaleString("ko-KR");
}

/** 유효숫자 4자리 (단위를 모르는 지표 값에 사용) */
export function sig(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : Number(value.toPrecision(4)).toLocaleString("ko-KR");
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
