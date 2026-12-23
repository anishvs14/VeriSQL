import { useRef, useState } from "react";
import { describeError, uploadDataset } from "../lib/api.js";

export default function DatasetPicker({ datasets, selectedId, onSelect, onUploaded }) {
  const fileInput = useRef(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const selected = datasets.find((d) => d.dataset_id === selectedId);

  async function handleFile(event) {
    const file = event.target.files?.[0];
    event.target.value = ""; // allow choosing the same file again later
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const { profile, notice: serverNotice } = await uploadDataset(file);
      setNotice(serverNotice);
      onUploaded(profile.dataset_id);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setUploading(false);
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold tracking-wide text-slate-500 uppercase">Dataset</h2>

      <label className="block text-sm">
        <span className="sr-only">Choose a dataset</span>
        <select
          value={selectedId ?? ""}
          onChange={(e) => onSelect(e.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
        >
          {datasets.map((d) => (
            <option key={d.dataset_id} value={d.dataset_id}>
              {d.display_name}
            </option>
          ))}
        </select>
      </label>

      {selected && (
        <p className="text-xs text-slate-500">
          {selected.row_count.toLocaleString("en-US")} rows, {selected.column_count} columns
          {selected.is_demo ? " (built-in demo data)" : ""}
        </p>
      )}

      <input ref={fileInput} type="file" accept=".csv" onChange={handleFile} className="hidden" />
      <button
        type="button"
        disabled={uploading}
        onClick={() => fileInput.current?.click()}
        className="w-full rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
      >
        {uploading ? "Uploading..." : "Upload a CSV"}
      </button>

      {error && <p className="rounded-lg bg-red-50 p-2 text-sm text-red-700">{error}</p>}
      {notice && <p className="rounded-lg bg-amber-50 p-2 text-xs text-amber-800">{notice}</p>}
    </section>
  );
}