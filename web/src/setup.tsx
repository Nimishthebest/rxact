import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { Definitions } from "./definitions";

createRoot(document.getElementById("root")!).render(<StrictMode><Definitions /></StrictMode>);
