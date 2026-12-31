
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import "@fontsource-variable/inter";
import "@fontsource-variable/noto-sans-devanagari";
import "./index.css";

import { applyTextSize, applyTheme } from "./ui/theme";

import WelcomePage from "./auth/WelcomePage";
import Login from "./auth/Login";
import Register from "./auth/Register";
import VerifyEmail from "./auth/VerifyEmail";
import RequireAuth from "./auth/RequireAuth";
import CitizenApp from "./citizen/CitizenApp";
import OfficerApp from "./officer/OfficerApp";
import PublicStats from "./public/PublicStats";
import Kiosk from "./channels/Kiosk";
import WhatsApp from "./channels/WhatsApp";

// Apply saved theme and text-size settings
applyTextSize();
applyTheme();

// Render application
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>

        {/* Default page: the way in. The citizen pages need a signed-in account (docs/DECISIONS.md #175). */}
        <Route
          path="/"
          element={<Navigate to="/welcome" replace />}
        />

        {/* Welcome and authentication pages */}
        <Route path="/welcome" element={<WelcomePage />} />
        <Route path="/register" element={<Register />} />
        <Route path="/login" element={<Login />} />
        <Route path="/verify" element={<VerifyEmail />} />

        {/* Existing application pages */}
        <Route
          path="/citizen/*"
          element={
            <RequireAuth>
              <CitizenApp />
            </RequireAuth>
          }
        />
        <Route path="/officer/*" element={<OfficerApp />} />
        <Route path="/public" element={<PublicStats />} />
        <Route path="/whatsapp" element={<WhatsApp />} />
        <Route path="/kiosk" element={<Kiosk />} />

        {/* Unknown URLs go to the way in */}
        <Route path="*" element={<Navigate to="/welcome" replace />} />

      </Routes>
    </BrowserRouter>
  </React.StrictMode>
);
