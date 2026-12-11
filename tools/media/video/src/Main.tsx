import React from "react";
import {
  AbsoluteFill, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Easing,
} from "remotion";

// Brand tokens (docs/brand/README.md)
const C = {
  paper: "#f7f6f2", surface: "#ffffff", ink: "#16171a", muted: "#676b72", line: "#e4e2db", accent: "#2b55c0",
  ok: "#1d7347", okSoft: "#e5f2ea", warn: "#8a5800", warnSoft: "#fbf0d9", bad: "#b3261e",
  gpu1: "#3b6fe0", gpu2: "#8a5be8", ram: "#b8b2a6",
};
const SPECTRUM = "linear-gradient(90deg,#ff2d6f,#ff6a3d 22%,#c03cff 55%,#3a6bff 85%,#14a3ff)";
const MONO = "ui-monospace, 'SF Mono', 'Cascadia Mono', Consolas, monospace";

// scene starts (frames at 30 fps)
const S = { title: 0, lib: 90, fit: 215, starter: 420, connect: 525, end: 660 };
export const TOTAL = 760;

const Fonts = () => (
  <style>{`
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Regular.ttf")});font-weight:400}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Medium.ttf")});font-weight:500}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-SemiBold.ttf")});font-weight:600}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-Bold.ttf")});font-weight:700}
    @font-face{font-family:Inter;src:url(${staticFile("Inter-ExtraBold.ttf")});font-weight:800}
  `}</style>
);

const ease = Easing.bezier(0.2, 0.8, 0.2, 1);
const fadeUp = (f: number, start: number, dist = 30, dur = 18) => ({
  opacity: interpolate(f, [start, start + dur], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
  transform: `translateY(${interpolate(f, [start, start + dur], [dist, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease })}px)`,
});
// fade a whole scene in and out
const SceneFade: React.FC<{ len: number; children: React.ReactNode }> = ({ len, children }) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 10, len - 10, len], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return <AbsoluteFill style={{ opacity: o }}>{children}</AbsoluteFill>;
};

const Glow: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <div style={{
        position: "absolute", left: "50%", top: "62%", width: 1500, height: 1100, marginLeft: -750, marginTop: -550,
        borderRadius: "50%", filter: "blur(140px)", opacity: 0.26,
        background: "conic-gradient(from 200deg,#ff3d6e,#ff9a1f,#ffe14d,#3ddc84,#22b8ff,#6b5bff,#d64bff,#ff3d6e)",
        transform: `rotate(${f * 0.25}deg)`,
      }} />
    </AbsoluteFill>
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

// caption + visual, stacked (4:5) or side by side (16:9)
const Layout: React.FC<{ wide: boolean; kicker: string; title: React.ReactNode; body?: string; children: React.ReactNode }> =
  ({ wide, kicker, title, body, children }) => {
    const f = useCurrentFrame();
    const text = (
      <div style={{ width: wide ? 760 : 912, flexShrink: 0 }}>
        <div style={{ ...fadeUp(f, 4), fontSize: 24, fontWeight: 700, color: C.accent, letterSpacing: "0.08em", textTransform: "uppercase" }}>{kicker}</div>
        <div style={{ ...fadeUp(f, 8), fontSize: wide ? 60 : 62, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.05, marginTop: 14, color: C.ink }}>{title}</div>
        {body && <div style={{ ...fadeUp(f, 14), fontSize: 28, lineHeight: 1.4, color: "#4d5158", marginTop: 22 }}>{body}</div>}
      </div>
    );
    return (
      <AbsoluteFill style={wide
        ? { flexDirection: "row", alignItems: "center", padding: "0 90px", gap: 70 }
        : { flexDirection: "column", padding: "120px 84px 0", gap: 56 }}>
        {text}
        <div style={{ flex: 1, position: "relative", display: "flex", justifyContent: wide ? "center" : "flex-start", alignItems: wide ? "center" : "flex-start" }}>{children}</div>
      </AbsoluteFill>
    );
  };

