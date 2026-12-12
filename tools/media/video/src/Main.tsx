import React from "react";
import {
  AbsoluteFill, Audio, Img, Sequence, interpolate, random, spring, staticFile, useCurrentFrame, useVideoConfig, Easing,
} from "remotion";
import TL from "../timeline.json";

// Brand tokens (docs/brand/README.md)
const C = {
  paper: "#f7f6f2", surface: "#ffffff", ink: "#16171a", muted: "#676b72", line: "#e4e2db", accent: "#33363b",
  ok: "#1d7347", okSoft: "#e5f2ea", warn: "#8a5800", warnSoft: "#fbf0d9", bad: "#b3261e", badSoft: "#f9e3e1",
  gpu1: "#33363b", gpu2: "#0f9bb5", ram: "#b8b2a6",
};
const RAIN = ["#ff3d6e", "#ff9a1f", "#ffd84d", "#3ddc84", "#22b8ff", "#6b5bff", "#d64bff"];
const MONO = "ui-monospace, 'SF Mono', 'Cascadia Mono', Consolas, monospace";

// Scene starts and every sound-effect frame live in timeline.json, shared with soundtrack.py, so picture and sound
// stay locked. 120 bpm: a beat is 15 frames and every cut lands on one.
const S = TL.scenes;
export const TOTAL = TL.total;
const CUTS = [S.hook, S.lib, S.fit, S.connect, S.end];

const Fonts = () => (
  <style>{`
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Regular.ttf")});font-weight:400}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Medium.ttf")});font-weight:500}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-SemiBold.ttf")});font-weight:600}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Bold.ttf")});font-weight:700}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-ExtraBold.ttf")});font-weight:800}
  `}</style>
);

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.2, 0.8, 0.2, 1);
const fadeUp = (f: number, start: number, dist = 30, dur = 16) => ({
  opacity: interpolate(f, [start, start + dur], [0, 1], clamp),
  transform: `translateY(${interpolate(f, [start, start + dur], [dist, 0], { ...clamp, easing: ease })}px)`,
});
const useSpring = (delay: number, config: object = { damping: 14, mass: 0.7 }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  return spring({ frame: f - delay, fps, config });
};
// a short decaying shake after frame `at`
const shake = (f: number, at: number, amp = 10, len = 12) => {
  const t = f - at;
  return t < 0 || t > len ? 0 : Math.sin(t * 2.6) * amp * (1 - t / len);
};

// ---------- building blocks ----------

// words rise out of a mask one after another, on a spring
const Words: React.FC<{ text: string; start: number; step?: number; color?: string }> = ({ text, start, step = 3, color }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  return (
    <>
      {text.split(" ").map((w, i) => {
        const p = spring({ frame: f - start - i * step, fps, config: { damping: 15, mass: 0.55 } });
        return (
          <React.Fragment key={i}>
            {i > 0 && " "}
            <span style={{ display: "inline-block", overflow: "hidden", verticalAlign: "top", padding: "0 .04em .14em", margin: "0 -.04em -.14em" }}>
              <span style={{ display: "inline-block", color, transform: `translateY(${(1 - p) * 110}%) rotate(${(1 - p) * 6}deg)`, opacity: Math.min(1, p * 2) }}>{w}</span>
            </span>
          </React.Fragment>
        );
      })}
    </>
  );
};

const Brand: React.FC<{ size?: number; mark?: boolean }> = ({ size = 44, mark = true }) => (
  <div style={{ display: "flex", alignItems: "center", gap: size * 0.3 }}>
    {mark && <Img src={staticFile("logo.svg")} style={{ width: size, height: size }} />}
    <div style={{ fontSize: size * 0.62, color: C.ink, letterSpacing: "-0.02em" }}>
      <span style={{ fontWeight: 500 }}>Model</span><span style={{ fontWeight: 800 }}>Locker</span>
    </div>
  </div>
);

