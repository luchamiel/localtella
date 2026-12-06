import "@fontsource/playfair-display/600.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/poppins/600.css";
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

// Sistema de marca Michel AI Solutions
export const BRAND = {
  bg: "#081120",
  bg2: "#0c1a2e",
  copper: "#c9722e",
  copper2: "#e0954f",
  ink: "#f7f4ec",
  ink2: "#9fb0c6",
  line: "rgba(247,244,236,.14)",
  display: "'Playfair Display', Georgia, serif",
  body: "Inter, 'Segoe UI', sans-serif",
  ui: "Poppins, Inter, sans-serif",
};

export type Base = { w: number; h: number; seconds: number };
export type IntroProps = Base & { eyebrow: string; title: string; subtitle: string };
export type LowerThirdProps = Base & { title: string; subtitle: string; position: "left" | "right" };
export type CalloutProps = Base & { eyebrow: string; text: string; position: "tr" | "tl" | "br" | "bl" };
export type OutroProps = Base & { brand: string; cta: string; url: string };

// Entrada con muelle y salida suave en los últimos 12 fotogramas.
const useInOut = (delay = 0) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const enter = spring({ frame: frame - delay, fps, config: { damping: 200, mass: 0.8 } });
  const exit = interpolate(frame, [durationInFrames - 12, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return { enter, exit, v: Math.min(enter, exit) };
};

const Eyebrow: React.FC<{ text: string; size: number; delay?: number }> = ({ text, size, delay = 0 }) => {
  const { v } = useInOut(delay);
  return (
    <div style={{ fontFamily: BRAND.ui, fontWeight: 600, fontSize: size, letterSpacing: "0.28em", textTransform: "uppercase",
      color: BRAND.copper2, opacity: v, transform: `translateY(${(1 - v) * size}px)` }}>
      {text}
    </div>
  );
};

const Fondo: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const x = interpolate(frame, [0, durationInFrames], [30, 70]);
  return (
    <AbsoluteFill style={{ background: `radial-gradient(ellipse 70% 60% at ${x}% 40%, rgba(201,114,46,.22), transparent 70%), ${BRAND.bg}` }} />
  );
};

export const Intro: React.FC<IntroProps> = ({ eyebrow, title, subtitle }) => {
  const { width, height } = useVideoConfig();
  const u = Math.min(width, height);
  const { v } = useInOut(6);
  const sub = useInOut(14).v;
  const linea = useInOut(10).v;
  return (
    <AbsoluteFill style={{ opacity: useInOut().exit }}>
      <Fondo />
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", textAlign: "center", padding: u * 0.08, gap: u * 0.035 }}>
        {eyebrow ? <Eyebrow text={eyebrow} size={u * 0.028} /> : null}
        <div style={{ fontFamily: BRAND.display, fontWeight: 600, fontSize: u * (title.length > 40 ? 0.07 : 0.095), lineHeight: 1.08,
          color: BRAND.ink, opacity: v, transform: `translateY(${(1 - v) * u * 0.04}px)`, maxWidth: width * 0.86, textWrap: "balance" }}>
          {title}
        </div>
        <div style={{ width: u * 0.12 * linea, height: Math.max(3, u * 0.004), background: BRAND.copper, borderRadius: 4 }} />
        {subtitle ? (
          <div style={{ fontFamily: BRAND.body, fontSize: u * 0.034, color: BRAND.ink2, opacity: sub, maxWidth: width * 0.8 }}>{subtitle}</div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const LowerThird: React.FC<LowerThirdProps> = ({ title, subtitle, position }) => {
  const { width, height } = useVideoConfig();
  const u = Math.min(width, height);
  const { enter, exit } = useInOut();
  const t = useInOut(5).v;
  const izq = position !== "right";
  const desliza = (1 - enter) * u * 0.5 * (izq ? -1 : 1);
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", bottom: height * (height > width ? 0.24 : 0.12), [izq ? "left" : "right"]: width * 0.05,
        display: "flex", alignItems: "stretch", transform: `translateX(${desliza}px)`, opacity: exit,
        boxShadow: "0 18px 50px rgba(0,0,0,.35)", borderRadius: u * 0.012, overflow: "hidden", maxWidth: width * 0.8 }}>
        <div style={{ width: Math.max(6, u * 0.008), background: `linear-gradient(${BRAND.copper2}, ${BRAND.copper})` }} />
        <div style={{ background: "rgba(8,17,32,.92)", padding: `${u * 0.022}px ${u * 0.035}px`, borderTop: `1px solid ${BRAND.line}` }}>
          <div style={{ fontFamily: BRAND.ui, fontWeight: 600, fontSize: u * 0.04, color: BRAND.ink, lineHeight: 1.15, opacity: t }}>{title}</div>
          {subtitle ? (
            <div style={{ fontFamily: BRAND.body, fontWeight: 500, fontSize: u * 0.026, color: BRAND.ink2, marginTop: u * 0.006, opacity: t }}>
              {subtitle}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const Callout: React.FC<CalloutProps> = ({ eyebrow, text, position }) => {
  const { width, height } = useVideoConfig();
  const u = Math.min(width, height);
  const { enter, exit } = useInOut();
  const m = u * 0.05;
  const pos: React.CSSProperties = {
    [position[0] === "t" ? "top" : "bottom"]: position[0] === "t" ? m : height * 0.18,
    [position[1] === "l" ? "left" : "right"]: m,
  };
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", ...pos, opacity: exit, transform: `scale(${0.85 + 0.15 * enter})`,
        transformOrigin: `${position[1] === "l" ? "left" : "right"} ${position[0] === "t" ? "top" : "bottom"}`,
        background: "rgba(12,26,46,.94)", border: `1px solid ${BRAND.line}`, borderRadius: u * 0.02,
        padding: `${u * 0.022}px ${u * 0.03}px`, maxWidth: width * (height > width ? 0.8 : 0.36),
        boxShadow: "0 18px 50px rgba(0,0,0,.35)" }}>
        {eyebrow ? <Eyebrow text={eyebrow} size={u * 0.02} delay={4} /> : null}
        <div style={{ fontFamily: BRAND.display, fontWeight: 600, fontSize: u * 0.045, lineHeight: 1.15, color: BRAND.ink,
          marginTop: eyebrow ? u * 0.008 : 0, opacity: enter }}>
          {text}
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const Outro: React.FC<OutroProps> = ({ brand, cta, url }) => {
  const { width, height } = useVideoConfig();
  const u = Math.min(width, height);
  const a = useInOut(0).v;
  const b = useInOut(8).v;
  const c = useInOut(14).v;
  return (
    <AbsoluteFill>
      <Fondo />
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", textAlign: "center", gap: u * 0.035, padding: u * 0.08 }}>
        <div style={{ fontFamily: BRAND.display, fontWeight: 600, fontSize: u * 0.08, color: BRAND.ink, opacity: a,
          transform: `translateY(${(1 - a) * u * 0.03}px)` }}>
          {brand}
        </div>
        {cta ? <div style={{ fontFamily: BRAND.body, fontSize: u * 0.038, color: BRAND.ink2, opacity: b, maxWidth: width * 0.8 }}>{cta}</div> : null}
        {url ? (
          <div style={{ fontFamily: BRAND.ui, fontWeight: 600, fontSize: u * 0.032, color: BRAND.bg, background: BRAND.copper2,
            padding: `${u * 0.014}px ${u * 0.035}px`, borderRadius: 999, opacity: c, transform: `scale(${0.9 + 0.1 * c})` }}>
            {url}
          </div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