const Window: React.FC<{ url: string; width: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ url, width, children, style }) => (
  <div style={{ width, borderRadius: 22, overflow: "hidden", background: C.surface, border: "1px solid rgba(0,0,0,.08)",
    boxShadow: "0 2px 0 rgba(0,0,0,.04), 0 30px 80px rgba(30,20,60,.26)", ...style }}>
    <div style={{ height: 40, background: "#ecebe7", display: "flex", alignItems: "center", gap: 9, paddingLeft: 18, borderBottom: "1px solid #dddcd6" }}>
      {[0, 1, 2].map((i) => <i key={i} style={{ width: 13, height: 13, borderRadius: 7, background: "#d6d4cd", display: "block" }} />)}
      <b style={{ marginLeft: 20, fontWeight: 500, fontSize: 16, color: "#7a7d83", background: C.paper, padding: "4px 16px", borderRadius: 7 }}>{url}</b>
    </div>
    {children}
  </div>
);

// ---------- scenes ----------

const Title: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame: f, fps, config: { damping: 12, mass: 0.7 } });
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", textAlign: "center" }}>
      <Img src={staticFile("logo.svg")} style={{ width: 170, height: 170, transform: `scale(${pop}) rotate(${(1 - pop) * -20}deg)` }} />
      <div style={{ ...fadeUp(f, 10), marginTop: 30 }}><Brand size={96} mark={false} /></div>
      <div style={{ fontSize: wide ? 92 : 80, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.04, marginTop: 56 }}>
        <div style={{ ...fadeUp(f, 24, 40) }}>Download AI models once.</div>
        <div style={{ ...fadeUp(f, 34, 40), background: SPECTRUM, WebkitBackgroundClip: "text", color: "transparent" }}>Keep them for good.</div>
      </div>
    </AbsoluteFill>
  );
};

const Library: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const w = wide ? 880 : 912;
  const rise = interpolate(f, [6, 30], [120, 0], { extrapolateRight: "clamp", extrapolateLeft: "clamp", easing: ease });
  const zoom = interpolate(f, [20, 125], [1, 1.12], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const seal = spring({ frame: f - 46, fps, config: { damping: 11 } });
  return (
    <Layout wide={wide} kicker="Your archive" title={<>Every file pinned<br />and verified.</>}
      body="Each model is fixed to an upstream commit, checked against the publisher's SHA-256, stored read-only and re-checked every 90 days.">
      <div style={{ transform: `translateY(${rise}px)`, opacity: interpolate(f, [6, 20], [0, 1], { extrapolateRight: "clamp" }), position: "relative" }}>
        <Window url="nas:8770" width={w}>
          <div style={{ overflow: "hidden", height: w * 0.6 }}>
            <Img src={staticFile("library.png")} style={{ width: w, transform: `scale(${zoom})`, transformOrigin: "40% 30%" }} />
          </div>
        </Window>
        <div style={{ position: "absolute", right: -18, top: wide ? -26 : -30, transform: `scale(${seal})`, background: C.okSoft, color: C.ok,
          border: `2px solid ${C.ok}`, borderRadius: 999, padding: "14px 26px", fontSize: 28, fontWeight: 700, boxShadow: "0 14px 40px rgba(20,60,40,.25)" }}>
          ✓ SHA-256 verified
        </div>
      </div>
    </Layout>
  );
};

// a machine card with animated placement bars, drawn like the app's "Runs on" panel
type Bar = { label: string; used: number; cap: number; color: string; hatch?: boolean };
const MachineCard: React.FC<{ name: string; spec: string; bars: Bar[]; level: "gpu" | "offload" | "no"; tps?: number; delay: number; width: number }> =
  ({ name, spec, bars, level, tps, delay, width }) => {
    const f = useCurrentFrame() - delay;
    const p = interpolate(f, [10, 50], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease });
    const badge = { gpu: ["Full speed on the GPU", C.okSoft, C.ok], offload: ["Runs with part in RAM", C.warnSoft, C.warn], no: ["Too big to run", "#efeee9", C.muted] }[level];
    return (
      <div style={{ ...fadeUp(f, 0, 40), width, background: C.surface, border: `1px solid ${C.line}`, borderRadius: 18, padding: "22px 26px",
        boxShadow: "0 16px 44px rgba(30,20,60,.12)" }}>
        <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
          <div style={{ fontSize: 30, fontWeight: 700, letterSpacing: "-0.02em" }}>{name}</div>
          <div style={{ fontSize: 19, color: C.muted, fontFamily: MONO }}>{spec}</div>
        </div>
        <div style={{ display: "inline-block", marginTop: 12, background: badge[1], color: badge[2], fontWeight: 600, fontSize: 20, padding: "5px 14px", borderRadius: 999 }}>● {badge[0]}</div>
        {bars.map((b, i) => (
          <div key={i} style={{ marginTop: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 21 }}>
              <span style={{ fontWeight: 500 }}>{b.label}</span>
              <span style={{ fontFamily: MONO, color: C.muted, fontSize: 19 }}>{(b.used * p).toFixed(1)} of {b.cap.toFixed(1)} GB</span>
            </div>
            <div style={{ height: 12, borderRadius: 6, background: "#efeee9", marginTop: 7, overflow: "hidden" }}>
              <div style={{ height: "100%", width: `${(b.used / b.cap) * 100 * p}%`, borderRadius: 6, background: b.hatch
                ? `repeating-linear-gradient(135deg, ${b.color} 0 6px, #d9d4ca 6px 12px)` : b.color }} />
            </div>
          </div>
        ))}
        {tps !== undefined && (
          <div style={{ marginTop: 16, display: "flex", alignItems: "baseline", gap: 12 }}>
            <span style={{ fontSize: 22, color: "#c08a00" }}>⚡</span>
            <span style={{ fontFamily: MONO, fontSize: 38, fontWeight: 600 }}>~{Math.round(tps * p)} tok/s</span>
          </div>
        )}
        {level === "no" && <div style={{ marginTop: 16, fontSize: 21, color: C.muted }}>Needs 32 GB; this laptop has 18 GB for the GPU.</div>}
      </div>
    );
  };

