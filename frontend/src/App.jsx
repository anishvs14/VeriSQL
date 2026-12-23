import { useCallback, useEffect, useState } from "react";
import { describeError, listDatasets } from "./lib/api.js";
import ChatPanel from "./components/ChatPanel.jsx";
import DatasetPicker from "./components/DatasetPicker.jsx";
import EvalPage from "./components/EvalPage.jsx";

export default function App() {
  const [tab, setTab] = useState("chat");
  const [datasets, setDatasets] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const refresh = useCallback(async (preferId) => {
    setLoading(true);
    setLoadError(null);
    try {
      const list = await listDatasets();
      setDatasets(list);
      setSelectedId((current) => preferId ?? current ?? list[0]?.dataset_id ?? null);
    } catch (err) {
      setLoadError(describeError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const selected = datasets.find((d) => d.dataset_id === selectedId);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <h1 className="text-lg font-semibold">Text-to-SQL Data Copilot</h1>
          <nav className="flex gap-1 text-sm">
            {[
              ["chat", "Chat"],
              ["eval", "Evaluation"],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`rounded-md px-3 py-1.5 ${
                  tab === id ? "bg-indigo-600 text-white" : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        {tab === "eval" && <EvalPage />}
        {tab === "chat" && loading && (
          <p className="text-slate-600">
            Connecting to the server... (the free tier can take up to a minute to wake up)
          </p>
        )}
        {tab === "chat" && !loading && loadError && (
          <div role="alert" className="space-y-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
            <p>{loadError}</p>
            <button type="button" onClick={() => refresh()} className="rounded-md bg-red-700 px-3 py-1.5 text-white">
              Try again
            </button>
          </div>
        )}
        {tab === "chat" && !loading && !loadError && selected && (
          <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
            <DatasetPicker
              datasets={datasets}
              selectedId={selectedId}
              onSelect={setSelectedId}
              onUploaded={(id) => refresh(id)}
            />
            {/* key= resets the conversation when another dataset is selected */}
            <ChatPanel key={selected.dataset_id} dataset={selected} />
          </div>
        )}
      </main>
    </div>
  );
}