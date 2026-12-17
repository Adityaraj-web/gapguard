"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Headline" },
  { href: "/weekend/", label: "Weekend" },
  { href: "/market/", label: "Market" },
  { href: "/cross/", label: "Cross" },
  { href: "/method/", label: "Method" },
] as const;

export function Nav() {
  const path = usePathname() ?? "/";
  const norm = (p: string) => (p.endsWith("/") ? p : `${p}/`);
  return (
    <nav aria-label="Pages" className="nav flex gap-4 overflow-x-auto sm:gap-6">
      {LINKS.map((l) => (
        <Link key={l.href} href={l.href} className="plain" aria-current={norm(path) === l.href ? "page" : undefined}>
          {l.label}
        </Link>
      ))}
    </nav>
  );
}
