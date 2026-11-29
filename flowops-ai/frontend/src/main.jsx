import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import GetStarted from "./GetStarted.jsx";
import "./style.css";

const SESSION_KEY = "flowops_workspace_opened_v1";

function FlowOpsRoot() {
  const [entered, setEntered] = useState(() => {
    try { return sessionStorage.getItem(SESSION_KEY) === "true"; }
    catch { return false; }
  });

  const start = () => {
    try { sessionStorage.setItem(SESSION_KEY, "true"); } catch { /* storage may be blocked */ }
    setEntered(true);
  };

  const home = () => {
    try { sessionStorage.removeItem(SESSION_KEY); } catch { /* storage may be blocked */ }
    setEntered(false);
  };

  return entered ? <App onHome={home} /> : <GetStarted onStart={start} />;
}

createRoot(document.getElementById("root")).render(<FlowOpsRoot />);
