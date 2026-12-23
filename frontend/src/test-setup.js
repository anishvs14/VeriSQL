// jsdom has no ResizeObserver, which Recharts' ResponsiveContainer needs. Real browsers do.
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};