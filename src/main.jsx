import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const initialForm = {
  name: '', year: 1995, month: 5, day: 28, hour: 12, minute: 0,
  lat: 18.6298, lng: 73.7997, tz_str: 'Asia/Kolkata', ayanamsa: 'LAHIRI',
};

const fields = [
  ['name', 'Name', 'text'], ['year', 'Year', 'number'],
  ['month', 'Month', 'number'], ['day', 'Day', 'number'],
  ['hour', 'Hour (24-hour)', 'number'], ['minute', 'Minute', 'number'],
  ['lat', 'Latitude', 'number'], ['lng', 'Longitude', 'number'],
  ['tz_str', 'IANA time zone', 'text'],
];

const MARK_SYMBOLS = { exalted: '▲', debilitated: '▼', combust: '☼', retrograde: '℞' };

const houseCenters = [
  [200, 100], [100, 34], [34, 100], [100, 200],
  [34, 300], [100, 366], [200, 300], [300, 366],
  [366, 300], [300, 200], [366, 100], [300, 34],
];

function BirthChart({ title, houses }) {
  return (
    <figure className="birth-chart">
      <figcaption>{title}</figcaption>
      <svg viewBox="0 0 400 400" role="img" aria-label={`${title}, North Indian chart`}>
        <rect x="1" y="1" width="398" height="398" />
        <path d="M 0 0 L 400 400 M 400 0 L 0 400 M 200 0 L 400 200 L 200 400 L 0 200 Z" />
        {houses.map((house, index) => {
          const [x, y] = houseCenters[index];
          const lines = [];
          for (let i = 0; i < house.planets.length; i += 2) {
            lines.push(house.planets.slice(i, i + 2));
          }
          const startY = y - lines.length * 6;
          return (
            <text key={house.house} x={x} y={startY} textAnchor="middle">
              <title>{`House ${house.house}, sign ${house.sign}, ${house.planets.join(', ') || 'no planets'}`}</title>
              <tspan className="sign-number" x={x}> {house.sign} </tspan>
              {lines.map((line, i) => (
                <tspan key={i} x={x} dy="13">
                  {line.map((planet, j) => (
                    <tspan key={planet}>{j ? '  ' : ''}{planet}{(house.marks?.[planet] || []).map(mark => (
                      <tspan key={mark} className={`mark ${mark}`} dx="1">{MARK_SYMBOLS[mark]}</tspan>
                    ))}</tspan>
                  ))}
                </tspan>
              ))}
            </text>
          );
        })}
      </svg>
    </figure>
  );
}

function Insights({ insights }) {
  const { dasha, yogas, shadbala, ashtakavarga, sade_sati: sadeSati } = insights;
  const signs = ['Ari', 'Tau', 'Gem', 'Can', 'Leo', 'Vir', 'Lib', 'Sco', 'Sag', 'Cap', 'Aqu', 'Pis'];
  return (
    <div className="insights">
      <h3>Current Vimshottari period</h3>
      <p>{dasha.current.map(p => `${p.level}: ${p.lord} (${p.start} → ${p.end})`).join(' · ')}</p>
      <details>
        <summary>Mahadasha timeline</summary>
        <ul>{dasha.mahadashas.map(m => <li key={m.start}>{m.lord}: {m.start} → {m.end}</li>)}</ul>
      </details>
      <h3>Active yogas and doshas</h3>
      {yogas.length ? <ul>{yogas.map(y => (
        <li key={y.name}><strong>{y.name}</strong> ({y.type}{y.strength ? `, ${y.strength}` : ''}): {y.description}</li>
      ))}</ul> : <p>None detected.</p>}
      <p>Sade Sati: {sadeSati.active ? `active (${sadeSati.phase})` : 'not active'} as of {sadeSati.reference_date}</p>
      <h3>Shadbala (ratio to required strength)</h3>
      <ul>{Object.entries(shadbala).map(([planet, v]) => (
        <li key={planet}>{planet}: {v.rupas} rupas / {v.required} required = {v.ratio} {v.strong ? '(adequate)' : '(below requirement)'}</li>
      ))}</ul>
      {ashtakavarga.sarvashtakavarga_by_sign && <>
        <h3>Sarvashtakavarga points by sign</h3>
        <p>{ashtakavarga.sarvashtakavarga_by_sign.map((n, i) => `${signs[i]} ${n}`).join(' · ')}</p>
      </>}
      <p>Source: {insights.source}</p>
    </div>
  );
}

