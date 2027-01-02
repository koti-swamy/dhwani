import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { forgetLaptop } from "./lib/deviceSongs";
import { startApp } from "./lib/phoneApp";
import "./index.css";

void startApp(forgetLaptop).finally(() =>
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  )
);