const Fit: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const w = wide ? 720 : 912;
  const cards = [
    <MachineCard key="ws" name="workstation" spec="2× RTX 3090 · 128 GB" level="gpu" tps={85} delay={18} width={w}
      bars={[{ label: "RTX 3090", used: 16.1, cap: 24, color: C.gpu1 }, { label: "RTX 3090", used: 16.1, cap: 24, color: C.gpu2 }]} />,
    <MachineCard key="pc" name="my-pc" spec="RTX 4070 Ti SUPER · 64 GB" level="offload" tps={18} delay={58} width={w}
      bars={[{ label: "RTX 4070 Ti SUPER", used: 16, cap: 16, color: C.gpu1 }, { label: "System RAM", used: 16.3, cap: 52, color: C.ram, hatch: true }]} />,
    <MachineCard key="lt" name="laptop" spec="Apple M3 Pro · 18 GB" level="no" delay={98} width={w} bars={[]} />,
  ];
  return (
    <Layout wide={wide} kicker="Every machine" title={<>Know what runs where.<br /><span style={{ background: SPECTRUM, WebkitBackgroundClip: "text", color: "transparent" }}>And how fast.</span></>}
      body={wide ? "Qwen4-35B-A3B, 32 GB with working memory, checked against each computer: split across GPUs, spilled into RAM, or too big." : undefined}>
      <div style={{ display: "flex", flexDirection: "column", gap: wide ? 18 : 22 }}>
        {!wide && <div style={{ ...fadeUp(f, 12), fontSize: 26, color: C.muted, marginTop: -26 }}>Qwen4-35B-A3B · 32 GB with working memory</div>}
        {cards}
      </div>
    </Layout>
  );
};

const Starter: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const w = wide ? 880 : 912;
  const pan = interpolate(f, [10, 100], [0, -w * 0.18], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.quad) });
  return (
    <Layout wide={wide} kicker="Getting started" title={<>Start from a<br />hand-checked set.</>}
      body="Open models for chat, coding, images, speech and video, each marked with whether it runs at full speed on your machine.">
      <div style={fadeUp(f, 6, 100, 24)}>
        <Window url="nas:8770/starter" width={w}>
          <div style={{ overflow: "hidden", height: wide ? w * 0.62 : w * 0.8 }}>
            <Img src={staticFile("starter.png")} style={{ width: w * 1.25, marginLeft: -w * 0.25, transform: `translateY(${pan - w * 0.06}px)` }} />
          </div>
        </Window>
      </div>
    </Layout>
  );
};

const LINES: [string, number][] = [
  ["pulling manifest", 62],
  ["pulling 9f1c2e7a3b44... 100% ▕██████████▏ 29.8 GB", 74],
  ["verifying sha256 digest", 92],
  ["writing manifest", 100],
  ["success", 106],
];
const CMD = "ollama pull --insecure nas:8770/library/best-coding";

