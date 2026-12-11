import { Composition } from "remotion";
import { Main, TOTAL } from "./Main";

export const Root = () => (
  <>
    <Composition id="Main" component={Main} durationInFrames={TOTAL} fps={30} width={1080} height={1350} defaultProps={{ wide: false }} />
    <Composition id="Wide" component={Main} durationInFrames={TOTAL} fps={30} width={1920} height={1080} defaultProps={{ wide: true }} />
  </>
);
