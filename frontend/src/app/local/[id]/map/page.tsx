import { notFound } from "next/navigation";
import { ProjectMap } from "@/features/ProjectMap";

export const metadata = { title: "项目脉络图 · DevDock" };

export default async function MapPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  if (!/^-?[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  return <ProjectMap key={id} id={Number(id)} />;
}
