import React from "react";
import * as L from "lucide-react";
import * as SI from "simple-icons";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Base, BRAND } from "./Templates";

// icon: "lucide:Globe" (icono genérico) o "si:gmail" (logo de marca de simple-icons)
export type IconPopProps = Base & { icon: string; label: string; position: "top" | "left" | "right" };

const Icono: React.FC<{ icon: string; size: number }> = ({ icon, size }) => {
  const [lib, name] = icon.split(":");
  if (lib === "si") {
    const key = "si" + name.charAt(0).toUpperCase() + name.slice(1).toLowerCase();
    const s = (SI as unknown as Record<string, { path: string; hex: string } | undefined>)[key];
    if (s) {
      return (
        <svg width={size} height={size} viewBox="0 0 24 24">
          <path d={s.path} fill={`#${s.hex}`} />
        </svg>
      );
    }
  }
  const C = (L as unknown as Record<string, React.FC<{ size: number; color: string; strokeWidth: number }> | undefined>)[name] ?? L.Sparkles;
  return <C size={size} color={BRAND.copper} strokeWidth={2.2} />;
};

// Tarjeta que salta con rebote, flota un poco y se va encogiendo al final.
export const IconPop: React.FC<IconPopProps> = ({ icon, label, position }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const u = Math.min(width, height);
  const vertical = height > width;
  const pop = spring({ frame, fps, config: { damping: 9, mass: 0.6, stiffness: 140 } });
  const salida = interpolate(frame, [durationInFrames - 8, durationInFrames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const escala = pop * salida;
  const giro = interpolate(pop, [0, 1], [-10, 0]);
  const flota = Math.sin(frame / 9) * u * 0.006;
  const lado = position === "top" ? 0.5 : position === "left" ? 0.2 : 0.8;
  const top = position === "top" ? (vertical ? 0.17 : 0.12) : 0.42;
  const icono = u * (vertical ? 0.1 : 0.085);
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: width * lado, top: height * top + flota,
        transform: `translate(-50%, -50%) scale(${escala}) rotate(${giro}deg)`, opacity: Math.min(1, salida * 1.5),
        display: "flex", flexDirection: "column", alignItems: "center", gap: u * 0.014 }}>
        <div style={{ width: icono * 1.7, height: icono * 1.7, borderRadius: icono * 0.45, background: "#fff",
          display: "flex", alignItems: "center", justifyContent: "center",
          boxShadow: `0 ${u * 0.012}px ${u * 0.04}px rgba(0,0,0,.35), 0 0 0 ${Math.max(3, u * 0.004)}px ${BRAND.copper2}` }}>
          <Icono icon={icon} size={icono} />
        </div>
        {label ? (
          <div style={{ fontFamily: BRAND.ui, fontWeight: 600, fontSize: u * (vertical ? 0.05 : 0.04), color: "#fff",
            background: BRAND.copper, padding: `${u * 0.006}px ${u * 0.024}px`, borderRadius: u * 0.014, whiteSpace: "nowrap",
            boxShadow: "0 10px 30px rgba(0,0,0,.3)", transform: `scale(${spring({ frame: frame - 4, fps, config: { damping: 11 } })})` }}>
            {label}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
