import { useState } from "react"
import { ArrowRight, Check, Copy, Eye, Gauge, ListOrdered, Lock } from "lucide-react"
import { Grain } from "@/components/site/Ambient"
import { Reveal } from "@/components/site/Reveal"
import { RevealGroup } from "@/components/site/RevealGroup"
import { Eyebrow, SectionHead } from "@/components/site/shared"

const REPO = "https://github.com/codeswithroh/tastemaker"
const PRICE = 49
const TURNAROUND = "3 business days"
/** Set this to the Polar checkout link once the audit product exists. Until
 * then the button opens the request form and payment happens by reply. */
const AUDIT_CHECKOUT = ""
const REQUEST_URL = `${REPO}/issues/new?template=audit_request.yml`
const CTA_URL = AUDIT_CHECKOUT || REQUEST_URL
const CTA_LABEL = AUDIT_CHECKOUT ? `Get an audit for $${PRICE}` : `Request an audit, $${PRICE}`
const FREE_CMD = "git clone https://github.com/codeswithroh/tastemaker && python3 tastemaker/skills/tastemaker/scripts/taste_score.py ./src"

/** This site's own score before and after we ran the audit on it. */
const CATEGORIES = [
  { name: "Anti-slop", max: 40, before: 0, after: 40 },
  { name: "Motion", max: 20, before: 8, after: 20 },
  { name: "Coherence", max: 20, before: 20, after: 20 },
  { name: "Contrast", max: 20, before: 20, after: 20 },
]

const FIXES = [
  { area: "Copy", issue: "7 em dashes in alt text, the page title and meta tags", where: "App.tsx, index.html" },
  { area: "Motion", issue: "No reduced-motion reset: hover lifts and float loops ran for everyone", where: "index.css" },
  { area: "Motion", issue: "transition-all on the mode cards", where: "App.tsx:491" },
  { area: "Copy", issue: "A hype verb on the pricing button, replaced with what you get", where: "App.tsx:515" },
  { area: "Icons", issue: "A star emoji standing in for an icon", where: "SponsorRail.tsx:189" },
  { area: "Trust", issue: "Sponsor modal said 286 stars and 7 weeks old; real numbers were 649 and 4 months", where: "SponsorRail.tsx" },
]

const DELIVERABLES = [
  { icon: Gauge, title: "The score", body: "Every check run on your whole codebase, each finding with file and line." },
  { icon: ListOrdered, title: "A ranked fix list", body: "The 10 fixes visitors notice most, in order, each with the exact change." },
  { icon: Eye, title: "A human review", body: "Hero, palette, type and copy against the 50-gate checklist. What a regex can't see." },
  { icon: Lock, title: "A style lock", body: "A contrast-checked .tastemaker/style-lock.md so your agent keeps to it after we're gone." },
]

const STEPS = [
  { n: "1", title: "Send the URL or repo", body: "Fill in the request form. Private repo? Add a read-only collaborator." },
  { n: "2", title: `Pay $${PRICE}`, body: "We reply with a checkout link and start once it's paid." },
  { n: "3", title: "Get the report", body: `Within ${TURNAROUND}: a Markdown report, or a pull request with the fixes.` },
]

const FAQS = [
  { q: "What do you need from me?", a: "A live URL or a repo. For a private repo, add codeswithroh as a read-only collaborator. A URL alone works too; the fix list then points at what to change instead of file and line." },
  { q: "Which stacks?", a: "Anything that ships HTML, CSS and JS: React, Next.js, Vue, Svelte, Astro, plain HTML. Tailwind or plain CSS." },
  { q: "Will you change my code?", a: "Only if you pick a pull request as the delivery. The default is a report you or your agent apply." },
  { q: "Who does the audit?", a: "The maintainer of tastemaker, the same person who writes the checks." },
  { q: "How is this different from running the free score?", a: "The script finds mechanical failures. The audit adds the judgment calls (is the hero specific, does the palette fit the product, does the copy sound like a person) and orders everything by what visitors actually notice." },
]

