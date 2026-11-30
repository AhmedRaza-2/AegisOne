import { Composition } from "remotion";
import { Demo, TOTAL } from "./Demo";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition id="AegisDemo" component={Demo} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
    </>
  );
};
