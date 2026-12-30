import { useEffect, useState } from "react";
import HomePage from "./pages/HomePage";
import PermitVerifyPage from "./pages/PermitVerifyPage";
import PublicReportPage from "./pages/PublicReportPage";

function readRoute() {
  const path = window.location.pathname;
  if (path.startsWith("/verify/")) {
    return { page: "verify", token: decodeURIComponent(path.slice("/verify/".length)) };
  }
  if (path === "/report") {
    return { page: "report", token: "" };
  }
  return { page: "home", token: "" };
}

export default function App() {
  const [route, setRoute] = useState(readRoute);

  useEffect(() => {
    const onPop = () => setRoute(readRoute());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  function navigateVerify(token) {
    window.history.pushState({}, "", `/verify/${encodeURIComponent(token)}`);
    setRoute({ page: "verify", token });
  }

  function navigateReport() {
    window.history.pushState({}, "", "/report");
    setRoute({ page: "report", token: "" });
  }

  function navigateHome() {
    window.history.pushState({}, "", "/");
    setRoute({ page: "home", token: "" });
  }

  if (route.page === "verify") {
    return <PermitVerifyPage initialToken={route.token} onBackHome={navigateHome} />;
  }
  if (route.page === "report") {
    return <PublicReportPage onBackHome={navigateHome} />;
  }
  return <HomePage onOpenVerify={navigateVerify} onOpenReport={navigateReport} />;
}
