import Link from "next/link";
import TextRoll from "@/components/ui/text-roll";
import { NAV_TABS, categoryHref } from "@/lib/categories";
import type { Category } from "@/lib/posts";

const TABS = NAV_TABS.filter((tab): tab is { label: string; category: Category } => tab.category !== "todos");

export default function NavTabs({ className }: { className?: string }) {
  return (
    <nav className={className} aria-label="Categorias">
      <ol>
        {TABS.map((tab) => (
          <li key={tab.category}>
            <Link href={categoryHref(tab.category)} className="vm-nav-link">
              <TextRoll>{tab.label}</TextRoll>
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}
