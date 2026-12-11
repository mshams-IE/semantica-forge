import { useMemo } from "react";

/** A small, dependency-free YAML/JSON viewer with syntax colours and line numbers. */
export function CodeView({ text, lang = "yaml", maxHeight = 520 }: { text: string; lang?: "yaml" | "json"; maxHeight?: number }) {
  const lines = useMemo(() => text.replace(/\n$/, "").split("\n"), [text]);
  return (
    <div className="codeview" style={{ maxHeight }} role="region" aria-label={`${lang.toUpperCase()} document`} tabIndex={0}>
      <table><tbody>{lines.map((l, i) => (
        <tr key={i}><td className="ln" aria-hidden>{i + 1}</td><td className="lc">{lang === "json" ? json(l) : yaml(l)}</td></tr>
      ))}</tbody></table>
    </div>
  );
}

function yaml(line: string) {
  if (/^\s*#/.test(line)) return <span className="tk-c">{line}</span>;
  const m = line.match(/^(\s*-?\s*)([A-Za-z0-9_$.\-"' ]+?)(:)(\s.*|$)/);
  if (m) return <>{m[1]}<span className="tk-k">{m[2]}</span>{m[3]}{value(m[4])}</>;
  const d = line.match(/^(\s*-\s)(.*)$/);
  if (d) return <>{d[1]}{value(d[2])}</>;
  return value(line);
}

function json(line: string) {
  const m = line.match(/^(\s*)("(?:[^"\\]|\\.)*")(\s*:\s*)(.*)$/);
  if (m) return <>{m[1]}<span className="tk-k">{m[2]}</span>{m[3]}{value(m[4])}</>;
  return value(line);
}

function value(v: string) {
  const t = v.trim();
  if (!t) return v;
  if (/^["'].*["']?,?$/.test(t)) return <span className="tk-s">{v}</span>;
  if (/^-?\d+(\.\d+)?,?$/.test(t)) return <span className="tk-n">{v}</span>;
  if (/^(true|false|null),?$/.test(t)) return <span className="tk-b">{v}</span>;
  return <span className="tk-v">{v}</span>;
}
