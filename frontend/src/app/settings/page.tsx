import { Settings } from "@/features/Settings";

export const metadata = { title: "设置 · DevDock" };

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string; repo?: string }>;
}) {
  const { tab, repo } = await searchParams;
  return <Settings tab={tab} repo={repo} />;
}
