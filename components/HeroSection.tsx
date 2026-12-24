import Link from "next/link";
import type { HomeItem } from "@/lib/home";
import HeroPlayerImage from "@/components/HeroPlayerImage";
import CrestShowcase from "@/components/CrestShowcase";
import { TimeAgo } from "@/components/TimeAgo";
import { cn } from "@/lib/utils";

// First screen: the news of the day set in big type over the club's own images (the fan, the historic
// crests, 1898). The headline's link covers the whole hero, so a click anywhere opens the story, and
// screen readers hear the headline instead of a nameless link.
export default function HeroSection({ item }: { item: HomeItem }) {
  // long headlines step down a size instead of being cut
  const size = item.title.length > 95 ? "is-long" : item.title.length > 65 ? "is-medium" : "";

  return (
    <section className="vm-hero" aria-label="A notícia do dia">
      <div className="pointer-events-none absolute left-6 top-6 z-20 flex items-center gap-3 lg:left-12">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/images/logo-vasco.png" alt="" className="h-9 w-auto lg:h-11" />
        <span className="text-[13px] uppercase tracking-[2.5px] text-text-hero lg:text-[15px]">Vascainamente</span>
      </div>

      {/* giant founding year behind the fan */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 right-0 z-0 flex w-[65%] flex-col items-center justify-center text-center font-serif leading-[0.8] text-text-hero opacity-[0.06]"
      >
        <span className="text-[26vw]">18</span>
        <span className="text-[26vw]">98</span>
      </div>

      <div className="vm-hero-news">
        <p className="vm-label vm-hero-kicker">
          A notícia do dia
          <span className="vm-hero-ago">
            <TimeAgo date={item.date} initial={item.ago} />
          </span>
        </p>
        <h2 className={cn("vm-hero-title", size)}>
          <Link href={`/${item.slug}`}>{item.title}</Link>
        </h2>
        {item.excerpt && <p className="vm-hero-copy">{item.excerpt}</p>}
        <span className="vm-button vm-hero-more" aria-hidden="true">
          Ler matéria
        </span>
      </div>

      {/* phones: the crests, small, next to the players */}
      <CrestShowcase intervalMs={5000} sizes="130px" className="vm-mhero-crest absolute md:hidden" />

      <p className="vm-hero-tagline">
        <span className="text-red">&ldquo;</span>Vascaíno não se escolhe. Se nasce.
      </p>

      <HeroPlayerImage intervalMs={6000} className="vm-hero-fan animate-float" />

      {/* the crests turn above the year they started in */}
      <div className="vm-hero-founded">
        <CrestShowcase intervalMs={5000} sizes="170px" className="vm-hero-crest" />
        <p className="vm-hero-year">1898</p>
        <p className="vm-hero-place">
          Fundado na
          <br />
          Rua da Saúde, Rio
        </p>
      </div>
    </section>
  );
}