// soft rainbow light drifting behind everything, plus film grain
const Backdrop: React.FC<{ wide: boolean; glow?: number }> = ({ wide, glow = 1 }) => {
  const f = useCurrentFrame(); const { width, height } = useVideoConfig();
  const blobs = [
    { c: RAIN[0], x: 0.82, y: 0.18, r: 0.55, s: 0.011 }, { c: RAIN[4], x: 0.12, y: 0.85, r: 0.6, s: 0.008 },
    { c: RAIN[5], x: 0.95, y: 0.9, r: 0.45, s: 0.013 }, { c: RAIN[2], x: 0.05, y: 0.1, r: 0.4, s: 0.009 },
  ];
  const grain = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='240' height='240'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`;
  const g = Math.floor(f / 2);
  return (
    <AbsoluteFill style={{ background: C.paper, overflow: "hidden" }}>
      {blobs.map((b, i) => {
        const r = Math.max(width, height) * b.r;
        return <div key={i} style={{ position: "absolute", width: r, height: r, borderRadius: "50%", background: b.c, opacity: 0.16 * glow,
          filter: "blur(120px)", left: width * b.x - r / 2 + Math.sin(f * b.s * 6 + i) * 60, top: height * b.y - r / 2 + Math.cos(f * b.s * 5 + i * 2) * 50 }} />;
      })}
      <AbsoluteFill style={{ backgroundImage: grain, opacity: 0.07, backgroundPosition: `${random(`gx${g}`) * 240}px ${random(`gy${g}`) * 240}px`, mixBlendMode: "multiply" }} />
      <AbsoluteFill style={{ background: `radial-gradient(ellipse at 50% 45%, transparent ${wide ? 55 : 50}%, rgba(40,35,25,.09))` }} />
    </AbsoluteFill>
  );
};

// a dark panel with a rainbow edge sweeps across each cut; the scene changes underneath it
const Wipe: React.FC<{ at: number }> = ({ at }) => {
  const f = useCurrentFrame(); const { width } = useVideoConfig();
  if (f < at - 8 || f > at + 8) return null;
  const p = interpolate(f, [at - 8, at + 8], [-1.45, 1.45], { ...clamp, easing: Easing.bezier(0.75, 0, 0.25, 1) });
  return (
    <div style={{ position: "absolute", top: -200, bottom: -200, left: -width * 0.2, width: width * 1.4, zIndex: 50,
      transform: `translateX(${p * width}px) skewX(-14deg)`, background: C.ink }}>
      <div style={{ position: "absolute", right: -26, top: 0, bottom: 0, width: 26, background: `linear-gradient(180deg, ${RAIN.join(",")})` }} />
      <div style={{ position: "absolute", left: -14, top: 0, bottom: 0, width: 14, background: `linear-gradient(180deg, ${[...RAIN].reverse().join(",")})` }} />
    </div>
  );
};

// confetti-like burst of rainbow dots from a point
const Burst: React.FC<{ at: number; x: number; y: number; n?: number; reach?: number }> = ({ at, x, y, n = 16, reach = 150 }) => {
  const f = useCurrentFrame(); const t = f - at;
  if (t < 0 || t > 26) return null;
  return (
    <>
      {Array.from({ length: n }).map((_, i) => {
        const a = (i / n) * Math.PI * 2 + random(`a${at}${i}`) * 0.5;
        const d = interpolate(t, [0, 20], [0, reach * (0.6 + random(`d${at}${i}`) * 0.6)], { ...clamp, easing: Easing.out(Easing.cubic) });
        const s = (i % 3 === 0 ? 14 : 9) * (1 - t / 28);
        return <div key={i} style={{ position: "absolute", left: x + Math.cos(a) * d - s / 2, top: y + Math.sin(a) * d - s / 2 + t * t * 0.08,
          width: s, height: i % 4 === 0 ? s * 0.45 : s, borderRadius: i % 4 === 0 ? 2 : "50%", background: RAIN[i % RAIN.length],
          opacity: interpolate(t, [14, 26], [1, 0], clamp), transform: `rotate(${a + t * 0.3}rad)`, zIndex: 20 }} />;
      })}
    </>
  );
};

// an expanding rainbow ring
const Ring: React.FC<{ at: number; size: number }> = ({ at, size }) => {
  const f = useCurrentFrame(); const t = f - at;
  if (t < 0 || t > 24) return null;
  const s = interpolate(t, [0, 24], [0.4, 2.2], { ...clamp, easing: Easing.out(Easing.cubic) });
  return <div style={{ position: "absolute", left: "50%", top: "50%", width: size, height: size, marginLeft: -size / 2, marginTop: -size / 2,
    borderRadius: "50%", transform: `scale(${s})`, opacity: interpolate(t, [6, 24], [0.9, 0], clamp),
    background: `conic-gradient(${[...RAIN, RAIN[0]].join(",")})`,
    WebkitMask: "radial-gradient(circle, transparent 64%, #000 65%, #000 70%, transparent 71%)" }} />;
};

const Window: React.FC<{ url: string; width: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ url, width, children, style }) => (
  <div style={{ width, borderRadius: 22, overflow: "hidden", background: C.surface, border: "1px solid rgba(0,0,0,.08)",
    boxShadow: "0 2px 0 rgba(0,0,0,.04), 0 40px 100px rgba(30,20,60,.28)", ...style }}>
    <div style={{ height: 40, background: "#ecebe7", display: "flex", alignItems: "center", gap: 9, paddingLeft: 18, borderBottom: "1px solid #dddcd6" }}>
      {[0, 1, 2].map((i) => <i key={i} style={{ width: 13, height: 13, borderRadius: 7, background: "#d6d4cd", display: "block" }} />)}
      <b style={{ marginLeft: 20, fontWeight: 500, fontSize: 16, color: "#7a7d83", background: C.paper, padding: "4px 16px", borderRadius: 7 }}>{url}</b>
    </div>
    {children}
  </div>
);

const Cursor: React.FC<{ path: [number, number, number][]; clickAt: number }> = ({ path, clickAt }) => {
  const f = useCurrentFrame();
  const frames = path.map((p) => p[0]);
  const x = interpolate(f, frames, path.map((p) => p[1]), { ...clamp, easing: Easing.bezier(0.45, 0, 0.2, 1) });
  const y = interpolate(f, frames, path.map((p) => p[2]), { ...clamp, easing: Easing.bezier(0.45, 0, 0.2, 1) });
  const press = f >= clickAt && f < clickAt + 5 ? 0.82 : 1;
  const t = f - clickAt;
  return (
    <div style={{ position: "absolute", left: x, top: y, zIndex: 30, opacity: interpolate(f, [frames[0], frames[0] + 6, clickAt + 30, clickAt + 40], [0, 1, 1, 0], clamp) }}>
      {t >= 0 && t < 16 && <div style={{ position: "absolute", left: -30, top: -30, width: 60, height: 60, borderRadius: "50%",
        border: `3px solid ${C.ink}`, transform: `scale(${interpolate(t, [0, 16], [0.3, 1.4], clamp)})`, opacity: interpolate(t, [0, 16], [0.6, 0], clamp) }} />}
      <svg width="34" height="40" viewBox="0 0 17 20" style={{ transform: `scale(${press})`, transformOrigin: "0 0", filter: "drop-shadow(0 4px 6px rgba(0,0,0,.3))" }}>
        <path d="M1 1 L1 16 L5 12 L8 19 L11 17.6 L8 11 L14 11 Z" fill={C.ink} stroke="#fff" strokeWidth="1.4" strokeLinejoin="round" />
      </svg>
    </div>
  );
};

// caption + visual, stacked (4:5) or side by side (16:9)
const Layout: React.FC<{ wide: boolean; kicker: string; lines: [string, string]; soft?: boolean; body?: string; children: React.ReactNode }> =
  ({ wide, kicker, lines, soft, body, children }) => {
    const f = useCurrentFrame();
    const ls = interpolate(f, [2, 20], [0.4, 0.08], { ...clamp, easing: ease });
    const text = (
      <div style={{ width: wide ? 560 : 912, flexShrink: 0 }}>
        <div style={{ opacity: interpolate(f, [2, 12], [0, 1], clamp), fontSize: 24, fontWeight: 700, color: C.accent, letterSpacing: `${ls}em`,
          textTransform: "uppercase", display: "flex", alignItems: "center", gap: 14 }}>
          <i style={{ display: "block", height: 4, borderRadius: 2, width: interpolate(f, [4, 18], [0, 36], { ...clamp, easing: ease }),
            background: `linear-gradient(90deg, ${RAIN.slice(0, 5).join(",")})` }} />{kicker}
        </div>
        <div style={{ fontSize: wide ? 58 : 66, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.05, marginTop: 14, color: C.ink }}>
          <div><Words text={lines[0]} start={6} /></div>
          <div><Words text={lines[1]} start={12} color={soft ? C.muted : undefined} /></div>
        </div>
        {body && <div style={{ ...fadeUp(f, 20), fontSize: wide ? 25 : 28, lineHeight: 1.42, color: "#4d5158", marginTop: 22 }}>{body}</div>}
      </div>
    );
    return (
      <AbsoluteFill style={wide
        ? { flexDirection: "row", alignItems: "center", padding: "0 80px 0 90px", gap: 56 }
        : { flexDirection: "column", padding: "120px 64px 0 84px", gap: 48 }}>
        {text}
        <div style={{ flex: 1, position: "relative", display: "flex", justifyContent: wide ? "center" : "flex-start", alignItems: wide ? "center" : "flex-start" }}>{children}</div>
      </AbsoluteFill>
    );
  };

// ---------- scenes ----------

const Title: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const pop = useSpring(4, { damping: 9, mass: 0.7, stiffness: 140 });
  const squash = 1 + Math.sin(Math.min(1, Math.max(0, (f - 8) / 10)) * Math.PI) * 0.08;
  const push = interpolate(f, [0, 80], [1, 1.05], clamp);
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", textAlign: "center", transform: `scale(${push})` }}>
      <div style={{ position: "relative", width: 170, height: 170 }}>
        <Ring at={10} size={200} />
        <Img src={staticFile("logo.svg")} style={{ width: 170, height: 170, transform: `translateY(${(1 - pop) * -260}px) scale(${pop * squash}, ${pop / squash}) rotate(${(1 - pop) * -30}deg)` }} />
        <Burst at={10} x={85} y={85} n={18} reach={190} />
      </div>
      <div style={{ ...fadeUp(f, 14), marginTop: 30 }}><Brand size={96} mark={false} /></div>
      <div style={{ fontSize: wide ? 92 : 80, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.06, marginTop: 50 }}>
        <div><Words text="Download AI models once." start={22} step={3} /></div>
        <div><Words text="Keep them for good." start={34} step={3} color={C.muted} /></div>
      </div>
    </AbsoluteFill>
  );
};

// why it matters: things that happen to models you don't keep yourself
const Hook: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const items = ["Models get deleted.", "Repos go private.", "Files change, same name."];
  const answer = spring({ frame: f - 53, fps, config: { damping: 11, mass: 0.7 } });
  return (
    <AbsoluteFill style={{ transform: `translate(${shake(f, 4, 8) + shake(f, 26, 8) + shake(f, 48, 8)}px, 0)` }}>
      <div style={{ position: "absolute", left: wide ? 260 : 84, right: wide ? 0 : 84, top: "50%", transform: "translateY(-50%)",
        display: "flex", flexDirection: "column", gap: wide ? 18 : 22 }}>
        {items.map((t, i) => {
          const at = 4 + i * 22;
          const p = spring({ frame: f - at, fps, config: { damping: 13, mass: 0.6 } });
          const dim = interpolate(f, [at + 20, at + 30], [1, 0.38], clamp);
          return (
            <div key={t} style={{ display: "flex", alignItems: "center", gap: 26, opacity: Math.min(1, p * 2) * dim,
              transform: `scale(${1.5 - 0.5 * p})`, transformOrigin: "left center" }}>
              <div style={{ width: wide ? 64 : 58, height: wide ? 64 : 58, flex: "none", borderRadius: 16, background: C.badSoft, color: C.bad,
                display: "grid", placeItems: "center", fontSize: wide ? 38 : 34, fontWeight: 800 }}>✕</div>
              <div style={{ fontSize: wide ? 84 : 64, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.05, position: "relative" }}>
                {t}
                <i style={{ position: "absolute", left: 0, top: "54%", height: 7, borderRadius: 4, background: C.bad, opacity: 0.85,
                  width: `${interpolate(f, [at + 12, at + 20], [0, 100], { ...clamp, easing: ease })}%` }} />
              </div>
            </div>
          );
        })}
        <div style={{ marginTop: wide ? 26 : 34, alignSelf: "flex-start", display: "flex", alignItems: "center", gap: 18, background: C.ink, color: "#fff",
          borderRadius: 22, padding: wide ? "24px 34px" : "22px 30px", fontSize: wide ? 46 : 40, fontWeight: 700, letterSpacing: "-0.025em",
          transform: `scale(${answer}) rotate(${(1 - answer) * -4}deg)`, transformOrigin: "left center", boxShadow: "0 20px 50px rgba(20,20,18,.3)" }}>
          <Img src={staticFile("logo.svg")} style={{ width: wide ? 54 : 48, height: wide ? 54 : 48 }} />
          Keep your own copy.
        </div>
      </div>
    </AbsoluteFill>
  );
};

const Library: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const w = wide ? 1130 : 932;
  const shown = 980;                                   // CSS px of the 1440-wide page that fit in the window
  const k = w / shown;                                 // window px per page px
  const h = w * (wide ? 0.66 : 0.82);
  const enter = spring({ frame: f - 2, fps, config: { damping: 16, mass: 0.9 } });
  const push = interpolate(f, [40, 118], [1, 1.1], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const CLICK = 50, SEAL = 58;
  const seal = spring({ frame: f - SEAL, fps, config: { damping: 9, mass: 0.6, stiffness: 180 } });
  const row = { x: 267 * k, y: 312 * k + 40, w: (shown - 280) * k, h: 82 * k };  // the first model's row
  const hl = spring({ frame: f - CLICK, fps, config: { damping: 20 } });
  const full = "sha256 9f1c2e7a3b44d0e1c58a6f2b7e90d4a1";
  const resolved = Math.floor(interpolate(f, [SEAL, SEAL + 22], [0, full.length], clamp));
  const hex = "0123456789abcdef";
  const hash = full.split("").map((c, i) => (i < 7 || i < resolved || c === " " ? c : hex[Math.floor(random(`h${i}${f}`) * 16)])).join("");
  return (
    <Layout wide={wide} kicker="Your archive" lines={["Every file pinned", "and verified."]}
      body="Each model is fixed to an upstream commit, checked against the publisher's SHA-256, stored read-only and re-checked every 90 days.">
      <div style={{ perspective: 2200 }}>
        <div style={{ position: "relative", transformStyle: "preserve-3d", opacity: Math.min(1, enter * 1.6),
          transform: `translate(${shake(f, SEAL, 9)}px, ${(1 - enter) * 260 + shake(f, SEAL + 1, 6)}px) rotateX(${(1 - enter) * 28}deg) rotateY(${(1 - enter) * -22}deg) scale(${push})`,
          transformOrigin: `${(row.x + 120) / w * 100}% ${(row.y / h) * 100}%` }}>
          <Window url="nas:8770" width={w}>
            <div style={{ overflow: "hidden", height: h, position: "relative" }}>
              <Img src={staticFile("library.png")} style={{ width: w * 1440 / shown }} />
              <div style={{ position: "absolute", left: row.x - 6, top: row.y - 40 - 4, width: row.w, height: row.h, borderRadius: 12,
                border: `3px solid ${C.ok}`, background: "rgba(29,115,71,.07)", opacity: hl, transform: `scale(${0.96 + 0.04 * hl})` }} />
            </div>
          </Window>
          <Cursor path={[[18, w * 0.9, h * 0.95], [CLICK - 4, row.x + 150, row.y + 16], [CLICK + 30, row.x + 150, row.y + 16]]} clickAt={CLICK} />
          <div style={{ position: "absolute", right: -18, top: wide ? -30 : -34, zIndex: 25, textAlign: "right" }}>
            <div style={{ display: "inline-block", transform: `scale(${seal})`, transformOrigin: "80% 50%", opacity: Math.min(1, seal * 3),
              background: C.okSoft, color: C.ok, border: `3px solid ${C.ok}`, borderRadius: 999, padding: "14px 28px", fontSize: 30, fontWeight: 800,
              boxShadow: "0 18px 44px rgba(20,60,40,.3)", rotate: `${(1 - seal) * 14}deg` }}>
              ✓ SHA-256 verified
            </div>
            {f >= SEAL && <div style={{ marginTop: 10, width: "fit-content", marginLeft: "auto", marginRight: 24, fontFamily: MONO, fontSize: 19, background: C.ink, color: "#e9e9e6",
              padding: "8px 14px", borderRadius: 10, opacity: interpolate(f, [SEAL + 2, SEAL + 8], [0, 1], clamp) }}>
              {hash}<span style={{ color: "#6fcf98" }}>{resolved >= full.length ? "  ✓ matches" : ""}</span>
            </div>}
          </div>
          <Burst at={SEAL} x={w - 150} y={wide ? 0 : -4} n={20} reach={180} />
        </div>
      </div>
    </Layout>
  );
};

// a machine card with placement bars, drawn like the app's "Runs on" panel
type Bar = { label: string; used: number; cap: number; color: string; hatch?: boolean };
const MachineCard: React.FC<{ name: string; spec: string; bars: Bar[]; level: "gpu" | "offload" | "no"; tps?: number; delay: number; width: number }> =
  ({ name, spec, bars, level, tps, delay, width }) => {
    const f = useCurrentFrame() - delay; const { fps } = useVideoConfig();
    const inn = spring({ frame: f, fps, config: { damping: 13, mass: 0.7 } });
    const p = spring({ frame: f - 8, fps, config: { damping: 18, mass: 1.1 } });
    const badge = { gpu: ["Full speed on the GPU", C.okSoft, C.ok], offload: ["Runs with part in RAM", C.warnSoft, C.warn], no: ["✕ Too big for this machine", C.badSoft, C.bad] }[level];
    const nope = level === "no" ? shake(f, 22, 12, 14) : 0;
    return (
      <div style={{ width, background: C.surface, border: `1px solid ${C.line}`, borderRadius: 18, padding: "22px 26px",
        boxShadow: "0 16px 44px rgba(30,20,60,.12)", opacity: Math.min(1, inn * 2),
        transform: `translateX(${(1 - inn) * 260 + nope}px) rotate(${(1 - inn) * 5}deg)` }}>
        <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
          <div style={{ fontSize: 30, fontWeight: 700, letterSpacing: "-0.02em" }}>{name}</div>
          <div style={{ fontSize: 19, color: C.muted, fontFamily: MONO }}>{spec}</div>
        </div>
        <div style={{ display: "inline-block", marginTop: 12, background: badge[1], color: badge[2], fontWeight: 600, fontSize: 20, padding: "5px 14px", borderRadius: 999,
          transform: `scale(${level === "no" ? interpolate(f, [20, 24, 30], [1, 1.12, 1], clamp) : 1})` }}>{level === "no" ? badge[0] : `● ${badge[0]}`}</div>
        {bars.map((b, i) => (
          <div key={i} style={{ marginTop: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 21 }}>
              <span style={{ fontWeight: 500 }}>{b.label}</span>
              <span style={{ fontFamily: MONO, color: C.muted, fontSize: 19 }}>{(b.used * Math.min(1, p)).toFixed(1)} of {b.cap.toFixed(1)} GB</span>
            </div>
            <div style={{ height: 12, borderRadius: 6, background: "#efeee9", marginTop: 7 }}>
              <div style={{ height: "100%", width: `${Math.min(100, (b.used / b.cap) * 100 * p)}%`, borderRadius: 6, background: b.hatch
                ? `repeating-linear-gradient(135deg, ${b.color} 0 6px, #d9d4ca 6px 12px)` : b.color, boxShadow: p > 0.05 && !b.hatch ? `0 0 14px ${b.color}66` : "none" }} />
            </div>
          </div>
        ))}
        {tps !== undefined && (
          <div style={{ marginTop: 16, display: "flex", alignItems: "baseline", gap: 12 }}>
            <span style={{ fontSize: 22, color: "#c08a00" }}>⚡</span>
            <span style={{ fontFamily: MONO, fontSize: 38, fontWeight: 600 }}>~{Math.round(tps * Math.min(1, p))} tok/s</span>
            <span style={{ fontSize: 18, color: C.muted }}>estimated</span>
          </div>
        )}
        {level === "no" && <div style={{ marginTop: 14, fontSize: 21, color: C.muted }}>Needs 32 GB; this laptop has 18 GB for the GPU.</div>}
      </div>
    );
  };

