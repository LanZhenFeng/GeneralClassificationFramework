"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CyberLogo } from "./cyber-logo";

const navItems = [
  { href: "/", label: "首页" },
  { href: "/projects", label: "项目" },
];

export function NavBar() {
  const pathname = usePathname();

  // Don't show navbar on workbench (full-screen annotation)
  if (pathname?.startsWith("/workbench")) return null;

  return (
    <header className="sticky top-0 z-50 glass border-b border-[var(--border)]">
      <div className="container mx-auto flex h-14 items-center justify-between px-6">
        <Link href="/" className="flex items-center gap-3">
          <CyberLogo size="sm" />
          <span className="text-sm text-muted-foreground font-mono hidden sm:inline">
            General Classification Framework
          </span>
        </Link>
        <nav className="flex items-center gap-1">
          {navItems.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${
                pathname === item.href
                  ? "text-[var(--color-neon-cyan)] bg-[var(--color-neon-cyan)]/10"
                  : "text-muted-foreground hover:text-foreground hover:bg-secondary"
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}
