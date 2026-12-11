import { lazy, Suspense } from "react";
import React, { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./styles/app.css";
import { ApiError } from "./lib/api";
import { CURRENT_PHASE, MODULES } from "./lib/modules";
import { GuidedDemoProvider } from "./components/GuidedDemo";
import { Shell } from "./components/Shell";
import { Empty, ToastProvider } from "./components/ui";
import Overview from "./pages/Overview";
import DataSources from "./pages/DataSources";
import Admin from "./pages/Admin";
import Setup from "./pages/Setup";
import Planned from "./pages/Planned";
import Discovery from "./pages/Discovery";
import Explorer from "./pages/Explorer";
import Review from "./pages/Review";
import Registry from "./pages/Registry";

import Products, { ProductDetail } from "./pages/Products";

const Ask = lazy(() => import("./pages/Ask"));
const Agents = lazy(() => import("./pages/Agents"));
const Ontology = lazy(() => import("./pages/Ontology"));
const Documents = lazy(() => import("./pages/Documents"));
const Governance = lazy(() => import("./pages/Governance"));
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5000,
      retry: (n, err) => !(err instanceof ApiError && err.status < 500) && n < 2,
      refetchOnWindowFocus: false,
    },
  },
});

const BUILT: Record<string, React.ReactElement> = {
  "/": <Overview />, "/sources": <DataSources />, "/admin": <Admin />,
  "/discovery": <Discovery />, "/explorer": <Explorer />, "/review": <Review />,
  "/products": <Products />, "/registry": <Registry />, "/ask": <Suspense fallback={null}><Ask /></Suspense>, "/agents": <Suspense fallback={null}><Agents /></Suspense>, "/ontology": <Suspense fallback={null}><Ontology /></Suspense>, "/documents": <Suspense fallback={null}><Documents /></Suspense>, "/governance": <Suspense fallback={null}><Governance /></Suspense>,
};

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <GuidedDemoProvider>
          <Shell>
            <Routes>
              {MODULES.map((m) => (
                <Route key={m.path} path={m.path} element={m.phase <= CURRENT_PHASE && BUILT[m.path] ? BUILT[m.path] : <Planned module={m} />} />
              ))}
              <Route path="/setup" element={<Setup />} />
              <Route path="/products/:id" element={<ProductDetail />} />
              <Route path="*" element={<div className="page"><Empty title="Page not found">This address does not exist.</Empty></div>} />
            </Routes>
          </Shell>
          </GuidedDemoProvider>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
