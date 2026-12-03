import type { GroupBody, ListBody, PivotBody, Report, ReportBody, SimpleBody, GListBody } from "../types/api";
import { safeInline } from "./ui";

function BarChart({ body }: { body: GroupBody }) {
  const rows = body.rows.slice(0, 12);
  if (!rows.length) return null;
  const max = Math.max(...rows.map((r) => r.values[0] || 0), 1);
  const rowH = 26, labelW = 150, W = 560, H = rows.length * rowH + 8;
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${body.group_label} chart`}>
        {rows.map((r, i) => {
          const w = Math.max(2, ((r.values[0] || 0) / max) * (W - labelW - 90));
          const y = i * rowH + 4;
          return (
            <g key={i}>
              <text x={labelW - 8} y={y + 14} textAnchor="end">{r.label.length > 22 ? r.label.slice(0, 21) + "…" : r.label}</text>
              <rect className={`bar${r.partial ? " partial" : ""}`} x={labelW} y={y} width={w} height={rowH - 8} rx={4} />
              <text className="ax" x={labelW + w + 6} y={y + 14}>{r.display[0]}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function GroupTable({ body }: { body: GroupBody }) {
  return (
    <div className="tablewrap">
      <table className="rt">
        <thead><tr><th>{body.group_label}</th>{body.measures.map((m, i) => <th key={i} className="num">{m.label}</th>)}{body.show_share && <th className="num">%</th>}</tr></thead>
        <tbody>{body.rows.map((r, i) => (
          <tr key={i}><td>{r.label}</td>{r.display.map((d, j) => <td key={j} className="num">{d}</td>)}{body.show_share && <td className="num">{r.share.toFixed(1)}%</td>}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function PivotTable({ body }: { body: PivotBody }) {
  return (
    <div className="tablewrap">
      <table className="rt">
        <thead><tr><th>{body.row_label} \ {body.col_label}</th>{body.cols.map((c, i) => <th key={i} className="num">{c}</th>)}<th className="num">Total</th></tr></thead>
        <tbody>{body.rows.map((r, i) => (
          <tr key={i}><td>{r.label}</td>
            {r.cells.map((c, j) => <td key={j} className="heat" style={{ background: `rgba(108,99,255,${Math.min(0.5, Math.max(0, c.heat) * 0.5)})` }}>{c.d}</td>)}
            <td className="num"><b>{r.total}</b></td></tr>
        ))}</tbody>
      </table>
      {body.truncated && <div className="more">Showing the largest rows only.</div>}
    </div>
  );
}

function ListTable({ body }: { body: ListBody }) {
  return (
    <div className="tablewrap">
      <table className="rt">
        <thead><tr>{body.columns.map((c, i) => <th key={i} className={c.numeric ? "num" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>{body.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={body.columns[j]?.numeric ? "num" : ""}>{v}</td>)}</tr>)}</tbody>
      </table>
      <div className="more">{body.rows.length} of {body.total} rows</div>
    </div>
  );
}

function GList({ body }: { body: GListBody }) {
  return (
    <div className="tablewrap">
      <table className="rt">
        <thead><tr>{body.columns.map((c, i) => <th key={i} className={c.numeric ? "num" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>{body.groups.map((g, gi) => [
          <tr className="grp" key={`g${gi}`}><td colSpan={body.columns.length}>{g.header} · {g.count}</td></tr>,
          ...g.rows.map((r, i) => <tr key={`${gi}-${i}`}>{r.map((v, j) => <td key={j} className={body.columns[j]?.numeric ? "num" : ""}>{v}</td>)}</tr>),
        ])}</tbody>
      </table>
      <div className="more">{body.total} total</div>
    </div>
  );
}

function Simple({ body }: { body: SimpleBody }) {
  if (body.type === "group") return <><BarChart body={body} /><GroupTable body={body} /></>;
  if (body.type === "pivot") return <PivotTable body={body} />;
  return <ListTable body={body} />;
}

function Body({ body, onAsk }: { body: ReportBody; onAsk?: (q: string) => void }) {
  if (body.type === "overview") {
    return (
      <div className="ov-grid">
        {body.sections.map((s, i) => (
          <div className="panel" key={i}>
            <h3><span>{s.title}</span>{onAsk && <button className="btn sm" onClick={() => onAsk(s.question)}>Open</button>}</h3>
            {s.subtitle && <div className="ov-sub">{s.subtitle}</div>}
            <Simple body={s.body} />
            {s.more > 0 && <div className="more">+{s.more} more</div>}
          </div>
        ))}
      </div>
    );
  }
  if (body.type === "glist") return <GList body={body} />;
  return <div className="panel"><Simple body={body} /></div>;
}

export default function ReportView({ report, onAsk }: { report: Report; onAsk?: (q: string) => void }) {
  if (report.error) return <div className="notice err">{report.error}</div>;
  return (
    <div className="report">
      <div><h2>{report.title}</h2><div className="rmeta">{report.meta}</div></div>
      {report.notice && <div className="notice warn">{report.notice}</div>}
      {report.interpreted_as && <div className="rmeta">Interpreted as: <b>{report.interpreted_as}</b></div>}
      {report.kpis?.length > 0 && (
        <div className="kpis">{report.kpis.map((k, i) => (
          <div key={i} className={`kpi${k.hero ? " hero" : ""}`}><div className="l">{k.label}</div><div className="v">{k.value}{k.unit && <small> {k.unit}</small>}</div></div>
        ))}</div>
      )}
      {report.narrative && <p className="narr" dangerouslySetInnerHTML={{ __html: safeInline(report.narrative) }} />}
      {report.insights?.map((ins, i) => (
        <div key={i} className={`ins ${ins.severity}`}>
          <p dangerouslySetInnerHTML={{ __html: safeInline(ins.html) }} />
          {ins.add && onAsk && <button className="btn sm" onClick={() => onAsk(`${report.text} ${ins.add}`)}>Add</button>}
        </div>
      ))}
      <Body body={report.body} onAsk={onAsk} />
      {report.sql != null && (
        <details className="sqlbox"><summary>Show query (read-only SQL)</summary>
          <pre>{typeof report.sql === "string" ? report.sql : JSON.stringify(report.sql, null, 2)}</pre></details>
      )}
    </div>
  );
}
