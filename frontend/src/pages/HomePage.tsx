import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  Check,
  ChevronRight,
  ClipboardList,
  Cpu,
  Database,
  ExternalLink,
  FileSearch,
  GitBranch,
  Layers,
  Loader2,
  Lock,
  Menu,
  Scale,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { useAppRouter } from '../hooks/useRouter';
import { useSession } from '../hooks/useSession';

const GITHUB_URL = 'https://github.com/Vasudha1512/OpsIQ';

interface ShowcaseItem {
  id: string;
  eyebrow: string;
  title: string;
  description: string;
  highlights: string[];
  image: string;
  alt: string;
  route: string;
  urlLabel: string;
}

const NAV_LINKS = [
  { label: 'Product', href: '#product' },
  { label: 'Features', href: '#features' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'About', href: '#about' },
];

const HERO_PILLARS = [
  'Evidence-backed investigation',
  'Guided SAP troubleshooting',
  'Human-validated recommendations',
];

const INTRO_BENEFITS = [
  {
    index: '01',
    title: 'Understand incidents with contextual AI assistance.',
    description:
      'OpsIQ extracts SAP error codes, transaction codes, ABAP dump names, and IDoc statuses directly from incident intake to frame the investigation before analysis begins.',
  },
  {
    index: '02',
    title: 'Retrieve relevant SAP knowledge with source citations.',
    description:
      'Hybrid semantic and exact-match retrieval pulls runbook passages across related modules and surfaces clickable [S1]–[Sk] excerpts alongside every documented fact.',
  },
  {
    index: '03',
    title: 'Follow structured investigation steps with human oversight.',
    description:
      'Recommendations stay read-only, separate confirmed facts from hypotheses, and produce concise handoff summaries so analysts retain full operational control.',
  },
];

const FEATURES: Array<{
  title: string;
  description: string;
  icon: ReactNode;
  accent: string;
}> = [
  {
    title: 'AI Incident Investigation',
    description:
      'Structured Gemini-powered analysis transforms raw SAP errors into problem understanding, documented facts, ranked hypotheses, and persisted follow-up threads.',
    icon: <Sparkles className="h-5 w-5" aria-hidden="true" />,
    accent: 'border-blue-100 bg-blue-50/80 text-[#2563EB]',
  },
  {
    title: 'SAP Knowledge Retrieval',
    description:
      'Persistent ChromaDB vector search with ONNX MiniLM embeddings and deterministic exact-match boosting surfaces relevant MM, SD, FI, CO, Integration, and BASIS context.',
    icon: <Database className="h-5 w-5" aria-hidden="true" />,
    accent: 'border-teal-100 bg-teal-50/80 text-[#0D9488]',
  },
  {
    title: 'Guided Troubleshooting',
    description:
      'Switch between Junior Guided explanations and Senior Concise checklists, track completed checks, and capture ticket-ready resolution summaries with one click.',
    icon: <ClipboardList className="h-5 w-5" aria-hidden="true" />,
    accent: 'border-slate-200 bg-[#F1F5F9] text-[#17365D]',
  },
  {
    title: 'Safe Human-Validated Recommendations',
    description:
      'Post-generation guardrails strip invalid citations, filter unsafe mutating actions, flag missing evidence honestly, and require manual verification in SAP.',
    icon: <ShieldCheck className="h-5 w-5" aria-hidden="true" />,
    accent: 'border-emerald-100 bg-emerald-50/80 text-[#15803D]',
  },
];

const PROCESS_STAGES = [
  {
    code: '01',
    title: 'Describe the Incident',
    description:
      'Capture the SAP error text, module context, and observed symptoms. Deterministic parsing extracts message codes, T-codes, dumps, and IDoc statuses.',
  },
  {
    code: '02',
    title: 'Retrieve Relevant Knowledge',
    description:
      'Search indexed runbooks using semantic similarity plus exact-match boosting across modules, applying a strict relevance threshold before generation.',
  },
  {
    code: '03',
    title: 'Investigate with AI',
    description:
      'Gemini receives the actual retrieved passages and returns structured output distinguishing facts, hypotheses, read-only steps, and knowledge gaps.',
  },
  {
    code: '04',
    title: 'Review Evidence and Next Steps',
    description:
      'Inspect linked source excerpts, verify findings manually in your SAP environment, continue with follow-up questions, and save a grounded summary.',
  },
];