const Fit: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const w = wide ? 760 : 900;
  return (
    <Layout wide={wide} kicker="Every machine" lines={["Know what runs where.", "And how fast."]} soft
      body={wide ? "Qwen4-35B-A3B, 32 GB with working memory, checked against each computer: how it would split across GPUs and RAM, or if it's too big." : undefined}>
      <div style={{ display: "flex", flexDirection: "column", gap: wide ? 18 : 22, zoom: wide ? 1.1 : 1.04 }}>
        {!wide && <div style={{ ...fadeUp(f, 10), fontSize: 26, color: C.muted, marginTop: -26 }}>Qwen4-35B-A3B · 32 GB with working memory</div>}
        <MachineCard name="workstation" spec="2× RTX 3090 · 128 GB" level="gpu" tps={85} delay={9} width={w}
          bars={[{ label: "RTX 3090", used: 16.1, cap: 24, color: C.gpu1 }, { label: "RTX 3090", used: 16.1, cap: 24, color: C.gpu2 }]} />
        <MachineCard name="my-pc" spec="RTX 4070 Ti SUPER · 64 GB" level="offload" tps={18} delay={23} width={w}
          bars={[{ label: "RTX 4070 Ti SUPER", used: 16, cap: 16, color: C.gpu1 }, { label: "System RAM", used: 16.3, cap: 52, color: C.ram, hatch: true }]} />
        <MachineCard name="laptop" spec="Apple M3 Pro · 18 GB" level="no" delay={37} width={w} bars={[]} />
      </div>
    </Layout>
  );
};

