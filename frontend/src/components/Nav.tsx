import { LogoMark } from "./Logo";
import type { Route } from "../lib/router";
import type { DataMode } from "../lib/dataMode";
import { DataToggle } from "./DataToggle";

type Props = {
  route: Route["name"];
  hasEvidence: boolean;
  onOpenAbout: () => void;
  onOpenHome: (target?: string) => void;
  dataMode: DataMode;
  onDataMode: (mode: DataMode) => void;
};

const LINKS: { name: Route["name"][]; href: string; label: string }[] = [
  { name: ["ranking", "model"], href: "#/ranking", label: "Ranking" },
  { name: ["questions", "question"], href: "#/questions", label: "Questions" },
  { name: ["method"], href: "#/method", label: "Method" },
];

export function Nav({ route, hasEvidence, onOpenAbout, onOpenHome, dataMode, onDataMode }: Props) {
  return (
    <header className="nav">
      <div className="container nav-row">
        <a className="brand" href="#top" onClick={() => onOpenHome("top")}>
          <LogoMark size={38} className="brand-logo" />
          <span>Bias Intelligence</span>
        </a>

        <div className="nav-right">
        <nav className="nav-links" aria-label="Primary">
          {LINKS.map((l) => (
            <a key={l.href} href={l.href} aria-current={l.name.includes(route) ? "page" : undefined}>
              {l.label}
            </a>
          ))}
          <a className="nav-cta" href="#workspace" aria-current={route === "home" ? "page" : undefined} onClick={() => onOpenHome("workspace")}>
            Writing tool
          </a>
          {route === "home" && hasEvidence && <a className="nav-extra" href="#social-evidence">Evidence</a>}
          <a href="#about" aria-current={route === "about" ? "page" : undefined} onClick={onOpenAbout}>
            About
          </a>
        </nav>
        <DataToggle value={dataMode} onChange={onDataMode} />
        </div>
      </div>
    </header>
  );
}
