import { notFound } from "next/navigation";
import { LocalRepo } from "@/features/LocalRepo";

export default async function LocalRepository({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  if (!/^-?[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  return <LocalRepo id={Number(id)} />;
}
