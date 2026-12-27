import type { Post } from "@/lib/posts";
import { CATEGORY_LABELS } from "@/lib/categories";
import { timeAgoWords, timeAgoCompact, formatDateFull } from "@/lib/time";

// Plain, serializable shape handed to the home's client sections.
// Relative times are computed on the server so the client never re-renders them differently.
export interface HomeItem {
  slug: string;
  title: string;
  excerpt: string;
  category: string;
  urgent: boolean;
  source: string;
  sourceShort: string;
  imageUrl: string;
  date: string;
  ago: string;
  agoCompact: string;
  dateFull: string;
  hasVideo: boolean;
}

// Photos from reporters' posts on X are often screenshots of documents or art with text, unreadable under a
// headline (and not theirs to share): only the club's official profile counts. The site's own cover stands in.
const OFFICIAL_X = "Vasco da Gama (X)";
export function coverPhoto(post: Pick<Post, "imageUrl" | "source">): string {
  return post.imageUrl.includes("pbs.twimg.com") && post.source !== OFFICIAL_X ? "" : post.imageUrl;
}

const SOURCE_SHORT: Record<string, string> = {
  "ge.globo": "GE",
  ge: "GE",
  "uol esporte": "UOL",
  uol: "UOL",
  espn: "ESPN",
  lance: "LN",
  "lance!": "LN",
  "gazeta esportiva": "GZ",
  trivela: "TRV",
};

export function sourceShort(source: string): string {
  const known = SOURCE_SHORT[source.trim().toLowerCase()];
  if (known) return known;
  // "Ramadas (X)": the network is not part of the name
  const words = source.replace(/\s*\(X\)\s*$/i, "").split(/[\s.]+/).filter(Boolean);
  const initials = words.length === 1 ? words[0].slice(0, 2) : words.map((w) => w[0]).join("").slice(0, 3);
  return initials.toUpperCase() || "VM";
}

export function toHomeItem(post: Post): HomeItem {
  return {
    slug: post.slug,
    title: post.title,
    excerpt: post.excerpt,
    category: CATEGORY_LABELS[post.category] ?? post.category.toUpperCase(),
    urgent: post.category === "urgente",
    source: post.source,
    sourceShort: sourceShort(post.source),
    imageUrl: coverPhoto(post),
    date: post.date,
    ago: timeAgoWords(post.date),
    agoCompact: timeAgoCompact(post.date),
    dateFull: formatDateFull(post.date),
    hasVideo: !!post.videoId,
  };
}

const DAY_MS = 24 * 60 * 60 * 1000;

// Cards section: only the last 24h; with fewer than 3, fall back to the most recent ones.
export function pickTodayPosts(posts: Post[], max = 9): { items: Post[]; isToday: boolean } {
  const now = Date.now();
  const today = posts.filter((p) => now - new Date(p.date).getTime() <= DAY_MS);
  if (today.length >= 3) return { items: today.slice(0, max), isToday: true };
  return { items: posts.slice(0, max), isToday: false };
}

// "A notícia do dia": the most important news of the last 30 hours, not simply the latest one.
// Older articles have no importance score, so they get one from what they are about.
function importanceOf(post: Post): number {
  if (post.importance) return post.importance;
  if (post.category === "urgente") return 5;
  const title = post.title.toLowerCase();
  // "contra o Vasco" / "Boca x Vasco": the news is about the rival, not about Vasco
  const aboutVasco = title.includes("vasco") && !/contra o vasco|\bx vasco/.test(title);
  const official = /\b(oficializa|oficial|anuncia|confirma|contrata|libera)\b/.test(title);
  if (post.category === "resultado" && /\b(vence|venceu|bate|goleia|vira|empata|perde|perdeu)\b|\d+ a \d+/.test(title))
    return aboutVasco ? 3.5 : 2;
  if (!aboutVasco) return 1.5;
  return (post.category === "transferencia" ? 3 : 2.5) + (official ? 1 : 0);
}

// calendar day in Brasília, so "today" turns at midnight for the fan, not at midnight UTC
const spDay = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: "America/Sao_Paulo" });

export function pickFeaturedPost(posts: Post[]): Post | null {
  const now = Date.now();
  const today = spDay(new Date(now));
  // the news of the day is always from today: the best of today's news, even a modest one.
  // Only when nothing came out yet today (early morning) does yesterday's story hold the spot.
  const ofToday = posts.filter((p) => spDay(new Date(p.date)) === today);
  const recent = posts.filter((p) => now - new Date(p.date).getTime() <= 30 * 60 * 60 * 1000);
  const pool = ofToday.length ? ofToday : recent.length ? recent : posts.slice(0, 10);
  return bestOf(pool, now);
}

// The other story that gets a big section, shown through the Maltese cross (so a photo weighs more here).
// It is from today whenever today has another story; the newest one is left to "latest", right under the
// hero. Only with nothing else from today does it reach back 36 hours.
export function pickSecondPost(posts: Post[], firstSlug?: string): Post | null {
  const now = Date.now();
  const today = spDay(new Date(now));
  const rest = posts.filter((p) => p.slug !== firstSlug);
  const ofToday = rest.filter((p) => spDay(new Date(p.date)) === today);
  const recent = rest.filter((p) => now - new Date(p.date).getTime() <= 36 * 60 * 60 * 1000);
  // posts come newest first, so ofToday[0] is the newest
  const pool = ofToday.length > 1 ? ofToday.slice(1) : ofToday.length ? ofToday : recent.length ? recent : rest.slice(0, 10);
  return bestOf(pool, now, 1);
}

// "Ontem em destaque": the most important story of the previous calendar day (Brasília),
// never one already shown above.
export function pickYesterdayPost(posts: Post[], exclude: Set<string | undefined>): Post | null {
  const now = Date.now();
  const yesterday = spDay(new Date(now - DAY_MS));
  const pool = posts.filter((p) => spDay(new Date(p.date)) === yesterday && !exclude.has(p.slug));
  return bestOf(pool, now);
}

function bestOf(pool: Post[], now: number, photoWeight = 0.3): Post | null {
  let best: Post | null = null;
  let bestScore = -Infinity;
  for (const p of pool) {
    // a photo makes the section; the newest wins a tie (pool is sorted newest first)
    // and fresher news weighs a little more
    const hoursAgo = (now - new Date(p.date).getTime()) / 3_600_000;
    const score = importanceOf(p) + (coverPhoto(p) ? photoWeight : 0) - hoursAgo / 24;
    if (score > bestScore) {
      best = p;
      bestScore = score;
    }
  }
  return best;
}