const SHOWCASE_ITEMS: ShowcaseItem[] = [
  {
    id: 'investigation',
    eyebrow: 'Investigation Workbench',
    title: 'AI Investigation Workbench',
    description:
      'A focused three-column environment uniting persisted incident threads, structured AI analysis, and clickable evidence citations so analysts never lose context.',
    highlights: [
      'Junior Guided and Senior Concise modes',
      'Collapsible facts, hypotheses, steps, and guardrail audit',
      'MongoDB-backed history across navigation and reload',
    ],
    image: '/screenshots/investigation.png',
    alt: 'OpsIQ AI Investigation Workbench displaying a grounded SAP ME 083 investigation with structured output and five source citations',
    route: '/investigate',
    urlLabel: 'opsiq.local/investigate',
  },
  {
    id: 'dashboard',
    eyebrow: 'Operations Overview',
    title: 'Dashboard and Analytics',
    description:
      'Monitor real-time service readiness, incident counts across all five lifecycle statuses, module and priority distributions, and indexed knowledge coverage.',
    highlights: [
      'Live MongoDB, ChromaDB, and Gemini readiness tiles',
      'Status donut, module distribution, and priority breakdowns',
      'Zero fabricated metrics or simulated historical charts',
    ],
    image: '/screenshots/dashboard.png',
    alt: 'OpsIQ Enterprise Dashboard showing live KPI cards, incident status donut, SAP module distribution, priority distribution, and backend service health',
    route: '/dashboard',
    urlLabel: 'opsiq.local/dashboard',
  },
  {
    id: 'incidents',
    eyebrow: 'Case Operations',
    title: 'Incident Management',
    description:
      'Search, filter, prioritize, and update SAP support cases with automatic code extraction, safe delete confirmations, and direct handoff to AI investigation.',
    highlights: [
      'Search by title, description, error code, or T-code',
      'Module, status, and priority filtering',
      'Full incident detail timeline and resolution notes',
    ],
    image: '/screenshots/incidents.png',
    alt: 'OpsIQ Incident Console listing educational SAP incidents with modules, statuses, priorities, extracted codes, and turn counts',
    route: '/incidents',
    urlLabel: 'opsiq.local/incidents',
  },
  {
    id: 'knowledge',
    eyebrow: 'Knowledge Registry',
    title: 'SAP Knowledge Base',
    description:
      'Manage PDF, Markdown, TXT, CSV, and JSON troubleshooting sources with SHA-256 deduplication, scenario-aware chunk previews, and non-LLM semantic search.',
    highlights: [
      'Consistent MongoDB and ChromaDB document lifecycle',
      'Ordered chunk previews with headings and SAP tokens',
      'Direct semantic + exact-match retrieval testing',
    ],
    image: '/screenshots/knowledge-base.png',
    alt: 'OpsIQ Knowledge Base listing indexed educational SAP runbooks, chunk counts, and embedding model status',
    route: '/knowledge',
    urlLabel: 'opsiq.local/knowledge',
  },
];

const TRUST_CONTROLS = [
  {
    title: 'Source citations',
    description:
      'Every documented fact, hypothesis, and step links directly to retrieved [S1]–[Sk] chunk IDs with full excerpt inspection.',
    icon: <FileSearch className="h-4 w-4 text-[#17365D]" aria-hidden="true" />,
  },
  {
    title: 'Evidence-grounded responses',
    description:
      'When indexed knowledge falls below the relevance threshold, OpsIQ refuses to speculate instead of inventing unsupported fixes.',
    icon: <BookOpenCheck className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />,
  },
  {
    title: 'Facts separated from hypotheses',
    description:
      'Verified runbook statements are structurally separated from likely causes so analysts clearly distinguish certainty from assumption.',
    icon: <Scale className="h-4 w-4 text-[#2563EB]" aria-hidden="true" />,
  },
  {
    title: 'Read-only investigation recommendations',
    description:
      'Post-generation guardrails filter mutating instructions and keep troubleshooting focused on safe display and diagnostic checks.',
    icon: <Lock className="h-4 w-4 text-[#17365D]" aria-hidden="true" />,
  },
  {
    title: 'No automatic SAP transaction execution',
    description:
      'OpsIQ operates standalone with no live SAP ECC or S/4HANA connection and never executes transactions or modifies configuration.',
    icon: <ShieldCheck className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />,
  },
  {
    title: 'Human validation',
    description:
      'Every recommended check and summary explicitly requires analyst confirmation in the target SAP system before action.',
    icon: <UserCheck className="h-4 w-4 text-[#15803D]" aria-hidden="true" />,
  },
];