function AskChart({ birth }) {
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState('');
  const suggestions = ['How is my career outlook?', 'What does my Moon placement say about me?',
    'What should I expect in my current dasha?', 'How are my relationships and marriage prospects?'];

  async function ask(text) {
    const trimmed = text.trim();
    if (trimmed.length < 2 || asking) return;
    const history = messages;
    setMessages([...history, { role: 'user', content: trimmed }]);
    setQuestion('');
    setAskError('');
    setAsking(true);
    try {
      const response = await fetch('/api/vedic-chart/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ birth, question: trimmed, history }),
      });
      const body = await response.json();
      if (!response.ok) {
        throw new Error(Array.isArray(body.detail) ? body.detail.map(item => item.msg).join('; ') : body.detail || 'Request failed');
      }
      setMessages(current => [...current, { role: 'assistant', content: body.answer }]);
    } catch (err) {
      setAskError(err.message);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="ask">
      <h2>Ask about your chart</h2>
      <p>Answers use only the chart data above and are traditional interpretations.</p>
      <div className="suggestions">
        {suggestions.map(text => <button type="button" key={text} disabled={asking} onClick={() => ask(text)}>{text}</button>)}
      </div>
      <div className="chat-log" aria-live="polite">
        {messages.map((m, i) => <p key={i} className={`bubble ${m.role}`}>{m.content}</p>)}
        {asking && <p className="bubble assistant">Consulting your chart…</p>}
      </div>
      {askError && <p className="error">{askError}</p>}
      <form className="ask-form" onSubmit={event => { event.preventDefault(); ask(question); }}>
        <input value={question} maxLength={500} placeholder="e.g. When is a good time to change jobs?"
          onChange={event => setQuestion(event.target.value)} />
        <button type="submit" disabled={asking || question.trim().length < 2}>Ask</button>
      </form>
    </div>
  );
}

