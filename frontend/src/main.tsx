import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { fetchParts, type PartSpec } from "./api";
import { Configurator } from "./Configurator";
import { Page } from "./Layout";
import { Home, Parts, Pricing } from "./pages";
import "./theme.css";

function useRoute(): string {
  const read = () => window.location.hash.replace(/^#/, "") || "/";
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onChange = () => { setRoute(read()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

function Message({ title, text }: { title: string; text: string }) {
  return (
    <Page active="Parts">
      <section className="wrap page-head">
        <h1 className="display">{title}</h1>
        <p className="lead">{text}</p>
        <a className="button big" href="#/parts">Browse the parts</a>
      </section>
    </Page>
  );
}

function PartRoute({ id }: { id: string }) {
  const [state, setState] = useState<{ parts?: PartSpec[]; error?: string }>({});
  useEffect(() => {
    fetchParts().then((parts) => setState({ parts }), (e) => setState({ error: e.message }));
  }, []);

  if (state.error) return <Message title="The parts did not load." text={state.error} />;
  if (!state.parts) return <Page active="Parts"><section className="wrap page-head"><p className="lead">Loading the part…</p></section></Page>;
  const spec = state.parts.find((p) => p.id === id);
  if (!spec) return <Message title="That part is not on the frame." text="It may have been renamed, or the link is mistyped." />;
  return <Configurator key={spec.id} spec={spec} />;
}

function App() {
  const route = useRoute();
  if (route === "/") return <Home />;
  if (route === "/how") return <Home scrollToSteps />;
  if (route === "/parts") return <Parts />;
  if (route === "/pricing") return <Pricing />;
  if (route.startsWith("/parts/")) return <PartRoute id={route.slice("/parts/".length)} />;
  return <Message title="There is no page here." text="The link may be mistyped." />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
