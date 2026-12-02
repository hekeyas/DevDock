import { LoadingState } from "@/components/LoadingState";
import s from "@/features/LocalEditor.module.css";

export default function Loading() {
  return (
    <main className={s.editor} aria-label="项目编辑器">
      <div className={s.centered}>
        <LoadingState label="正在打开项目编辑器…" />
      </div>
    </main>
  );
}
