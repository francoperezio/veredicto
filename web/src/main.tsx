import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./style.css";

// The landing is its own chunk: the app never downloads vgpu or the 3D scene.
const Landing = lazy(() => import("./landing/Landing"));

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
  return <App first={first} />;
}

createRoot(document.getElementById("root")!).render(<Root />);
