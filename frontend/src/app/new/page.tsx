import { NewRepository } from "@/features/NewRepository";

export const metadata = { title: "新建仓库 · DevDock" };

export default async function NewRepositoryPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const input = await searchParams;
  return (
    <NewRepository
      prefill={{
        name: typeof input.name === "string" ? input.name.slice(0, 100) : "",
        description:
          typeof input.description === "string"
            ? input.description.slice(0, 350)
            : "",
        public: input.visibility === "public",
      }}
    />
  );
}