const CMD = "ollama pull nas.your-tailnet.ts.net/library/best-coding";
const TYPE_FROM = TL.typing[0] - S.connect, TYPE_TO = TL.typing[1] - S.connect;
const LINES: [string, number][] = [
  ["pulling manifest", 46], ["pulling 9f1c2e7a3b44", 50], ["verifying sha256 digest", 82], ["writing manifest", 86], ["success", 90],
];
const CLIENTS = ["Ollama", "llama.cpp", "LM Studio", "ComfyUI", "Hugging Face tools", "Agents"];

const Connect: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame(); const { fps } = useVideoConfig();
  const w = wide ? 1130 : 932;
  const n = Math.floor(interpolate(f, [TYPE_FROM, TYPE_TO], [0, CMD.length], clamp));
  const typed = CMD.slice(0, n);
  const cursor = Math.floor(f / 8) % 2 === 0 || (f >= TYPE_FROM && f < TYPE_TO);
  const dl = interpolate(f, [52, 80], [0, 1], { ...clamp, easing: Easing.inOut(Easing.quad) });
  const ok = spring({ frame: f - 90, fps, config: { damping: 12 } });
  const enter = spring({ frame: f - 2, fps, config: { damping: 15, mass: 0.8 } });
  return (
    <Layout wide={wide} kicker="Load anywhere" lines={["From your network,", "not the internet."]}
      body="Ollama, llama.cpp, LM Studio, ComfyUI, Hugging Face tools and agents pull from the archive. Aliases like best-coding follow the best model that fits.">
      <div style={{ display: "flex", flexDirection: "column", gap: 26 }}>
        <div style={{ width: w, background: "#16171a", borderRadius: 22, padding: "26px 30px 30px", position: "relative", overflow: "hidden",
          boxShadow: `0 30px 70px rgba(20,20,18,.32), 0 0 0 ${ok * 4}px rgba(111,207,152,${0.5 * (1 - Math.min(1, Math.max(0, (f - 90) / 25)))})`,
          fontFamily: MONO, fontSize: wide ? 25 : 22, whiteSpace: "nowrap", lineHeight: 1.6, color: "#ececea",
          opacity: Math.min(1, enter * 2), transform: `translateY(${(1 - enter) * 120}px) scale(${0.92 + 0.08 * enter})` }}>
          <div style={{ display: "flex", gap: 9, marginBottom: 18 }}>
            {["#ff5f57", "#febc2e", "#28c840"].map((c) => <i key={c} style={{ width: 13, height: 13, borderRadius: 7, background: c, display: "block" }} />)}
          </div>
          <div><span style={{ color: "#6fcf98" }}>~ $</span> {typed}{cursor && <span style={{ background: "#ececea", color: "transparent" }}>_</span>}</div>
          {LINES.map(([t, at]) => f >= at && (
            <div key={t} style={{ color: t === "success" ? "#6fcf98" : "#a0a3a8", whiteSpace: "pre", fontWeight: t === "success" ? 700 : 400,
              transform: t === "success" ? `scale(${0.9 + 0.1 * ok})` : undefined, transformOrigin: "left center" }}>
              {t.startsWith("pulling 9") ? <>
                {t}  <span style={{ display: "inline-block", width: wide ? 260 : 170, height: 14, borderRadius: 7, background: "#2c2e33", verticalAlign: "middle", overflow: "hidden" }}>
                  <span style={{ display: "block", height: "100%", width: `${dl * 100}%`, background: `linear-gradient(90deg, ${RAIN.slice(3, 6).join(",")})` }} />
                </span>  {(dl * 29.8).toFixed(1)} / 29.8 GB
              </> : t === "success" ? "✓ success" : t}
            </div>
          ))}
          <div style={{ position: "absolute", inset: 0, background: "#6fcf98", opacity: interpolate(f, [90, 92, 104], [0, 0.18, 0], clamp), pointerEvents: "none" }} />
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, maxWidth: w }}>
          {CLIENTS.map((c, i) => {
            const p = spring({ frame: f - 18 - i * 4, fps, config: { damping: 12, mass: 0.6 } });
            return <div key={c} style={{ background: C.surface, border: `1px solid ${C.line}`, borderRadius: 999, padding: "10px 20px", fontSize: 23, fontWeight: 600,
              boxShadow: "0 8px 22px rgba(30,20,60,.1)", transform: `translateY(${(1 - p) * 40}px) scale(${p})`, opacity: Math.min(1, p * 2) }}>{c}</div>;
          })}
        </div>
      </div>
    </Layout>
  );
};

