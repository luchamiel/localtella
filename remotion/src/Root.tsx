import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { IconPop, IconPopProps } from "./Efectos";
import { Base, Callout, CalloutProps, Intro, IntroProps, LowerThird, LowerThirdProps, Outro, OutroProps } from "./Templates";

const FPS = 30;
// Tamaño y duración salen de las props: la misma plantilla sirve para 16:9, 9:16 y 4K.
const meta = <T extends Base>(): CalculateMetadataFunction<T> => ({ props }) => ({
  width: props.w,
  height: props.h,
  durationInFrames: Math.max(15, Math.round(props.seconds * FPS)),
});

export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Intro" component={Intro} fps={FPS} width={1920} height={1080} durationInFrames={90}
      calculateMetadata={meta<IntroProps>()}
      defaultProps={{ w: 1920, h: 1080, seconds: 3, eyebrow: "Michel AI Solutions", title: "Cómo automatizar tu negocio con IA", subtitle: "Demo en 3 minutos" }} />
    <Composition id="LowerThird" component={LowerThird} fps={FPS} width={1920} height={1080} durationInFrames={120}
      calculateMetadata={meta<LowerThirdProps>()}
      defaultProps={{ w: 1920, h: 1080, seconds: 4, title: "Luca Michel", subtitle: "Fundador · Michel AI Solutions", position: "left" as const }} />
    <Composition id="Callout" component={Callout} fps={FPS} width={1920} height={1080} durationInFrames={120}
      calculateMetadata={meta<CalloutProps>()}
      defaultProps={{ w: 1920, h: 1080, seconds: 4, eyebrow: "Dato clave", text: "Ahorra 10 horas a la semana", position: "tr" as const }} />
    <Composition id="Outro" component={Outro} fps={FPS} width={1920} height={1080} durationInFrames={120}
      calculateMetadata={meta<OutroProps>()}
      defaultProps={{ w: 1920, h: 1080, seconds: 4, brand: "Michel AI Solutions", cta: "¿Hablamos de tu proyecto?", url: "michelaisolutions.com" }} />
    <Composition id="IconPop" component={IconPop} fps={FPS} width={1080} height={1920} durationInFrames={54}
      calculateMetadata={meta<IconPopProps>()}
      defaultProps={{ w: 1080, h: 1920, seconds: 1.8, icon: "si:gmail", label: "Gmail", position: "top" as const }} />
  </>
);