const TECH_STACK = [
  { name: 'React', detail: 'Interface', icon: <Layers className="h-4 w-4 text-[#2563EB]" aria-hidden="true" /> },
  { name: 'TypeScript', detail: 'Type Safety', icon: <GitBranch className="h-4 w-4 text-[#17365D]" aria-hidden="true" /> },
  { name: 'Python', detail: 'AI & Parsing', icon: <FileSearch className="h-4 w-4 text-[#17365D]" aria-hidden="true" /> },
  { name: 'FastAPI', detail: 'REST API', icon: <Cpu className="h-4 w-4 text-[#0D9488]" aria-hidden="true" /> },
  { name: 'Gemini AI', detail: 'Reasoning', icon: <Sparkles className="h-4 w-4 text-[#2563EB]" aria-hidden="true" /> },
  { name: 'ChromaDB', detail: 'Vector Store', icon: <Database className="h-4 w-4 text-[#0D9488]" aria-hidden="true" /> },
  { name: 'RAG', detail: 'Retrieval', icon: <SearchCheck className="h-4 w-4 text-[#2563EB]" aria-hidden="true" /> },
  { name: 'MongoDB', detail: 'Persistence', icon: <Database className="h-4 w-4 text-[#15803D]" aria-hidden="true" /> },
];

function OpsIQBrandMark() {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="7" fill="#17365D" />
        <rect
          x="6.5"
          y="8.5"
          width="19"
          height="15"
          rx="2.5"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth="1.9"
        />
        <circle cx="12.2" cy="16" r="2.5" fill="#0D9488" />
        <path
          d="M17.2 13.4H22M17.2 18.6H22"
          stroke="#E2E8F0"
          strokeWidth="1.9"
          strokeLinecap="round"
        />
      </svg>
      <span className="min-w-0">
        <span className="block text-[15px] leading-tight font-bold tracking-tight text-[#17365D]">
          OpsIQ
        </span>
        <span className="block text-[10px] leading-tight font-medium tracking-[0.08em] text-[#64748B] uppercase">
          Operations Intelligence
        </span>
      </span>
    </span>
  );
}

function ProductBrowserFrame({
  src,
  alt,
  urlLabel,
  onInspect,
  elevated = false,
}: {
  src: string;
  alt: string;
  urlLabel: string;
  onInspect: () => void;
  elevated?: boolean;
}) {
  return (
    <div
      className={`overflow-hidden rounded-xl border border-[#E2E8F0] bg-white ${
        elevated
          ? 'shadow-[0_20px_50px_-12px_rgba(23,43,77,0.14),0_4px_14px_-4px_rgba(23,43,77,0.06)]'
          : 'shadow-[0_10px_30px_-10px_rgba(23,43,77,0.10),0_2px_8px_-2px_rgba(23,43,77,0.04)]'
      }`}
    >
      <div className="flex items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5">
        <div className="flex items-center gap-1.5" aria-hidden="true">
          <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
          <span className="h-2.5 w-2.5 rounded-full bg-slate-200" />
          <span className="h-2.5 w-2.5 rounded-full bg-slate-200" />
        </div>
        <span className="truncate rounded border border-[#E2E8F0] bg-white px-3 py-0.5 font-mono text-[10px] text-[#64748B]">
          {urlLabel}
        </span>
        <span className="w-10 shrink-0" aria-hidden="true" />
      </div>
      <button
        type="button"
        onClick={onInspect}
        aria-label={`Inspect screenshot: ${alt}`}
        className="group block w-full cursor-zoom-in overflow-hidden bg-[#F5F7FA] text-left focus-visible:outline-offset-[-2px]"
      >
        <img
          src={src}
          alt={alt}
          loading="eager"
          className="block aspect-[16/10] w-full object-cover object-top transition-transform duration-300 ease-out group-hover:scale-[1.012]"
        />
      </button>
    </div>
  );
}