function Ring({ value, tone, label }: { value: number; tone: "bad" | "good"; label: string }) {
  const r = 52
  const c = 2 * Math.PI * r
  const color = tone === "good" ? "var(--teal-bright)" : "var(--orange)"
  return (
    <figure className="m-0 flex flex-col items-center">
      <svg viewBox="0 0 132 132" className="h-auto w-[96px] sm:w-[132px]" role="img" aria-label={`${label}: ${value} out of 100`}>
        <circle cx="66" cy="66" r={r} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="12" />
        <circle
          cx="66" cy="66" r={r} fill="none" stroke={color} strokeWidth="12" strokeLinecap="round"
          strokeDasharray={`${(value / 100) * c} ${c}`} transform="rotate(-90 66 66)"
        />
        <text x="66" y="74" textAnchor="middle" fill="#e5f6f6" fontFamily="var(--font-display)" fontSize="30" fontWeight="800">{value}</text>
      </svg>
      <figcaption className="mt-2 font-mono text-[0.7rem] font-bold tracking-wider text-muted-dark uppercase">{label}</figcaption>
    </figure>
  )
}

function ScoreCard() {
  return (
    <div className="overflow-hidden rounded-2xl border border-white/10 bg-dark p-5 shadow-[0_20px_50px_rgba(23,21,20,0.14)] sm:p-7">
      <div className="flex items-center justify-between">
        <p className="min-w-0 truncate font-mono text-[0.72rem] font-bold tracking-wider text-muted-dark uppercase">tastemaker-skill.online</p>
        <span className="rounded-full bg-teal-bright/15 px-2.5 py-1 font-mono text-[0.66rem] font-bold text-teal-bright">audited</span>
      </div>
      <div className="mt-6 flex items-center justify-around gap-2 sm:gap-4">
        <Ring value={48} tone="bad" label="before · F" />
        <ArrowRight className="flex-none text-muted-dark" size={22} aria-hidden="true" />
        <Ring value={100} tone="good" label="after · A+" />
      </div>
      <div className="mt-6 flex gap-4 font-mono text-[0.66rem] text-muted-dark">
        <span className="inline-flex items-center gap-1.5"><span className="h-1.5 w-3 rounded-full bg-orange" />before</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-1.5 w-3 rounded-full bg-teal-bright" />after</span>
      </div>
      <ul className="m-0 mt-4 list-none space-y-3.5 p-0">
        {CATEGORIES.map((cat) => (
          <li key={cat.name}>
            <div className="flex items-baseline justify-between font-mono text-[0.74rem]">
              <span className="font-bold text-[#e5f6f6]">{cat.name}</span>
              <span className="text-muted-dark">
                {cat.before} <span aria-hidden="true">→</span><span className="sr-only">to</span> {cat.after} / {cat.max}
              </span>
            </div>
            <div className="mt-1.5 space-y-1" aria-hidden="true">
              <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                <div className="h-full rounded-full bg-orange" style={{ width: `${(cat.before / cat.max) * 100}%` }} />
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                <div className="h-full rounded-full bg-teal-bright" style={{ width: `${(cat.after / cat.max) * 100}%` }} />
              </div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

function CommandRow() {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex w-full items-center gap-2 rounded-2xl border border-ink/10 bg-ink/[0.04] py-2 pr-2 pl-5">
      <code className="min-w-0 flex-1 overflow-x-auto font-mono text-[0.78rem] whitespace-nowrap text-foreground [scrollbar-width:none]">{FREE_CMD}</code>
      <button
        type="button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(FREE_CMD)
            setCopied(true)
            window.setTimeout(() => setCopied(false), 1600)
          } catch {
            /* clipboard blocked; the command stays selectable */
          }
        }}
        aria-label="Copy the scoring command"
        className="inline-flex min-h-9 flex-none cursor-pointer items-center gap-2 rounded-full bg-teal-bright px-4 font-mono text-[0.68rem] font-extrabold text-dark transition-[filter] hover:brightness-110 focus-visible:ring-2 focus-visible:ring-teal-bright focus-visible:ring-offset-2 focus-visible:outline-none"
      >
        {copied ? <Check size={13} /> : <Copy size={13} />}
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  )
}

function Cta({ large = false }: { large?: boolean }) {
  return (
    <a
      href={CTA_URL}
      target="_blank"
      rel="noopener"
      className={`inline-flex items-center gap-2 rounded-full bg-primary font-extrabold text-primary-foreground transition-[filter] hover:brightness-110 focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:outline-none ${
        large ? "min-h-[52px] px-7 text-[1rem]" : "min-h-[46px] px-6 text-[0.92rem]"
      }`}
    >
      {CTA_LABEL}
      <ArrowRight size={16} aria-hidden="true" />
    </a>
  )
}

export default function Audit() {
  return (
    <>
      <Grain />
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-100 focus:rounded-xl focus:bg-teal-bright focus:px-4 focus:py-2.5 focus:font-bold focus:text-dark">
        Skip to content
      </a>

      <header className="sticky top-0 z-90 border-b border-ink/[0.08] bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex w-[min(1200px,calc(100%-40px))] items-center justify-between gap-3 py-4">
          <a href="/" aria-label="Tastemaker home" className="flex items-center gap-2.5 font-display text-[1.05rem] font-black tracking-tight">
            <img src="/assets/mark-tastemaker.svg" alt="" width={28} height={28} />
            <span>tastemaker</span>
          </a>
          <nav aria-label="Audit page" className="hidden items-center gap-8 md:flex">
            {[["What you get", "#get"], ["Case study", "#case"], ["Free score", "#free"], ["FAQ", "#faq"]].map(([l, h]) => (
              <a key={h} href={h} className="text-[0.86rem] text-muted-dark transition-colors hover:text-foreground">{l}</a>
            ))}
          </nav>
          <a href={CTA_URL} target="_blank" rel="noopener" className="inline-flex min-h-9 items-center rounded-full bg-primary px-4 text-[0.86rem] font-extrabold text-primary-foreground transition-[filter] hover:brightness-110">
            ${PRICE} audit
          </a>
        </div>
      </header>

      <main id="main">
        <section className="py-16 lg:py-24">
          <div className="mx-auto grid w-[min(1200px,calc(100%-40px))] items-center gap-12 lg:grid-cols-[1.05fr_1fr]">
            <Reveal className="min-w-0">
              <Eyebrow>taste audit · ${PRICE}</Eyebrow>
              <h1 className="max-w-[min(16ch,100%)] font-display text-[clamp(2.4rem,5.4vw,4.2rem)] leading-[1.02] font-extrabold tracking-[-0.025em]">
                Your UI, scored and fixed.
              </h1>
              <p className="mt-6 max-w-[min(48ch,100%)] text-[clamp(1rem,1.3vw,1.12rem)] leading-relaxed text-muted-dark">
                Send a repo or a live URL. Within {TURNAROUND} you get a 0 to 100 score, the 10 fixes that matter most with file and line, and a
                style lock your coding agent follows from then on.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-4">
                <Cta large />
                <a href="#free" className="text-[0.9rem] font-bold text-foreground underline-offset-4 hover:underline">
                  Score it yourself first, free
                </a>
              </div>
              <ul className="m-0 mt-8 flex list-none flex-wrap gap-x-6 gap-y-2 p-0 font-mono text-[0.74rem] text-muted-dark">
                <li>One-time ${PRICE}</li>
                <li>{TURNAROUND}</li>
                <li>Report or pull request</li>
              </ul>
            </Reveal>
            <Reveal delay={120} className="min-w-0">
              <ScoreCard />
            </Reveal>
          </div>
        </section>

        <section id="get" className="py-16 lg:py-24">
          <div className="mx-auto w-[min(1200px,calc(100%-40px))]">
            <SectionHead eyebrow="what you get" title="Four things, one report." />
            <RevealGroup className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {DELIVERABLES.map(({ icon: Icon, title, body }) => (
                <div key={title} className="rounded-2xl border border-ink/10 bg-card p-6 shadow-[0_1px_2px_rgba(23,21,20,0.04)]">
                  <span className="grid h-10 w-10 place-items-center rounded-xl bg-teal-bright/15 text-primary">
                    <Icon size={19} aria-hidden="true" />
                  </span>
                  <h3 className="mt-5 font-display text-[1.08rem] font-extrabold">{title}</h3>
                  <p className="mt-2 text-[0.9rem] leading-relaxed text-muted-dark">{body}</p>
                </div>
              ))}
            </RevealGroup>
          </div>
        </section>

        <section id="case" className="py-16 lg:py-24">
          <div className="mx-auto w-[min(1200px,calc(100%-40px))]">
            <SectionHead
              eyebrow="case study"
              title="We audited our own site first."
              lede="It scored 48. These are the fixes that took it to 100, in the order a visitor would notice them."
            />
            <ol className="m-0 mt-10 list-none space-y-3 p-0 sm:hidden">
              {FIXES.map((f, i) => (
                <li key={f.issue} className="rounded-2xl border border-ink/10 bg-card p-4">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-mono text-[0.72rem] text-muted-dark">#{i + 1}</span>
                    <span className="rounded-full border border-ink/10 bg-ink/[0.04] px-2.5 py-1 font-mono text-[0.68rem] font-bold">{f.area}</span>
                    <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-teal-bright/15 px-2.5 py-1 font-mono text-[0.68rem] font-bold text-primary">
                      <Check size={12} aria-hidden="true" /> fixed
                    </span>
                  </div>
                  <p className="mt-3 text-[0.9rem] text-foreground">{f.issue}</p>
                  <p className="mt-1 font-mono text-[0.72rem] text-muted-dark">{f.where}</p>
                </li>
              ))}
            </ol>
            <Reveal delay={80} className="mt-10 hidden overflow-x-auto rounded-2xl border border-ink/10 bg-card sm:block">
              <table className="w-full min-w-[640px] border-collapse text-left text-[0.88rem]">
                <thead>
                  <tr className="border-b border-ink/10 font-mono text-[0.68rem] tracking-wider text-muted-dark uppercase">
                    <th scope="col" className="px-5 py-3.5 font-bold">#</th>
                    <th scope="col" className="px-5 py-3.5 font-bold">Area</th>
                    <th scope="col" className="px-5 py-3.5 font-bold">Finding</th>
                    <th scope="col" className="px-5 py-3.5 font-bold">Where</th>
                    <th scope="col" className="px-5 py-3.5 font-bold">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {FIXES.map((f, i) => (
                    <tr key={f.issue} className="border-b border-ink/[0.06] last:border-b-0">
                      <td className="px-5 py-4 font-mono text-muted-dark">{i + 1}</td>
                      <td className="px-5 py-4">
                        <span className="rounded-full border border-ink/10 bg-ink/[0.04] px-2.5 py-1 font-mono text-[0.68rem] font-bold">{f.area}</span>
                      </td>
                      <td className="px-5 py-4 text-foreground">{f.issue}</td>
                      <td className="px-5 py-4 font-mono text-[0.76rem] text-muted-dark">{f.where}</td>
                      <td className="px-5 py-4">
                        <span className="inline-flex items-center gap-1 rounded-full bg-teal-bright/15 px-2.5 py-1 font-mono text-[0.68rem] font-bold text-primary">
                          <Check size={12} aria-hidden="true" /> fixed
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Reveal>
          </div>
        </section>

        <section className="py-16 lg:py-24">
          <div className="mx-auto w-[min(1200px,calc(100%-40px))]">
            <SectionHead eyebrow="how it works" title="Three steps, no calls." />
            <RevealGroup className="mt-12 grid gap-4 md:grid-cols-3">
              {STEPS.map((s) => (
                <div key={s.n} className="relative rounded-2xl border border-ink/10 bg-card p-6">
                  <span className="font-display text-[2.4rem] leading-none font-black text-gold">{s.n}</span>
                  <h3 className="mt-4 font-display text-[1.08rem] font-extrabold">{s.title}</h3>
                  <p className="mt-2 text-[0.9rem] leading-relaxed text-muted-dark">{s.body}</p>
                </div>
              ))}
            </RevealGroup>
          </div>
        </section>

        <section id="free" className="py-16 lg:py-24">
          <div className="mx-auto grid w-[min(1200px,calc(100%-40px))] items-center gap-10 lg:grid-cols-2">
            <SectionHead
              eyebrow="free first"
              title="Run the score yourself."
              lede="The mechanical half of the audit is open source. Run it on your src folder; if it comes back 95 or higher and you like the page, you may not need us."
            />
            <Reveal delay={80} className="min-w-0">
              <CommandRow />
              <p className="mt-3 font-mono text-[0.72rem] text-muted-dark">Python 3.9+. Nothing is uploaded; it reads files on your machine.</p>
            </Reveal>
          </div>
        </section>

        <section id="faq" className="py-16 lg:py-24">
          <div className="mx-auto w-[min(1200px,calc(100%-40px))]">
            <SectionHead center eyebrow="questions" title="Before you send it." />
            <dl className="mx-auto mt-10 max-w-[720px] divide-y divide-ink/[0.08] border-t border-ink/[0.08]">
              {FAQS.map((f, i) => (
                <details key={f.q} className="group py-5" open={i === 0}>
                  <summary className="flex cursor-pointer list-none items-baseline justify-between gap-4 font-display text-[1.02rem] font-bold text-foreground">
                    {f.q}
                    <span className="flex-none font-mono text-lg font-normal text-muted-dark group-open:hidden">+</span>
                    <span className="hidden flex-none font-mono text-lg font-normal text-muted-dark group-open:inline">−</span>
                  </summary>
                  <p className="mt-2.5 max-w-[62ch] text-[0.95rem] leading-relaxed text-muted-dark">{f.a}</p>
                </details>
              ))}
            </dl>
          </div>
        </section>

        <section className="relative isolate overflow-hidden py-20 lg:py-28">
          <div aria-hidden="true" className="absolute top-1/2 left-1/2 -z-10 h-[400px] w-[800px] max-w-full -translate-x-1/2 -translate-y-1/2 rounded-full bg-teal/20 blur-[120px]" />
          <Reveal className="mx-auto flex w-[min(1200px,calc(100%-40px))] flex-col items-center text-center">
            <h2 className="max-w-[min(20ch,100%)] font-display text-[clamp(2rem,4.4vw,3.4rem)] leading-[1.05] font-extrabold tracking-[-0.02em]">
              ${PRICE}, {TURNAROUND}, one report.
            </h2>
            <div className="mt-8">
              <Cta large />
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-ink/[0.08] py-10">
        <div className="mx-auto flex w-[min(1200px,calc(100%-40px))] flex-wrap items-center justify-between gap-6 text-[0.82rem] text-muted-dark">
          <a href="/" className="flex items-center gap-2.5 font-display text-[1.05rem] font-black text-foreground">
            <img src="/assets/mark-tastemaker.svg" alt="" width={26} height={26} />
            <span>tastemaker</span>
          </a>
          <div className="flex flex-wrap items-center gap-6">
            <a href="/" className="transition-colors hover:text-foreground">Home</a>
            <a href={REPO} target="_blank" rel="noopener" className="transition-colors hover:text-foreground">GitHub</a>
            <a href={`${REPO}/blob/main/LICENSE`} target="_blank" rel="noopener" className="transition-colors hover:text-foreground">MIT</a>
          </div>
        </div>
      </footer>
    </>
  )
}
