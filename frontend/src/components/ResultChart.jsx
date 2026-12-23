import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const COLORS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#14b8a6", "#64748b"];
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const shorten = (value) => {
  const text = String(value);
  return text.length > 14 ? `${text.slice(0, 13)}\u2026` : text;
};
const tickNumber = (value) => (typeof value === "number" ? compact.format(value) : value);

export default function ResultChart({ spec }) {
  return (
    <div className="h-80 w-full">
      <ResponsiveContainer width="100%" height="100%">
        {renderChart(spec)}
      </ResponsiveContainer>
    </div>
  );
}

function renderChart(spec) {
  if (spec.kind === "bar") {
    return (
      <BarChart data={spec.data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey={spec.xKey} tickFormatter={shorten} />
        <YAxis tickFormatter={tickNumber} />
        <Tooltip />
        {spec.yKeys.length > 1 && <Legend />}
        {spec.yKeys.map((key, i) => (
          <Bar key={key} dataKey={key} fill={COLORS[i % COLORS.length]} />
        ))}
      </BarChart>
    );
  }
  if (spec.kind === "line") {
    return (
      <LineChart data={spec.data}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey={spec.xKey} tickFormatter={shorten} />
        <YAxis tickFormatter={tickNumber} />
        <Tooltip />
        {spec.yKeys.length > 1 && <Legend />}
        {spec.yKeys.map((key, i) => (
          <Line key={key} type="monotone" dataKey={key} stroke={COLORS[i % COLORS.length]} dot={false} strokeWidth={2} />
        ))}
      </LineChart>
    );
  }
  if (spec.kind === "pie") {
    return (
      <PieChart>
        <Tooltip />
        <Legend />
        <Pie data={spec.data} dataKey={spec.valueKey} nameKey={spec.nameKey} outerRadius="80%" label>
          {spec.data.map((_, i) => (
            <Cell key={i} fill={COLORS[i % COLORS.length]} />
          ))}
        </Pie>
      </PieChart>
    );
  }
  return (
    <ScatterChart>
      <CartesianGrid strokeDasharray="3 3" />
      <XAxis type="number" dataKey={spec.xKey} name={spec.xKey} tickFormatter={tickNumber} />
      <YAxis type="number" dataKey={spec.yKey} name={spec.yKey} tickFormatter={tickNumber} />
      <Tooltip cursor={{ strokeDasharray: "3 3" }} />
      <Scatter data={spec.data} fill={COLORS[0]} />
    </ScatterChart>
  );
}