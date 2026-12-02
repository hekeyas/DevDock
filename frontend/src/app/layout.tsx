import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@primer/primitives/dist/css/primitives.css";
import "@primer/primitives/dist/css/functional/themes/light.css";
import "./globals.css";
import { Providers } from "@/components/Providers";
import { WorkbenchLayout } from "@/components/WorkbenchLayout";
import headerStyles from "@/components/AppHeader.module.css";

export const metadata: Metadata = {
  title: "DevDock · 仓库工作台",
  description: "浏览 GitHub 仓库、克隆到本机并查看本地更改与提交。",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="zh-CN"
      data-color-mode="light"
      data-light-theme="light"
      className={`js-focus-visible ${headerStyles.viewport}`}
      data-js-focus-visible=""
    >
      <body>
        <Providers>
          <WorkbenchLayout>{children}</WorkbenchLayout>
        </Providers>
      </body>
    </html>
  );
}