export function HomePage() {
  const { navigate } = useAppRouter();
  const { launchDemoWorkspace, isBusy, error: sessionError, clearError } = useSession();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [lightboxItem, setLightboxItem] = useState<ShowcaseItem | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);

  const launchWorkspace = async (path = '/dashboard') => {
    if (isBusy) return;
    setMobileMenuOpen(false);
    setLaunchError(null);
    clearError();
    const ok = await launchDemoWorkspace();
    if (ok) {
      navigate(path);
    } else {
      setLaunchError(
        sessionError || 'Unable to launch the demo workspace. Please retry.',
      );
    }
  };

  const displayedError = launchError ? sessionError || launchError : null;
  const ctaLabel = isBusy ? 'Launching demo workspace...' : 'Launch Demo Workspace';

  const scrollToSection = (href: string) => {
    setMobileMenuOpen(false);
    if (href === '#top') {
      window.scrollTo?.({ top: 0, behavior: 'smooth' });
      return;
    }
    const id = href.replace(/^#/, '');
    const target = document.getElementById(id);
    if (target && typeof target.scrollIntoView === 'function') {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div id="top" className="min-h-screen bg-white text-[#172B4D]">
      {/* SECTION 1 — Enterprise Navigation Bar */}
      <header className="sticky top-0 z-40 border-b border-[#E2E8F0] bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-[1280px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <a
            href="#top"
            onClick={(e) => {
              e.preventDefault();
              scrollToSection('#top');
            }}
            className="shrink-0 rounded-md focus-visible:outline-offset-4"
            aria-label="OpsIQ Home"
          >
            <OpsIQBrandMark />
          </a>

          <nav aria-label="Primary homepage navigation" className="hidden items-center md:flex md:gap-5 lg:gap-8">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                onClick={(e) => {
                  e.preventDefault();
                  scrollToSection(link.href);
                }}
                className="whitespace-nowrap text-[13px] font-medium text-[#64748B] transition-colors hover:text-[#17365D]"
              >
                {link.label}
              </a>
            ))}
          </nav>

          <div className="flex shrink-0 items-center gap-2.5">
            <button
              type="button"
              disabled={isBusy}
              aria-busy={isBusy}
              onClick={() => void launchWorkspace('/dashboard')}
              className="ops-btn-navy hidden whitespace-nowrap px-3.5 py-2 text-xs disabled:cursor-wait disabled:opacity-70 sm:inline-flex lg:px-4 lg:text-[13px]"
            >
              {ctaLabel}
              {isBusy ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-expanded={mobileMenuOpen}
              aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-[#172B4D] transition-colors hover:bg-[#F5F7FA] md:hidden"
            >
              {mobileMenuOpen ? (
                <X className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Menu className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          </div>
        </div>

        {mobileMenuOpen ? (
          <nav
            aria-label="Mobile homepage navigation"
            className="border-t border-[#E2E8F0] bg-white px-4 py-4 md:hidden"
          >
            <div className="flex flex-col gap-1">
              {NAV_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={(e) => {
                    e.preventDefault();
                    scrollToSection(link.href);
                  }}
                  className="rounded-lg px-3 py-2.5 text-sm font-medium text-[#172B4D] transition-colors hover:bg-[#F5F7FA]"
                >
                  {link.label}
                </a>
              ))}
              <button
                type="button"
                disabled={isBusy}
                aria-busy={isBusy}
                onClick={() => void launchWorkspace('/dashboard')}
                className="ops-btn-navy mt-2 w-full px-4 py-2.5 text-sm disabled:cursor-wait disabled:opacity-70"
              >
                {ctaLabel}
                {isBusy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </nav>
        ) : null}
      </header>

      <main>
        {/* SECTION 2 — Two-Column Executive Hero */}
        <section className="border-b border-[#E2E8F0] bg-white">
          <div className="mx-auto max-w-[1280px] px-4 py-14 sm:px-6 sm:py-20 lg:px-8 lg:py-24">
            <div className="grid items-center gap-12 lg:grid-cols-12 lg:gap-10">
              {/* Left column: concise enterprise positioning */}
              <div className="lg:col-span-5">
                <p className="text-[11px] font-semibold tracking-[0.14em] text-[#0D9488] uppercase">
                  AI-Powered SAP Operations Intelligence
                </p>

                <h1 className="mt-4 text-3xl leading-[1.12] font-bold tracking-tight text-[#17365D] sm:text-4xl xl:text-[46px]">
                  Resolve SAP Complexity With Intelligent Investigation.
                </h1>

                <p className="mt-5 text-[15px] leading-relaxed text-[#64748B] sm:text-base">
                  Investigate SAP incidents, discover relevant technical knowledge and guide
                  troubleshooting with evidence-backed AI assistance.
                </p>

                <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
                  <button
                    type="button"
                    disabled={isBusy}
                    aria-busy={isBusy}
                    onClick={() => void launchWorkspace('/dashboard')}
                    className="ops-btn-primary w-full px-5 py-3 text-sm disabled:cursor-wait disabled:opacity-70 sm:w-auto"
                  >
                    {ctaLabel}
                    {isBusy ? (
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                  <a
                    href="#product"
                    onClick={(e) => {
                      e.preventDefault();
                      scrollToSection('#product');
                    }}
                    className="ops-btn-secondary w-full px-5 py-3 text-sm sm:w-auto"
                  >
                    Explore Platform
                  </a>
                </div>

                {displayedError ? (
                  <div
                    role="alert"
                    className="mt-4 flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50/90 px-3.5 py-2.5 text-xs leading-relaxed text-[#991B1B]"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <div className="flex-1">
                      <p className="font-medium">{displayedError}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setLaunchError(null);
                        clearError();
                      }}
                      className="rounded px-1 font-semibold hover:bg-red-100"
                      aria-label="Dismiss launch error"
                    >
                      ×
                    </button>
                  </div>
                ) : null}

                <ul className="mt-8 space-y-2.5 border-t border-[#E2E8F0] pt-6">
                  {HERO_PILLARS.map((pillar) => (
                    <li
                      key={pillar}
                      className="flex items-center gap-2.5 text-[13px] font-medium text-[#172B4D]"
                    >
                      <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-teal-50 text-[#0D9488]">
                        <Check className="h-3 w-3 stroke-[2.5]" aria-hidden="true" />
                      </span>
                      <span>{pillar}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Right column: real framed OpsIQ product screenshot */}
              <div className="min-w-0 lg:col-span-7">
                <ProductBrowserFrame
                  src="/screenshots/dashboard.png"
                  alt="OpsIQ Enterprise Dashboard showing live KPI cards, incident status breakdown, SAP module distribution, priority distribution, and backend service health"
                  urlLabel="opsiq.local/dashboard"
                  elevated
                  onInspect={() => setLightboxItem(SHOWCASE_ITEMS[1])}
                />
                <p className="mt-3 text-right text-[11px] text-[#64748B]">
                  Live capture from the OpsIQ educational demo workspace · Click to inspect
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 3 — Product Introduction */}
        <section id="product" className="border-b border-[#E2E8F0] bg-[#F5F7FA] py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#2563EB] uppercase">
                Platform Overview
              </p>
              <h2 className="mt-2.5 text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                A Smarter Approach to SAP Support.
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-[#64748B]">
                Built for analysts who need clarity across complex, cross-module SAP errors—without
                sacrificing traceability or operational safety.
              </p>
            </div>

            <div className="mt-12 grid gap-8 md:grid-cols-3">
              {INTRO_BENEFITS.map((item) => (
                <div key={item.index} className="border-t-2 border-[#17365D]/15 pt-6">
                  <span className="font-mono text-xs font-semibold text-[#0D9488]">
                    {item.index}
                  </span>
                  <h3 className="mt-2.5 text-base leading-snug font-semibold text-[#172B4D]">
                    {item.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-[#64748B]">
                    {item.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* SECTION 4 — Features */}
        <section id="features" className="border-b border-[#E2E8F0] bg-white py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#0D9488] uppercase">
                Capabilities
              </p>
              <h2 className="mt-2.5 text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                Intelligence Across the Investigation Workflow.
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-[#64748B]">
                Four tightly integrated capabilities connect intake parsing, vector retrieval,
                structured AI reasoning, and human review.
              </p>
            </div>

            <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {FEATURES.map((feat) => (
                <article
                  key={feat.title}
                  className="group flex h-full flex-col rounded-xl border border-[#E2E8F0] bg-white p-6 transition-all duration-200 hover:border-[#CBD5E1] hover:shadow-[0_10px_28px_-12px_rgba(23,43,77,0.12)]"
                >
                  <div
                    className={`flex h-10 w-10 items-center justify-center rounded-lg border ${feat.accent}`}
                  >
                    {feat.icon}
                  </div>
                  <h3 className="mt-5 text-[15px] leading-snug font-semibold text-[#172B4D]">
                    {feat.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-[#64748B]">
                    {feat.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* SECTION 5 — How It Works (Enterprise Process Diagram) */}
        <section id="how-it-works" className="border-b border-[#E2E8F0] bg-[#F5F7FA] py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="mx-auto max-w-2xl text-center">
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#2563EB] uppercase">
                How It Works
              </p>
              <h2 className="mt-2.5 text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                From Incident to Evidence-Based Action.
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-[#64748B]">
                A transparent, repeatable four-stage pipeline ensures every AI recommendation traces
                back to retrieved technical documentation.
              </p>
            </div>

            <ol className="mt-14 grid gap-4 md:grid-cols-2 lg:grid-cols-4 lg:gap-0">
              {PROCESS_STAGES.map((stage, idx) => (
                <li key={stage.code} className="relative flex">
                  <div className="flex w-full flex-col rounded-xl border border-[#E2E8F0] bg-white p-6 shadow-[0_1px_2px_rgba(23,43,77,0.03)] lg:rounded-none lg:border-r-0 lg:first:rounded-l-xl lg:last:rounded-r-xl lg:last:border-r">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[#DBEAFE] bg-[#EFF6FF] font-mono text-xs font-bold text-[#17365D]">
                        {stage.code}
                      </span>
                      {idx < PROCESS_STAGES.length - 1 ? (
                        <ChevronRight
                          className="hidden h-4 w-4 text-[#94A3B8] lg:block"
                          aria-hidden="true"
                        />
                      ) : null}
                    </div>
                    <h3 className="mt-5 text-[15px] font-semibold text-[#172B4D]">
                      {stage.title}
                    </h3>
                    <p className="mt-2 text-[13px] leading-relaxed text-[#64748B]">
                      {stage.description}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* SECTION 6 — Product Showcase (Alternating Editorial Split Rows) */}
        <section id="showcase" className="border-b border-[#E2E8F0] bg-white py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#0D9488] uppercase">
                Product Showcase
              </p>
              <h2 className="mt-2.5 text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                One Workspace. Complete Investigation Visibility.
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-[#64748B]">
                Every screen below is captured directly from the working OpsIQ application running
                against MongoDB and persistent ChromaDB storage.
              </p>
            </div>

            <div className="mt-16 space-y-20 lg:space-y-24">
              {SHOWCASE_ITEMS.map((item, idx) => {
                const mediaFirst = idx % 2 === 1;
                return (
                  <article
                    key={item.id}
                    className="grid items-center gap-8 lg:grid-cols-12 lg:gap-12"
                  >
                    <div className={`lg:col-span-5 ${mediaFirst ? 'lg:order-2' : ''}`}>
                      <p className="text-[11px] font-semibold tracking-[0.14em] text-[#2563EB] uppercase">
                        {item.eyebrow}
                      </p>
                      <h3 className="mt-2 text-xl font-bold tracking-tight text-[#17365D] sm:text-2xl">
                        {item.title}
                      </h3>
                      <p className="mt-3 text-sm leading-relaxed text-[#64748B] sm:text-[15px]">
                        {item.description}
                      </p>
                      <ul className="mt-5 space-y-2">
                        {item.highlights.map((hl) => (
                          <li key={hl} className="flex items-start gap-2.5 text-[13px] text-[#172B4D]">
                            <Check
                              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#0D9488]"
                              aria-hidden="true"
                            />
                            <span>{hl}</span>
                          </li>
                        ))}
                      </ul>
                      <button
                        type="button"
                        onClick={() => launchWorkspace(item.route)}
                        className="mt-6 inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#17365D] transition-colors hover:text-[#2563EB]"
                      >
                        Open {item.title}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>

                    <div className={`min-w-0 lg:col-span-7 ${mediaFirst ? 'lg:order-1' : ''}`}>
                      <ProductBrowserFrame
                        src={item.image}
                        alt={item.alt}
                        urlLabel={item.urlLabel}
                        onInspect={() => setLightboxItem(item)}
                      />
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        {/* SECTION 7 — Trust and Safety */}
        <section id="about" className="border-b border-[#E2E8F0] bg-[#F5F7FA] py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="grid gap-12 lg:grid-cols-12 lg:items-start">
              <div className="lg:col-span-4">
                <p className="text-[11px] font-semibold tracking-[0.14em] text-[#0D9488] uppercase">
                  Trust &amp; Safety
                </p>
                <h2 className="mt-2.5 text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                  Built Around Evidence. Designed for Control.
                </h2>
                <p className="mt-4 border-l-2 border-[#0D9488] pl-4 text-sm leading-relaxed text-[#64748B]">
                  Operational SAP support demands discipline. OpsIQ pairs deterministic guardrails
                  with transparent evidence so analysts never rely on unverified claims.
                </p>
              </div>

              <div className="lg:col-span-8">
                <div className="grid overflow-hidden rounded-xl border border-[#E2E8F0] bg-white sm:grid-cols-2">
                  {TRUST_CONTROLS.map((ctrl, idx) => (
                    <div
                      key={ctrl.title}
                      className={`flex items-start gap-3.5 border-[#E2E8F0] p-6 ${
                        idx > 0 ? 'border-t' : ''
                      } ${idx < 2 ? 'sm:border-t-0' : ''} ${
                        idx % 2 === 1 ? 'sm:border-l' : ''
                      }`}
                    >
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#F8FAFC]">
                        {ctrl.icon}
                      </div>
                      <div className="min-w-0">
                        <h3 className="text-sm font-semibold text-[#172B4D]">{ctrl.title}</h3>
                        <p className="mt-1.5 text-[13px] leading-relaxed text-[#64748B]">
                          {ctrl.description}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 8 — Technology Stack */}
        <section className="border-b border-[#E2E8F0] bg-white py-16 sm:py-20">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <p className="text-[11px] font-semibold tracking-[0.14em] text-[#2563EB] uppercase">
                  Architecture &amp; Stack
                </p>
                <h2 className="mt-2 text-xl font-bold tracking-tight text-[#17365D] sm:text-2xl">
                  Built With Modern Full-Stack &amp; AI Technologies
                </h2>
              </div>
              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noreferrer"
                className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-[#64748B] transition-colors hover:text-[#17365D]"
              >
                Inspect architecture on GitHub
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
            </div>

            <div className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              {TECH_STACK.map((tech) => (
                <div
                  key={tech.name}
                  className="flex flex-col items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#F5F7FA]/60 px-3 py-4 text-center"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-md border border-[#E2E8F0] bg-white">
                    {tech.icon}
                  </span>
                  <span className="mt-2.5 text-xs font-semibold text-[#172B4D]">{tech.name}</span>
                  <span className="mt-0.5 text-[10px] text-[#64748B]">{tech.detail}</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* SECTION 9 — Final CTA */}
        <section className="bg-[#F5F7FA] py-20 sm:py-24">
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-8">
            <div className="overflow-hidden rounded-2xl border border-[#E2E8F0] border-t-[3px] border-t-[#17365D] bg-white px-6 py-12 text-center shadow-[0_8px_30px_-12px_rgba(23,43,77,0.08)] sm:px-12 sm:py-16">
              <h2 className="text-2xl font-bold tracking-tight text-[#17365D] sm:text-3xl">
                Bring More Intelligence to SAP Investigation.
              </h2>
              <p className="mx-auto mt-3.5 max-w-xl text-[15px] leading-relaxed text-[#64748B]">
                Explore a structured, evidence-driven approach to SAP troubleshooting.
              </p>
              <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
                <button
                  type="button"
                  disabled={isBusy}
                  aria-busy={isBusy}
                  onClick={() => void launchWorkspace('/dashboard')}
                  className="ops-btn-primary w-full px-6 py-3 text-sm disabled:cursor-wait disabled:opacity-70 sm:w-auto"
                >
                  {ctaLabel}
                  {isBusy ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
                <a
                  href={GITHUB_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="ops-btn-secondary w-full px-6 py-3 text-sm sm:w-auto"
                >
                  View GitHub Repository
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              </div>
              {displayedError ? (
                <p className="mx-auto mt-4 max-w-lg rounded-lg border border-red-200 bg-red-50/90 px-3.5 py-2 text-xs font-medium text-[#991B1B]">
                  {displayedError}
                </p>
              ) : null}
            </div>
          </div>
        </section>
      </main>

      {/* SECTION 10 — Enterprise Footer */}
      <footer className="border-t border-[#E2E8F0] bg-white">
        <div className="mx-auto max-w-[1280px] px-4 py-12 sm:px-6 lg:px-8">
          <div className="grid gap-10 md:grid-cols-12">
            <div className="md:col-span-5">
              <OpsIQBrandMark />
              <p className="mt-3.5 max-w-sm text-xs leading-relaxed text-[#64748B]">
                Standalone portfolio MVP demonstrating grounded RAG retrieval, deterministic safety
                guardrails, and evidence-backed SAP support investigation.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-8 text-xs sm:grid-cols-3 md:col-span-7">
              <div>
                <p className="font-semibold tracking-wider text-[#172B4D] uppercase">Product</p>
                <ul className="mt-3 space-y-2 text-[#64748B]">
                  {NAV_LINKS.map((link) => (
                    <li key={link.href}>
                      <a
                        href={link.href}
                        onClick={(e) => {
                          e.preventDefault();
                          scrollToSection(link.href);
                        }}
                        className="transition-colors hover:text-[#17365D]"
                      >
                        {link.label}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>

              <div>
                <p className="font-semibold tracking-wider text-[#172B4D] uppercase">Resources</p>
                <ul className="mt-3 space-y-2 text-[#64748B]">
                  <li>
                    <button
                      type="button"
                      onClick={() => launchWorkspace('/dashboard')}
                      className="transition-colors hover:text-[#17365D]"
                    >
                      Demo Workspace
                    </button>
                  </li>
                  <li>
                    <a
                      href={GITHUB_URL}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 transition-colors hover:text-[#17365D]"
                    >
                      GitHub Repository
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </a>
                  </li>
                </ul>
              </div>

              <div className="col-span-2 sm:col-span-1">
                <p className="font-semibold tracking-wider text-[#172B4D] uppercase">Technology</p>
                <p className="mt-3 leading-relaxed text-[#64748B]">
                  React 19, TypeScript, FastAPI, Python, Gemini AI, ChromaDB, ONNX MiniLM, RAG, and
                  MongoDB.
                </p>
              </div>
            </div>
          </div>

          <div className="mt-10 flex flex-col gap-2 border-t border-[#E2E8F0] pt-6 text-[11px] text-[#64748B] sm:flex-row sm:items-center sm:justify-between">
            <p>
              Educational prototype disclaimer: OpsIQ uses originally authored sample runbooks and
              educational demo incidents only. It has no live SAP integration and never executes SAP
              transactions.
            </p>
            <p className="shrink-0 font-medium text-[#475569]">OpsIQ Portfolio Project</p>
          </div>
        </div>
      </footer>

      {/* Screenshot Inspection Lightbox */}
      {lightboxItem ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`${lightboxItem.title} screenshot preview`}
          onClick={(e) => {
            if (e.target === e.currentTarget) setLightboxItem(null);
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#102845]/50 p-4 backdrop-blur-[2px] sm:p-6"
        >
          <div className="w-full max-w-5xl overflow-hidden rounded-2xl border border-[#E2E8F0] bg-white shadow-2xl">
            <div className="flex items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 sm:px-5">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-[#172B4D]">
                  {lightboxItem.title}
                </p>
                <p className="truncate text-xs text-[#64748B]">{lightboxItem.description}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const target = lightboxItem.route;
                    setLightboxItem(null);
                    launchWorkspace(target);
                  }}
                  className="ops-btn-navy hidden px-3 py-1.5 text-xs sm:inline-flex"
                >
                  Open View
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => setLightboxItem(null)}
                  aria-label="Close preview"
                  className="rounded-lg border border-[#E2E8F0] bg-white p-1.5 text-[#64748B] hover:text-[#172B4D]"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
            <div className="max-h-[78vh] overflow-auto bg-[#F5F7FA] p-3 sm:p-4">
              <img
                src={lightboxItem.image}
                alt={lightboxItem.alt}
                className="mx-auto block w-full rounded-lg border border-[#E2E8F0]"
              />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