const End: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const pop = useSpring(3, { damping: 9, mass: 0.7, stiffness: 150 });
  const chips = ["Open source", "One container on your NAS", "Light and dark, phone too"];
  const url = "github.com/spoisseroux/modellocker";
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", textAlign: "center", transform: `scale(${interpolate(f, [0, 90], [1.03, 1], clamp)})` }}>
      <div style={{ position: "relative" }}>
        <Ring at={6} size={150} />
        <div style={{ transform: `scale(${pop})` }}><Brand size={110} /></div>
        <Burst at={6} x={70} y={55} n={16} reach={200} />
      </div>
      <div style={{ fontSize: wide ? 54 : 46, fontWeight: 800, letterSpacing: "-0.03em", marginTop: 40, maxWidth: wide ? 1100 : 900, lineHeight: 1.1 }}>
        <Words text="Your own copy of every model you rely on." start={12} step={2} />
      </div>
      <div style={{ ...fadeUp(f, 28), display: "flex", gap: 12, marginTop: 36, flexWrap: "wrap", justifyContent: "center", maxWidth: 980 }}>
        {chips.map((c) => <div key={c} style={{ fontSize: 24, fontWeight: 600, color: C.ink, background: "rgba(255,255,255,.8)", border: `1px solid ${C.line}`,
          borderRadius: 999, padding: "9px 20px" }}>{c}</div>)}
      </div>
      <div style={{ ...fadeUp(f, 36), fontFamily: MONO, fontSize: 32, marginTop: 44, color: C.ink, position: "relative", paddingBottom: 10 }}>
        {url}
        <i style={{ position: "absolute", left: 0, bottom: 0, height: 5, borderRadius: 3, background: `linear-gradient(90deg, ${RAIN.join(",")})`,
          width: `${interpolate(f, [44, 64], [0, 100], { ...clamp, easing: ease })}%` }} />
      </div>
    </AbsoluteFill>
  );
};