function App() {
  const [form, setForm] = useState(initialForm);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitted, setSubmitted] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setResult(null);
    setSubmitted(null);
    setLoading(true);
    try {
      async function request(path) {
        const response = await fetch(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(form),
        });
        const body = await response.json();
        if (!response.ok) {
          const detail = Array.isArray(body.detail)
            ? body.detail.map(item => item.msg).join('; ')
            : body.detail;
          throw new Error(detail || `Request failed (${response.status})`);
        }
        return body;
      }
      const placements = await request('/api/vedic-chart/placements');
      setResult(placements);
      setSubmitted(form);
      const extra = await request('/api/vedic-chart/insights');
      const withInsights = { ...placements, ...extra };
      setResult(withInsights);
      const interpreted = await request('/api/vedic-chart');
      setResult(interpreted);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <header className="page-header">
        <span className="om" aria-hidden="true">ॐ</span>
        <h1>Vedic Janma Kundali</h1>
        <p>Sidereal zodiac, whole-sign houses and mean lunar nodes.</p>
        <p className="divider" aria-hidden="true">✦ ✦ ✦</p>
      </header>
      <div className="workspace">
      <form onSubmit={submit}>
        <h2>Birth details</h2>
        <div className="fields">
          {fields.map(([key, label, type]) => (
            <label key={key} className={['name', 'tz_str'].includes(key) ? 'wide-field' : undefined}>{label}
              <input required type={type} step={type === 'number' && ['lat', 'lng'].includes(key) ? 'any' : undefined}
                value={form[key]}
                onChange={event => setForm({ ...form, [key]: type === 'number' && event.target.value !== '' ? Number(event.target.value) : event.target.value })} />
            </label>
          ))}
          <label>Ayanamsa
            <select value={form.ayanamsa} onChange={event => setForm({ ...form, ayanamsa: event.target.value })}>
              <option value="LAHIRI">Lahiri</option>
              <option value="KRISHNAMURTI">Krishnamurti</option>
              <option value="RAMAN">Raman</option>
            </select>
          </label>
        </div>
        <button disabled={loading}>{loading ? 'Generating…' : 'Generate chart'}</button>
      </form>
      <div className="results">
      {error && <p role="alert" className="error">{error}</p>}
      {!result && !error && <section className="empty-state">Enter your birth details to generate your D1 and D9 charts.</section>}
      {result && <section>
        <h2>Birth charts</h2>
        <p>North Indian layout: houses are fixed; numbers indicate signs (1 = Aries, 12 = Pisces).</p>
        <div className="charts">
          <BirthChart title="D1 — Rashi" houses={result.diagrams.d1} />
          <BirthChart title="D9 — Navamsha" houses={result.diagrams.d9} />
        </div>
        <p className="chart-legend mark-legend">
          <span className="mark exalted">▲</span> Exalted · <span className="mark debilitated">▼</span> Debilitated · <span className="mark combust">☼</span> Combust · <span className="mark retrograde">℞</span> Retrograde.
          Exalted/debilitated follow each chart's own sign; combust and retrograde come from the birth positions.
        </p>
        <p className="chart-legend">Asc = Ascendant; Su = Sun; Mo = Moon; Ma = Mars; Me = Mercury; Ju = Jupiter; Ve = Venus; Sa = Saturn; Ra = Rahu; Ke = Ketu.</p>
        <h2>Placements</h2>
        <dl className="placements">{Object.entries(result.vedic_chart).map(([key, value]) => (
          <div key={key}><dt>{key}</dt><dd>{value}</dd></div>
        ))}</dl>
        <h2>Chart evidence</h2>
        <p>Whole-sign house lordships, sign-based dignities and classical planetary aspects are calculated from the displayed charts.</p>
        <details>
          <summary>D1 and D9 house lords</summary>
          {['d1', 'd9'].map(chart => <div key={chart}>
            <h3>{chart.toUpperCase()}</h3>
            <div className="table-scroll">
              <table>
                <thead><tr><th>House</th><th>Sign</th><th>Lord</th><th>Lord's placement</th></tr></thead>
                <tbody>{result.evidence.house_lords[chart].map(item => (
                  <tr key={item.house}><td>{item.house}</td><td>{item.sign}</td><td>{item.lord}</td><td>{item.lord_sign}, house {item.lord_house}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>)}
        </details>
        <details>
          <summary>D1 dignities, aspects and D1/D9 vargottama</summary>
          <h3>Sign-based dignities</h3>
          {result.evidence.d1_sign_dignities.length
            ? <ul>{result.evidence.d1_sign_dignities.map(item => <li key={item.planet}>{item.planet}: {item.sign} ({item.conditions.join(', ')})</li>)}</ul>
            : <p>No own, exaltation or debilitation signs found.</p>}
          <h3>Vargottama</h3>
          <p>{result.evidence.vargottama_planets.join(', ') || 'None'}</p>
          <h3>Planetary aspects (D1)</h3>
          <ul>{result.evidence.d1_graha_drishti.map(item => (
            <li key={`${item.planet}-${item.aspect}`}>{item.planet}'s {item.aspect}{item.aspect === 3 ? 'rd' : 'th'} aspect: house {item.target_house}, {item.target_sign}{item.target_planets.length ? ` (${item.target_planets.join(', ')})` : ''}</li>
          ))}</ul>
          <p>Aspects are whole-sign Parashari graha drishti for the seven classical planets; node aspects are not included.</p>
        </details>
        <h2>Dasha, yogas and strength</h2>
        {result.insights ? <Insights insights={result.insights} />
          : <p>{result.insights_error ? `FreeAstroAPI data unavailable: ${result.insights_error}` : 'Loading FreeAstroAPI data…'}</p>}
        <h2>Interpretation</h2>
        <p>AI-generated traditional interpretation; verify its claims against the chart evidence above.</p>
        <p className="analysis">{(result.analysis || (loading ? 'Generating interpretation…' : 'Interpretation unavailable.')).split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
          part.startsWith('**') && part.endsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong> : part
        )}</p>
        {submitted && <AskChart key={JSON.stringify(submitted)} birth={submitted} />}
      </section>}
      </div>
      </div>
    </main>
  );
}

createRoot(document.getElementById('root')).render(<App />);
