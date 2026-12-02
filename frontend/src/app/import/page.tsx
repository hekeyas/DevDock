import { ImportRepository } from "@/features/ImportRepository";

export const metadata = { title: "导入仓库 · DevDock" };
export default async function ImportPage({
  searchParams,
}: {
  searchParams: Promise<{ source?: string }>;
}) {
  return <ImportRepository github={(await searchParams).source === "github"} />;
}
