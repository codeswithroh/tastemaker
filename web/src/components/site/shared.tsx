import type { ReactNode } from "react"

export function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <p className="mb-6 inline-flex w-max items-center gap-2 rounded-full border border-ink/10 bg-ink/[0.04] px-3.5 py-1.5 font-mono text-[0.66rem] font-bold tracking-[0.14em] text-muted-dark uppercase backdrop-blur-xl">
      <span className="inline-block h-1.5 w-1.5 rounded-full bg-teal-bright" />
      {children}
    </p>
  )
}

export function SectionHead({
  eyebrow,
  title,
  lede,
  center = false,
}: {
  eyebrow: string
  title: ReactNode
  lede?: string
  center?: boolean
}) {
  return (
    <div className={center ? "flex flex-col items-center text-center" : ""}>
      <Eyebrow>{eyebrow}</Eyebrow>
      <h2 className="max-w-[min(20ch,100%)] font-display text-[clamp(2rem,4.2vw,3.4rem)] leading-[1.06] font-extrabold tracking-[-0.02em] text-foreground">
        {title}
      </h2>
      {lede && (
        <p className="mt-5 max-w-[min(54ch,100%)] text-[clamp(0.98rem,1.2vw,1.1rem)] leading-relaxed text-muted-dark">
          {lede}
        </p>
      )}
    </div>
  )
}
