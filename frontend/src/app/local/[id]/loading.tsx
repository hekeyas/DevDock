import { LoadingState } from "@/components/LoadingState";
import { DockFrame } from "@/features/DockFrame";

export default function Loading() {
  return (
    <DockFrame>
      <LoadingState label="正在打开本地仓库…" rows={3} />
    </DockFrame>
  );
}
