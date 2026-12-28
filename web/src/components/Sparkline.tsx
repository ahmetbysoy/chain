type Props = {
  series: { a: (number | null)[]; b?: (number | null)[] };
  height?: number;
  colorA?: string;
  colorB?: string;
};

const norm = (vals: (number | null)[]) => {
  const nums = vals.filter((v): v is number => typeof v === "number" && isFinite(v));
  if (!nums.length) return { min: 0, max: 1 };
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  return { min, max: max === min ? min + 1 : max };
};

const path = (vals: (number | null)[], min: number, max: number, w: number, h: number) => {
  const n = vals.length;
  if (!n) return "";
  const px = (i: number) => (n === 1 ? w / 2 : (i / (n - 1)) * w);
  const py = (v: number) => h - ((v - min) / (max - min)) * (h - 4) - 2;
  let d = "";
  let started = false;
  vals.forEach((v, i) => {
    if (v == null || !isFinite(v)) return;
    d += `${started ? "L" : "M"}${px(i).toFixed(1)},${py(v).toFixed(1)}`;
    started = true;
  });
  return d;
};

export default function Sparkline({ series, height = 120, colorA = "#5eead4", colorB = "#94a3b8" }: Props) {
  const w = 640;
  const h = height;
  const all = [...series.a, ...(series.b ?? [])];
  const { min, max } = norm(all);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width="100%" height={h} preserveAspectRatio="none" role="img">
      {[0.25, 0.5, 0.75].map((f) => (
        <line key={f} x1={0} x2={w} y1={h * f} y2={h * f} stroke="rgba(148,163,184,0.14)" strokeWidth={1} />
      ))}
      {series.b && <path d={path(series.b, min, max, w, h)} fill="none" stroke={colorB} strokeWidth={1.4} />}
      <path d={path(series.a, min, max, w, h)} fill="none" stroke={colorA} strokeWidth={2} />
    </svg>
  );
}