const Connect: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const w = wide ? 880 : 912;
  const typed = CMD.slice(0, Math.max(0, Math.floor((f - 18) * 1.4)));
  const cursor = Math.floor(f / 8) % 2 === 0 && typed.length < CMD.length + 1;
  return (
    <Layout wide={wide} kicker="Load anywhere" title={<>From your network,<br />not the internet.</>}
      body="Ollama, llama.cpp, LM Studio, ComfyUI, Hugging Face tools and agents pull from the archive. Aliases like best-coding follow the best model that fits.">
      <div style={{ ...fadeUp(f, 6, 80, 22), width: w, background: "#16171a", borderRadius: 22, padding: "26px 30px 34px",
        boxShadow: "0 30px 80px rgba(30,20,60,.35)", fontFamily: MONO, fontSize: wide ? 21 : 22, whiteSpace: "nowrap", overflow: "hidden", lineHeight: 1.6, color: "#ececea" }}>
        <div style={{ display: "flex", gap: 9, marginBottom: 18 }}>
          {["#ff5f57", "#febc2e", "#28c840"].map((c) => <i key={c} style={{ width: 13, height: 13, borderRadius: 7, background: c, display: "block" }} />)}
        </div>
        <div><span style={{ color: "#6fcf98" }}>~ $</span> {typed}{cursor && <span style={{ background: "#ececea", color: "transparent" }}>_</span>}</div>
        {LINES.map(([t, at]) => f >= at && (
          <div key={t} style={{ color: t === "success" ? "#6fcf98" : "#a0a3a8", whiteSpace: "pre" }}>
            {t.includes("100%") ? t.replace("100%", `${Math.min(100, Math.round((f - at) * 8))}%`.padStart(4)) : t}
          </div>
        ))}
      </div>
    </Layout>
  );
};

const End: React.FC<{ wide: boolean }> = ({ wide }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame: f, fps, config: { damping: 13 } });
  const chips = ["Open source", "One container on your NAS", "Light and dark, phone too"];
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", textAlign: "center" }}>
      <div style={{ transform: `scale(${0.85 + 0.15 * pop})`, opacity: pop }}><Brand size={110} /></div>
      <div style={{ ...fadeUp(f, 12), fontSize: wide ? 50 : 46, fontWeight: 700, letterSpacing: "-0.03em", marginTop: 40, maxWidth: 900 }}>
        Your own copy of every model you rely on.
      </div>
      <div style={{ ...fadeUp(f, 22), display: "flex", gap: 14, marginTop: 40, flexWrap: "wrap", justifyContent: "center", maxWidth: 940 }}>
        {chips.map((c) => <div key={c} style={{ background: "rgba(255,255,255,.92)", border: "1px solid rgba(0,0,0,.08)", borderRadius: 999,
          padding: "13px 24px", fontSize: 25, fontWeight: 600, boxShadow: "0 6px 20px rgba(30,20,60,.1)" }}>{c}</div>)}
      </div>
      <div style={{ ...fadeUp(f, 32), fontFamily: MONO, fontSize: 30, marginTop: 46, color: C.accent }}>github.com/spoisseroux/modellocker</div>
    </AbsoluteFill>
  );
};

export const Main: React.FC<{ wide: boolean }> = ({ wide }) => {
  const scenes: [number, number, React.FC<{ wide: boolean }>][] = [
    [S.title, S.lib, Title], [S.lib, S.fit, Library], [S.fit, S.starter, Fit], [S.starter, S.connect, Starter],
    [S.connect, S.end, Connect], [S.end, TOTAL, End],
  ];
  return (
    <AbsoluteFill style={{ background: C.paper, fontFamily: "Inter, sans-serif", color: C.ink, fontFeatureSettings: "'cv11'" }}>
      <Fonts />
      <Glow />
      {scenes.map(([from, to, Scene], i) => (
        <Sequence key={i} from={from} durationInFrames={to - from + (i < scenes.length - 1 ? 8 : 0)}>
          <SceneFade len={to - from + (i < scenes.length - 1 ? 8 : 0)}><Scene wide={wide} /></SceneFade>
        </Sequence>
      ))}
      {/* small brand mark on content scenes */}
      <Sequence from={S.lib} durationInFrames={S.end - S.lib}>
        <div style={{ position: "absolute", left: wide ? 90 : 84, top: wide ? 54 : 44 }}><Brand size={40} /></div>
      </Sequence>
    </AbsoluteFill>
  );
};
