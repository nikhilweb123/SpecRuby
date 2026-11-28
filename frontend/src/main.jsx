import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API = "http://localhost:8000";

function App() {
  const [rfqs, setRfqs] = useState([]);
  const [selected, setSelected] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [cost, setCost] = useState(null);
  const [plan, setPlan] = useState(null);
  const [form, setForm] = useState({
    customer_name: "",
    part_name: "",
    part_number: "",
    quantity: 1,
    material: "",
  });
  const [costForm, setCostForm] = useState({
    material_rate: 100,
    weight_kg: 1,
    machine_rate: 500,
    machine_hours: 2,
    setup_hours: 0.5,
    secondary_cost: 50,
    overhead_percent: 10,
    profit_percent: 15,
  });
  const [message, setMessage] = useState("");

  async function refresh() {
    const response = await fetch(`${API}/api/rfqs`);
    setRfqs(await response.json());
  }

  useEffect(() => {
    refresh();
  }, []);

  async function createRfq(event) {
    event.preventDefault();
    const response = await fetch(`${API}/api/rfqs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(form),
    });
    if (!response.ok) {
      setMessage("Unable to create RFQ");
      return;
    }
    const rfq = await response.json();
    setSelected(rfq);
    setMessage(`Created RFQ #${rfq.id}`);
    setForm({ customer_name: "", part_name: "", part_number: "", quantity: 1, material: "" });
    refresh();
  }

  async function runCost() {
    if (!selected) return;
    const response = await fetch(`${API}/api/rfqs/${selected.id}/cost`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(costForm),
    });
    setCost(await response.json());
  }

  async function runAnalysis() {
    if (!selected) return;
    const [analysisResult, planResult] = await Promise.all([
      fetch(`${API}/api/rfqs/${selected.id}/analysis`, { method: "POST" }).then((r) => r.json()),
      fetch(`${API}/api/rfqs/${selected.id}/process-plan`).then((r) => r.json()),
    ]);
    setAnalysis(analysisResult);
    setPlan(planResult);
  }

  return (
    <main>
      <header>
        <div>
          <p className="eyebrow">MANUFACTURING RFQ DESK</p>
          <h1>SpecRuby</h1>
        </div>
        <span className="status">Prototype</span>
      </header>

      {message && <div className="toast">{message}</div>}

      <section className="grid">
        <aside className="panel">
          <h2>New RFQ</h2>
          <form onSubmit={createRfq}>
            {[
              ["customer_name", "Customer"],
              ["part_name", "Part name"],
              ["part_number", "Part number"],
              ["material", "Material"],
            ].map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  required={key === "customer_name" || key === "part_name"}
                  value={form[key]}
                  onChange={(event) => setForm({ ...form, [key]: event.target.value })}
                />
              </label>
            ))}
            <label>
              Quantity
              <input
                type="number"
                min="1"
                value={form.quantity}
                onChange={(event) => setForm({ ...form, quantity: Number(event.target.value) })}
              />
            </label>
            <button className="primary" type="submit">Create RFQ</button>
          </form>
        </aside>

        <section className="panel">
          <h2>RFQ Queue</h2>
          <div className="rfq-list">
            {rfqs.map((rfq) => (
              <button
                key={rfq.id}
                className={selected?.id === rfq.id ? "rfq active" : "rfq"}
                onClick={() => { setSelected(rfq); setAnalysis(null); setCost(null); setPlan(null); }}
              >
                <strong>#{rfq.id} {rfq.part_name}</strong>
                <span>{rfq.customer_name} · Qty {rfq.quantity}</span>
              </button>
            ))}
            {!rfqs.length && <p className="muted">No RFQs yet.</p>}
          </div>
        </section>

        <section className="panel workflow">
          <h2>Selected RFQ</h2>
          {selected ? (
            <>
              <div className="selected-title">
                <div>
                  <strong>{selected.part_name}</strong>
                  <p>{selected.customer_name} · {selected.material || "Material TBD"}</p>
                </div>
                <button onClick={runAnalysis}>Analyze & Plan</button>
              </div>

              {analysis && (
                <div className="results">
                  <h3>Drawing analysis</h3>
                  <p>{analysis.disclaimer}</p>
                  <ul>{analysis.missing_or_unclear.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}

              {plan && (
                <div className="results">
                  <h3>Process plan</h3>
                  <ol>{plan.operations.map((item) => <li key={item}>{item}</li>)}</ol>
                </div>
              )}

              <div className="cost-grid">
                {Object.entries(costForm).map(([key, value]) => (
                  <label key={key}>
                    {key.replaceAll("_", " ")}
                    <input
                      type="number"
                      step="0.01"
                      value={value}
                      onChange={(event) => setCostForm({ ...costForm, [key]: Number(event.target.value) })}
                    />
                  </label>
                ))}
              </div>
              <button className="primary" onClick={runCost}>Calculate cost</button>
              {cost && (
                <div className="cost-total">
                  <span>Estimated total</span>
                  <strong>₹ {cost.total_cost.toLocaleString()}</strong>
                </div>
              )}
            </>
          ) : (
            <p className="muted">Select or create an RFQ to begin.</p>
          )}
        </section>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
