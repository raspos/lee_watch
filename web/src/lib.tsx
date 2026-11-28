import { createContext, useContext, useEffect, useState } from "react";

export type Lang = "ko" | "en";
export const LangCtx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: "ko", setLang: () => {} });
export const useLang = () => useContext(LangCtx).lang;
export const tr = (lang: Lang, ko: string, en: string) => (lang === "ko" ? ko : en);

export function useData<T>(name: string): T | null {
  const [d, setD] = useState<T | null>(null);
  useEffect(() => {
    fetch(`./data/${name}`, { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : null))
      .then(setD)
      .catch(() => setD(null));
  }, [name]);
  return d;
}

export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(digits)}%`;
export const pp = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v * 100).toFixed(digits)}%p`;
export const num = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? "—" : v.toFixed(d));
export const rate3 = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : v.toFixed(3).replace(/^0/, "");

export function fmtDate(s: string | null | undefined, lang: Lang, withYear = false) {
  if (!s) return "—";
  const d = new Date(s.length <= 10 ? s + "T12:00:00" : s);
  if (lang === "ko") return `${withYear ? d.getFullYear() + ". " : ""}${d.getMonth() + 1}. ${d.getDate()}.`;
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", ...(withYear ? { year: "numeric" } : {}) });
}

export const GL_HEAD = (id: number) => `https://ak-static.cms.nba.com/wp-content/uploads/headshots/gleague/1040x760/${id}.png`;
export const NBA_HEAD = (id: number) => `https://cdn.nba.com/headshots/nba/latest/260x190/${id}.png`;

/** Player face: official G League headshot -> NBA headshot -> initials. Never a broken image. */
export function Face({ id, name, size = 44, nbaFirst = false }: { id: number; name: string; size?: number; nbaFirst?: boolean }) {
  const chain = nbaFirst ? [NBA_HEAD(id), GL_HEAD(id)] : [GL_HEAD(id), NBA_HEAD(id)];
  const [i, setI] = useState(0);
  const initials = name.split(" ").map((p) => p[0]).slice(0, 2).join("");
  if (i >= chain.length)
    return (
      <span className="face face-fallback" style={{ width: size, height: size, fontSize: size * 0.36 }} aria-hidden>
        {initials}
      </span>
    );
  return (
    <span className="face" style={{ width: size, height: size }}>
      <img src={chain[i]} alt="" loading="lazy" decoding="async" onError={() => setI(i + 1)} />
    </span>
  );
}

export type Photo = {
  id: string; era: string; date: string; event_ko: string; event_en: string; caption_ko?: string;
  source: string; original_url: string; license: string; credit: string; files: Record<string, string>; kind: string;
};

export function PhotoImg({ p, className, eager = false, sizes = "100vw" }: { p: Photo; className?: string; eager?: boolean; sizes?: string }) {
  const [ok, setOk] = useState(true);
  if (!ok) return <div className={`photo-fallback ${className || ""}`} />;
  const srcSet = p.files["800"] !== p.files["1600"] ? `${p.files["800"]} 800w, ${p.files["1600"]} 1600w` : undefined;
  return (
    <img className={className} src={p.files["1600"]} srcSet={srcSet} sizes={sizes} alt={p.event_ko}
         loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setOk(false)} />
  );
}

export function PhotoCredit({ p, lang }: { p: Photo; lang: Lang }) {
  return (
    <figcaption className="credit">
      <span>{fmtDate(p.date.length > 7 ? p.date : p.date + "-01", lang, true).replace(/ 1\.$/, "")} · {lang === "ko" ? p.event_ko : p.event_en}</span>
      <span className="credit-src">{p.credit}</span>
    </figcaption>
  );
}

