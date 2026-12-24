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
import { pickFeaturedPost, pickTodayPosts, pickYesterdayPost, toHomeItem } from "@/lib/home";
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
  const featured = posts[0] ?? null;
  const today = pickTodayPosts(posts);
  const ofTheDay = pickFeaturedPost(posts);
  const yesterday = pickYesterdayPost(posts, ofTheDay?.slug);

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
        <NavTabs className="absolute bottom-10 left-6 z-30 hidden md:block lg:bottom-14 lg:left-12" />
        {/* Instagram and X, top right of the hero (desktop and phone) */}
        <SocialLinks className="vm-social-hero" size={22} />
        {/* phones only (hidden from 768px up): categories under the logo + pinned bar, and the players */}
        <div className="md:hidden">
          <MobileCategoryNav />
          <MobileHeroPlayer />
        </div>
        {/* the whole hero is one big link: keep the cursor as a plain dot over it */}
        {featured && (
          <div data-cursor="plain">
            <HeroSection post={featured} />
          </div>
        )}
      </div>

      <HeadlineMarquee items={posts.slice(0, 12).map(toHomeItem)} />
      <NewsOfTheDay item={ofTheDay ? toHomeItem(ofTheDay) : null} />
      <YesterdayStrip item={yesterday ? toHomeItem(yesterday) : null} />
      <LatestHorizontal items={posts.slice(1, 5).map(toHomeItem)} />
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
