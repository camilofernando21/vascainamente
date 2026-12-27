import { CruzMalta } from "@/components/ui/cruz-malta";

// Cover made by the site for an article that came without a photo. Never a photo from another outlet.
// Four looks, so two days in a row do not look the same; the article's slug picks one. The middle matters most:
// it is what shows through the Maltese cross before the section opens. Fills its parent.
const VARIANTS = ["brilho", "faixa-preta", "faixa-clara", "vermelha"] as const;

function variantOf(seed: string): (typeof VARIANTS)[number] {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return VARIANTS[h % VARIANTS.length];
}

export default function NewsCover({ label, seed = "" }: { label: string; seed?: string }) {
  const variant = variantOf(seed);
  const sash = variant === "faixa-preta" || variant === "faixa-clara";
  return (
    <div className={`vm-cover is-${variant}`} aria-hidden="true">
      {sash ? (
        // the sash of the shirt, with the cross on it
        <div className="vm-cover-sash">
          <CruzMalta size="100%" color="#C8003C" className="vm-cover-badge" />
        </div>
      ) : (
        <CruzMalta
          size="100%"
          color="#F0EBE1"
          opacity={variant === "vermelha" ? 0.16 : 0.045}
          className="vm-cover-cross"
        />
      )}
      <span className="vm-cover-word">{label.toLowerCase()}</span>
    </div>
  );
}
