export type BearColor = "blue" | "yellow" | "pink" | "green";

export const BEARS: Record<
  BearColor,
  { src: string; label: string; ring: string; tint: string }
> = {
  blue: {
    src: "/bears/blue.png",
    label: "Explorer bear",
    ring: "border-[#c9d4ff] bg-[#eef2ff]",
    tint: "border-[#dbe3ff] bg-[#f4f7ff]",
  },
  yellow: {
    src: "/bears/yellow.png",
    label: "Coder bear",
    ring: "border-[#ffe3a3] bg-[#fff8e6]",
    tint: "border-[#ffeec2] bg-[#fffaf0]",
  },
  pink: {
    src: "/bears/pink.png",
    label: "Artist bear",
    ring: "border-[#ffd3df] bg-[#fff1f5]",
    tint: "border-[#ffe0e9] bg-[#fff6f9]",
  },
  green: {
    src: "/bears/green.png",
    label: "Scholar bear",
    ring: "border-[#c9ebd2] bg-[#eef9f1]",
    tint: "border-[#d8f0df] bg-[#f5fbf7]",
  },
};

export function bearForTool(name: string): BearColor {
  switch (name) {
    case "run_art_director":
      return "pink";
    case "render_posters":
    case "edit_artifact":
      return "yellow";
    case "audit_posters":
      return "green";
    default:
      return "blue";
  }
}

export function bearForAgent(agent: string): BearColor {
  const a = (agent || "").toLowerCase();
  if (a.includes("art")) return "pink";
  if (a.includes("canvas") || a.includes("render") || a.includes("builder")) return "yellow";
  if (a.includes("compliance") || a.includes("audit") || a.includes("critic")) return "green";
  return "blue";
}
