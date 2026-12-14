import { notFound } from "next/navigation";
import { LocalEditor } from "@/features/LocalEditor";

export const metadata = { title: "项目编辑器 · DevDock" };

export default async function EditorPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ file?: string | string[]; view?: string | string[] }>;
}) {
  const { id } = await params;
  if (!/^-?[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  const { file, view } = await searchParams;
  return (
    <LocalEditor
      key={id}
      id={Number(id)}
      sourceView={view === "source"}
      initialFile={typeof file === "string" ? file : undefined}
    />
  );
}
