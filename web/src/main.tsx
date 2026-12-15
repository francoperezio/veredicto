import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

// Two chunks: the landing does not wait for the app, and fetches it once it is on screen.
const loadApp = () => import("./App");
const App = lazy(() => loadApp().then((m) => ({ default: m.App })));
const Landing = lazy(() => import("./landing/Landing"));

function Root() {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const back = () => setPath(location.pathname);
    addEventListener("popstate", back);
    if (location.pathname === "/") setTimeout(loadApp, 2500);
    return () => removeEventListener("popstate", back);
  }, []);
  if (path === "/") {
    const open = () => { history.pushState(null, "", "/app"); scrollTo(0, 0); setPath("/app"); };
    return <Suspense fallback={<div className="landing-boot" />}><Landing onOpen={open} /></Suspense>;
  }
  return <Suspense fallback={<div className="landing-boot" />}><App /></Suspense>;
}

createRoot(document.getElementById("root")!).render(<Root />);