export const Main: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const scenes: [number, number, React.FC<{ wide: boolean }>][] = [
    [S.title, S.hook, Title], [S.hook, S.lib, Hook], [S.lib, S.fit, Library], [S.fit, S.connect, Fit],
    [S.connect, S.end, Connect], [S.end, TOTAL, End],
  ];
  const glow = f < S.hook ? 1.3 : f >= S.end ? 1.4 : 0.8;
  return (
    <AbsoluteFill style={{ fontFamily: "Inter, sans-serif", color: C.ink, fontFeatureSettings: "'cv11'" }}>
      <Fonts />
      <Audio src={staticFile("soundtrack.wav")} />
      <Backdrop wide={wide} glow={glow} />
      {scenes.map(([from, to, Scene], i) => (
        <Sequence key={i} from={from} durationInFrames={to - from}><Scene wide={wide} /></Sequence>
      ))}
      {/* small brand mark on content scenes */}
      <Sequence from={S.lib} durationInFrames={S.end - S.lib}>
        <div style={{ position: "absolute", left: wide ? 90 : 84, top: wide ? 54 : 44 }}><Brand size={40} /></div>
      </Sequence>
      {CUTS.map((c) => <Wipe key={c} at={c} />)}
      {/* fade out at the very end */}
      <AbsoluteFill style={{ background: C.paper, opacity: interpolate(f, [TOTAL - 12, TOTAL], [0, 1], clamp), pointerEvents: "none" }} />
    </AbsoluteFill>
  );
};
