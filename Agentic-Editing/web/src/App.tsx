import { useHash } from "./hooks";
import { ProjectView } from "./ProjectView";
import { Projects } from "./Projects";

export function App() {
  const hash = useHash();
  const m = hash.match(/^#\/p\/([a-z0-9-]+)(\/create)?$/);
  if (m) return <ProjectView key={m[1]} slug={m[1]} tab={m[2] ? "create" : "edit"} />;
  return <Projects />;
}
