import { notFound } from "next/navigation";
import { LocalRepo } from "@/features/LocalRepo";
export const metadata = { title: "项目 Agent · DevDock" };
export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  if (!/^-?[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  return <LocalRepo id={Number(id)} />;
}
