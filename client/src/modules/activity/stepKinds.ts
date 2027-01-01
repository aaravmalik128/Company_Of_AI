// What each kind of step looks like. One icon means one thing, everywhere in the panel.
// A new tool of ours in shared/tools.json needs a line here. Connected apps show their logo.
import {
  Brain,
  CircleStop,
  ClipboardList,
  createLucideIcon,
  FileText,
  GraduationCap,
  ListChecks,
  ListTree,
  type LucideIcon,
  Newspaper,
  Scale,
  ScrollText,
  ShieldQuestion,
  Table2,
  Telescope,
  Wrench,
} from "lucide-react";
import { APPS, logoOf } from "../connections/apps.ts";
import type { Step } from "./types.ts";

export type StepKind = {
  name: string;
  /** what the timeline says while it runs and after. Without them: the step's own title */
  doing?: string;
  did?: string;
} & ({ Icon: LucideIcon; logo?: undefined } | { logo: string });

// a globe with a magnifying glass: lucide has none
const WebSearch = createLucideIcon("web-search", [
  ["path", { d: "M12 22a10 10 0 1 1 10-10", key: "rim" }],
  ["path", { d: "M2 12h20", key: "equator" }],
  [
    "path",
    {
      d: "M12 22a14.500 14.500 0 0 1 0-20 14.500 14.500 0 0 1 4 10",
      key: "meridian",
    },
  ],
  ["circle", { cx: "17.500", cy: "17.500", r: "3", key: "lens" }],
  ["path", { d: "m22 22-2.300-2.300", key: "handle" }],
]);

export const THINKING: StepKind = { name: "Thinking", Icon: Brain };
export const OTHER: StepKind = { name: "Tool", Icon: Wrench };
const TOOLS: Record<string, StepKind> = {
  add_card: { name: "Whiteboard", Icon: ClipboardList },
  // the Researcher's own (agent/agents/researcher)
  start_research: { name: "Research", Icon: Telescope },
  save_file: { name: "Vault", Icon: FileText },
  save_scope: { name: "What to find out", Icon: FileText },
  save_questions: { name: "Questions", Icon: ListTree },
  save_verdicts: { name: "What is proven", Icon: ListChecks },
  save_report: { name: "Report", Icon: FileText },
  save_audit: { name: "Check of the report", Icon: ListChecks },
  save_challenge: { name: "Doubts", Icon: ShieldQuestion },
  save_chart: { name: "Parts of the idea", Icon: Table2 },
  // the two tools of a voice call (agent/voice/talker.py)
  look_at_whiteboard: {
    name: "Whiteboard",
    Icon: ClipboardList,
    doing: "Looking at the whiteboard",
    did: "Looked at the whiteboard",
  },
  stop_it: { name: "Stop work", Icon: CircleStop, did: "Stopped the work" },
  search: { name: "Web search", Icon: WebSearch }, // several searches at once
  read_pages: { name: "Reading pages", Icon: FileText },
  search_web: {
    name: "Web search",
    Icon: WebSearch,
  },
  search_news: {
    name: "News search",
    Icon: Newspaper,
  },
  search_papers: {
    name: "Research papers",
    Icon: GraduationCap,
  },
  search_patents: {
    name: "Patents",
    Icon: ScrollText,
    doing: "Looking for patents",
    did: "Looked for patents",
  },
  search_law: {
    name: "Laws",
    Icon: Scale,
  },
  read_page: {
    name: "Reading a page",
    Icon: FileText,
  },
};

export function kindOf({ kind, tool }: Pick<Step, "kind" | "tool">): StepKind {
  if (kind === "progress") return THINKING;
  const app = APPS.find((a) => tool?.startsWith(`${a.slug}_`));
  if (app) return { name: app.name, logo: logoOf(app) };
  return TOOLS[tool ?? ""] ?? OTHER;
}
