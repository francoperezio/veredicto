import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";

// The landing is its own chunk: the app never downloads vgpu or the 3D scene.
const Landing = lazy(() => import("./landing/Landing"));
// And the app is its own chunk: the landing never downloads the glass kit.
const App = lazy(() => import("./App").then((m) => ({ default: m.App })));

function Root() {
  const [path, setPath] = useState(location.pathname);
  const [first, setFirst] = useState<string | undefined>();     // the rule typed on the landing, carried into a new chat
  useEffect(() => {
    const back = () => setPath(location.pathname);
    addEventListener("popstate", back);
    return () => removeEventListener("popstate", back);
  }, []);
  if (path === "/") {
    const open = (rule?: string) => { setFirst(rule); history.pushState(null, "", "/app"); scrollTo(0, 0); setPath("/app"); };
    return <Suspense fallback={<div className="landing-boot" />}><Landing onOpen={open} /></Suspense>;
  }
  return <Suspense fallback={null}><App first={first} /></Suspense>;
}

createRoot(document.getElementById("root")!).render(<Root />);
