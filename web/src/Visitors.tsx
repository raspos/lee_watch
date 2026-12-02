import { useEffect, useState } from "react";
import { tr, useLang } from "./lib";

// Real visitor counts (CountAPI, same service as the other databrew projects).
// One hit per browser session; "today" is the Korea-time date. Nothing is shown if the service fails.
const API = "https://countapi.mileshilliard.com/api/v1";
const TOTAL = "raspos_lee_watch_total_v1";
const SESSION = "lee_watch_session_counted_v1";

const kstDay = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" }).replace(/-/g, "");

async function get(url: string) {
  const c = new AbortController(); const t = setTimeout(() => c.abort(), 4000);
  try { const r = await fetch(url, { signal: c.signal }); return r.ok ? await r.json() : null; } catch { return null; } finally { clearTimeout(t); }
}

export default function Visitors() {
  const lang = useLang();
  const [v, setV] = useState<{ today: number; total: number } | null>(null);
  useEffect(() => {
    let isNew = true;
    try { isNew = !sessionStorage.getItem(SESSION); } catch { isNew = false; }
    if (!["raspos.github.io", "lee.databrew.co.kr"].includes(location.hostname)) isNew = false; // local previews never count
    const day = `raspos_lee_watch_d_${kstDay()}`;
    const one = async (key: string) => {
      let d = await get(`${API}/${isNew ? "hit" : "get"}/${key}`);
      if (typeof d?.value !== "number" && !isNew && ["raspos.github.io", "lee.databrew.co.kr"].includes(location.hostname)) d = await get(`${API}/hit/${key}`); // key not created yet
      return typeof d?.value === "number" ? d.value : null;
    };
    Promise.all([one(day), one(TOTAL)]).then(([today, total]) => {
      if (today != null && total != null) {
        setV({ today, total });
        try { if (isNew) sessionStorage.setItem(SESSION, "1"); } catch { /* ignore */ }
      }
    });
  }, []);
  if (!v) return null;
  return <span className="visitors">{tr(lang, `오늘 ${v.today.toLocaleString()} · 누적 ${v.total.toLocaleString()}`, `Today ${v.today.toLocaleString()} · Total ${v.total.toLocaleString()}`)}</span>;
}
