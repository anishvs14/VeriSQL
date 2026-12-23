import { useEffect, useRef, useState } from "react";
import { askQuestion, describeError } from "../lib/api.js";
import { applyClarification } from "../lib/clarify.js";
import AssistantMessage from "./AssistantMessage.jsx";

const DEMO_EXAMPLES = [
  "Which category had the biggest revenue drop last month?",
  "What are the top 5 products by total revenue?",
  "Show the total revenue for each month of 2024, with the month formatted as YYYY-MM.",
  "What percentage of total revenue comes from Electronics?",
  "Show revenue by date",
];

function Loading() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 6000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 shadow-sm">
      <span className="animate-pulse">Thinking...</span>
      {slow && (
        <p className="mt-1 text-xs text-slate-500">
          Still working. The free server may be waking up from sleep, which can take up to a minute.
        </p>
      )}
    </div>
  );
}

export default function ChatPanel({ dataset }) {
  const [messages, setMessages] = useState([]); // { id, question, status: loading|done|error, response?, error? }
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages]);

  async function ask(question) {
    const text = question.trim();
    if (!text || busy) return;
    const id = nextId.current++;
    const update = (patch) => setMessages((all) => all.map((m) => (m.id === id ? { ...m, ...patch } : m)));

    setMessages((all) => [...all, { id, question: text, status: "loading" }]);
    setInput("");
    setBusy(true);
    try {
      update({ status: "done", response: await askQuestion(dataset.dataset_id, text) });
    } catch (err) {
      update({ status: "error", error: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="flex min-h-[28rem] flex-col gap-4">
      <div className="flex-1 space-y-4">
        {messages.length === 0 && (
          <div className="rounded-xl border border-dashed border-slate-300 p-6 text-sm text-slate-600">
            <p className="font-medium text-slate-800">Ask a question about {dataset.display_name}</p>
            <p className="mt-1">Plain English works. The assistant writes SQL, runs it safely and explains the result.</p>
            {dataset.is_demo && (
              <div className="mt-3 flex flex-wrap gap-2">
                {DEMO_EXAMPLES.map((example) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => ask(example)}
                    className="rounded-full border border-slate-300 bg-white px-3 py-1 text-xs hover:bg-slate-50"
                  >
                    {example}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {messages.map((m) => (
          <div key={m.id} className="space-y-2">
            <div className="ml-auto w-fit max-w-[85%] rounded-xl bg-indigo-600 px-4 py-2 text-white">{m.question}</div>
            {m.status === "loading" && <Loading />}
            {m.status === "error" && (
              <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                {m.error}
              </div>
            )}
            {m.status === "done" && (
              <AssistantMessage
                response={m.response}
                disabled={busy}
                onClarify={(option) => ask(applyClarification(m.question, m.response.clarification_term, option))}
              />
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="flex gap-2"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          maxLength={500}
          placeholder="Ask a question about your data..."
          aria-label="Your question"
          className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="rounded-lg bg-indigo-600 px-4 py-2 font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          Ask
        </button>
      </form>
    </section>
  );
}