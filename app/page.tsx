import HeroSection from "@/components/HeroSection";
import Loader, { LOADER_HEAD_SCRIPT } from "@/components/effects/Loader";
import NavTabs from "@/components/NavTabs";
import ScrollBadge from "@/components/effects/ScrollBadge";
import HeadlineMarquee from "@/components/home/HeadlineMarquee";
import NewsOfTheDay from "@/components/home/NewsOfTheDay";
import YesterdayStrip from "@/components/home/YesterdayStrip";
import LatestHorizontal from "@/components/home/LatestHorizontal";
import TodayCards from "@/components/home/TodayCards";
import Competitions from "@/components/home/Competitions";
import HistoricResponse from "@/components/home/HistoricResponse";
import RobertoDinamite from "@/components/home/RobertoDinamite";
import VascoTv from "@/components/home/VascoTv";
import Idols from "@/components/home/Idols";
import SiteFooter from "@/components/home/SiteFooter";
import { getAllPosts } from "@/lib/posts";
import { getCompetitions } from "@/lib/competitions";
import { pickFeaturedPost, pickSecondPost, pickTodayPosts, pickYesterdayPost, toHomeItem } from "@/lib/home";
import { OG_DEFAULTS, SITE_DESCRIPTION } from "@/lib/site";
import { VASCO_TV_CHANNEL_URL, getVascoTvVideos } from "@/lib/vascotv";
import { dayLabel, factsForToday } from "@/lib/historia";
import JsonLd from "@/components/JsonLd";
import SocialLinks from "@/components/SocialLinks";
import MobileCategoryNav from "@/components/home/MobileCategoryNav";
import MobileHeroPlayer from "@/components/home/MobileHeroPlayer";
import { organizationSchema, websiteSchema } from "@/lib/schema";
import type { Metadata } from "next";

// live blocks (games, Vasco TV) refresh every 5 min; every minute was too costly in Vercel CPU
export const revalidate = 300;

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: {
    ...OG_DEFAULTS,
    type: "website",
    url: "/",
    title: "Vascainamente · Notícias do Vasco da Gama",
    description: SITE_DESCRIPTION,
  },
  twitter: { card: "summary_large_image", title: "Vascainamente", description: SITE_DESCRIPTION },
};

export default async function Home() {
  const posts = getAllPosts();
  const [channelVideos, competitions] = await Promise.all([getVascoTvVideos(6), getCompetitions()]);
  const historyToday = factsForToday()[0];
  const today = pickTodayPosts(posts);
  const ofTheDay = pickFeaturedPost(posts);
  const second = pickSecondPost(posts, ofTheDay?.slug);
  // each story shows up once in the top sections: the hero, the cross, yesterday's strip and the latest
  const shown = new Set([ofTheDay?.slug, second?.slug]);
  const yesterday = pickYesterdayPost(posts, shown);
  shown.add(yesterday?.slug);
  const latest = posts.filter((p) => !shown.has(p.slug)).slice(0, 4);

  return (
    <main className="relative min-h-screen">
      {/* the opening, on the home only. The script comes first: it runs before the loader is painted, so
          returning visitors never see it (Loader.tsx repeats the check for client-side navigation). */}
      <script dangerouslySetInnerHTML={{ __html: LOADER_HEAD_SCRIPT }} />
      <Loader />
      <JsonLd data={[organizationSchema(), websiteSchema()]} />
      <h1 className="sr-only">Vascainamente: notícias do Vasco da Gama</h1>
      {/* hero keeps its own box so the menu stays pinned to the hero, not to the bottom of the page */}
      <div className="relative vm-hero-wrap">
        <NavTabs className="vm-hero-nav hidden md:block" />
        {/* Instagram and X, top right of the hero (desktop and phone) */}
        <SocialLinks className="vm-social-hero" size={22} />
        {/* phones only (hidden from 768px up): categories under the logo + pinned bar, and the players */}
        <div className="md:hidden">
          <MobileCategoryNav />
          <MobileHeroPlayer />
        </div>
        {/* the headline's link covers the hero: keep the cursor as a plain dot over it */}
        {ofTheDay && (
          <div data-cursor="plain">
            <HeroSection item={toHomeItem(ofTheDay)} />
          </div>
        )}
      </div>

      <HeadlineMarquee items={posts.slice(0, 12).map(toHomeItem)} />
      {/* what just came out sits right under the hero: the site must look up to date at first scroll */}
      <LatestHorizontal items={latest.map(toHomeItem)} />
      <NewsOfTheDay item={second ? toHomeItem(second) : null} />
      <YesterdayStrip item={yesterday ? toHomeItem(yesterday) : null} />
      <TodayCards
        items={today.items.map(toHomeItem)}
        isToday={today.isToday}
        history={
          historyToday
            ? { year: historyToday.ano, title: historyToday.titulo, day: dayLabel(historyToday.dia) }
            : null
        }
      />
      {competitions && <Competitions data={competitions} />}
      <VascoTv videos={channelVideos} channelUrl={VASCO_TV_CHANNEL_URL} />
      <HistoricResponse />
      <RobertoDinamite />
      <Idols />
      <SiteFooter />

      <ScrollBadge stopAtId="vm-goal" />
    </main>
  );
}
